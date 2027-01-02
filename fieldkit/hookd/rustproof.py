"""The proof that the Rust hook client (rust/gorilla-hook) gives exactly the verdicts of the Python hook.

The decision stays in Python (the resident server runs fieldkit.autopilot.toolrouter.hook); the Rust binary is only a
faster client of that server. So the proof is end to end: every call of a corpus goes through BOTH
  - the reference: the Python hook function itself, in a process with the proof's own isolated state, and
  - the Rust client, through a resident server started for the proof (its own key, port and state),
and the normalised answers must be equal: the same refusal (the whole deny JSON) or the same pass, the same exit code.
Any difference fails (exit 3). A Rust answer that came from its Python fallback instead of the server is counted, not
hidden. The corpus is `proof_corpus.json` (one refused command per route row, so a new route needs a case: tests assert
it), the string cases of tests/test_autopilot_toolrouter.py, tool calls of every other kind, and, on this computer only,
real recorded calls from the capture journal (`--capture`, never committed: they are personal).

    python -m fieldkit.hookd.rustproof [--binary PATH] [--capture JOURNAL.jsonl] [--limit N]
    python -m fieldkit.hookd.rustproof --bench [--limit N] [--json] [--out FILE] [--budget-ms MS]
        time per call: Python hook, Python client, Rust client; --out keeps it as the CI baseline (G14.44),
        --budget-ms fails (exit 3) when the Rust client's median is over the target (I-44: under 10 ms)
"""
import ast
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .. import proc as fkproc

ROOT = Path(__file__).resolve().parents[2]
CLIENT = Path(__file__).resolve().with_name("client.py")
CORPUS = Path(__file__).resolve().with_name("proof_corpus.json")
TOOLROUTER_TESTS = ROOT / "tests" / "test_autopilot_toolrouter.py"
SHELLS = ("Bash", "PowerShell")
#: every folder the hook writes under, so the proof never touches the real room, claims, breaker or hog registry
ISOLATED = ("FIELDKIT_COORDINATION_DIR", "FIELDKIT_LINK_HOME", "FIELDKIT_ROOM_DIR", "FIELDKIT_ROTATE_DIR", "FIELDKIT_HOG_DIR",
            "FIELDKIT_MODE_DIR", "FIELDKIT_LIFECYCLE_DIR", "FIELDKIT_KEEPER_DIR", "FIELDKIT_TRIM_DIR", "FIELDKIT_USAGE_DIR",
            "FIELDKIT_AGENT_MODELS_DIR", "FIELDKIT_JOB_DIR")


def binary_path(root=ROOT):
    """The one built here, else the ready one that came with Fieldkit."""
    from ..desk import readybin
    built = Path(root) / "rust" / "gorilla-hook" / "target" / "release" / ("gorilla-hook.exe" if os.name == "nt" else "gorilla-hook")
    return built if built.is_file() else readybin.program("gorilla-hook") or built


def isolated_env(base, name, port=None):
    """-> the environment of one side of the proof: every state folder under base/name."""
    root = Path(base) / name
    env = dict(os.environ)
    for key in ISOLATED:
        env[key] = str(root / key.lower())
    env.update(HOME=str(root / "home"), USERPROFILE=str(root / "home"), FIELDKIT_HOOKD_DIR=str(root / "hookd"),
               PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1")
    for key in ("FIELDKIT_LOCAL_TESTS", "FIELDKIT_AUDIT_ONLY", "FIELDKIT_ROTATE", "FIELDKIT_PERMANENT_ZERO"):
        env.pop(key, None)
    if port:
        env["FIELDKIT_HOOKD_PORT"] = str(port)
    for d in (root / "home", root / "hookd"):
        d.mkdir(parents=True, exist_ok=True)
    return env


def call(tool, tool_input, n):
    return {"session_id": f"proof-{n:05d}", "hook_event_name": "PreToolUse", "cwd": str(ROOT), "tool_name": tool,
            "tool_input": tool_input}


def test_literals():
    """The string cases of tests/test_autopilot_toolrouter.py (whatever the test passes to the router)."""
    try:
        tree = ast.parse(TOOLROUTER_TESTS.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return []
    seen = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and 4 <= len(node.value) <= 600:
            if node.value not in seen and "\x00" not in node.value:
                seen.append(node.value)
    return seen


def corpus(limit=0):
    """-> the calls of the proof, in a fixed order."""
    data = json.loads(CORPUS.read_text(encoding="utf-8"))
    commands = [c for cmds in data["routes"].values() for c in cmds] + list(data["commands"]) + test_literals()
    commands = list(dict.fromkeys(commands))
    calls = [call(shell, {"command": c}, 0) for c in commands for shell in SHELLS]
    calls += [call(t, ti, 0) for t, ti in (tuple(x) for x in data["tools"])]
    calls = calls[:limit] if limit else calls
    for n, c in enumerate(calls):
        c["session_id"] = f"proof-{n:05d}"
    return calls


def captured(journal, limit=300):
    """-> up to `limit` real recorded tool calls of the capture journal (a local file; the result is never committed)."""
    calls, seen = [], set()
    with open(journal, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                p = json.loads(line)["data"]["payload"]
            except (ValueError, KeyError, TypeError):
                continue
            tool, ti = p.get("tool_name"), p.get("tool_input")
            if not tool or not isinstance(ti, dict):                                   # the journal keeps the call as PostToolUse: same tool and input
                continue
            key = json.dumps([tool, ti], sort_keys=True)
            if key in seen or len(key) > 4000:
                continue
            seen.add(key)
            calls.append({"session_id": "", "hook_event_name": "PreToolUse", "cwd": p.get("cwd") or str(ROOT),
                          "tool_name": tool, "tool_input": ti})
    step = max(1, len(calls) // limit) if limit else 1
    calls = calls[::step][:limit] if limit else calls
    for n, c in enumerate(calls):
        c["session_id"] = f"proof-real-{n:05d}"
        c["cwd"] = c["cwd"] if os.path.isdir(c["cwd"]) else str(ROOT)
    return calls


def normalise(code, out):
    """-> a comparable answer: a decision (the whole JSON) or a pass (the room's added context is state, not a verdict)."""
    out = (out or "").strip()
    if not out:
        return [code, "pass"]
    try:
        d = json.loads(out)
        if "permissionDecision" in (d.get("hookSpecificOutput") or {}):
            return [code, "decision", json.dumps(d, sort_keys=True)]
        return [code, "pass"]
    except ValueError:
        return [code, "raw", out]


def compare(calls, reference, got):
    """-> [(index, call, reference answer, answer)] for every call whose answers differ."""
    if len(reference) != len(calls) or len(got) != len(calls):
        raise ValueError(f"{len(calls)} calls, {len(reference)} reference answers, {len(got)} answers")
    return [(i, c, r, g) for i, (c, r, g) in enumerate(zip(calls, reference, got)) if r != g]


def reference(calls, env):
    """The Python hook, called as the server calls it: toolrouter.hook(stdin). One process, the proof's own state."""
    code = ("import io,json,sys,contextlib\n"
            "from fieldkit.autopilot import toolrouter\n"
            "out=[]\n"
            "for line in sys.stdin:\n"
            "    buf=io.StringIO()\n"
            "    with contextlib.redirect_stdout(buf):\n"
            "        rc=toolrouter.hook(io.StringIO(line))\n"
            "    out.append([rc or 0,buf.getvalue()])\n"
            "sys.stdout.write(json.dumps(out))\n")
    r = fkproc.run([sys.executable, "-c", code], input="\n".join(json.dumps(c) for c in calls) + "\n", env=env,
                   cwd=str(ROOT), capture_output=True, text=True, timeout=1800)
    if r.returncode:
        raise RuntimeError("reference run failed: " + r.stderr[-800:])
    return [normalise(rc, out) for rc, out in json.loads(r.stdout)]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    """A resident server of the proof's own (key, port and state): started here, stopped here, by its PID."""

    def __init__(self, env, port):
        self.env, self.port, self.proc = env, port, None

    def __enter__(self):
        flags = {"creationflags": 0x00000200 | 0x08000000} if os.name == "nt" else {"start_new_session": True}
        self.proc = fkproc.Popen([sys.executable, "-m", "fieldkit.hookd.server"], cwd=str(ROOT), env=self.env,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
        for _ in range(200):                                   # up to ~20 s for the first import of the hook modules
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.2).close()
                return self
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("the proof's server did not come up")

    def __exit__(self, *exc):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def _rust_once(binary, c, env, module):
    r = fkproc.run([str(binary), "--python", sys.executable, "--client", str(CLIENT), module, "--hook"],
                   input=json.dumps(c).encode(), env=env, cwd=str(ROOT), capture_output=True, timeout=60)
    return normalise(r.returncode, r.stdout.decode("utf-8", "replace")), b"warm (rust)" in r.stderr


def run_rust(binary, calls, env, module="fieldkit.autopilot.toolrouter", retries=0, stats=None):
    """-> ([answer], warm count): each call through the Rust client; FIELDKIT_HOOKD_TRACE tells warm from the fallback.
    `retries`: a call that missed the 0.4 s handshake (a busy CI runner, G15.15) and ran the fallback is replayed up to
    that many times; its answer is the server's or stays the fallback's and counts as not warm. `stats["retried"]`."""
    answers, warm = [], 0
    env = dict(env, FIELDKIT_HOOKD_TRACE="1")
    for c in calls:
        answer, ok = _rust_once(binary, c, env, module)
        for _ in range(retries if not ok else 0):
            if stats is not None:
                stats["retried"] = stats.get("retried", 0) + 1
            answer, ok = _rust_once(binary, c, env, module)
            if ok:
                break
        warm += ok
        answers.append(answer)
    return answers, warm


def prove(binary, calls=None, fallback_sample=12):
    """-> a report dict: calls, warm, differing (the list), fallback_differing. Raises when the proof cannot run."""
    binary = Path(binary)
    if not binary.is_file():
        raise FileNotFoundError(f"no Rust client at {binary}: build it with fieldkit emerge run gorilla-hook")
    calls = corpus() if calls is None else calls
    with tempfile.TemporaryDirectory(prefix="fk-rustproof-") as tmp:
        ref = reference(calls, isolated_env(tmp, "python"))
        port = free_port()
        env = isolated_env(tmp, "rust", port)
        stats = {"retried": 0}
        with Server(env, port):
            got, warm = run_rust(binary, calls, env, retries=2, stats=stats)
        diff = compare(calls, ref, got)
        # no server at all: the Rust client must run the Python client, which runs the hook itself (cold path)
        sample = calls[:fallback_sample]
        dead = isolated_env(tmp, "rust", free_port())
        dead["FIELDKIT_HOOKD_NOSPAWN"] = "1"
        cold, cold_warm = run_rust(binary, sample, dead)
        cold_diff = compare(sample, ref[:len(sample)], cold)
    return {"calls": len(calls), "warm": warm, "retried": stats["retried"], "differing": diff, "fallback_calls": len(sample),
            "fallback_warm": cold_warm, "fallback_differing": cold_diff}


def summarise(ms):
    """-> {n, median, p95, max} in milliseconds of one path's call times (I-52: the hook measured, not guessed)."""
    xs = sorted(float(x) for x in ms)
    if not xs:
        return {"n": 0, "median": None, "p95": None, "max": None}
    mid = len(xs) // 2
    median = xs[mid] if len(xs) % 2 else (xs[mid - 1] + xs[mid]) / 2
    p95 = xs[min(len(xs) - 1, int(round(0.95 * (len(xs) - 1))))]
    return {"n": len(xs), "median": round(median, 1), "p95": round(p95, 1), "max": round(xs[-1], 1)}


def timed(argv, calls, env):
    """-> [ms] wall time per call of one hook command line (process start + decision, as the agent pays it)."""
    out = []
    for c in calls:
        t = time.perf_counter()
        fkproc.run(argv, input=json.dumps(c).encode(), env=env, cwd=str(ROOT), capture_output=True, timeout=60)
        out.append((time.perf_counter() - t) * 1000.0)
    return out


def bench(binary, calls=None, module="fieldkit.autopilot.toolrouter"):
    """-> {path: summary}: the same calls through the Python hook (direct), the Python thin client and the Rust client.

    The two clients share one resident server of the bench's own; the direct hook starts a full Python each call."""
    calls = corpus(40) if calls is None else calls
    with tempfile.TemporaryDirectory(prefix="fk-rustbench-") as tmp:
        direct = timed([sys.executable, "-m", module, "--hook"], calls, isolated_env(tmp, "python"))
        port = free_port()
        env = isolated_env(tmp, "rust", port)
        with Server(env, port):
            thin = timed([sys.executable, "-S", str(CLIENT), module, "--hook"], calls, env)
            rust = timed([str(binary), "--python", sys.executable, "--client", str(CLIENT), module, "--hook"], calls, env)
    return {"python_hook": summarise(direct), "python_client": summarise(thin), "rust_client": summarise(rust)}


def bench_lines(rep):
    """-> the plain lines of a bench report, slowest path first."""
    lines = []
    for name, s in sorted(rep.items(), key=lambda kv: -(kv[1]["median"] or 0)):
        lines.append(f"{name:14s} median {s['median']} ms, p95 {s['p95']} ms, max {s['max']} ms ({s['n']} calls)")
    return lines


def over_budget(rep, budget_ms):
    """-> the plain finding when the Rust client's median is over budget_ms, else None (no budget: never)."""
    med = (rep.get("rust_client") or {}).get("median")
    if budget_ms is None or med is None or med <= budget_ms:
        return None
    return f"rust_client median {med} ms is over the budget of {budget_ms} ms"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)

    def opt(name, default=None):
        if name in argv:
            i = argv.index(name)
            v = argv[i + 1]
            del argv[i:i + 2]
            return v
        return default
    binary = Path(opt("--binary") or binary_path())
    if "--bench" in argv:
        out, budget = opt("--out"), opt("--budget-ms")
        budget = float(budget) if budget else None
        rep = bench(binary, corpus(int(opt("--limit", "40"))))
        finding = over_budget(rep, budget)
        if out:
            Path(out).write_text(json.dumps({"bench_ms": rep, "budget_ms": budget, "finding": finding}, indent=2),
                                 encoding="utf-8")
        if "--json" in argv:
            print(json.dumps(rep, indent=2))
        else:
            print("\n".join(bench_lines(rep)))
        if finding:
            print(f"FAIL: {finding}")
            return 3
        return 0
    journal, limit = opt("--capture"), int(opt("--limit", "300"))
    calls = corpus() + (captured(journal, limit) if journal else [])
    for n, c in enumerate(calls):
        c["session_id"] = f"proof-{n:05d}"
    return verdict(prove(binary, calls), len(captured(journal, limit)) if journal else 0)


def verdict(rep, recorded=0):
    """Print what the proof found -> 0 proven, 3 a difference or a call that never reached the server."""
    for i, c, r, g in rep["differing"][:10]:
        print(f"DIFFERS #{i} {c['tool_name']} {json.dumps(c['tool_input'])[:160]}\n  python: {r}\n  rust:   {g}")
    for i, c, r, g in rep["fallback_differing"][:10]:
        print(f"FALLBACK DIFFERS #{i} {c['tool_name']} {json.dumps(c['tool_input'])[:160]}\n  python: {r}\n  rust:   {g}")
    bad = len(rep["differing"]) + len(rep["fallback_differing"])
    cold = rep["calls"] - rep["warm"]                 # these ran the Python fallback: Python was compared with Python
    print(f"{'FAIL' if bad else 'NOT PROVEN' if cold else 'PASS'}: {rep['calls']} call(s) through the Python hook and the Rust client, "
          f"{len(rep['differing'])} differing; {rep['warm']} answered by the server; fallback (no server) "
          f"{rep['fallback_calls']} call(s), {len(rep['fallback_differing'])} differing"
          + (f"; {recorded} real recorded call(s) included" if recorded else ""))
    if cold:
        print(f"{cold} call(s) did not reach the server (they ran the Python fallback)")
    return 3 if bad or cold else 0


if __name__ == "__main__":
    sys.exit(main())
