"""G19.551 steps 6-13: a project's own goal, in the file that already states it (projects/NAME/project.yaml, key `goals`).

    goals:
      vision: "words, rarely changes"
      project: {words: "...", number: 2000, unit: "merges a day", period: day, read: "fieldkit ship numbers",
                source: {file: "kpi/kpi.json", field: "merged_today"}}     # file is under state/; or {call: "module:function"}
      session: "what this session is for"
      floors: [{id: ..., words: ..., number: 0, dir: max, unit: ..., source: {call: "module:function"}}]

The words and numbers of a project live in ITS file, never in this code. What happens is kept beside it in
state/goals/ID.json (done goals with their dates, floors raised by a reached goal, lifted floors, the session goal)
and state/goals/ID.live.json (the line the prompt hook shows, written by the keeper's round: the hook starts no program).
A goal that has a number and is reached becomes a FLOOR: when the live number later falls under it the keeper's
ordinary alarm says "<goal> was reached on DATE and is now at N." A goal with `period` (a rate per day) is never
filed done by a reading: only the person says so (`fieldkit goals reached`). No model, no network, no program start.
"""
import json
import re
import time
from pathlib import Path

LIVE_MAX_S = 900           # a cached live number older than this is "not measured"
EVERY_TURNS = 10           # the model is reminded at most once in this many turns
MAX_WORDS = 30
NOT_YET = "not measured yet"


def find(root):
    """-> the project.yaml that states the goal for `root` (the folder or one above it), or None."""
    root = Path(root)
    for d in (root, *root.parents):
        for f in [d / "project.yaml", *sorted((d / "projects").glob("*/project.yaml"))]:
            if f.is_file() and "goals:" in f.read_text(encoding="utf-8", errors="replace"):
                return f
        if (d / ".git").exists():
            break
    return None


def goals_of(root):
    """-> (project id, the `goals` mapping); ({}) when the project states none: every command still works."""
    from ..core.settings import load_yaml
    f = find(root)
    if not f:
        return "", {}
    data = load_yaml(f.read_text(encoding="utf-8")) or {}
    return str(data.get("id") or f.parent.name), dict(data.get("goals") or {})


def _dir(root):
    from ..core.settings import state_root
    d = Path(state_root(root)) / "state" / "goals"
    return d


def _mem(root, pid):
    p = _dir(root) / f"{pid}.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"done": [], "floors": {}, "lifted": []}


def _save(root, pid, data, suffix=""):
    p = _dir(root) / f"{pid}{suffix}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{__import__('os').getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(p)


def read_source(src, root):
    """-> a number, or None when it cannot be read (said as "not measured yet", never as 0). In this process only."""
    from ..core.settings import state_root
    try:
        if src.get("call"):
            mod, fn = str(src["call"]).split(":")
            v = getattr(__import__(mod, fromlist=[fn]), fn)(root)
        else:
            f = Path(src["file"])
            f = f if f.is_absolute() else Path(state_root(root)) / "state" / f
            v = json.loads(f.read_text(encoding="utf-8"))[src["field"]]
        return None if v is None else float(v)
    except Exception:  # noqa: BLE001  unreadable = not measured; the caller says so
        return None


def _n(x):
    return f"{x:,.0f}".replace(",", "") if float(x).is_integer() else f"{x:g}"


def unit_of(root):
    """The unit of the project's goal ("merges a day"), or "" when it has none."""
    return str(((goals_of(root)[1].get("project") or {}).get("unit")) or "")


def cost_ask(root):
    """What the --costs refusal names: the project's own unit, or plain words when it states no goal."""
    u = unit_of(root)
    return (f"with a number in {u} (or minutes, hours, money)" if u
            else "in plain words (this project states no goal line yet: fieldkit goals show)")


def goal_line(words, today, number, unit):
    """-> `GOAL: words. Today: T of N unit.` at most MAX_WORDS words (the goal words are cut at a space)."""
    tail = f" Today: {NOT_YET}." if today is None else f" Today: {_n(today)} of {_n(number)}{(' ' + unit) if unit else ''}."
    room = MAX_WORDS - len(("GOAL:" + tail).split())
    w = str(words).split()
    cut = " ".join(w[:max(room, 1)]).rstrip(".")
    return f"GOAL: {cut}.{tail}"


def tick(root, now=None, every_floor_s=3600):
    """The keeper's round: read the live numbers in this process, file a reached goal as a floor, write the hook's file.
    -> the alarm texts [(key, text)] for floors the live number fell under."""
    now = time.time() if now is None else now
    pid, g = goals_of(root)
    if not g:
        return []
    mem, date = _mem(root, pid), time.strftime("%Y-%m-%d", time.localtime(now))
    pr, today = _project(root, pid, mem, g.get("project") or {}, date)
    alarms = _floors(root, g, mem, now, date, every_floor_s)
    _save(root, pid, mem)
    _save(root, pid, {"at": now, "pid": pid, "line": _live_line(pr, today), "carry": carry_line(g, mem)}, ".live")
    return alarms


def _project(root, pid, mem, pr, date):
    """-> (the project goal still open, its live number): a reached goal (not a rate) is filed and leaves."""
    today = read_source(pr["source"], root) if pr.get("source") else None
    if pr and today is not None and pr.get("number") is not None and not pr.get("period") and today >= float(pr["number"]):
        reach(root, pid, mem, pr, today, date)
        return {}, today
    return pr, today


def _live_line(pr, today):
    if pr.get("words") and pr.get("number") is not None:
        return goal_line(pr["words"], today, pr["number"], pr.get("unit", ""))
    return ""


def _floors(root, g, mem, now, date, every_s):
    floors = {**{str(f["id"]): {**f, "since": date} for f in g.get("floors") or []}, **mem.get("floors", {})}
    seen, alarms = mem.setdefault("floor_read", {}), []
    for fid, f in floors.items():
        if _due(fid, mem, seen.get(fid) or {}, now, every_s):
            v = read_source(f["source"], root) if f.get("source") else None
            seen[fid] = {"at": now, "value": v, "state": "ok" if v is not None else "none"}
            alarm = None if v is None else _floor_step(fid, f, v, mem, date)
            alarms += [alarm] if alarm else []
    return alarms


def _due(fid, mem, old, now, every_s):
    """A floor is read when it is not lifted and was not read in the last every_s seconds."""
    return fid not in mem.get("lifted", []) and not (now - old.get("at", 0) < every_s and "state" in old)


def _floor_step(fid, f, v, mem, date):
    """-> (key, text) when the reading fell past the floor, else None; a ratchet (number null, dir max) is seeded and only shrinks."""
    number, below = f.get("number"), f.get("dir", "min") == "min"
    if number is None or (not below and v < float(number)):
        f["number"] = number = v
        mem["floors"][fid] = {**f, "since": f.get("since", date)}
    if (v < float(number)) if below else (v > float(number)):
        return f"{fid}:{_n(v)}", f"{f.get('words', fid)} was reached on {f.get('since', date)} and is now at {_n(v)}."
    return None


def reach(root, pid, mem, pr, today, date):
    """File a reached goal as done with its date; with a number and no period it becomes a floor."""
    mem.setdefault("done", []).append({"words": pr["words"], "number": pr.get("number"), "unit": pr.get("unit", ""), "date": date})
    if pr.get("source") and not pr.get("period") and pr.get("number") is not None:
        fid = "reached-" + re.sub(r"\W+", "-", str(pr["words"]).lower()).strip("-")[:40]
        mem.setdefault("floors", {})[fid] = {"id": fid, "words": pr["words"], "number": pr["number"], "dir": "min",
                                              "unit": pr.get("unit", ""), "source": pr["source"], "since": date}


def carry_line(g, mem):
    """The one line a new session shows: the goal carried over and `Still this? Enter = yes.` (never a question that stops work)."""
    s = mem.get("session") or g.get("session")
    p = (g.get("project") or {}).get("words")
    mine = s or p
    return f"Goal carried over: {mine}. Still this? Enter = yes." if mine else ""


def hook_lines(root, session, event, now=None, turns_file=None):
    """-> (goal line, carry line) for the prompt hook: reads one small file, starts no program. The goal line is shown
    at a session's start (also after a compaction) and at most once in EVERY_TURNS prompts; the carry line only at the start."""
    now = time.time() if now is None else now
    try:
        pid, _ = goals_of(root)
        live = json.loads((_dir(root) / f"{pid}.live.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001  no goal, no file: no line
        return "", ""
    line = _fresh(live.get("line") or "", live, now)
    start = event == "SessionStart"
    n = _turn(root, session, turns_file) if event == "UserPromptSubmit" else 0
    show = start or n % EVERY_TURNS == 1
    return (line if show else ""), (live.get("carry", "") if start or n == 1 else "")


def _fresh(line, live, now):
    """A cached number older than LIVE_MAX_S is shown as not measured."""
    if line and now - live.get("at", 0) > LIVE_MAX_S:
        return re.sub(r"Today: .*$", f"Today: {NOT_YET}.", line)
    return line


def _turn(root, session, turns_file=None):
    p = Path(turns_file) if turns_file else _dir(root) / "turns.json"
    try:
        t = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        t = {}
    t[session] = t.get(session, 0) + 1
    t = dict(list(t.items())[-50:])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(t), encoding="utf-8")
    return t[session]


def person_reached(root, now=None):
    """The person says the project goal is reached: filed done with the date, a floor when it has a number and no period."""
    now = time.time() if now is None else now
    pid, g = goals_of(root)
    pr = g.get("project") or {}
    if not pr:
        return "no project goal to file"
    mem = _mem(root, pid)
    reach(root, pid, mem, pr, None, time.strftime("%Y-%m-%d", time.localtime(now)))
    _save(root, pid, mem)
    return f"filed done: {pr['words']}"


def lift(root, fid):
    pid, _ = goals_of(root)
    mem = _mem(root, pid)
    known = set(mem.get("floors", {})) | {str(f["id"]) for f in _g(root).get("floors") or []}
    if fid not in known:
        return f"no floor named {fid}; known: {', '.join(sorted(known)) or 'none'}"
    mem.setdefault("lifted", []).append(fid)
    _save(root, pid, mem)
    return f"floor {fid} lifted"


def _g(root):
    return goals_of(root)[1]


def set_session(root, words):
    pid, _ = goals_of(root)
    mem = _mem(root, pid)
    mem["session"] = " ".join(words.split())
    _save(root, pid, mem)


def show(root):
    """-> the lines `fieldkit goals` prints: three layers, done goals, floors."""
    pid, g = goals_of(root)
    if not g:
        return ["This project states no goal yet. Add a `goals:` block to its project.yaml (vision, project, session).",
                "NEXT: fieldkit goals show"]
    mem, pr = _mem(root, pid), g.get("project") or {}
    out = [f"vision:  {g.get('vision', '-')}", f"project: {pr.get('words', '-')}{_read_words(pr)}",
           f"session: {mem.get('session') or g.get('session') or '-'}"]
    out += [f"done:    {d['words']} (reached {d['date']})" for d in mem.get("done", [])]
    every = {**{str(x["id"]): x for x in g.get("floors") or []}, **mem.get("floors", {})}
    return out + [_floor_line(fid, f, mem) for fid, f in every.items()] + ["NEXT: fieldkit goals check"]


def _read_words(pr):
    if pr.get("number") is None or not pr.get("read"):
        return ""
    return f" ({_n(pr['number'])} {pr.get('unit', '')}; read with `{pr['read']}`)"


def _floor_line(fid, f, mem):
    v = ((mem.get("floor_read") or {}).get(fid) or {}).get("value")
    side = "under" if f.get("dir") == "max" else "at or over"
    num = "its first reading" if f.get("number") is None else _n(f["number"])
    lifted = "; LIFTED" if fid in mem.get("lifted", []) else ""
    return f"floor:   {fid}: {f.get('words')} stays {side} {num}; now {NOT_YET if v is None else _n(v)}{lifted}"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit goals", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="act")
    sub.add_parser("show", help="the three layers, goals done, floors")
    sub.add_parser("check", help="read the live numbers now, file a reached goal, name a floor that fell")
    sub.add_parser("reached", help="say the project goal is reached: filed done with today's date")
    pl = sub.add_parser("lift", help="lift one floor")
    pl.add_argument("id")
    ps = sub.add_parser("session", help="say what this session is for")
    ps.add_argument("words", nargs="+")
    a = ap.parse_args(argv)
    root = Path.cwd()
    if a.act == "check":
        for _, t in tick(root):
            print("!! " + t)
    elif a.act == "reached":
        print(person_reached(root))
    elif a.act == "lift":
        print(lift(root, a.id))
    elif a.act == "session":
        set_session(root, " ".join(a.words))
        print("session goal kept")
    else:
        print("\n".join(show(root)))
    return 0


def rule_goals(p, cfg, st, ctx, send=None):
    """Keeper rule (a round the keeper already makes): tick, then one alarm per floor and reading, said once."""
    from ..lifecycle import keeper
    mine = st.setdefault("goals", {})
    if ctx.get("dry") or not cfg.get("enabled", True) or ctx["now"] - mine.get("at", 0) < float(cfg.get("every_min", 15)) * 60:
        return []
    mine["at"] = ctx["now"]
    out = []
    for key, text in tick(getattr(p, "repo", None) or ".", ctx["now"]):
        if key in mine.setdefault("said", []):
            continue
        try:
            (send or _send_zero)("GOAL FLOOR: " + text)
        except Exception as e:  # noqa: BLE001  no net: the next round tries again
            out.append(keeper._act("goals", key, f"floor alarm not sent: {e}", False))
            continue
        mine["said"] = (mine["said"] + [key])[-100:]
        out.append(keeper._act("goals", key, text))
    return out


def _send_zero(text):
    from ..github import kpi
    kpi.send_zero(text)
