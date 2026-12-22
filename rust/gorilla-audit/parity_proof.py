"""G17.29 wave 1 proof: the Rust `session-cost` and `cost-report` give the same numbers and JSON keys as the old
Python readers on the same input.

    python rust/gorilla-audit/parity_proof.py            # a made-up home (fixture) and this computer's own sessions
    python rust/gorilla-audit/parity_proof.py --fixture  # only the fixture (what CI runs)

Exit 0 when every pair is equal, 3 when one differs (each difference printed), 2 when the Rust program is not built.
Reads files only. The fixture lives in a temporary folder and is removed afterwards.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CRATE = Path(__file__).resolve().parent
ROOT = CRATE.parents[1]
PRICES = ROOT / "fieldkit" / "tokens" / "prices.json"
SKIP = {"machine"}          # Python asks the peers registry; the Rust program is given the tag by its caller


def binary():
    for n in ("gorilla-audit.exe", "gorilla-audit"):
        p = CRATE / "target" / "release" / n
        if p.is_file():
            return p
    return None


def diff(a, b, path="$"):
    """-> a list of differences between two JSON values: keys, their order, strings and numbers."""
    if isinstance(a, dict) and isinstance(b, dict):
        ka, kb = [k for k in a if k not in SKIP], [k for k in b if k not in SKIP]
        if ka != kb:
            return ["%s: keys %s != %s" % (path, ka, kb)]
        return [d for k in ka for d in diff(a[k], b[k], "%s.%s" % (path, k))]
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return ["%s: %d items != %d" % (path, len(a), len(b))]
        return [d for i, (x, y) in enumerate(zip(a, b)) for d in diff(x, y, "%s[%d]" % (path, i))]
    num = (int, float)
    if isinstance(a, num) and isinstance(b, num) and not isinstance(a, bool) and not isinstance(b, bool):
        return [] if abs(a - b) <= 1e-9 * max(1.0, abs(a)) else ["%s: %r != %r" % (path, a, b)]
    return [] if a == b else ["%s: %r != %r" % (path, a, b)]


def run(cmd, env):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", env=env, cwd=str(ROOT), timeout=900)
    return r.returncode, r.stdout, r.stderr


def lines(out):
    return [json.loads(x) for x in out.splitlines() if x.strip()]


def line(mid, model, ts, inp, read, w, w1h, out, speed=None):
    u = {"input_tokens": inp, "cache_read_input_tokens": read, "cache_creation_input_tokens": w,
         "cache_creation": {"ephemeral_1h_input_tokens": w1h}, "output_tokens": out}
    if speed:
        u["speed"] = speed
    return json.dumps({"type": "assistant", "timestamp": ts, "message": {"id": mid, "model": model, "usage": u}})


def fixture(home):
    proj = home / ".claude" / "projects" / "p"
    (proj / "s1" / "subagents").mkdir(parents=True)
    rows = [line("a", "claude-opus-4-6", "2026-12-20T09:00:00.120Z", 3, 0, 12000, 0, 400),
            line("a", "claude-opus-4-6", "2026-12-20T09:00:00.120Z", 3, 0, 12000, 0, 400),
            line("b", "claude-opus-4-6", "2026-12-20T10:00:00Z", 2, 150000, 3000, 1000, 900),
            line("c", "claude-sonnet-4-5-20250929", "2026-12-20T23:30:00Z", 10, 260000, 0, 0, 50),
            line("d", "internal-model-x", "2026-12-21T00:10:00Z", 5, 1000, 0, 0, 7),
            line("e", "<synthetic>", "2026-12-21T00:11:00Z", 0, 0, 0, 0, 0)]
    (proj / "s1.jsonl").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (proj / "s1" / "subagents" / "agent-1.jsonl").write_text(
        line("f", "claude-haiku-4-5", "2026-12-20T12:00:00Z", 100, 2000, 500, 0, 60) + "\n", encoding="utf-8")
    (proj / "s1" / "custom-title.json").write_text('{"customTitle": "fixture"}', encoding="utf-8")
    (proj / "s2.jsonl").write_text(line("g", "claude-sonnet-4-5", "2026-12-19T08:00:00Z", 1, 2, 3, 0, 4) + "\n",
                                   encoding="utf-8")


def pairs(exe, home_env, real):
    py = [sys.executable, "-m", "fieldkit.tokens.session_cost"]
    ga = [str(exe), "session-cost", "--prices", str(PRICES)]
    src = ["--source", "claude-code"]
    out = []
    for name, args in (("newest session --json", ["--json"]),
                       ("--list 5 --json", ["--list", "5", "--json"]),
                       ("--calls --json", ["--list", "5", "--calls", "--json"]),
                       ("--assume --json", ["--list", "5", "--assume", "internal-model-x=claude-sonnet-4-5", "--json"]),
                       ("--since/--until --json", ["--since", "2026-12-20T00:00:00Z", "--until", "2026-12-21T00:00:00Z", "--json"]),
                       ("--warn-usd --json", ["--list", "5", "--warn-usd", "0.01", "--json"])):
        if real and name in ("--calls --json",):
            continue
        out.append(("session-cost " + name, py + src + args, ga + src + args))
    if not real:       # the text a person reads must be the same bytes (--text-- marks these pairs)
        for name, args in (("--list 5", ["--list", "5"]), ("--list 5 --calls", ["--list", "5", "--calls"]),
                           ("--warn-usd 0.01", ["--list", "5", "--warn-usd", "0.01"])):
            out.append(("session-cost text " + name, py + src + args, ga + src + args))
    if real:
        out = [o for o in out if ("--list" in o[1] or "--since" in o[1]) and "text" not in o[0]]
    rep = ["--since", "2026-12-19T00:00:00Z", "--until", "2026-12-22T00:00:00Z", "--json"]
    out.append(("cost report --mine", [sys.executable, "-m", "fieldkit.tokens.cost_report", "--mine"] + rep,
                [str(exe), "cost-report", "--prices", str(PRICES), "--mine"] + rep))
    peer = home_env["_PEER"]
    out.append(("cost report --peer --bill", [sys.executable, "-m", "fieldkit.tokens.cost_report", "--peer", peer, "--bill", "250"] + rep,
                [str(exe), "cost-report", "--prices", str(PRICES), "--peer", peer, "--bill", "250"] + rep))
    return out


def compare(exe, env, real):
    bad, n = [], 0
    for name, pcmd, rcmd in pairs(exe, env, real):
        e = {k: v for k, v in env.items() if not k.startswith("_")}
        (pc, po, pe), (rc, ro, re_) = run(pcmd, e), run(rcmd, e)
        if pc != rc:
            bad.append("%s: exit %d (Python) != %d (Rust)\n  %s\n  %s" % (name, pc, rc, pe.strip()[-300:], re_.strip()[-300:]))
            continue
        if " text " in name:
            n += 1
            print("%-34s %s  %d bytes" % (name, "SAME" if po == ro else "DIFFERENT", len(ro)))
            if po != ro:
                bad.append("%s: the text differs" % name)
            continue
        pj, rj = lines(po), lines(ro)
        if name.startswith("cost report") and real:
            # this computer: Python also reads Antigravity, Codex and the rest (wave 1b); compare the Claude Code part
            for x in pj:
                x["usd"] = x.get("by_source", x.get("by_source_mine", {})).get("claude-code", 0)
            pj, rj = [{"claude_code_usd": x["usd"]} for x in pj], [{"claude_code_usd": x.get("usd", x.get("usd_mine"))} for x in rj]
        d = diff(pj, rj)
        n += 1
        usd = [round(x.get("usd", x.get("usd_mine", x.get("claude_code_usd", 0))), 4) for x in rj]
        print("%-34s %s  sessions/objects %d  usd %s" % (name, "SAME" if not d else "DIFFERENT", len(rj), usd[:6]))
        bad += ["%s: %s" % (name, x) for x in d[:20]]
    return n, bad


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    exe = binary()
    if exe is None:
        print("parity_proof: build rust/gorilla-audit first (fieldkit emerge run gorilla-audit)", file=sys.stderr)
        return 2
    tmp = Path(tempfile.mkdtemp(prefix="ga-proof-"))
    try:
        home = tmp / "home"
        fixture(home)
        peer = tmp / "cost-report-B.json"
        peer.write_text(json.dumps({"kind": "cost-report", "machine": "B-PEER", "days": {"2026-12-20": {"usd": 12.345}}}),
                        encoding="utf-8")
        env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), CLAUDE_CONFIG_DIR=str(home / ".claude"),
                   CODEX_HOME=str(home / ".codex"), LOCALAPPDATA=str(home / "AppData"), XDG_DATA_HOME=str(home / ".local"),
                   PYTHONPATH=str(ROOT), _PEER=str(peer))
        print("fixture (made-up home %s):" % home)
        n, bad = compare(exe, env, False)
        if "--fixture" not in argv:
            print("this computer (claude-code sessions):")
            renv = dict(os.environ, PYTHONPATH=str(ROOT), _PEER=str(peer))
            n2, bad2 = compare(exe, renv, True)
            n, bad = n + n2, bad + bad2
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for b in bad:
        print("DIFF " + b)
    print("parity_proof: %d pair(s), %s" % (n, "all the same numbers and JSON keys" if not bad else "%d difference(s)" % len(bad)))
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
