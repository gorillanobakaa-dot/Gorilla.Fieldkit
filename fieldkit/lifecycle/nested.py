"""No archive shoots the command post in the foot (owner, 2026-10-31 19:1x, after Zero 16's archive_session "self"
also archived Zero 17, the session it had started: "TO MAKE SURE THE NESTED SUBSESSIONS are not archived as well";
then: "is good for the zero to have the capability to archive_session "blablah1", archive_session "blablah2" ... We
just need to make sure it does not shoot himself in the foot and it does not archive running sessions, newly started
sessions that are controling the other sessions like 0 sessions are. we definitely need a proper deterministic tool").

The tool router asks `verdict()` before every `archive_session` (self or an id). Refused when the target:

    ZERO      is the session that holds the Zero seat now (fieldkit zero), archived by another session (Zero archives
              itself only through fieldkit zero retire, zero/retire.py)
    RUNNING   was active in the last ACTIVE_MIN minutes (the app's own lastActivityAt), unless it is the caller itself
    NESTED    has side sessions it started that are not archived, DETACHED OR NOT: the app archives the attached ones
              with it and hides the detached ones under it (2026-11-01: Zero 20 archived itself after Zero 21 had
              detached; the owner had to unarchive Zero 20 to see Zero 21). Each one listed; such a session is left
              idle, never archived, until its children are archived on their own

Archiving finished sessions one by one stays allowed: that is the cleanup. The facts come from the desktop app's own
session records (claude-code-sessions/**/local_*.json: spawnedFrom, lineageDetached, isArchived, lastActivityAt,
cliSessionId); where there are none (another system, no app), from the caller's transcript (start_session results
without a detach_session after them).

    fieldkit sessions-nested check [SESSION_ID|self] [--transcript PATH]   the verdict (exit 3 when refused)
    fieldkit sessions-nested ok SESSION_ID          record a child that was archived on its own (transcript fallback only)

Zero tokens: plain file reading.
"""
import glob
import json
import os
import re
import sys
import time
from pathlib import Path

ARCHIVE = "archive_session"
STARTS = ("start_session", "hand_off_to_session")
DETACH = "detach_session"
SID = re.compile(r"\blocal_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
ACTIVE_MIN = 10


def zero_seat_line(target, title):
    """The one refusal sentence for the Zero seat (verdict and agent_verdict both say it)."""
    return f"ZERO: {target} holds the Zero seat now ({title or '?'}); Zero leaves only through fieldkit zero retire"


def _ok_dir():
    from ..core.settings import state_root
    return state_root(Path(__file__).resolve().parents[2]) / "state" / "lifecycle" / "detached"


# ------------------------------------------------------------------ the app's records

def records_glob():
    """Where the Claude desktop app keeps one JSON per Code session (Windows; elsewhere none is known: fallback)."""
    if sys.platform != "win32":
        return None
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return os.path.join(base, "Claude-Data", "*", "claude-code-sessions", "*", "*", "local_*.json")


def load_records(pattern=None):
    """-> {local id: record} of the app's sessions (empty when the app keeps none here)."""
    pattern = pattern or records_glob()
    out = {}
    for f in glob.glob(pattern) if pattern else []:
        try:
            r = json.loads(Path(f).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if r.get("sessionId"):
            out[r["sessionId"]] = r
    return out


def _parent(r):
    sf = r.get("spawnedFrom")
    return sf.get("sessionId") if isinstance(sf, dict) else None


def live_children(recs, sid):
    """-> the ids of sessions `sid` started that are not archived. Detached ones count too: the app lists a detached
    child under its parent, so archiving the parent hides it from the sidebar (owner, 2026-11-01)."""
    return sorted(k for k, r in recs.items() if _parent(r) == sid and not r.get("isArchived"))


def _by_cli(recs, cli):
    return next((k for k, r in recs.items() if cli and str(r.get("cliSessionId") or "") == str(cli)), None)


def _zero_cli():
    """-> the 8-character transcript id of the station holding the Zero seat (claude:XXXXXXXX@host), or None."""
    try:
        from ..zero import net
        st = str((net.load_net().get("zero") or {}).get("station") or "")
    except Exception:  # noqa: BLE001
        return None
    m = re.match(r"claude:([0-9a-f]{8})@", st)
    return m.group(1) if m else None


def verdict(target, caller_cli, recs, zero_cli=None, now=None):
    """-> [reason] that refuse archiving `target` ("self" or a local id) by the session whose transcript id is
    caller_cli; [] = allowed. Pure: every fact is passed in."""
    now = time.time() if now is None else now
    me = _by_cli(recs, caller_cli)
    tid = me if target == "self" else target
    r = recs.get(tid or "")
    if not r:
        return []                                     # not a session the app knows here: nothing to judge from
    why = []
    cli = str(r.get("cliSessionId") or "")
    if zero_cli and cli.startswith(zero_cli) and tid != me:
        why.append(zero_seat_line(tid, r.get("title")))
    act = (r.get("lastActivityAt") or 0) / 1000
    if tid != me and act and now - act < ACTIVE_MIN * 60:
        why.append(f"RUNNING: {tid} ({r.get('title') or '?'}) was active {int((now - act) / 60)} min ago "
                   f"(< {ACTIVE_MIN}); archive only finished sessions")
    kids = live_children(recs, tid)
    if kids:
        names = ", ".join(f"{k} ({(recs[k].get('title') or '?')[:40]})" for k in kids)
        why.append(f"NESTED: archiving {tid} would archive or hide the side session(s) it started: {names}. "
                   "detach_session does not help (the app still lists a detached child under its parent): leave "
                   f"{tid} idle; archive it only after those sessions are archived on their own")
    return why


def _zero_station():
    try:
        from ..zero import net
        return str((net.load_net().get("zero") or {}).get("station") or "")
    except Exception:  # noqa: BLE001
        return ""

def agent_verdict(agent, target, caller, run_state="", update_time="", title="", zero_station=None, now=None):
    """The same ZERO and RUNNING refusals for any agent that archives by id (Antigravity, Codex, Gemini: no app
    session records). -> [reason]; [] = allowed. Pure: every fact is passed in. `agent` is the station prefix
    (antigravity, codex, gemini); the Zero seat is `agent:XXXXXXXX@host`. The caller itself is never judged here."""
    now = time.time() if now is None else now
    if not target or target == caller:
        return []
    zs = _zero_station() if zero_station is None else zero_station
    m = re.match(r"([a-z]+):([0-9A-Za-z-]{4,}?)@", zs or "")
    why = []
    if m and m.group(1) == agent and str(target).startswith(m.group(2)):
        why.append(zero_seat_line(target, title))
    running = str(run_state).lower() in ("running", "run_state_running", "busy")
    age = None
    if update_time:
        try:
            import datetime as _dt
            age = now - _dt.datetime.fromisoformat(str(update_time).replace("Z", "+00:00")).timestamp()
        except ValueError:
            age = None
    if running or (age is not None and age < ACTIVE_MIN * 60):
        why.append(f"RUNNING: {target} ({title or '?'}) is active (< {ACTIVE_MIN} min); archive only finished sessions")
    return why

# ------------------------------------------------------------------ fallback: the caller's transcript

def _text(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(str(b.get("text") or "") for b in c if isinstance(b, dict))
    return ""


def _stream(fh):
    """The lines of an open transcript one at a time, then close it: a transcript of many MB is never held whole."""
    with fh:
        yield from fh


def children(transcript):
    """-> (started, detached): session ids this session started, and the ones it detached, from its transcript."""
    uses, started, detached = {}, [], set()
    try:
        fh = open(transcript, encoding="utf-8", errors="replace")
    except OSError:
        return [], set()
    for line in _stream(fh):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        content = (e.get("message") or {}).get("content")
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                uses[b.get("id")] = (str(b.get("name") or ""), b.get("input") or {})
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in uses and not b.get("is_error"):
                name, inp = uses[b["tool_use_id"]]
                out = _text(b.get("content"))
                if name.endswith(STARTS):
                    for s in SID.findall(out):
                        if s not in started:
                            started.append(s)
                elif name.endswith(DETACH):
                    target = str(inp.get("session_id") or "")
                    if target != "self" and ("top-level" in out.lower() or "detached" in out.lower()):
                        detached.add(target)
    return started, detached


def recorded_ok():
    d = _ok_dir()
    return {p.stem for p in d.glob("*.txt")} if d.is_dir() else set()


def nested(transcript, ok=None):
    started, detached = children(transcript)
    ok = recorded_ok() if ok is None else ok
    return [s for s in started if s not in ok]      # detached children stay listed under the parent (2026-11-01)


# ------------------------------------------------------------------ the archive queue (G17.24)

def _queue_dir():
    return _ok_dir().parent / "archive-queue"


def queue_once(tid, kids):
    """-> True the first time `tid` is queued (the refusal is then shown in full), False when it already waits."""
    d = _queue_dir()
    f = d / f"{tid}.json"
    if f.exists():
        return False
    d.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"session": tid, "waiting_for": kids, "at": time.time()}), encoding="utf-8")
    return True


def drain(recs):
    """-> the queued sessions whose children have all ended; their queue files are removed.
    The agent then archives each one once: no loop of refusals, no polling."""
    ready = []
    d = _queue_dir()
    for f in sorted(d.glob("local_*.json")) if d.is_dir() else []:
        tid = f.stem
        r = recs.get(tid)
        if r is None or r.get("isArchived") or not live_children(recs, tid):
            f.unlink(missing_ok=True)
            if r is not None and not r.get("isArchived"):
                ready.append(tid)
    return ready


# ------------------------------------------------------------------ the hook

def _ordered_and_reported(call):
    """G8.7: True when the caller's current turn holds the owner's archive order AND the caller showed a checked
    report. Only the RUNNING check yields to it (ZERO and NESTED never do). Any error -> False (the refusal stands)."""
    try:
        from . import sitrepgate
        tp, sid = call.get("transcript_path"), call.get("session_id")
        return bool(tp and sid and sitrepgate.owner_order(tp) and sitrepgate.verdict(sid, tp) is None)
    except Exception:  # noqa: BLE001
        return False


def pretool(call, ok=None, recs=None, zero_cli=None, now=None):
    """PreToolUse: -> the refusal text for an archive_session call that would archive Zero, a running session or a
    session with live nested children; else None. Never raises (fails open: the hard lines are the safety layer)."""
    try:
        tool = str(call.get("tool_name") or "")
        if not tool.endswith(ARCHIVE):
            return None
        target = str((call.get("tool_input") or {}).get("session_id") or "")
        recs = load_records() if recs is None else recs
        if recs:
            why = verdict(target, call.get("session_id"), recs, _zero_cli() if zero_cli is None else zero_cli, now)
            if target != "self" and any(w.startswith("RUNNING") for w in why) and _ordered_and_reported(call):
                why = [w for w in why if not w.startswith("RUNNING")]   # G8.7: ordered by the owner, report shown
        elif target == "self":
            left = nested(call.get("transcript_path") or "", ok)
            why = [f"NESTED: archiving this session would also archive the side session(s) it started: "
                   f"{', '.join(left)}. A detached child still shows only under its parent: leave this session idle "
                   "(one archived on its own: fieldkit sessions-nested ok ID)"] if left else []
        else:
            why = []
        from .archive_override import tail
        if why and recs and all(w.startswith("NESTED") for w in why):
            qid = target if target in recs else _by_cli(recs, call.get("session_id"))
            if qid and not queue_once(qid, live_children(recs, qid)):
                return "ARCHIVE QUEUED: already told once; stop retrying. It is offered again when its side sessions end (fieldkit sessions-nested drain)."
            if qid:
                why = [w + " QUEUED: this archive waits and is offered again when the last child ends; do not retry." for w in why]
        return tail("ARCHIVE REFUSED (fieldkit sessions-nested): " + " | ".join(why)) if why else None
    except Exception:  # noqa: BLE001
        return None


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit sessions-nested", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["check", "ok", "drain"])
    ap.add_argument("session", nargs="?", default="self")
    ap.add_argument("--transcript")
    ap.add_argument("--me", help="check: the caller's transcript id (default: the newest Claude Code session here)")
    a = ap.parse_args(argv)
    if a.action == "drain":
        ready = drain(load_records())
        print("\n".join(f"archive_session {t}: its side sessions ended; archive it now" for t in ready) or "nothing queued is ready")
        print("NEXT: " + ("archive each listed session once" if ready else "carry on; run again later"))
        return 0
    if a.action == "ok":
        if not SID.fullmatch(a.session or ""):
            print("fieldkit sessions-nested ok local_<uuid>", file=sys.stderr)
            return 2
        d = _ok_dir()
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{a.session}.txt").write_text("detached (recorded by fieldkit sessions-nested ok)\n", encoding="utf-8")
        print(f"recorded {a.session} as top-level\nNEXT: archive_session \"self\"")
        return 0
    why = (pretool({"tool_name": ARCHIVE, "tool_input": {"session_id": a.session}, "session_id": a.me,
                    "transcript_path": a.transcript or ""}) or "")
    print(why or f"archive_session {a.session}: allowed (not Zero, not running, nothing nested under it)")
    print("NEXT: " + ("do what the refusal says, then check again" if why else "archive it"))
    return 3 if why else 0
