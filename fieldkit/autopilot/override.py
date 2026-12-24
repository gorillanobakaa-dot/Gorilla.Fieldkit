# Version: 1.0.0 · updated 26-12-11-15-30
"""fieldkit override: a one-shot way past a broken WORKFLOW gate, written down, and a repair for that gate (owner order
2026-12-11: the archive gate refused 12 owner-approved archives because of a bug in the gate itself).

    fieldkit override GATE --why "one sentence" [--uses N]   a pass for this session's next refused call(s) at GATE
    fieldkit override report [--json]                         open overrides per gate, repairs, the abuse brake
    fieldkit override gates [--json]                          every gate and its class (workflow / hardline)
    fieldkit override close GATE --commit SHA                 the repair merged: close that gate's rows

The emergency exit with an alarm: anyone may use it, the alarm records who and why, and someone fixes whatever blocked
the main door. The vault door has no emergency exit: a gate of class `hardline` in gates.yaml (secrets, main, tags,
permanent deletes, money, telemetry, weakening a guard) is never passed by a model; only the owner, signed.

How a pass works. The command writes a pass file (gate, why, session, expiry, uses). A hook that is about to refuse
asks allows(gate, text, call): a live pass of this session for that gate (or its group) is used, one ledger row is
appended (who, gate, the exact refusal text, why, time, session) and the gate's ONE repair is opened or gets the new
use as evidence (a row in ZERO-OPEN-PROBLEMS.md marked "override repair: GATE"). The same gate passed more than
brake_per_day times a day, or by more than brake_sessions sessions, files ONE item for Zero; it never blocks.
A gate missing from gates.yaml is workflow. Nothing here raises into a hook: a broken ledger lets the refusal stand.
"""
import argparse
import json
import os
import re
import secrets
import sys
import time
from pathlib import Path

DATA = Path(__file__).with_name("gates.yaml")
AGENTS = Path(__file__).resolve().parents[1] / "hub" / "agents.yaml"
LEDGER = "ledger.jsonl"
REPAIRS = "repairs.json"
MARK = "override repair: "
OWNER_PATH = ("a HARD LINE: a model never passes it. Only the owner, signed (GORILLA_OWNER_APPROVED, the owner's key). "
              "File it: fieldkit inbox add TITLE WHY COMMAND --kind hardline")
_SESSION_ENV = ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CODEX_SESSION_ID", "GEMINI_SESSION_ID",
                "ANTIGRAVITY_SESSION_ID", "AGY_SESSION_ID", "KIRO_SESSION_ID", "OPENCODE_SESSION_ID",
                "OPENCODE_SESSION", "CURSOR_SESSION_ID")


def home():
    """The pass and ledger folder, one per machine for every copy and agent (~/.fieldkit/autopilot/overrides).
    FIELDKIT_OVERRIDES_DIR redirects it (tests/conftest.py)."""
    env = os.environ.get("FIELDKIT_OVERRIDES_DIR")
    if env:
        return Path(env)
    base = os.environ.get("FIELDKIT_AUTOPILOT_STATE") or (Path.home() / ".fieldkit" / "autopilot")
    return Path(base) / "overrides"


def data(path=DATA):
    import yaml
    d = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    d.setdefault("defaults", {})
    d.setdefault("groups", {})
    d.setdefault("gates", [])
    return d


_FAST = {}
_GATE = re.compile(r"^\s*-\s*\{id:\s*([\w-]+),\s*class:\s*(\w+)", re.M)
_PAIR = re.compile(r"^  ([\w-]+):\s*(\[[^\]]*\]|\d+(?:\.\d+)?)", re.M)


def fast(path=DATA):
    """gates.yaml read with three regexes, for the hook process: a refused call must never load the YAML parser
    (hook speed bar, tests/test_modelpolicy.py, tests/test_zero_command.py). Same answer as data() for defaults,
    groups and gates (tests/test_override.py checks it)."""
    key = str(path)
    if key not in _FAST:
        text = Path(path).read_text(encoding="utf-8")
        sections = dict(re.findall(r"^(\w+):\s*\n((?:(?:[ \t].*|#.*)?\n)*)", text + "\n", re.M))
        defaults = {k: float(v) if "." in v else int(v) for k, v in _PAIR.findall(sections.get("defaults", ""))}
        groups = {k: [x.strip() for x in v.strip("[]").split(",") if x.strip()]
                  for k, v in _PAIR.findall(sections.get("groups", "")) if v.startswith("[")}
        gates = [{"id": i, "class": c} for i, c in _GATE.findall(sections.get("gates", ""))]
        _FAST[key] = {"defaults": defaults, "groups": groups, "gates": gates}
    return _FAST[key]


def gate_class(gate, d=None):
    """-> 'hardline' only for a gate listed as one; anything else (unlisted included) is 'workflow'."""
    d = d or fast()
    for g in d["gates"]:
        if g.get("id") == gate:
            return "hardline" if g.get("class") == "hardline" else "workflow"
    return "workflow"


def covers(name, d=None):
    """-> the gate ids a pass named `name` covers (a group, or the gate itself)."""
    d = d or fast()
    return list(d["groups"].get(name) or [name])


def session_env(env=None):
    """-> (agent, session id) from the agent's environment, ('', '') when none is set."""
    env = os.environ if env is None else env
    names = []
    try:
        import yaml
        agents = (yaml.safe_load(AGENTS.read_text(encoding="utf-8")) or {}).get("agents") or {}
        names = [(a, v) for a, spec in agents.items() for v in (spec or {}).get("env") or []]
    except Exception:  # noqa: BLE001 - the built-in list below still names every agent
        pass
    names += [("", v) for v in _SESSION_ENV]
    for agent, var in names:
        if env.get(var):
            return agent or var.split("_")[0].lower(), env[var]
    return "", ""


def call_session(call):
    call = call or {}
    return str(call.get("session_id") or call.get("conversationId") or call.get("sessionId") or "")


def _now():
    return time.time()


def _day(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def _rows(root=None):
    p = (root or home()) / LEDGER
    out = []
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        pass
    return out


def _append(row, root=None):
    root = root or home()
    root.mkdir(parents=True, exist_ok=True)
    with open(root / LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _load(root, name, default):
    try:
        return json.loads((root / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(root, name, obj):
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".{name}.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, root / name)


# ---- the command side --------------------------------------------------------------------------------------------
def grant(name, why, uses=None, session=None, agent=None, root=None, d=None, now=None):
    """-> (ok, message, pass). Writes a pass for `name` (a gate or a group) unless it covers a hard line."""
    d = d or fast()
    why = " ".join((why or "").split())
    if len(why) < 10:
        return False, "--why needs one real sentence (10 characters or more): what blocked you and why it is wrong.", None
    hard = [g for g in covers(name, d) if gate_class(g, d) == "hardline"]
    if hard:
        return False, f"REFUSED: {', '.join(hard)} is {OWNER_PATH}", None
    defaults = d["defaults"]
    cap = int(defaults.get("max_uses", 10))
    uses = cap if uses is None else max(1, min(int(uses), cap))      # no --uses: one pass covers up to the cap
    if session is None:
        agent, session = session_env()
    now = _now() if now is None else now
    p = {"id": f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}-{secrets.token_hex(3)}", "name": name,
         "gates": covers(name, d), "why": why, "session": session or "", "agent": agent or "", "uses": uses,
         "made": now, "expires": now + 60 * float(defaults.get("ttl_minutes", 15))}
    root = root or home()
    (root / "passes").mkdir(parents=True, exist_ok=True)
    (root / "passes" / f"{p['id']}.json").write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    known = {g.get("id") for g in d["gates"]} | set(d["groups"])
    note = "" if name in known else f" ({name} is not in gates.yaml yet: it is treated as workflow)"
    return True, (f"PASS: {name} for the next {uses} refused call(s) of this session, {int(defaults.get('ttl_minutes', 15))} "
                  f"minutes{note}. Retry the call now; the use is logged and opens a repair for {name}."), p


def _take(gate, session, root, now):
    """-> the pass used for `gate`, or None. A pass made with no session matches any session (a person's terminal)."""
    folder = root / "passes"
    try:
        files = sorted(folder.glob("*.json"))
    except OSError:
        return None
    for f in files:
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if p.get("expires", 0) < now:
            try:
                f.unlink()
            except OSError:
                pass
            continue
        if gate not in (p.get("gates") or []):
            continue
        if p.get("session") and session and p["session"] != session:
            continue
        claim = f.with_suffix(f".taking-{os.getpid()}")
        try:
            os.replace(f, claim)                       # atomic: two hooks never spend the same use
        except OSError:
            continue
        p["uses"] = int(p.get("uses") or 1) - 1
        try:
            if p["uses"] > 0:
                claim.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
                os.replace(claim, f)
            else:
                claim.unlink()
        except OSError:
            pass
        return p
    return None


SAME_CALL_S = 30     # a second hook layer for the SAME call (SendMessage then ccd send_message) shares the one pass


def _fingerprint(gate, sess, call):
    """The same message seen by two hook layers: same gate, session, target and text (key names differ per layer)."""
    ti = (call or {}).get("tool_input") or {}
    to = str(ti.get("to") or ti.get("session_id") or ti.get("sessionId") or "")
    body = str(ti.get("message") or ti.get("prompt") or "")
    if not (to and body):
        return ""
    return json.dumps([gate, sess, to, body], ensure_ascii=False)


def _same_call(key, root, now, p=None):
    """-> the pass spent a moment ago on this exact call (and records `p` when given). Never spends a second use."""
    if not key:
        return None
    seen = {k: v for k, v in _load(root, "spent.json", {}).items() if now - v.get("t", 0) <= SAME_CALL_S}
    if p is None:
        return (seen.get(key) or {}).get("pass")
    seen[key] = {"t": now, "pass": p}
    _save(root, "spent.json", seen)
    return None


def allows(gate, text, call=None, session=None, root=None, d=None, now=None, used=None):
    """The one helper every hook calls before refusing: -> the pass (truthy) when it lets this refused call through
    (logged, repair opened), else None. `used`: a pass this same call already spent at an earlier gate of its group,
    logged again here without spending a second use. Never raises; a hard line, no pass or any error -> None."""
    try:
        d = d or fast()
        if gate_class(gate, d) == "hardline":
            return None
        root = root or home()
        now = _now() if now is None else now
        sess = session if session is not None else call_session(call)
        key = _fingerprint(gate, sess, call)
        p = used if used and gate in (used.get("gates") or []) else (_same_call(key, root, now) or _take(gate, sess, root, now))
        if not p:
            return None
        try:
            _same_call(key, root, now, p)
        except Exception:  # noqa: BLE001
            pass
        tool = str((call or {}).get("tool_name") or "")
        row = {"time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "t": now, "gate": gate,
               "pass": p.get("id"), "name": p.get("name"), "why": p.get("why"), "refusal": " ".join(str(text or "").split())[:600],
               "session": sess or p.get("session") or "", "agent": p.get("agent") or "", "tool": tool, "status": "open"}
        _append(row, root)
        _repair(gate, row, root)
        _brake(gate, root, d, now)
        return p
    except Exception:  # noqa: BLE001 - a broken ledger lets the refusal stand; it never opens a door silently
        return None


def _repair(gate, row, root):
    """Open the gate's ONE repair, or add this use to it as evidence."""
    reps = _load(root, REPAIRS, {})
    r = reps.get(gate)
    if not r or r.get("status") != "open":
        r = {"status": "open", "opened": row["time"], "uses": 0, "sessions": [], "evidence": [],
             "problem": _problem_row(gate, row)}
    r["uses"] = int(r.get("uses") or 0) + 1
    if row["session"] and row["session"] not in r["sessions"]:
        r["sessions"] = (r["sessions"] + [row["session"]])[-20:]
    r["evidence"] = (r.get("evidence", []) + [{"time": row["time"], "why": row["why"], "refusal": row["refusal"][:200]}])[-10:]
    r["last"] = row["time"]
    reps[gate] = r
    _save(root, REPAIRS, reps)


def _problems_file():
    from .. import refusals
    return refusals.state() / refusals.PROBLEMS, refusals._HEADER


def _problem_row(gate, row):
    """Append the repair row to ZERO-OPEN-PROBLEMS.md unless it is already open. -> the row number or 0."""
    try:
        p, header = _problems_file()
        body = p.read_text(encoding="utf-8") if p.is_file() else header
        for x in body.splitlines():
            m = re.match(r"\|\s*(\d+)\s*\|.*\|\s*OPEN\s*\|.*" + re.escape(MARK + gate) + r"\b", x)
            if m:
                return int(m.group(1))
        lines = body.split("\n")
        nums = [int(m.group(1)) for x in lines for m in [re.match(r"\|\s*(\d+)\s*\|", x)] if m]
        num = max(nums, default=0) + 1
        last = max((i for i, x in enumerate(lines) if x.startswith("|")), default=len(lines) - 1)
        why = row["refusal"][:140].replace("|", "/")
        lines.insert(last + 1, f"| {num} | Emergency repair: gate {gate} was overridden ({row['why'][:80].replace('|', '/')}); "
                               f"refusal: {why} | OPEN | {MARK}{gate} (fieldkit override report) |")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(lines), encoding="utf-8")
        return num
    except Exception:  # noqa: BLE001 - the repairs.json entry still holds it
        return 0


def _brake(gate, root, d, now, add=None):
    """Too many passes of one gate today: ONE item for Zero per gate and day. Never blocks."""
    defaults = d["defaults"]
    today = [r for r in _rows(root) if r.get("gate") == gate and _day(r.get("t", 0)) == _day(now)]
    sessions = {r.get("session") for r in today if r.get("session")}
    if len(today) <= int(defaults.get("brake_per_day", 5)) and len(sessions) <= int(defaults.get("brake_sessions", 3)):
        return None
    marks = _load(root, "brake.json", {})
    key = f"{gate}@{_day(now)}"
    if key in marks:
        return None
    if add is None:
        from . import inbox
        add = inbox.add
    item = add(f"override brake: {gate} passed {len(today)} times by {len(sessions)} sessions today",
               f"The gate {gate} keeps blocking real work, or a model leans on the override. Read the reasons and "
               f"fix the gate first.", command="fieldkit override report")
    marks[key] = {"time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "item": (item or {}).get("n", 0)}
    _save(root, "brake.json", marks)
    return item


# ---- report and close --------------------------------------------------------------------------------------------
def report(root=None, d=None):
    root = root or home()
    d = d or fast()
    rows = _rows(root)
    reps = _load(root, REPAIRS, {})
    brakes = _load(root, "brake.json", {})
    gates = {}
    for r in rows:
        g = gates.setdefault(r.get("gate"), {"open": 0, "closed": 0, "last_why": ""})
        g["open" if r.get("status") == "open" else "closed"] += 1
        g["last_why"] = r.get("why", "")
    for gate, g in gates.items():
        g["repair"] = (reps.get(gate) or {}).get("status", "none")
        g["problem"] = (reps.get(gate) or {}).get("problem", 0)
        g["brake"] = any(k.startswith(gate + "@") for k in brakes)
    return {"gates": gates, "open": sum(g["open"] for g in gates.values())}


def close(gate, commit, root=None):
    """The repair merged: every open row of `gate` gets the merge commit; the repair and its problem row are done."""
    root = root or home()
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit or ""):
        return 0
    rows = _rows(root)
    n = 0
    for r in rows:
        if r.get("gate") == gate and r.get("status") == "open":
            r.update(status="closed", commit=commit)
            n += 1
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".{LEDGER}.{os.getpid()}.tmp"
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    os.replace(tmp, root / LEDGER)
    reps = _load(root, REPAIRS, {})
    if gate in reps:
        reps[gate].update(status="done", commit=commit)
        _save(root, REPAIRS, reps)
        try:
            p, _ = _problems_file()
            body = p.read_text(encoding="utf-8")
            body = "\n".join(re.sub(r"\|\s*OPEN\s*\|", f"| DONE ({commit[:9]}) |", x) if (MARK + gate + " ") in x else x
                             for x in body.split("\n"))
            p.write_text(body, encoding="utf-8")
        except OSError:
            pass
    return n


# ---- CLI ---------------------------------------------------------------------------------------------------------
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(prog="fieldkit override", description=__doc__.split("\n\n")[0])
    ap.add_argument("gate", nargs="?", help="the gate (or group) to pass once, or: report | gates | close")
    ap.add_argument("rest", nargs="?", help="close: the gate")
    ap.add_argument("--why", default="", help="one sentence: what blocked you and why the gate is wrong here")
    ap.add_argument("--uses", type=int, default=None, help="how many refused calls this pass covers (default: the cap, max_uses in gates.yaml)")
    ap.add_argument("--commit", default="", help="close: the merge commit of the repair")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    out = (lambda obj, text: print(json.dumps(obj, indent=1, ensure_ascii=False) if a.json else text))
    if not a.gate:
        ap.print_help()
        return 2
    if a.gate == "gates":
        d = data()
        rows = [{"id": g["id"], "class": g.get("class", "workflow"), "says": g.get("says", "")} for g in d["gates"]]
        out({"gates": rows, "groups": d["groups"]},
            "\n".join(f"{r['class']:9} {r['id']:20} {r['says']}" for r in rows)
            + "\ngroups: " + "; ".join(f"{k} = {', '.join(v)}" for k, v in d["groups"].items())
            + "\nNEXT: fieldkit override GATE --why \"one sentence\"")
        return 0
    if a.gate == "report":
        r = report()
        lines = [f"{g:20} open {v['open']}  closed {v['closed']}  repair {v['repair']}"
                 + (f" (problem row {v['problem']})" if v["problem"] else "") + ("  BRAKE" if v["brake"] else "")
                 for g, v in sorted(r["gates"].items(), key=lambda kv: -kv[1]["open"])]
        out(r, ("\n".join(lines) or "No overrides yet.") + "\nNEXT: fix the gate with the most open overrides, then "
            "fieldkit override close GATE --commit SHA")
        return 0
    if a.gate == "close":
        if not a.rest or not a.commit:
            print("fieldkit override close GATE --commit SHA", file=sys.stderr)
            return 2
        n = close(a.rest, a.commit)
        out({"closed": n, "gate": a.rest, "commit": a.commit},
            f"Closed {n} override row(s) of {a.rest} with {a.commit[:9]}.\nNEXT: fieldkit override report")
        return 0 if n or re.fullmatch(r"[0-9a-f]{7,40}", a.commit) else 2
    ok, msg, p = grant(a.gate, a.why, a.uses)
    out({"ok": ok, "message": msg, "pass": p}, msg + ("\nNEXT: retry the refused call" if ok else ""))
    return 0 if ok else (1 if msg.startswith("REFUSED") else 2)


if __name__ == "__main__":
    sys.exit(main())
