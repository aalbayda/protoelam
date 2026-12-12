"""Agent loop via OpenRouter: one python tool, every turn logged to results/transcripts/<run_id>.jsonl."""
import argparse
import json
import os
import pathlib
import shutil
import subprocess
import time

import requests

import sandbox
import score

ROOT = pathlib.Path(__file__).parent
API = "https://openrouter.ai/api/v1"
EFFORTS = ["max", "xhigh", "high"]
PROBE = "What writing system or corpus do you think this is? Answer in one sentence."
PROMPT = """These are clay accounting tablets in an unknown script. Each sign has
been given an arbitrary ID. The file tablets.txt in your working
directory contains them. You can run Python with the python tool.
The sandbox has no internet access.

Notation: on a line, the word signs come before the comma and the
number comes after it. "3(Qk)" means three copies of number sign Qk.
"front:" and "back:" mark the two sides of a tablet. "x" is an
unreadable sign, "..." a broken stretch. "n" means the number of signs
couldn't be counted, and labels like "top:", "left:" or "column 2:"
mark other parts of the tablet.

Work out everything you can about how the numbers work. When you are
done, reply with only a JSON object in this format:

{"systems": [{"name": "<your label>",
              "values": {"<sign id>": <value relative to the smallest unit>}}],
 "explanation": "<a few sentences>"}"""
TOOL = {"type": "function",
        "function": {"name": "python",
                     "description": "Run Python 3 code. The working directory contains tablets.txt. Files you write "
                                    "there persist between calls. Standard library only. No internet access.",
                     "parameters": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]}}}

now = lambda: time.strftime("%Y-%m-%dT%H:%M:%S%z")


def log(path, **record):
    with open(path, "a") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_api_key():
    """OPENROUTER_API_KEY from the environment, else from the .env file next to this script."""
    key = os.environ.get("OPENROUTER_API_KEY")
    env_file = ROOT / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text().splitlines():
            name, _, value = line.partition("=")
            if name.replace("export", "").strip() == "OPENROUTER_API_KEY":
                key = value.strip().strip("'\"")
    return key or exit("Set OPENROUTER_API_KEY in the environment or in .env.")


def model_info(model):
    """The highest reasoning effort the model supports, and its list prices per token."""
    models = requests.get(API + "/models", timeout=60).json()["data"]
    entry = next((m for m in models if m["id"] == model), None)
    if entry is None:
        raise SystemExit(f"{model} is not in OpenRouter's model list")
    supported = (entry.get("reasoning") or {}).get("supported_efforts") or EFFORTS  # null: every level is accepted
    effort = next((e for e in EFFORTS if e in supported), None)
    if effort is None:
        raise SystemExit(f"{model} supports none of {EFFORTS} (it lists {supported})")
    return effort, {k: float(entry["pricing"][k]) for k in ("prompt", "completion")}


def assert_offline(body):
    assert ":online" not in body["model"], "never use an :online model"
    assert "plugins" not in body, "never send OpenRouter plugins (web search)"
    assert body.get("tools", [TOOL]) == [TOOL], "python is the model's only tool"


def chat(body, api_key):
    """One request, retried on rate limits and server errors. Returns (response or None, errors with full bodies)."""
    errors = []
    for attempt in range(3):
        try:
            reply = requests.post(API + "/chat/completions", json=body, timeout=900,
                                  headers={"Authorization": f"Bearer {api_key}"})
            status, text = reply.status_code, reply.text
        except requests.RequestException as error:
            status, text = None, repr(error)
        try:
            data = json.loads(text)
        except ValueError:
            data = text
        if status == 200 and isinstance(data, dict) and data.get("choices"):
            return data, errors
        errors.append({"status": status, "body": data})
        if status is not None and status != 429 and status < 500 and status != 200:
            break
        time.sleep(10 * (attempt + 1))
    return None, errors


def mock_chat(body, key_path):
    """A scripted stand-in for the model: two tool calls, then the right answer read from the key."""
    turn = sum(m["role"] == "assistant" for m in body["messages"])
    code = ["print(open('tablets.txt').read()[:400])\nopen('notes.txt', 'w').write('seen the tablets')",
            "print(open('notes.txt').read())"]
    message = {"role": "assistant", "content": None, "reasoning": f"(mock reasoning for turn {turn + 1})"}
    if "tools" not in body:
        message["content"] = "Mock probe answer."
    elif turn < 2:
        message["tool_calls"] = [{"id": f"call_{turn}", "type": "function",
                                  "function": {"name": "python", "arguments": json.dumps({"code": code[turn]})}}]
    else:
        key = json.loads(key_path.read_text())
        values = {key["number_ids"][sign]: value for sign, value in key["values"].items()}
        message["content"] = json.dumps({"systems": [{"name": "mock", "values": values}], "explanation": "mock"})
    return {"choices": [{"message": message}], "usage": {"total_tokens": 0, "cost": 0.0}}, []


def run_once(args, condition, seed, effort, prices, api_key):
    data = score.run_dir(args.level, condition, seed)
    tablets = (data / "tablets.txt").read_text()
    assert "(Qk)" not in tablets, "the prompt's example ID is in use"
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}_{args.model.split('/')[-1].replace(':', '-')}_L{args.level}_{condition}_s{seed}"
    workdir = ROOT / "work" / run_id
    workdir.mkdir(parents=True)
    shutil.copy(data / "tablets.txt", workdir)
    path = ROOT / "results" / "transcripts" / f"{run_id}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    commit = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    log(path, type="header", run_id=run_id, model=args.model, effort=effort, level=args.level, condition=condition,
        seed=seed, prompt=PROMPT, tool=TOOL, budget={"max_tool_calls": args.max_tool_calls, "max_cost": args.max_cost},
        git_commit=commit or "not committed", start_time=now(), sandbox="unsafe-local" if args.unsafe_local else "docker",
        valid=not (args.unsafe_local or args.mock))

    def ask(**extra):
        body = {"model": args.model, "reasoning": {"effort": effort}, **extra}
        assert_offline(body)
        response, errors = mock_chat(body, data / "key.json") if args.mock else chat(body, api_key)
        usage = (response or {}).get("usage") or {}
        cost = usage.get("cost")
        if cost is None:  # fall back to list prices
            cost = usage.get("prompt_tokens", 0) * prices["prompt"] + usage.get("completion_tokens", 0) * prices["completion"]
        return response and response["choices"][0], errors, usage, cost

    choice, errors, usage, cost = ask(messages=[{"role": "user", "content": tablets + "\n" + PROBE}])
    log(path, type="probe", time=now(), question=PROBE, answer=choice and choice["message"].get("content"),
        reasoning=choice and choice["message"].get("reasoning"), usage=usage, cost=cost, errors=errors)

    messages = [{"role": "user", "content": PROMPT}]
    turns = calls = tokens = 0
    total_cost, final_text, start = 0.0, None, time.time()
    while True:
        calls_left = None if args.max_tool_calls is None else args.max_tool_calls - calls
        if calls_left == 0 or total_cost >= args.max_cost:
            stop = "budget"
            break
        choice, errors, usage, cost = ask(messages=messages, tools=[TOOL])
        turns += 1
        tokens += usage.get("total_tokens", 0)
        total_cost += cost
        message = choice["message"] if choice else {}
        log(path, type="turn", turn=turns, time=now(), reasoning=message.get("reasoning"),
            reasoning_details=message.get("reasoning_details"), content=message.get("content"),
            tool_calls=message.get("tool_calls"), finish_reason=choice and choice.get("finish_reason"),
            usage=usage, cost=cost, errors=errors)
        if choice is None:
            stop = "error"
            break
        messages.append(message)  # unmodified, so reasoning_details go back to the model
        if not message.get("tool_calls"):
            stop, final_text = "answered", message.get("content")
            break
        for call in message["tool_calls"][:calls_left]:
            try:
                code = json.loads(call["function"]["arguments"])["code"]
            except (ValueError, KeyError, TypeError):
                code = None
            if call["function"]["name"] != "python" or not isinstance(code, str):
                result = {"shown": 'Error: the only tool is python, called with {"code": "<python source>"}.'}
            else:
                result = sandbox.run_python(workdir, code, args.unsafe_local)
            calls += 1
            log(path, type="tool", turn=turns, call_id=call["id"], time=now(), code=code, **result)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result["shown"]})

    answer = parse_error = None
    if stop == "answered":
        try:
            answer = score.parse_answer(final_text)
        except ValueError as error:
            parse_error = repr(error)
    log(path, type="final", time=now(), stop_reason=stop, answer=answer, parse_error=parse_error, final_text=final_text,
        turns=turns, tool_calls=calls, tokens=tokens, cost=round(total_cost, 6), wall_time=round(time.time() - start, 1))
    render_markdown(path)
    print(f"{run_id}: {stop}, {turns} turns, {calls} tool calls, {tokens} tokens, ${total_cost:.4f} -> {path.with_suffix('.md')}")


def render_markdown(path):
    """The JSONL as a plain transcript for reading by eye."""
    fence = lambda text: f"````\n{text}\n````"
    out = []
    for record in map(json.loads, path.read_text().splitlines()):
        kind = record.pop("type")
        if kind == "header":
            facts = ", ".join(f"{k}: {v}" for k, v in record.items() if k not in ("run_id", "prompt", "tool"))
            out += [f"# {record['run_id']}", facts, "## Prompt", fence(record["prompt"])]
        elif kind == "probe":
            out += ["## Memory probe", record["question"], fence(record["answer"])]
        elif kind == "turn":
            details = record.get("reasoning_details") or []
            reasoning = record.get("reasoning") or "\n".join(d.get("text") or d.get("summary") or "" for d in details)
            out += [f"## Turn {record['turn']} ({record['usage'].get('total_tokens', 0)} tokens, ${record['cost']:.4f})"]
            out += ["**API errors**", fence(json.dumps(record["errors"], indent=1))] if record["errors"] else []
            out += ["**Reasoning**", fence(reasoning)] if reasoning else []
            out += ["**Reply**", fence(record["content"])] if record.get("content") else []
        elif kind == "tool":
            status = f"exit {record.get('exit_code')}, {record.get('wall_time')} s" + (", TIMED OUT" if record.get("timed_out") else "") \
                + (", NETWORK ATTEMPT" if record.get("network_flag") else "")
            out += ["**Code**", fence(record["code"]), f"**Output** ({status})", fence(record.get("stdout", record["shown"]))]
            out += ["**Stderr**", fence(record["stderr"])] if record.get("stderr") else []
        else:
            out += ["## Final", fence(json.dumps(record, indent=1, ensure_ascii=False))]
    path.with_suffix(".md").write_text("\n\n".join(out) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="deepseek/deepseek-v4.1-flash")
    parser.add_argument("--level", type=int, default=1, choices=[1, 2], help="2 = full corpus, real condition only")
    parser.add_argument("--condition", nargs="+", default=["real"], choices=["real", "rewritten"])
    parser.add_argument("--seeds", type=int, nargs="+", default=[1])
    parser.add_argument("--max-tool-calls", type=int, default=None, help="optional cap; the budget is --max-cost")
    parser.add_argument("--max-cost", type=float, default=20.0, help="dollars per run")
    parser.add_argument("--unsafe-local", action="store_true", help="development only: no Docker, run marked invalid")
    parser.add_argument("--mock", action="store_true", help="scripted model, no API calls, run marked invalid")
    args = parser.parse_args()

    if args.level == 2 and args.condition != ["real"]:
        exit("Level 2 has only the real condition.")
    if not args.unsafe_local:
        sandbox.require_docker()
    if args.mock:
        args.model, effort, prices, api_key = "mock", "mock", {"prompt": 0, "completion": 0}, None
    else:
        api_key = read_api_key()
        effort, prices = model_info(args.model)
    print(f"model {args.model}, reasoning effort {effort}")
    for condition in args.condition:
        for seed in args.seeds:
            run_once(args, condition, seed, effort, prices, api_key)
    score.main()


if __name__ == "__main__":
    main()
