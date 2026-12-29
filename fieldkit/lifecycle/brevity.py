"""BREVITY CODES: status, end of exercise and hold for every session, at 0 model tokens (G11.34, owner 2026-12-10: 18
sessions of ~500k tokens each cost ~9M tokens just to be ASKED for status, because a woken session re-reads all of it).

    fieldkit brevity sitrep SESSION|all [--json]   one line per session, read from disk; nobody is messaged
    fieldkit brevity endex SESSION|all [--json]    prove no work is lost (permanence check on its worktrees), record it,
                                                   and print what to do: ARCHIVE (no wake), WAIT, KEEP, or WAKE once
    fieldkit brevity hold [WHY]                    set the flag: ship push, merges and CI re-runs are refused
    fieldkit brevity resume                        lift it
    fk sitrep-of | fk endex | fk hold | fk resume

SESSION is an app id (local_...), a transcript id, a prefix of 8 or more of either, a headless task id, or a part of
the title that matches exactly one session. Providers: every one `fieldkit roundup` reads.

Facts come from the app's session records, the transcript tail, git in the session's folder, the room log, the shared
CI board FILE (never a new GitHub poll) and the task ledger. The ENDEX record (state/lifecycle/endex/<id>.json) is the
evidence the archive gate accepts for ANOTHER session: clean, at most FRESH_MIN old, and no turn in that session since.
Anything that cannot be read counts as NOT clean.
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from .. import proc as fkproc
from ..core import proc
from ..core.settings import state_root
from . import permanence, roundup

FRESH_MIN = 15
STALE_H = 6.0
TAIL = 400_000
WAKE_LINE = "ENDEX: save, push, stop. Nothing more."
LOSS = ("UNCOMMITTED", "UNPUSHED", "UNMERGED", "UNKNOWN")


def _state():
    return state_root(Path(__file__).resolve().parents[2]) / "state"


def record_file(sid):
    return _state() / "lifecycle" / "endex" / (re.sub(r"[^0-9A-Za-z_-]", "_", str(sid)) + ".json")


def hold_file():
    return _state() / "coordination" / "HOLD.json"


# ------------------------------------------------------------------ reading, never waking

def tail_entries(path, size=TAIL):
    """The JSON entries in the last `size` bytes of a JSONL transcript (a 500k-token session is not read whole)."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            n = f.tell()
            f.seek(max(0, n - size))
            lines = f.read().decode("utf-8", "replace").split("\n")
    except OSError:
        return []
    out = []
    for line in lines[1 if n > size else 0:]:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict):
            out.append(d)
    return out


def last_report(path):
    for d in reversed(tail_entries(path)):
        if not d.get("isSidechain"):
            t = roundup._msg_text(d).strip()
            if len(t) >= 20:
                return t
    side = Path(str(path)).with_suffix(".report.md") if path else None
    return side.read_text(encoding="utf-8", errors="replace").strip() if side and side.is_file() else ""


def last_turn(path):
    """-> when the session last said or was told something (epoch); the file's mtime when no entry says."""
    from .sitrepgate import _stamp
    for d in reversed(tail_entries(path)):
        if d.get("type") in ("user", "assistant") and _stamp(d):
            return _stamp(d)
    return Path(path).stat().st_mtime


def _room_lines(log=None):
    """-> the tail of the room log (read once for a whole report), [] when unreadable."""
    try:
        if log is None:
            from ..autopilot import room
            log = room._log()
        with open(log, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - TAIL))
            return f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []


def _last_of(lines, cli):
    for line in reversed(lines):
        p = line.split("\t")
        if len(p) >= 5 and p[2] == cli:
            return f"{p[0][11:16]} {p[3]} {p[4][:60]}"
    return ""


def room_last(cli, log=None):
    """-> this session's last room line as 'HH:MM verb object', or ''."""
    return _last_of(_room_lines(log), cli) if cli else ""


def git_facts(cwd):
    """-> {branch, uncommitted, unpushed} of a folder; {} when it is not a readable git worktree."""
    if not cwd or not Path(cwd).is_dir():
        return {}
    branch = permanence._run_git(cwd, ("rev-parse", "--abbrev-ref", "HEAD"))
    status = permanence._run_git(cwd, ("status", "--porcelain=v1", "--no-renames"))
    if branch is None or status is None:
        return {}
    ahead = permanence._run_git(cwd, ("rev-list", "--count", "HEAD", "--not", "--remotes")) or "0"
    return {"branch": branch.strip(), "unpushed": int(ahead.strip() or 0),
            "uncommitted": sum(1 for x in status.splitlines() if not x[3:].startswith("state/"))}


def board_prs(cwd=None, slug=None):
    """-> {branch or number: board row} from the shared CI board FILE; never asks GitHub (no new polling)."""
    try:
        from ..method import ciwatch
        b = ciwatch._read(ciwatch._file(slug or ciwatch._slug(cwd))) or {}
    except Exception:  # noqa: BLE001
        return {}
    out = {}
    for n, row in (b.get("prs") or {}).items():
        out[str(n)] = out[row.get("branch") or str(n)] = dict(row, number=str(n))
    return out


def pr_of(row, board):
    """-> (number, state: red|pending|green|merged|closed|open) of the session's newest PR, or ('', '')."""
    branch = row.get("branch") or ""
    hit = board.get(branch) if branch else None
    prs = row.get("prs") or []
    if not hit and prs:
        num = prs[-1]["url"].rsplit("/", 1)[-1]
        hit = board.get(num)
        if not hit:
            return num, (prs[-1].get("state") or "open").lower()
    if not hit:
        return "", ""
    return hit["number"], {"failure": "red", "success": "green"}.get(str(hit.get("state")).lower(),
                                                                   str(hit.get("state") or "open").lower())


def state_of(row, now):
    """working | idle-pr-red | waiting-on-pr | done | stale | idle. Pure."""
    age = now - (row.get("last") or 0)
    if row.get("pr_state") in ("red", "failing"):
        return "idle-pr-red" if age > 600 else "working"
    if age <= 600:
        return "working"
    dirty = row.get("uncommitted") or row.get("unpushed")
    if row.get("pr_state") == "merged" and not dirty:
        return "done"
    if row.get("pr_state") in ("pending", "green", "open"):
        return "waiting-on-pr"
    return "stale" if age > STALE_H * 3600 else "idle"


def headless(ledger=None, alive=None, hours=24, now=None):
    """-> rows for the headless jobs (fieldkit task): running ones, and ended ones of the last `hours`."""
    from . import tasks
    now = now or time.time()
    led = {k: dict(v) for k, v in (tasks.ledger() if ledger is None else ledger).items()}
    tasks.settle(led, **({"alive": alive} if alive else {}))
    out = []
    for t in led.values():
        try:
            at = time.mktime(time.strptime(t.get("reported") or t.get("at"), "%Y-%m-%d %H:%M:%S"))
        except (TypeError, ValueError):
            at = 0
        running = t.get("status") == "started"
        if running or now - at < hours * 3600:
            out.append({"id": t["id"], "provider": "headless", "title": t.get("title") or t["id"],
                        "cwd": t.get("worktree") or "", "last": at, "prs": [], "task": t,
                        "state": "working" if running else str(t.get("status"))})
    return out


def rows_for(target="all", rows=None, jobs=None):
    """-> the sessions and headless jobs `target` names. ValueError when a name matches none or several."""
    if rows is None:
        from . import desktop
        rows = []
        for s in desktop.sessions():
            if not s["archived"]:
                rows.append(dict(s, provider="claude-code", transcript=str(desktop.transcript(s["cli"]) or "")))
        rows += roundup.gather_others()
    rows = list(rows) + (headless() if jobs is None else jobs)
    if target == "all":
        return rows
    t = str(target).lower()

    def ids(r):
        return [x.lower() for x in (r["id"], r.get("cli") or "", r["id"].split(":", 1)[-1],
                                    r["id"].removeprefix("local_")) if x]
    t = t.strip()
    bare = t.removeprefix("local_")
    hit = [r for r in rows if t in ids(r) or bare in ids(r)]
    # a short id typed as `local_<8 hex>` or a full `local_<uuid>` against a row known by either form
    hit = hit or [r for r in rows if len(bare) >= 8 and any(i.startswith(bare) or bare.startswith(i)
                                                            for i in ids(r) if len(i) >= 8)]
    hit = hit or [r for r in rows if t in (r.get("title") or "").lower()]
    if len(hit) != 1:
        raise ValueError(f"{len(hit)} sessions match {target!r}: " +
                         (", ".join(r["id"] for r in hit[:6]) or "none (fk sitrep-of all lists them)"))
    return hit


def sitrep(target="all", rows=None, jobs=None, now=None, board=None, log=None):
    now = now or time.time()
    out, boards, facts = [], {}, {}
    room_lines = None                                    # the room log is read once for every row, not once per row
    for r in rows_for(target, rows, jobs):
        if r.get("cwd") not in facts:                    # four git programs once per folder, not once per session
            facts[r.get("cwd")] = git_facts(r.get("cwd"))
        r = dict(r, **facts[r.get("cwd")])
        if board is None and r.get("cwd") and r.get("branch") and r["cwd"] not in boards:
            boards[r["cwd"]] = board_prs(r["cwd"])
        r["pr"], r["pr_state"] = pr_of(r, board if board is not None else boards.get(r.get("cwd")) or {})
        if r["provider"] != "headless":
            r["state"] = state_of(r, now)
        r["age_min"] = int(max(0, now - (r.get("last") or 0)) // 60)
        if room_lines is None:
            room_lines = _room_lines(log)
        r["room"] = _last_of(room_lines, r["cli"]) if r.get("cli") else ""
        r["said"] = " ".join(last_report(r.get("transcript")).split())[:200] if r.get("transcript") else \
            str((r.get("task") or {}).get("note") or "")[:200]
        out.append({k: r.get(k) for k in ("id", "cli", "provider", "title", "state", "age_min", "branch",
                                          "uncommitted", "unpushed", "pr", "pr_state", "room", "said")})
    return out


OLD_MIN = 24 * 60                                  # a session not working and silent this long is folded, not ended


def fold_old(rows):
    """-> (rows alive or recent, how many are folded). Display only: nothing is ended, archived or woken."""
    live = [r for r in rows if r.get("state") == "working" or r["age_min"] < OLD_MIN]
    return live, len(rows) - len(live)


def sitrep_text(rows, target, everything):
    """-> the lines to print: who works first, then the youngest. Sessions silent over a day fold into one counted line."""
    folded = 0
    if not everything and target == "all":
        rows, folded = fold_old(rows)
    text = [sitrep_line(r) for r in sorted(rows, key=lambda r: (r.get("state") != "working", r["age_min"]))]
    return text + ([f"{folded} more silent over a day, not listed (nothing ended): fk sitrep-of all --all"] if folded else [])


def short_id(i):
    """Short, still enough to name the session in the next command."""
    head, sep, tail = i.partition(":")
    return f"{head}:{tail[:8]}" if sep else i[:14]


def sitrep_line(r):
    bits = [f"{r['state']:<13}", f"{short_id(r['id']):<14}", f"{(r.get('title') or '?')[:34]:<34}",
            f"{r['age_min']}m" if r["age_min"] < 600 else f"{r['age_min'] // 60}h"]
    if r.get("uncommitted"):
        bits.append(f"{r['uncommitted']} uncommitted")
    if r.get("unpushed"):
        bits.append(f"{r['unpushed']} unpushed")
    if r.get("pr"):
        bits.append(f"PR {r['pr']} {r['pr_state']}")
    if r.get("said"):
        bits.append(f'"{r["said"][:70]}"')
    return "  ".join(bits)


# ------------------------------------------------------------------ ENDEX: the proof, then the decision

def proof(row, gh=None, alive=None, parked=None):
    """-> (roots, findings): the permanence check of every worktree the session touched or sits in. What git or gh
    cannot say is an UNKNOWN finding, never silence."""
    tp = row.get("transcript") or ""
    roots, edited = permanence.session_scope(tp) if tp else (set(), set())
    top = permanence._toplevel(row["cwd"]) if row.get("cwd") else None
    if top and permanence._linked(top):
        roots.add(top.resolve())
    found = []

    def unknown(root, why):
        found.append({"kind": "UNKNOWN", "root": str(root), "branch": "", "detail": why, "next": "fieldkit permanence check"})
    if row.get("provider") == "claude-code" and not (tp and Path(tp).is_file()):
        unknown(row.get("cwd"), "no transcript: what the session touched cannot be known")
    if parked is None:
        from ..method import strikes
        parked = strikes.parked_for
    for root in sorted(roots):
        if permanence._run_git(root, ("status", "--porcelain=v1")) is None:
            unknown(root, "git cannot read this worktree")
            continue
        silent = []

        def ask(r, b):
            got = (gh or permanence._gh_prs)(r, b)
            if got is None:
                silent.append(b)
            return got
        found += permanence.scan_worktree(root, edited, not permanence._linked(root), gh=ask, alive=alive, parked=parked)
        if silent:
            unknown(root, f"GitHub did not answer for branch {silent[0]}")
    return sorted(str(r) for r in roots), found


def self_merging(finding, board):
    """True for an open PR that auto-merge will land by itself: waiting costs nothing, waking costs the whole context."""
    row = board.get(finding.get("branch") or "")
    return finding["kind"] == "UNMERGED" and bool(row and row.get("auto") and str(row.get("state")).lower()
                                                  not in ("red", "failing", "failure"))


def decide(row, findings, board, keep):
    """-> ARCHIVE | WAIT | KEEP | WAKE. Pure."""
    bad = [f for f in findings if f["kind"] in LOSS]
    if bad:
        return "WAIT" if all(self_merging(f, board) for f in bad) else "WAKE"
    return "KEEP" if keep else "ARCHIVE"


def keep_reasons(row, recs=None, now=None):
    """Why the app's archive would be refused anyway (Zero, running, side sessions under it)."""
    from . import nested
    recs = nested.load_records() if recs is None else recs
    return nested.verdict(row["id"], None, recs, nested._zero_cli(), now) if row["id"] in recs else []


def write_record(sid, clean, roots, findings, now=None):
    f = record_file(sid)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"session": sid, "at": time.time() if now is None else now, "clean": bool(clean),
                             "roots": roots, "findings": [permanence.line(x) for x in findings if x["kind"] in LOSS]},
                            indent=1), encoding="utf-8")
    return f


def record_verdict(sid, transcript, now=None):
    """The archive gate's question about ANOTHER session: -> None when a fresh clean ENDEX record proves no work is
    lost, else why not."""
    now = time.time() if now is None else now
    try:
        r = json.loads(record_file(sid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "no ENDEX record for it"
    if r.get("session") != sid or r.get("clean") is not True:
        return "its ENDEX record is NOT clean: " + " | ".join((r.get("findings") or ["work would be lost"])[:2])
    if now - float(r.get("at") or 0) > FRESH_MIN * 60:
        return f"its ENDEX record is older than {FRESH_MIN} minutes"
    if last_turn(transcript) > float(r["at"]) + 1:
        return "it had a turn after its ENDEX record"
    return None


ACTIVE_S = 600          # the app refuses to archive a session active in the last 10 minutes

def notes_plan(r, unread=None):
    """-> (station, stale, blocking): the unread notes of session `r` split by the archive gate's rule
    (peers/unread_ledger.blocking: broadcasts and notes older than its last turn are acked for it; a note sent to it
    directly after its last turn is only listed). Never raises: an unreadable ledger blocks, it never passes."""
    try:
        if unread is not None:
            return unread(r)
        from ..peers import unread_ledger as ul
        cli = r.get("cli") or ""
        if not cli:
            return "", [], []
        ul.sync_if_due()
        me = ul.station_of_session(cli)
        seen = last_turn(r["transcript"]) if r.get("transcript") and Path(r["transcript"]).is_file() else None
        block, stale = ul.blocking(ul.open_rows(me, (cli, cli[:8])), seen)
        return me, stale, block
    except Exception as e:  # noqa: BLE001
        return "", [], [{"id": "?", "from": f"unreadable ledger ({type(e).__name__})"}]

def archive_plan(r, now, stale, station, pin=True):
    """The calls that archive an idle session, in order: unpin (the app refuses pinned sessions; unpinning an
    unpinned one does nothing, and the owner's order to archive is the consent), ack stale notes, archive.
    `pin` is true only when the owner named this session: under `all` a pin stays and the app refuses the archive."""
    steps = []
    if pin:
        steps.append(f'set_pinned session_id="{r["id"]}" pinned=false')
    if stale:
        steps.append(f"fieldkit peers unread ack {' '.join(str(x['id']) for x in stale)} --as {station}")
    steps.append(f'archive_session session_id="{r["id"]}"')
    return " -> ".join(steps)

def endex(target, rows=None, jobs=None, now=None, gh=None, alive=None, parked=None, recs=None, board=None,
          stopper=None, unread=None):
    out = []
    now_t = time.time() if now is None else now
    named = str(target).strip().lower() != "all"      # G14.47: a running job is stopped, a pin removed, only when named
    for r in rows_for(target, rows, jobs):
        r = dict(r)
        roots, found = proof(r, gh, alive, parked)
        b = board if board is not None else (board_prs(r["cwd"]) if r.get("cwd") and Path(r["cwd"]).is_dir() else {})
        task = r.get("task")
        keep = [] if task else keep_reasons(r, recs, now)
        what = decide(r, found, b, keep)
        sid = r.get("cli") or r["id"]
        clean = not any(f["kind"] in LOSS for f in found)
        write_record(sid, clean, roots, found, now)
        if sid != r["id"]:                      # the gate may know the session by either id
            write_record(r["id"], clean, roots, found, now)
        row = {"id": r["id"], "title": r.get("title"), "decision": what, "keep": keep,
               "findings": [permanence.line(f) for f in found if f["kind"] in LOSS]}
        if task and what == "ARCHIVE" and task.get("status") == "started" and not named:
            row["decision"] = "KEEP"
            row["do"] = f"leave it: headless job {r['id']} still runs; only naming it stops it: fk endex {r['id']}"
        elif task and what == "ARCHIVE":
            running = task.get("status") == "started"
            res = {}
            if running:
                from . import taskstop
                res = (stopper or taskstop.stop)(task) or {}
            row["decision"] = "STOPPED" if running else "ENDED"
            row["do"] = f"headless job {r['id']}: " + (f"stopped by PID {task.get('pid')}" if running else "already ended")
            if res.get("left"):
                row["decision"] = "NOT FULLY STOPPED"
                row["do"] = (f"headless job {r['id']}: still running: PID {', '.join(map(str, res['left']))}; "
                             f"run fieldkit task stop {r['id']}")
            elif res.get("note"):
                row["do"] += f" ({res['note']})"
        elif what == "ARCHIVE":
            station, stale, block = notes_plan(r, unread)
            wake = float(r.get("last") or 0) + ACTIVE_S + 60
            if now_t - float(r.get("last") or 0) <= ACTIVE_S:
                row["decision"] = "WAIT"
                row["do"] = (f"WAIT {r['id']} until {time.strftime('%H:%M', time.localtime(wake))} "
                             "(the app refuses a session active in the last 10 minutes; nothing retries it by itself: run this check again then, never poll)")
            elif block:
                row["decision"] = "KEEP"
                row["do"] = ("read " + "; ".join(f"{x['id']} from {x['from']}" for x in block[:5]) +
                             ", answer, then fk endex " + r["id"])
            else:
                row["do"] = archive_plan(r, now_t, stale, station, named and r.get("provider") == "claude-code")
        elif what == "WAKE":
            row["do"] = (f"fieldkit task status (a headless job takes no message; its files stay in {r.get('cwd')})"
                         if task else f'SendMessage to="{r["id"]}" message="{WAKE_LINE}"')
        elif what == "WAIT":
            row["do"] = f"nothing: auto-merge will land it; run fk endex {r['id']} after the merge"
        else:
            row["do"] = "leave it: " + keep[0]
        out.append(row)
    return out


# ------------------------------------------------------------------ HOLD / RESUME

HELD = re.compile(r"\b(?:git\s+push|gh\s+(?:pr\s+merge|run\s+rerun|workflow\s+run|api\b[^\n;&|]*/(?:merge|rerun)\b)|"
                  r"(?:fieldkit|fk)(?:\.exe)?\s+(?:push\b|ship\s+(?:push|batch\s+run|merge|rerun|train|gh-release|release)\b|"
                  r"ship\s+ci-wait\b[^\n;&|]*--merge|batch\b))")


def hold_state():
    try:
        return json.loads(hold_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {"why": "the HOLD file is unreadable", "at": ""}     # a flag that exists holds


def hold(why="", now=None, pid=None):
    """Set the flag. It names the SESSION that set it (the parent of this short command, G19.290, owner item 742)."""
    f = hold_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    pid = pid or os.getppid()
    rec = {"why": why or "Zero holds", "at": time.strftime("%Y-%m-%d %H:%M", time.localtime(now)),
           "pid": pid, "started": proc.create_time(pid)}
    f.write_text(json.dumps(rec), encoding="utf-8")
    return f


def setter_gone(h):
    """True only on proof: the hold names a process and that process is gone (or the number now belongs to another)."""
    pid, started = h.get("pid"), h.get("started")
    if not isinstance(pid, int) or started is None:
        return False                                   # an old or unreadable flag keeps holding
    now = proc.create_time(pid)
    return now is None or abs(now - started) > 2


def resume():
    try:
        hold_file().unlink()
        return True
    except FileNotFoundError:
        return False


def hold_text():
    h = hold_state()
    if h is not None and setter_gone(h):
        resume()                                       # proof: the session that set it has ended
        return None
    return None if h is None else (f"HOLD since {h.get('at')}: {h.get('why')}. No push, merge or CI re-run while it is "
                                   "set; carry on with local work. Only Zero or the owner lifts it, with this command: fieldkit brevity resume "
                                   "(short: fk resume); a model never runs it on its own")


def hold_refusal(call):
    """PreToolUse: -> the refusal for a shell command that pushes, merges or re-runs while HOLD is set, else None."""
    cmd = str((call.get("tool_input") or {}).get("command") or "")
    tool = str(call.get("tool_name") or "")
    if tool.endswith(("merge_pull_request", "set_auto_merge")) or HELD.search(re.sub(r"[\"']", "", cmd)):
        return hold_text()
    return None


def hold_gate(root=None):
    """The same flag as a `ship preflight` gate: it also stops agents that have no hook (every provider)."""
    return hold_text()


# ------------------------------------------------------------------ command line

def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit brevity", description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=["sitrep", "endex", "hold", "resume"])
    ap.add_argument("target", nargs="*", help="sitrep/endex: a session or all; hold: why")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--all", action="store_true", help="sitrep: also list sessions silent over a day")
    a = ap.parse_args(sys.argv[1:] if argv is None else argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    if a.action == "hold":
        hold(" ".join(a.target))
        print(hold_text() + "\nNEXT: fk resume")
        return 0
    if a.action == "resume":
        print(("HOLD lifted" if resume() else "no HOLD was set") + "\nNEXT: fk sitrep-of all")
        return 0
    target = " ".join(a.target)
    if not target:
        print(f"say which session: fk {'sitrep-of' if a.action == 'sitrep' else 'endex'} SESSION|all", file=sys.stderr)
        return 2
    try:
        rows = sitrep(target) if a.action == "sitrep" else endex(target)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 2
    if a.action == "sitrep":
        text = sitrep_text(rows, target, a.all or a.json)
        nxt = f"fk endex all   ({len(rows)} read from disk, none woken, 0 model tokens)"
    else:
        text = [f"{r['decision']:<8} {r['id']}  {(r['title'] or '')[:34]}  -> {r['do']}" +
                "".join(f"\n         {x}" for x in r["findings"][:3]) for r in rows]
        nxt = "do the line after -> for each row; nothing else wakes a session"
    held = hold_text()
    if a.json:
        print(json.dumps({"rows": rows, "hold": held, "next": nxt}, indent=1, ensure_ascii=False))
    else:
        print("\n".join(([held] if held else []) + text) or "no sessions")
        print("NEXT: " + nxt)
    return 3 if any(r.get("decision") == "WAKE" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
