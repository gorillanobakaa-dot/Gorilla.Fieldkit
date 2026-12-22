"""Hidden desktop sessions: ones the app runs or keeps that the owner cannot see or stop in the sidebar.

Owner, 2026-12-06: an old untitled session (created 2026-11-25, started with Remote Control) was listed by the app as
running and needs_input, was not in the sidebar, and `archive_session` refused it (the sitrep gate wants a checked
report in the TARGET's own last message). Plain code, no model, nobody woken, nothing in the app's records written
(hardlines.py: agents never edit claude-code-sessions/*.json).

    fieldkit sessions hidden [--days N] [--visible FILE] [--json]   list every hidden session, one row each
    fieldkit sessions hidden --stop                                  the exact app action that interrupts each live one
    fieldkit sessions hidden --sitrep ID [ID ...]                    a checked report from the transcript, recorded for
                                                                     the sitrep gate (state/lifecycle/sitrep/)

A session is hidden when it is not archived and
    (a) is running or needs_input but has no title,
    (b) was started through Remote Control and has been idle more than N days (default 7),
    (c) has no transcript on disk,
    (d) is nested under a parent that is archived or has no record,
    (e) is missing from the sidebar list the app gave (`--visible FILE`, ids from the app's list_sessions; the sidebar
        itself lives in the app's memory, so without the file this reason is not tested).

Closing a hidden session, lawful paths only: the app's own stop_session interrupts the running turn (Fieldkit has no
way to call it, so `--stop` prints the call); `--sitrep` makes the checked report the archive gate asks for; the archive
itself stays the app's archive_session or the owner's button behind the sitrep, permanence and nested gates. Fieldkit
never kills a process it did not start (rule: stop only what you started, by PID): a desktop session's claude CLI is the
app's, so --stop never signals it.

Scale: the records are read once (desktop.sessions), the transcripts are indexed by one directory listing per project
folder, and only the flagged rows read the last TAIL_BYTES of their transcript, in parallel above PARALLEL_FROM rows.
"""
import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import desktop

TAIL_BYTES = 256 * 1024
PARALLEL_FROM = 32
REMOTE_IDLE_DAYS = 7
HOOK_EVERY_S = 86400
LAST_CHARS = 160


def _text(msg):
    c = (msg or {}).get("content")
    if isinstance(c, str):
        return c
    return "\n".join((b.get("text") or "") for b in c or [] if isinstance(b, dict) and b.get("type") == "text")


def tail_facts(path, nbytes=TAIL_BYTES):
    """-> {last_words, last_user, calls, at}: read only the last `nbytes` of a JSONL transcript (a cut first line is
    dropped). `at` is the newest line's timestamp (epoch seconds) or 0."""
    out = {"last_words": "", "last_user": "", "calls": 0, "at": 0.0, "cut": False}
    try:
        with open(path, "rb") as fh:
            size = fh.seek(0, os.SEEK_END)
            fh.seek(max(0, size - nbytes))
            data = fh.read()
            cut = size > nbytes
            out["cut"] = cut
    except OSError:
        return out
    lines = data.decode("utf-8", errors="replace").splitlines()
    if cut and lines:
        lines = lines[1:]
    for line in lines:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not isinstance(d, dict) or d.get("isSidechain"):
            continue
        ts = desktop._ts(d)
        if ts:
            out["at"] = max(out["at"], ts)
        if d.get("type") == "assistant":
            msg = d.get("message") or {}
            out["calls"] += sum(1 for b in msg.get("content") or [] if isinstance(b, dict) and b.get("type") == "tool_use")
            t = _text(msg).strip()
            if len(t) >= 20:
                out["last_words"] = t
        elif d.get("type") == "user" and not d.get("isMeta"):
            t = _text(d.get("message")).strip()
            if t and not t.startswith("<"):
                out["last_user"] = t
    return out


def transcript_index(env=None):
    """-> {cli session id: path}: one directory listing per project folder, not one glob per session."""
    idx = {}
    for c in desktop.config_dirs(env):
        try:
            with os.scandir(c / "projects") as it:
                projects = [e.path for e in it if e.is_dir()]
        except OSError:
            continue
        for p in projects:
            try:
                with os.scandir(p) as it:
                    for e in it:
                        if e.name.endswith(".jsonl"):
                            idx.setdefault(e.name[:-6], e.path)
            except OSError:
                continue
    return idx


def _visible_ids(path):
    """The ids a sidebar listing names (a JSON list of ids or of objects with sessionId / id), or None."""
    if not path:
        return None
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("sessions") or []
    return {str(x.get("sessionId") or x.get("id")) if isinstance(x, dict) else str(x) for x in data}


def scan(dirs=None, now=None, days=REMOTE_IDLE_DAYS, procs=None, visible=None, env=None, recs=None, tails=True):
    """-> [row] for every hidden session, oldest first. row: id, cli, title, age_days, idle_days, state, pids,
    why [..], last_words, remote, next [..]. `procs` is desktop.processes() (None = read it now)."""
    now = now or time.time()
    env = os.environ if env is None else env
    me = env.get("CLAUDE_CODE_HOST_SESSION_ID", "")
    recs = desktop.sessions(dirs) if recs is None else recs
    by_id = {r["id"]: r for r in recs}
    procs = desktop.processes() if procs is None else procs
    index = transcript_index(env)
    rows = []
    for r in recs:
        if r["archived"] or r["id"] == me:
            continue
        pids = (procs.get(r["id"]) or {}).get("pids") or []
        live = bool(pids)
        awaiting = bool(r["awaiting"])
        state = "needs_input" if awaiting else "running" if live else "idle"
        idle_days = (now - r["last"]) / 86400 if r["last"] else 0.0
        why = []
        if (live or awaiting) and not r["title"]:
            why.append(f"(a) {state} but has no title")
        if r["remote"] and idle_days > days:
            why.append(f"(b) started via Remote Control and idle {idle_days:.0f} days")
        if not (r["cli"] and r["cli"] in index):
            why.append("(c) its transcript is missing")
        if r["parent"] and (r["parent"] not in by_id or by_id[r["parent"]]["archived"]):
            why.append("(d) nested under a parent that is " + ("missing" if r["parent"] not in by_id else "archived"))
        if visible is not None and r["id"] not in visible:
            why.append("(e) not in the sidebar list")
        if why:
            rows.append({"id": r["id"], "cli": r["cli"], "title": r["title"] or "(untitled)", "state": state,
                         "pids": pids, "remote": r["remote"], "idle_days": round(idle_days, 1),
                         "age_days": round((now - r.get("created", 0)) / 86400, 1) if r.get("created") else None,
                         "why": why, "_path": index.get(r["cli"], ""), "last_words": ""})
    if tails and rows:
        paths = [x["_path"] for x in rows]
        if len(rows) >= PARALLEL_FROM:
            with ThreadPoolExecutor(max_workers=8) as ex:
                facts = list(ex.map(lambda p: tail_facts(p) if p else None, paths))
        else:
            facts = [tail_facts(p) if p else None for p in paths]
        for x, f in zip(rows, facts):
            if f:
                w = " ".join(f["last_words"].split())
                x["last_words"] = w if len(w) <= LAST_CHARS else f"{w[:LAST_CHARS]} [... the end: {x.get('_path') or 'no transcript'}]"
    for x in rows:
        x["next"] = next_steps(x)
        x.pop("_path", None)
    rows.sort(key=lambda x: -x["idle_days"])
    return rows


def next_steps(x):
    out = []
    if x["state"] in ("running", "needs_input"):
        out.append(f"stop the turn: the app's stop_session session_id={x['id']} (or its Stop button)")
    if x["remote"]:
        out.append(f"set_remote_control off for {x['id']} (archive needs it off)")
    out.append(f"python -m fieldkit sessions hidden --sitrep {x['id']}")
    out.append(f"archive: the app's archive_session {x['id']} once the session shows that report as its last message "
               f"(send_message it: print state/lifecycle/hidden/{x['cli'] or x['id']}.md), else the app's own button")
    return out


def render(rows, visible_known=False):
    head = f"HIDDEN sessions: {len(rows)}" + ("" if visible_known else "  (sidebar list not readable from disk: reason (e) not tested; "
                                                                      "pass --visible FILE)")
    out = [head]
    for x in rows:
        pid = ",".join(map(str, x["pids"][:3])) or "-"
        out.append(f"{x['id'][:22]}  {x['state']:<11} idle {x['idle_days']}d  age {x['age_days']}d  pid {pid}  {x['title'][:40]}")
        out += [f"    why: {w}" for w in x["why"]]
        out.append(f"    last words: {x['last_words'] or '(none readable)'}")
        out += [f"    next: {n}" for n in x["next"]]
    return "\n".join(out)


def stop_lines(rows, ours=None):
    """-> the exact app actions that interrupt each live hidden session. A process is signalled only when `ours(pid)`
    says Fieldkit started it; a desktop session's CLI never is, so this normally prints the app's call."""
    ours = ours or (lambda pid: False)
    out = []
    for x in rows:
        if x["state"] == "idle":
            continue
        mine = [p for p in x["pids"] if ours(p)]
        if mine:
            out.append(f"{x['id']}: Fieldkit started pid {','.join(map(str, mine))}: stop it with `fieldkit task` (by PID)")
        else:
            out.append(f"{x['id']}: not ours (pid {','.join(map(str, x['pids'])) or '-'}). Interrupt its turn with the app's "
                       f"stop_session session_id={x['id']}; never kill the process")
    return out


def sitrep_text(x, facts):
    """The deterministic report for the gate, built from record facts only (no model, nothing quoted)."""
    idle = x["idle_days"]
    why = "; ".join(w.split(") ", 1)[1] for w in x["why"])
    return "\n".join([
        "# One line", "",
        f"This hidden session has been idle for {idle:.0f} days and Fieldkit wrote its report from the transcript.", "",
        "# What I need from you", "",
        "1. Archive this session with the app, after you read the report below.", "",
        "# Where we started", "",
        f"- The session was started {x['age_days'] if x['age_days'] is not None else 'an unknown number of'} days ago.",
        f"- It was hidden because: {why}.", "",
        "# What happened", "",
        f"1. Fieldkit read the last part of its transcript. That part holds {facts['calls']} tool calls"
        + (" (the session is longer, so the whole total is higher)." if facts.get("cut") else "."),
        "2. Nobody woke the session and nothing in the app was changed.", "",
        "# What was achieved", "",
        "- The state of the session is now written down and can be checked.", "",
        "# Where we are now", "",
        f"- The session is {x['state'].replace('_', ' ')}.", "",
        "# What is left", "",
        "- Any work the session left open is not known to this report. Its last words are in the hidden list.", ""])


def make_sitrep(x, env=None):
    """Write the report for one hidden row, check it, record the check for the sitrep gate. -> (ok, file, problems)."""
    from .. import sitrep
    from ..core.settings import state_root
    from . import sitrepgate
    key = x["cli"] or x["id"]
    path = transcript_index(env).get(x["cli"], "")
    text = sitrep_text(x, tail_facts(path) if path else {"calls": 0})
    out = state_root(Path(__file__).resolve().parents[2]) / "state" / "lifecycle" / "hidden"
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"{key}.md"
    f.write_text(text, encoding="utf-8")
    res = sitrep.check(text)
    ok = bool(res.get("ok"))
    sitrepgate.record(key, text, ok, file=f)
    return ok, f, res.get("problems") or res.get("errors") or []


# -- the once-a-day hook line ---------------------------------------------------------------------------------------

def hook_line(now=None, state=None, dirs=None, procs=None):
    """-> one line naming hidden LIVE sessions, at most once per day; "" otherwise. Never raises."""
    try:
        now = now or time.time()
        if state is None:
            from ..core.settings import state_root
            state = state_root(Path(__file__).resolve().parents[2]) / "state" / "lifecycle" / "hidden-hook.json"
        state = Path(state)
        try:
            if now - json.loads(state.read_text(encoding="utf-8")).get("t", 0) < HOOK_EVERY_S:
                return ""
        except (OSError, ValueError):
            pass
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({"t": now}), encoding="utf-8")
        rows = [x for x in scan(dirs, now, procs=procs, tails=False) if x["state"] != "idle"]
        if not rows:
            return ""
        ids = ", ".join(x["id"][:14] for x in rows[:3])
        return (f"HIDDEN LIVE SESSION: {len(rows)} desktop session(s) run or wait for input with no title in the sidebar "
                f"({ids}). See them: `python -m fieldkit sessions hidden`")
    except Exception:  # noqa: BLE001 - a courtesy line must never break the hook
        return ""


def summary_rows(dirs=None, now=None, procs=None):
    """For `roundup sitreps`: the hidden rows (no transcript tails), as short dicts."""
    return scan(dirs, now, procs=procs, tails=False)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit sessions hidden", description=__doc__.split("\n\n")[0])
    ap.add_argument("--days", type=int, default=REMOTE_IDLE_DAYS, help="Remote Control sessions idle longer than this are hidden")
    ap.add_argument("--visible", help="JSON list of the ids the app shows (from list_sessions), to test reason (e)")
    ap.add_argument("--stop", action="store_true", help="print the app action that interrupts each live hidden session")
    ap.add_argument("--sitrep", nargs="+", metavar="ID", help="write and record a checked report for these sessions")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    vis = _visible_ids(a.visible) if a.visible else None
    rows = scan(days=a.days, visible=vis)
    if a.sitrep:
        bad = 0
        for sid in a.sitrep:
            x = next((r for r in rows if r["id"] == sid or r["id"].startswith(sid) or sid in (r["cli"],)), None)
            if not x:
                print(f"{sid}: not a hidden session (nothing written)")
                bad += 1
                continue
            ok, f, why = make_sitrep(x)
            print(f"{'PASS' if ok else 'FAIL'} sitrep for {x['id']}: {f}" + ("" if ok else f"  {why}"))
            bad += not ok
        print("NEXT: the gate also wants the session to show the report as its last message; "
              "or archive with the app's own button")
        return 3 if bad else 0
    if a.stop:
        for ln in stop_lines(rows):
            print(ln)
        print("NEXT: fieldkit sessions hidden --sitrep ID")
        return 0
    if a.json:
        print(json.dumps({"visible_known": vis is not None, "rows": rows}, indent=1, ensure_ascii=False))
    else:
        print(render(rows, vis is not None))
    print("NEXT: " + (rows[0]["next"][0] if rows else "nothing is hidden"))
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
