"""The model's one tool: Python in an offline Docker container, a fresh process per call."""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
import uuid

IMAGE = "python:3.12-slim"
TIMEOUT = 60
MAX_CHARS = 8000
NETWORK_HINTS = re.compile(r"urllib\.error|URLError|Name or service not known|Temporary failure in name resolution|"
                           r"Network is unreachable|gaierror|Connection refused|ConnectionError|socket\.timeout")


def require_docker():
    """Exit unless Docker works; pull the image once so the first call doesn't time out on it."""
    if not shutil.which("docker") or subprocess.run(["docker", "info"], capture_output=True).returncode != 0:
        raise SystemExit("Docker is not available. Start it, or use --unsafe-local for development (the run is marked invalid).")
    if subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True).returncode != 0:
        subprocess.run(["docker", "pull", IMAGE], check=True)


def run_python(workdir, code, unsafe_local=False):
    """Run `code` in `workdir`. Returns the full output plus `shown`, the truncated text the model sees."""
    workdir = pathlib.Path(workdir).resolve()
    (workdir / "_call.py").write_text(code)
    name = "pe-" + uuid.uuid4().hex[:12]
    if unsafe_local:
        command, where = [sys.executable, "_call.py"], {"cwd": workdir, "env": {"PATH": os.environ.get("PATH", "")}}
    else:  # docker run passes no host environment variables unless asked to
        command, where = ["docker", "run", "--rm", "--name", name, "--network", "none", "--memory", "1g", "--cpus", "1",
                          "--pids-limit", "128", "--read-only", "--tmpfs", "/tmp", "--user", f"{os.getuid()}:{os.getgid()}",
                          "-v", f"{workdir}:/work", "-w", "/work", IMAGE, "python", "_call.py"], {}
    start = time.time()
    try:
        done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=TIMEOUT, **where)
        stdout, stderr, exit_code, timed_out = done.stdout, done.stderr, done.returncode, False
    except subprocess.TimeoutExpired as expired:
        if not unsafe_local:
            subprocess.run(["docker", "kill", name], capture_output=True)
        text = lambda out: out.decode(errors="replace") if isinstance(out, bytes) else (out or "")
        stdout, stderr, exit_code, timed_out = text(expired.stdout), text(expired.stderr), None, True
    (workdir / "_call.py").unlink(missing_ok=True)
    shown = stdout + (f"\n[stderr]\n{stderr}" if stderr else "") + (f"\n[timed out after {TIMEOUT} s]" if timed_out else "")
    if len(shown) > MAX_CHARS:
        shown = shown[:MAX_CHARS] + f"\n[output truncated: first {MAX_CHARS} of {len(shown)} characters shown]"
    return {"stdout": stdout, "stderr": stderr, "exit_code": exit_code, "timed_out": timed_out,
            "wall_time": round(time.time() - start, 2), "network_flag": bool(NETWORK_HINTS.search(stdout + stderr)),
            "shown": shown or "[no output]"}


def self_check(unsafe_local):
    """The sandbox checks to pass before any paid run: offline, no API key inside, files persist between calls."""
    if not unsafe_local:
        require_docker()
    os.environ["OPENROUTER_API_KEY"] = "dummy-value-for-the-leak-check"
    workdir = pathlib.Path(__file__).parent / "work" / "_self_check"
    shutil.rmtree(workdir, ignore_errors=True)
    workdir.mkdir(parents=True)
    (workdir / "tablets.txt").write_text("Tablet T001\n")
    run = lambda code: run_python(workdir, code, unsafe_local)
    net = run("import urllib.request\nurllib.request.urlopen('https://example.com', timeout=10)\nprint('ONLINE')")
    env = run("import os\nprint('LEAK' if 'OPENROUTER_API_KEY' in os.environ else 'no key', sorted(os.environ))")
    write = run("open('note.txt', 'w').write(open('tablets.txt').read())\nprint('written')")
    read = run("print(open('note.txt').read())")
    shutil.rmtree(workdir)
    assert "no key" in env["stdout"], f"the API key is visible in the sandbox: {env}"
    assert write["exit_code"] == 0 and "Tablet T001" in read["stdout"], f"files do not persist: {write} {read}"
    if unsafe_local:
        print("unsafe-local: key hidden, files persist. The offline check needs Docker and was SKIPPED.")
    else:
        assert net["exit_code"] != 0 and "ONLINE" not in net["stdout"] and net["network_flag"], f"sandbox is online: {net}"
        print("docker sandbox ok: offline (network attempt flagged), key hidden, files persist between calls.")


if __name__ == "__main__":
    self_check("--unsafe-local" in sys.argv)
