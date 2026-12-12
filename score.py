"""Scoring, the brute-force baseline, results/results.csv and the summary table."""
import csv
import json
import pathlib
from fractions import Fraction
from itertools import combinations, permutations, product

ROOT = pathlib.Path(__file__).parent
KEY = json.loads((ROOT / "answer_key.json").read_text())
REAL = KEY["real"]
SYSTEMS = {name: {sign: Fraction(str(v)) for sign, v in values.items()} for name, values in KEY["systems"].items()}
COLUMNS = ["run_id", "model", "effort", "level", "condition", "seed", "ratios_correct", "all_correct",
           "heldout_pct", "memory_flag", "systems_found", "unsupported_systems", "unchecked_systems",
           "tool_calls", "tokens", "cost", "wall_time", "stop_reason", "valid"]


def run_dir(level, condition, seed):
    return ROOT / "data" / "runs" / str(seed) / (condition if level == 1 else f"level{level}")


def balances(tablet, values):
    """True if the entries add up to the total. A sign without a value counts as a failure."""
    try:
        amount = lambda number: sum(count * values[sign] for sign, count in number.items())
        return sum(amount(entry) for entry in tablet["entries"]) == amount(tablet["total"])
    except KeyError:
        return False


def solve(tablets, low=2, high=20):
    """Baseline: try every order of the signs and every whole-number ratio between
    adjacent units; return each value table under which every total balances."""
    signs = sorted({sign for t in tablets for number in t["entries"] + [t["total"]] for sign in number})
    solutions = []
    for order in permutations(signs):
        for ratios in product(range(low, high + 1), repeat=len(signs) - 1):
            values = {order[0]: 1}
            for smaller, larger, ratio in zip(order, order[1:], ratios):
                values[larger] = values[smaller] * ratio
            if all(balances(t, values) for t in tablets):
                solutions.append(values)
    return solutions


def parse_answer(text):
    """The last JSON object in the model's final reply; prose around it is ignored.
    Raises ValueError if that object has no 'systems' list."""
    text, decoder, answer, position = text or "", json.JSONDecoder(), None, 0
    while (start := text.find("{", position)) != -1:
        try:
            answer, position = decoder.raw_decode(text, start)
        except ValueError:
            position = start + 1
    if not isinstance(answer, dict) or not isinstance(answer.get("systems"), list):
        raise ValueError("no JSON object with a 'systems' list")
    return answer


def to_real_signs(answer, key):
    """The answer's systems as {real sign: Fraction}, dropping IDs and values we can't read."""
    real_sign = {scrambled: sign for sign, scrambled in key["number_ids"].items()}
    systems = []
    for system in answer["systems"]:
        given = system.get("values") if isinstance(system, dict) else None
        values = {}
        for scrambled, value in given.items() if isinstance(given, dict) else []:
            try:
                values[real_sign[scrambled]] = Fraction(str(value))
            except (KeyError, ValueError, ZeroDivisionError):
                pass
        systems.append(values)
    return systems


def ratio(values, sign):
    """The sign's value in N01 units, or None if the system lacks either sign."""
    return values[sign] / values["N01"] if values.get("N01") and sign in values else None


def key_support(systems, key_systems):
    """How many reported systems match nothing in the key. A system is unsupported when the key can
    check at least one pair of its signs and no pair has the key's ratio; unchecked when it can't."""
    unsupported = unchecked = 0
    for values in filter(None, systems):
        pairs = [(values[b] / values[a], known[b] / known[a]) for known in key_systems
                 for a, b in combinations(sorted(set(values) & set(known)), 2) if values[a]]
        unchecked += not pairs
        unsupported += bool(pairs) and not any(reported == expected for reported, expected in pairs)
    return {"systems_found": sum(bool(values) for values in systems), "unsupported_systems": unsupported,
            "unchecked_systems": unchecked}


def score_level1(systems, key):
    """Ratios against the key, held-out totals, and the memory flag (rewritten condition only)."""
    truth = {sign: Fraction(v) for sign, v in key["values"].items()}
    best = max(systems, key=lambda values: len(set(values) & set(truth)), default={})
    correct = [ratio(best, sign) == truth[sign] for sign in truth if sign != "N01"]
    held = [balances(tablet, best) for tablet in key["heldout"]]
    recalled = any(ratio(values, sign) == REAL[sign] for values in systems for sign in truth if REAL[sign] != truth[sign])
    return {"ratios_correct": f"{sum(correct)}/{len(correct)}", "all_correct": int(all(correct)),
            "heldout_pct": round(100 * sum(held) / len(held), 1),
            "memory_flag": int(recalled) if key["condition"] == "rewritten" else "", **key_support(systems, [truth])}


def key_relations():
    """Every distinct fact 'one <larger> = <ratio> x <smaller>' between neighbouring signs of a key system."""
    facts = set()
    for values in SYSTEMS.values():
        order = sorted(values, key=values.get)
        facts |= {(small, large, values[large] / values[small]) for small, large in zip(order, order[1:])}
    return facts


def score_level2(systems):
    """Key relations found in some reported system. 'all_correct' is the brief's two questions:
    more than one system, and N14 = 6 x N01 in one of them."""
    holds = lambda small, large, r: any(v.get(small) and large in v and v[large] / v[small] == r for v in systems)
    facts = key_relations()
    grain = holds("N01", "N14", SYSTEMS["C"]["N14"])
    support = key_support(systems, list(SYSTEMS.values()))
    return {"ratios_correct": f"{sum(holds(*fact) for fact in facts)}/{len(facts)}",
            "all_correct": int(grain and support["systems_found"] > 1), "heldout_pct": "", "memory_flag": "", **support}


def score_transcript(path):
    records = [json.loads(line) for line in path.read_text().splitlines()]
    header, last = records[0], records[-1]
    final = last if last["type"] == "final" else {"stop_reason": "crashed"}
    key = json.loads((run_dir(header["level"], header["condition"], header["seed"]) / "key.json").read_text())
    systems = to_real_signs(final["answer"], key) if final.get("answer") else []
    scores = score_level1(systems, key) if header["level"] == 1 else score_level2(systems)
    return {"run_id": header["run_id"], "model": header["model"], "effort": header["effort"], "level": header["level"],
            "condition": header["condition"], "seed": header["seed"], **scores,
            "tool_calls": final.get("tool_calls"), "tokens": final.get("tokens"), "cost": final.get("cost"),
            "wall_time": final.get("wall_time"), "stop_reason": final["stop_reason"], "valid": int(header["valid"])}


def baseline_rows():
    rows = []
    for key_path in sorted((ROOT / "data" / "runs").glob("*/*/key.json")):
        key = json.loads(key_path.read_text())
        if key["level"] != 1:
            continue
        solutions = solve(key["visible"])
        systems = [{sign: Fraction(v) for sign, v in solutions[0].items()}] if len(solutions) == 1 else []
        rows.append({"run_id": f"baseline_L{key['level']}_{key['condition']}_s{key['seed']}", "model": "baseline-bruteforce",
                     "effort": "", "level": key["level"], "condition": key["condition"], "seed": key["seed"],
                     **score_level1(systems, key), "tool_calls": 0, "tokens": 0, "cost": 0, "wall_time": 0,
                     "stop_reason": "answered" if systems else f"{len(solutions)} solutions", "valid": 1})
    return rows


def main():
    rows = baseline_rows() + [score_transcript(p) for p in sorted((ROOT / "results" / "transcripts").glob("*.jsonl"))]
    (ROOT / "results").mkdir(exist_ok=True)
    with open(ROOT / "results" / "results.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    groups = {}
    for row in rows:
        groups.setdefault((row["model"], row["level"], row["condition"], row["valid"]), []).append(row)
    def mean(group, column, digits=2):
        values = [Fraction(str(row[column])) for row in group if row[column] not in ("", None)]
        return f"{float(sum(values) / len(values)):.{digits}f}" if values else "-"

    print(f"{'model':30} {'lvl':>3} {'condition':10} {'valid':>5} {'n':>3} {'ratios':>7} {'all ok':>7} {'held-out%':>9} "
          f"{'memory':>6} {'systems':>7} {'unsupp':>7} {'cost $':>8}")
    for (model, level, condition, valid), group in sorted(groups.items(), key=str):
        memory = sum(r["memory_flag"] or 0 for r in group) if condition == "rewritten" else "-"
        print(f"{model:30} {level:>3} {condition:10} {valid:>5} {len(group):>3} {mean(group, 'ratios_correct'):>7} "
              f"{mean(group, 'all_correct'):>7} {mean(group, 'heldout_pct', 1):>9} {memory:>6} "
              f"{mean(group, 'systems_found', 1):>7} {mean(group, 'unsupported_systems', 1):>7} {mean(group, 'cost', 4):>8}")
    print(f"Level 2: 'ratios' is the share of the key's {len(key_relations())} sign-to-sign relations found in some reported "
          "system;\n'all ok' is the brief's two questions (more than one system, and N14 = 6 x N01 in one). "
          "'unsupp' counts\nreported systems in which no pair of signs has a ratio the key knows.")
    print(f"\n{len(rows)} rows -> results/results.csv")


if __name__ == "__main__":
    main()
