# Version: 1.0.0 · updated 26-11-03
"""Session budget: a warning at half the budget, and at 90% the handover prepared and the fresh session named.

Owner, 2026-11-03: "rotate check budget warnings: 50% 'you are at half the budget'; 90% 'you used N tokens, stop
writing: I am preparing the handover and starting a new VISIBLE session automatically'". Built on rotate.py (the same
meters, the same handover note and PLAN.md section, the same session-name numbering), so there is no second rotation
mechanism.

    fraction = the worse of  context per call / the context ROTATE line (rotate.ctx_lines)  and  session dollars / usd_rotate;
               a session that compacts itself (rotate.can_compact) counts its dollars only (P28 C)
    (the budget is the ROTATE line of rotate.py; the defaults are 120k tokens per call and $75)
    HALF  at >= 50%: one line in the session's context: "you are at half the budget"
    STOP  at >= 90%: the tool writes the handover (rotate.handover), writes the successor's brief, and lists the
          finished sessions to archive; the session is told to start the successor visibly with that brief. The
          tool cannot press start_session itself (that is the desktop app's own tool), so the line says so.
    Each line is said once per session. Inside an autopilot job the budget hook decides instead (rotate.hook_line).

Session names: "[L15-WIN] #NN HH:MM <job>" - the machine tag, an increasing counter (state/rotate/counter.json) and the
start time. `fieldkit sessions tag --check` accepts it: it only needs the tag in front (machine.tagged).

Writes state/rotate/ only (budget marks, successor briefs, the counter). Reads transcripts, never edits one.
"""
import json
import os
import time
from pathlib import Path

from . import rotate
from . import session_cost as sc
from ..core import heldfile

HALF, STOP = 0.5, 0.9
HALF_TEXT = "you are at half the budget"
STOP_TEXT = "you used {used}, stop writing: I am preparing the handover and starting a new VISIBLE session automatically"
BRAIN_TEXT = ("you are the brain of extreme fable ({at_most}${usd:.2f} of the owner's ${line:g} ceiling): no handover, no other "
              "model. At the ceiling you pause and the owner is asked. Write your notes down now and keep the turns short")


def spent(row):
    """Session dollars at their upper bound: a model with no price row never counts as 0 dollars."""
    return float(row.get("usd_at_most") or row.get("usd") or 0.0)

def at_most(row):
    """'at most ' when the upper bound is above the priced figure, else ''."""
    return "at most " if spent(row) > float(row.get("usd") or 0.0) + 1e-9 else ""

def used_text(row, cfg=None):
    """What was used, by the meter that tripped: dollars when the money line is the worse one, else tokens."""
    cfg = rotate.cfg_for_source(row.get("source"), cfg)
    dollars = spent(row) / (row.get("ceiling") or cfg["usd_rotate"])
    if row.get("compactable") or row.get("ceiling") or dollars >= row.get("context_last", 0) / rotate.ctx_lines(row.get("window"), cfg)[1]:
        return f"{at_most(row)}${spent(row):.2f} of the ${row.get('ceiling') or cfg['usd_rotate']:g} money line"
    return f"{row.get('context_last', 0):,} tokens"
#: how many finished sessions the STOP line names for archiving (the rest stay in `rotate finished`)
ARCHIVE_MAX = 12


def fraction(row, cfg=None):
    """The share of the budget (the ROTATE line) this session has used: the worse of its two meters, 0.0 .. n."""
    cfg = rotate.cfg_for_source(row.get("source"), cfg)
    dollars = spent(row) / (row.get("ceiling") or cfg["usd_rotate"])   # the brain: the owner's ceiling
    if row.get("compactable") or row.get("ceiling"):   # a session that compacts itself never hands over for context (P28 C)
        return dollars
    _warn, rot = rotate.ctx_lines(row.get("window"), cfg)
    return max(row.get("context_last", 0) / rot, dollars)


def level(frac):
    """-> "STOP", "HALF" or None."""
    if frac >= STOP:
        return "STOP"
    if frac >= HALF:
        return "HALF"
    return None


def job_title(row):
    """The short job name for the title: the first line of the task the session was started with, else its title."""
    task = " ".join(str(row.get("task") or "").split())
    base = task or str(row.get("title") or "").strip() or "session"
    return base[:60].rstrip()


def numbered_title(job, now=None, tag=None, state=None):
    """-> "[TAG] #NN HH:MM job" with NN one more than the last number handed out here (never reused)."""
    from ..peers import machine
    now = time.time() if now is None else now
    f = (state or rotate.state_dir()) / "counter.json"
    try:
        n = int(json.loads(f.read_text(encoding="utf-8")).get("n", 0))
    except (OSError, ValueError, AttributeError):
        n = 0
    n += 1
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"n": n}), encoding="utf-8")
    heldfile.replace_quiet(tmp, f)
    tag = machine.current() if tag is None else tag
    head = f"{tag} " if tag else ""
    return f"{head}#{n:02d} {time.strftime('%H:%M', time.localtime(now))} {job}".strip()


def handed_over(sid):
    """True once the 90% handover was written for this session (its successor is named in the BUDGET line)."""
    return _mark(sid).get("told") == "STOP"


def _mark_file(sid):
    return rotate.state_dir() / "budget" / (sid + ".json")


def _mark(sid):
    try:
        return json.loads(_mark_file(sid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"told": None}


def _set_mark(sid, m):
    f = _mark_file(sid)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(m), encoding="utf-8")


def archive_candidates(row_sid, now=None, cfg=None):
    """Finished sessions (idle, end of turn, no open PR) to archive by id: never the rotated session, never Zero's.
    The app's own archive_session refuses Zero's parent and running sessions (lifecycle/nested.py) on top of this."""
    from ..zero import net
    try:
        zero = net.zero_of(net.load_net()) or ""
    except Exception:  # noqa: BLE001 - an unreadable net keeps every candidate out: fail closed on Zero
        zero = None
    if zero is None:
        return []
    done, _held = rotate.finished(cfg=cfg, now=now)
    out = []
    for r in done:
        sid = r["session"]
        if sid == row_sid or sid[:8] in zero:
            continue
        out.append({"id": sid, "title": (r.get("title") or "")[:60], "idle_minutes": r.get("idle_minutes")})
    return out[:ARCHIVE_MAX]


REPLY_MAX = 1200          # characters of the last reply the automatic note quotes; the transcript holds the rest
COMMITS_MAX = 12


def state_facts(row, transcript):
    """-> what the disk says about the work at a budget STOP: the last reply, the commits made since the session began,
    the files not committed. The automatic note used to say only "the work up to the last reply" (2026-12-22): the
    successor had to read the whole transcript again to learn where the work stood. Each fact that cannot be read is
    said as not read."""
    from .. import proc
    from ..lifecycle import brevity
    out = []
    try:
        reply = " ".join(brevity.last_report(transcript).split())
    except (OSError, ValueError, TypeError):
        reply = ""
    out.append(f'last reply: "{reply[:REPLY_MAX]}{"..." if len(reply) > REPLY_MAX else ""}"' if reply
               else "last reply: not read")
    cwd = row.get("cwd")
    if not cwd or not Path(cwd).is_dir():
        return out + ["git: no working folder on record"]

    def git(*args):
        try:                                           # no clock of its own: the hook's deadline is proc.set_deadline
            r = proc.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, encoding="utf-8",
                         errors="replace")
        except (OSError, ValueError, proc.subprocess.SubprocessError):
            return None
        return [x for x in r.stdout.splitlines() if x.strip()] if r.returncode == 0 else None

    first = row.get("first")
    since = [f"--since=@{int(first)}"] if isinstance(first, (int, float)) else []
    log = git("log", "--no-merges", "--format=%h %s", f"-{COMMITS_MAX}", *since)
    out.append("commits: not read" if log is None else
               "commits since the session began: " + ("; ".join(x[:110] for x in log) or "none"))
    dirty = git("status", "--porcelain", "--untracked-files=no")
    out.append("files not committed: " + ("not read" if dirty is None else
               ", ".join(x[3:] for x in dirty[:COMMITS_MAX]) + (f" and {len(dirty) - COMMITS_MAX} more"
                                                               if len(dirty) > COMMITS_MAX else "") or "none"))
    return out


def prepare_successor(row, transcript, now=None, cfg=None):
    """STOP: write the handover (note, PLAN.md section, brief), write the successor's brief next to it, and list the
    archive candidates. Deterministic: the texts are fixed, the facts come from the transcript. -> the dict."""
    now = time.time() if now is None else now
    job = job_title(row)
    title = numbered_title(job, now)
    done = (f"budget STOP at {round(fraction(row, cfg) * 100)}% (automatic), nothing in the last turn was "
            "re-checked by the handover. " + ". ".join(state_facts(row, transcript)))
    next_ = ("finish the original task in the brief below; before writing more, read the note's Done and Next lines "
             "and the PLAN.md section it wrote")
    r = rotate.handover(transcript, title, next_, done=done,
                        not_verified="everything the session did in its last turn, and every number in this note")
    sid = row["session"]
    brief_file = Path(r["launch_brief"]) if r.get("launch_brief") else rotate.state_dir() / "briefs" / f"{sid}.md"
    if not r.get("launch_brief"):
        brief_file.parent.mkdir(parents=True, exist_ok=True)
        brief_file.write_text(r["brief"], encoding="utf-8")
    archive = archive_candidates(sid, now, cfg)
    mark = {"told": "STOP", "stopped_at": now, "title": title, "note": r["note"], "brief": str(brief_file),
            "archive": [a["id"] for a in archive]}
    _set_mark(sid, mark)
    return {"title": title, "note": r["note"], "brief": str(brief_file), "archive": archive,
            "plan_written": r["plan_written"]}


def lines(row, transcript, cfg=None, now=None, owner=False):
    """-> the budget text for the session's context ("" when nothing is due). Each line is said once per session."""
    cfg = cfg or rotate.config()
    sid = row["session"]
    frac = fraction(row, cfg)
    lv = level(frac)
    m = _mark(sid)
    if lv is None or m.get("told") == "STOP" or (lv == "HALF" and m.get("told") == "HALF"):
        return ""
    pct = round(frac * 100)
    if lv == "HALF":
        _set_mark(sid, {**m, "told": "HALF"})
        return f"BUDGET {pct}%: {HALF_TEXT} ({'; '.join(row.get('why') or []) or 'by the meters'})."
    from . import rotate_stop
    if rotate_stop.permanent_zero(sid):    # owner 2026-11-10: Zero never rotates; no handover is written for it
        _set_mark(sid, {**m, "told": "STOP"})
        return f"BUDGET {pct}%: you are Zero, which never rotates (owner 2026-11-10): keep the turns short."
    if row.get("ceiling"):                 # owner 2026-12-22: the brain is never replaced; no handover is written for it
        _set_mark(sid, {**m, "told": "STOP"})
        return f"BUDGET {pct}%: {BRAIN_TEXT.format(at_most=at_most(row), usd=spent(row), line=row['ceiling'])}."
    res = prepare_successor(row, transcript, now, cfg)
    start = rotate.start_text(row, owner).replace("<the brief file>", res["brief"]).replace("<job>", res["title"])
    desktop = (row.get("entrypoint") or "").startswith("claude-desktop")
    archive = "; ".join(f"archive_session \"{a['id']}\"" for a in res["archive"]) or "none to archive"
    return (f"BUDGET {pct}%: {STOP_TEXT.format(used=used_text(row, cfg))}. "
            f"The handover is written: {res['note']} (plan section {'appended' if res['plan_written'] else 'NOT found'}). "
            f"NOW, before any more work: {start} - the brief is {res['brief']}, the title {res['title']}."
            + (f" Finished sessions to archive by id, after the successor is up: {archive}." if desktop else ""))


def _log_successor(rec):
    f = rotate.state_dir() / "successors.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")


def _send_zero(text, now=None):
    """-> the station the note went to: Zero when Zero is UP; else the nearest other UP session (owner 2026-11-03: a
    note to a dead Zero is lost); else this session assumes Zero (only a MISSING Zero, one winner) and the call raises,
    so the ladder moves on. Never sends to a SILENT/MISSING/absent Zero, never to itself."""
    from ..zero import net
    now = time.time() if now is None else now
    n = net.load_net()
    zero, me = net.zero_of(n), net.station_id()
    if not zero:
        raise RuntimeError("no Zero on the net")
    st = net.load_stations()["stations"]
    if zero != me and net.state_of(st.get(zero) or {}, now) == "UP":
        net.send(me, text, to=zero, flash=True)
        return zero
    near = sorted((r.get("last") or 0, s) for s, r in st.items()
                  if s not in (me, zero) and r.get("kind") == "claude" and net.state_of(r, now) == "UP")
    if near:
        peer = near[-1][1]
        net.send(me, text, to=peer, flash=True)
        return peer
    why = "Zero is this session" if zero == me else f"Zero {zero} is not UP"
    try:
        net.handover(me, assume=True, now=now)
        raise RuntimeError(f"{why} and no other session is UP: this session assumed Zero")
    except net.Refused as e:
        raise RuntimeError(f"{why}: {e}") from e


def _caller_model():
    """-> the model of the session that hands over, or None when it cannot be told."""
    try:
        me = rotate.caller()
        return rotate.check(session=me[1], adapters=rotate.sc.adapters_for(me[0]))[0].get("model") or None
    except Exception:  # noqa: BLE001 - no caller named, no transcript: unknown
        return None


def _headless_sonnet(brief, model=None):
    """The last resort. The successor keeps the model of the session it follows (surfaces.yaml: "The successor keeps
    the owner's model"); Sonnet when that model is unknown or the start on it is refused (never Haiku)."""
    first = model or _caller_model() or "sonnet"
    r = _start_headless(brief, first)
    if r.returncode and first != "sonnet":             # refused on that model: Sonnet, as before
        r = _start_headless(brief, "sonnet")
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-300:] or f"exit {r.returncode}")
    return r.stdout.strip().splitlines()[-1:] or [""]


def _start_headless(brief, model):
    import sys
    from fieldkit import proc as fkproc
    return fkproc.run([sys.executable, "-m", "fieldkit", "task", "start", str(brief), "--model", model, "--pin"],
                      capture_output=True, text=True)


#: WHY A SUCCESSOR IS VISIBLE, NOT HEADLESS (owner, 2026-11-15, written here so no session forgets it):
#: "no headless" does NOT mean "do not start it". It means start it in the FOREGROUND, as a visible desktop session the
#: owner can watch and steer. The rule exists because headless (background) sessions were not controlled or directed:
#: they did not finish their job, filled their context with nothing, spun in place, and passed the job on to yet
#: another session. A visible session is watched, steered and archived by Zero. Never answer "no headless" by starting
#: nothing or by leaving a card for the owner to click: Zero starts the visible session itself.
WHY_VISIBLE = ("VISIBLE, not headless, because headless sessions ran uncontrolled: they did not finish, filled their "
               "context with nothing, spun in place and passed the job to another session. Not headless does not mean "
               "do not start: start it in the foreground yourself, never leave a card for the owner. If the app refuses "
               "start_session (an event turn), reuse the rotated session: it stops its own background tasks (TaskStop) "
               "and clears itself (clear_session \"self\"), then Zero sends it the brief: same visible session, empty "
               "context (2026-11-15, Opencode worker 2). Zero also keeps one idle visible \"Reserve N\" session, "
               "started on an owner turn, to clear and order on an event turn (`fieldkit pool plan` keeps them).")


def _terminal_row():
    """-> the calling session's facts when it is Claude Code in a terminal, else None."""
    me = rotate.caller()
    if not me or me[0] != "claude-code":
        return None
    try:
        row = rotate.check(session=me[1], adapters=rotate.sc.adapters_for("claude-code"))[0]
    except (FileNotFoundError, IndexError):
        return None
    return row if rotate.surface(row)["how"] == "window" else None


def start_successor(brief, title, origin, send=None, headless=None, now=None, window=None):
    """A successor that must be VISIBLE (owner 2026-11-03). The Claude desktop app lets start_session "user_asked" run
    only in a turn the owner's own message started; a turn started by another session's message is refused. So:
      origin "user":    the session itself calls start_session user_asked (nothing to do here but say so).
      origin "session": never a silent headless fallback - (a) an owner-visible line in state/rotate/successors.jsonl,
                        (b) a flash note to Zero (a top-level session the owner drives) asking it to call start_session
                        user_asked with this brief, (c) only if Zero cannot be reached: headless on Sonnet, pinned
                        (never Haiku). -> {step, line}."""
    now = time.time() if now is None else now
    if origin not in ("user", "session"):
        raise ValueError("origin is user or session")
    path = Path(brief)
    if path.is_file():
        lines = path.read_text(encoding="utf-8").splitlines()
        work = next((line.removeprefix("Work ID: ") for line in lines if line.startswith("Work ID: ")), None)
        note = next((line.removeprefix("Handoff note: ") for line in lines if line.startswith("Handoff note: ")), None)
        row = _terminal_row()
        # Never reserve on the "self" path (origin user, no terminal window): it only prints the command, and that
        # command (`antigravity start-session --brief`) reserves the launch itself. Reserving here made the real
        # launch print ALREADY LAUNCHED and open nothing (Antigravity 4bc0670a, 2026-12-17: at 322k and 402k no
        # successor appeared in the sidebar and the session was locked). The window and Zero paths still reserve,
        # so a successor is asked for once.
        if (row or origin == "session") and work and note and not rotate.reserve_launch(work, note):
            return {"step": "already-requested", "line": f"Launch already requested for work {work}."}
        if row:                                         # Claude Code in a terminal has no start_session: open a window
            rec = {"at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "brief": str(brief), "title": title,
                   "origin": origin}
            try:
                from . import rotate_window
                done = (window or rotate_window.start_claude)(row, str(path), title)
            except Exception as e:  # noqa: BLE001 - whatever failed, the old session goes on
                if work and note:
                    rotate.release_launch(work, note)
                _log_successor({**rec, "step": "window-failed", "why": str(e)[:300]})
                return {"step": "window-failed", "line": f"The new terminal session did not start: {e}"}
            _log_successor({**rec, "step": "window", "to": done["successor"]})
            return {"step": "window", "line": f"Work continues in {done['where']} (session {done['successor']})."}
    rec = {"at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "brief": str(brief), "title": title,
           "origin": origin}
    if origin == "user":
        if os.environ.get("ANTIGRAVITY_CONVERSATION_ID") or os.environ.get("ANTIGRAVITY_LS_ADDRESS"):
            line = f'start it here: python -m fieldkit antigravity start-session --brief "{brief}" --title "{title}"'
        else:
            line = (f"start it here: start_session initiation \"user_asked\", context \"fresh\", prompt = {brief}, "
                    f"title {title}")
        _log_successor({**rec, "step": "self"})
        return {"step": "self", "line": line}
    owner = (f"OWNER: the app refused a visible successor ({title}): this turn was started by a session message, "
             "not by you")
    _log_successor({**rec, "step": "refused", "line": owner})
    ask = (f"START VISIBLE SUCCESSOR: call start_session initiation \"user_asked\", context \"fresh\", title "
           f"\"{title}\", prompt = the file {brief}. The session that needs it was refused by the app (its turn came "
           "from a session message). " + WHY_VISIBLE)
    try:
        zero = (send or _send_zero)(ask)
        _log_successor({**rec, "step": "zero", "to": zero})
        return {"step": "zero", "line": f"{owner}. Asked Zero ({zero}) to start it visibly; do not start it headless."}
    except Exception as e:                              # no net, no Zero, send refused: the last resort
        why = str(e)[:200]
    try:
        out = (headless or _headless_sonnet)(brief)
        _log_successor({**rec, "step": "headless-sonnet", "why": why})
        return {"step": "headless-sonnet",
                "line": f"{owner}. Zero unreachable ({why}): started HEADLESS, pinned, on this session's own model "
                        f"(Sonnet when that is unknown or refused): {out}"}
    except Exception as e2:
        _log_successor({**rec, "step": "failed", "why": f"{why}; {e2}"[:300]})
        return {"step": "failed", "line": f"{owner}. Zero unreachable ({why}) and the headless start failed ({e2}): "
                                          "fieldkit inbox add it for the owner"}


def pending_wakes(sid):
    """-> the CI wake lines for this session (fieldkit/method/ci_wake.py), read once."""
    try:
        from ..method import ci_wake
        return ci_wake.take(sid)
    except Exception:  # noqa: BLE001 - a wake that cannot be read is skipped, the session is not
        return []
