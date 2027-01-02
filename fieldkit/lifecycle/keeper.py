# Version: 1.0.0 · updated 26-11-12
"""THE KEEPER (plan P9): work never waits for a model turn that is not running.

    fieldkit keeper tick [--dry-run] [--scheduled] [--json]   one pass: read tasks, open PRs and the queue; act by the rule table
    fieldkit keeper status [--json]                             the timer, what is open, the last actions
    fieldkit keeper install | remove                            the 5-minute timer (it also installs itself on `task start`)

2026-11-12, 05:47 to 11:17: Zero ended its turn with two jobs started and no watcher of its own. A model session acts
only inside a turn, and a turn starts on a user message or when a background command of that session ends; nothing was
left to wake it. A PR went BEHIND, a job died, one blocked, one PR went red, and all of it waited 5.5 hours for the
owner to type "sitrep". Nothing in the harness moved work on by itself: `task watch` needs a session running it (and
its timer was never installed), the goal supervisor covers goals only.

The keeper is a deterministic pass, no model, idempotent, started by a timer (systemd user timer, Task Scheduler,
LaunchAgent: fieldkit/zero/schedule.py) while anything is open. The rules are DATA (keeper.yaml), the code is the port
of each one:

    batch_join      a green PR with the train label (batch.yaml train), or 2+ with auto-merge on and one BEHIND main,
                    no batch in flight -> `fieldkit ship batch run` (detached;
                    method/batchwatch.py decides, `ship push --auto` and the hook line use the same decision); a red PR
                    is told its failing test ids, a run stuck over 30 min is cancelled and re-run once
    stale_checkout  a checkout BEHIND origin/main: fast-forward it to the newest green commit every tick; still stale
                    after stale_after_min -> wake Zero once (G13.12; never reset, killed or taken over)
    job_folders     the folders of finished jobs whose work is on GitHub -> removed a few at a time (worktrees.reap)
    timer_failed    a timer of ours whose last start ended with a fault -> wake Zero once per timer and code
    job_truth       a job said done, its PR not merged after after_min: green -> ci-wait --merge, red -> repair job, no PR -> --again
    combo_guard     green CLEAN PR whose files main changed since its CI -> update-branch (F4), once per head
    behind_update   PR with auto-merge on, CI green, BEHIND main        -> GitHub update-branch, once per head
    clean_merge     PR CLEAN, auto-merge on, CI green, still open after after_min -> `fieldkit ship ci-wait N --merge` (P59)
    ready_done      PR green, not draft, its job ended done in the ledger -> declared ready (`ship ready`, any checkout) (G15.46)
    red_fix         PR red by its OWN fault (strikes), under the strikes ladder -> one fix job per (branch, head), brief
                                                                            generated from the failing test names
    died_restart    task died/blocked with work in its worktree          -> restart once (--again, RESUME note naming
                                                                            the worktree and its HANDOFF); second death: parked
    sent_back       a job the reviewer sent back, with no later job on its row -> ONE second round, the finding in its
                                                                            brief (G17.111); a second send-back: said once
    queue_start     first unstarted brief of the queue file + a free slot -> task start
    silent_child    a worker with an open order from Zero that is silent past silent_after_min (no report, no room
                    activity, no live ci-wait), or whose auto-report (fieldkit/zero/autoreport.py, the Stop hook) says
                    `rotating` -> wake Zero: "STATION silent since HH:MM, last words: ..." / the successor brief path,
                    to start VISIBLE (budget.py WHY_VISIBLE); never a headless model, never a card.
    notice_pairs    G19.558: a merged pull request whose row still waits, a closed job the anchor still lists -> a mistake record each
    approved_stale  an inbox item the owner APPROVED, not done after after_h (1) -> a job in Zero's anchor ledger with a
                    brief, and one net note to Zero; closed there when the item is done
    roadmap         each page of state/roadmaps.yaml older than 15 min is rewritten (fieldkit roadmap tick, G17.34); reads only
    progress        the plan's burndown line (`fieldkit plan progress`), in the room when it changes (hourly at most)
    throughput      main had no merge for after_min while the merge train has work -> once per stall: a room
                    line, an item in the agent ledger, one headless diagnosis job (method/throughput.py)
    wake            only a model can decide (a blocked task without a handoff, a red nobody can attribute, a stalled
                    job): said in the room and in Zero's hook file now; a headless Sonnet job with the situation as its
                    brief once the finding is headless_after_min old. Never waits silently.

Every action is a line in state/keeper/keeper.jsonl and in the room ("keeper did X"). When nothing is open the tick
removes its own timer. Never (but clean_merge, inside the mandate: merge on green CI): merge, push, delete, tag, touch main; a parked branch or a strike limit is never overridden.

The queue file (state/coordination/QUEUE.yaml, `fk queue`) is a list, one brief path per line (or {brief, on, title}); the keeper only reads it and remembers what it started. With the queue empty, slot_fill takes the oldest open plan row (fieldkit/lifecycle/slotfill.py):
    - brief: state/briefs/some-job.md      # a path (relative to the checkout) of a brief that names its plan item
      on: peer-name                        # optional, as `task start --on`
      title: optional title
"""
import contextlib
import json
import os
import re
import subprocess
from fieldkit import proc as fkproc
import sys
import threading
import time
from pathlib import Path

from . import jobcard, tasks, watch
from ..core import ghhidden
from ..core.installed import updated_folder
from fieldkit.core.settings import load_yaml

# yaml is imported where it is used (load, queue), never at module level: every session hook imports this module
# (rotate.hook_line -> hook_tick) and the YAML parser cost ~20 ms there, ~40 ms on a Windows CI runner, which put
# test_the_whole_hook_process_measured_and_loads_no_yaml at 150-157 ms against its 150 ms bar (2026-12-09).

DATA = Path(__file__).with_name("keeper.yaml")
BRANCHES = ("feat/", "fix/", "release-", "night/")          # the owner-wide mandate's branches: the PRs the keeper looks after
LOCK_SAY_S = 1800                    # a live owner older than this is said once to Zero, never removed


def load(path=None):
    d = load_yaml(Path(path or DATA).read_text(encoding="utf-8")) or {}
    d.setdefault("every_min", 5)
    d.setdefault("hours", 24)
    d.setdefault("rules", {})
    return d


def state_dir():
    from ..core import settings
    d = Path(os.environ.get("FIELDKIT_KEEPER_DIR") or (settings.state_root() / "state" / "keeper"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _state_path():
    return state_dir() / "keeper.json"


def load_state():
    try:
        d = json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    for k in ("done", "restarts", "roots", "wake", "woken", "capped_at", "queue", "parked", "own", "owner_wait"):
        d.setdefault(k, {})
    return d


def save_state(d):
    """Atomic: a pass cut off mid-write must never leave half a file, which load_state reads as EMPTY and every row
    it remembered would start again (2026-12-14)."""
    p = _state_path()
    tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, sort_keys=True), encoding="utf-8")     # no indent: 10 times less work
    from ..core import heldfile    # G17.51: another program may be reading it (WinError 5)
    heldfile.replace_quiet(tmp, p)


def _stamp(now):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))


def _free_if_owner_gone(p, now, alive=None):
    """Remove the lock only on proof its owner is gone (its PID is dead), never on age. A live owner keeps it; one
    older than LOCK_SAY_S is said once to Zero (room line), never removed. An unreadable PID is kept (not proof)."""
    if not p.exists():
        return
    if alive is None:
        from ..method.ci_wake import pid_alive as alive
    try:
        pid = int(p.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return
    if not alive(pid):
        p.unlink()
        return
    try:
        old = now - p.stat().st_mtime > LOCK_SAY_S
    except OSError:
        return
    mark = p.with_name("keeper.lock.said")
    if old and not mark.exists():
        with contextlib.suppress(OSError):
            mark.write_text(str(pid), encoding="utf-8")
        tasks._room("keeper", f"keeper.lock held by live PID {pid} for over {LOCK_SAY_S // 60} min: left alone (Zero: look)")
    elif not old and mark.exists():
        with contextlib.suppress(OSError):
            mark.unlink()


def lock_holder():
    """-> "process N, since HH:MM" of the pass that holds the lock now, '' when nobody does."""
    p = state_dir() / "keeper.lock"
    try:
        return f"process {int(p.read_text(encoding='utf-8').strip() or 0)}, since {time.strftime('%H:%M', time.localtime(p.stat().st_mtime))}"
    except (OSError, ValueError):
        return ""


def busy_pass_line(r):
    """What a pass run by hand says when another pass was at work: it looked at nothing, so it claims nothing
    (2026-12-23: it said "open work, nothing to move on" and a reader took that for the keeper's answer)."""
    who = f" ({r['holder']})" if r.get("holder") else ""
    return f"keeper: another pass is running now{who}: this one looked at nothing and changed nothing. Ask again when it ends."


def places_line(led, cap=None, live=None):
    """What `keeper status` says about running jobs: the places that are busy, counted as the starter counts them, and
    apart from that the older jobs the ledger still calls started (2026-12-23: "38 task(s) running" with 4 of 4 at work)."""
    from . import routing
    if cap is None:
        d = routing.load()
        cap = int(d["parallel"][routing.choice(d)["mode"]])
    live = len(routing.running(led)) if live is None else live
    marked = sum(1 for t in led.values() if t.get("status") == "started")
    more = f"; {marked - live} older job(s) are still marked started in the ledger and hold no place" if marked > live else ""
    return f"{live} of {cap} job place(s) busy{more}"


def _process_gone(t, alive, born):
    """Proof only, never age: this computer's job whose recorded process is not running, or whose number another program
    has now. A job with no process id, a job elsewhere, an unreadable answer and a job under check are not proof."""
    from . import jobpid
    if t.get("status") != "started" or t.get("on") != "here" or t.get("checking") or tasks.being_checked(t.get("id")):
        return False
    try:
        pid = int(t.get("pid") or 0)
        return pid > 0 and (not alive(pid) or jobpid.reused(t, born))
    except (OSError, TypeError, ValueError):
        return False


def rule_dead_jobs(p, cfg, st, ctx):
    """G19.236: settle() judged a gone job `died` in memory only, so the ledger file called it started for ever
    (2026-12-27: 43 such jobs). The verdict is written here, once per job. Nothing is stopped or started."""
    records = getattr(p, "job_records", None)            # a port that reads no ledger marks nothing
    if not records:
        return []
    gone = {i: t for i, t in records().items() if _process_gone(t, p.job_alive, p.job_born)}
    if not gone:
        return []
    tasks.settle(gone, alive=lambda pid: False)          # how each one ended: its log, merged PR, checkpoint, login
    dead = [i for i, t in gone.items() if t.get("status") == "died" and not _names_a_pull_request(t)]
    for i in dead:
        tasks._append({"id": i, "status": "died", "answer": gone[i].get("answer", ""), "source": "keeper"})
    if not dead:
        return []
    return [_act("dead_jobs", f"dead:{dead[0]}", f"{len(dead)} job(s) marked died in the ledger, their process is gone: "
                 f"{_names(dead)}. NEXT: fieldkit task status")]


def _names(ids, most=8):
    return ", ".join(ids[:most]) + (f" and {len(ids) - most} more" if len(ids) > most else "")


def _names_a_pull_request(t):
    """A gone job whose log names a pull request is not written `died`: tasks.settle judges it again on every read and
    closes it `done` when that pull request merges. A pass that cannot read GitHub would else write `died` for good."""
    return bool(t.get("pr") or tasks.merged_pr(t.get("log"), merged=lambda url: True))


def _why_left(t):
    """-> why a job that holds no place stays marked started."""
    if t.get("on") not in (None, "", "here"):
        return f"it runs on {t['on']}: that computer reports it"
    if not t.get("pid"):
        return "no process id was recorded"
    if _names_a_pull_request(t):
        return "it names a pull request that is not merged yet (it closes as done when that merges)"
    return "its end is not judged yet (the next keeper pass does that)"


def left_marked_line(led, live):
    """Name each job still marked started that holds no place, by reason. '' when there is none."""
    why = {}
    for i, t in led.items():
        if t.get("status") == "started" and i not in live:
            why.setdefault(_why_left(t), []).append(i)
    return "".join(f"left marked started, {k}: {_names(v)}\n" for k, v in why.items())


def unread_rows_line(rows):
    """Name the plan rows no job can ever get: the reader finds no state word, so the keeper never lists them."""
    ids = [r["row"] for r in rows if not r["state"]]
    if not ids:
        return ""
    return (f"{len(ids)} plan row(s) have a `state:` line the keeper cannot read, so no job gets them: {_names(ids)}. "
            f"NEXT: fieldkit plan row {ids[0]}\n")


def _row_files(repo):
    """-> the row files as origin/main has them, else as this folder has them."""
    from . import slotfill
    if not repo:
        return []
    rows = slotfill.main_file_rows(repo)
    return slotfill.file_rows(Path(repo) / slotfill.ROWS_REL) if rows is None else rows


def _status_notes(led, port):
    from . import routing
    live = {t["id"] for t in routing.running(led)}
    return left_marked_line(led, live) + unread_rows_line(_row_files(getattr(port, "repo", None)))


def note_repair_why(st, ctx):
    """Keep the words of the repair's refusal while it waits; drop them when nobody waits."""
    why = ctx.get("refused_why") or {}
    own = next((why[r] for r in TURN_WITH if r in why), "")
    st["repair_why"] = own or "the admission check gave no reason"
    if not st["repair_waits"]:
        st.pop("repair_why")


def repair_wait_line(st):
    """G19.456 step 3: why a repair was told "no free slot" while places stood free: the refusal's own words."""
    if not st.get("repair_waits"):
        return ""
    return f"a repair waits for a job place; it was refused: {st.get('repair_why') or 'no reason kept'}\n"


def capped_line(st):
    """G19.263: how many wake findings wait over the daily cap, and since when (each opens again 24 h after it was capped)."""
    w, at = st.get("woken") or {}, st.get("capped_at") or {}
    t = sorted(at[k] for k, v in w.items() if v == "capped" and k in at)
    if not t:
        return ""
    return f"{len(t)} job(s) queued over the daily cap, oldest since {time.strftime('%H:%M', time.localtime(t[0]))}\n"


def place_use(led, now, cap, hours=2.0, live=None):
    """Pure: -> (used, offered) place-minutes of the last `hours`. A job counts from its start to its report; a job
    still marked started counts to `now` only when it holds a place (`live`: its ids), so the older jobs the ledger
    still calls started add nothing. 2026-12-23: this number was worked out by hand from the ledger (286 of 480, 60 %)
    and nothing in the program said it; `keeper status` says it now, so the next reader does not count."""
    since, used = now - hours * 3600, 0.0
    for i, t in led.items():
        start = watch._t(t.get("at"))
        if not start:
            continue
        if t.get("status") == "started":
            end = now if (live is None or i in live) else 0
        else:
            end = watch._t(t.get("reported"))
        used += max(0.0, min(end, now) - max(start, since))
    offered = cap * hours * 60
    return min(round(used / 60), round(offered)), round(offered)


def place_use_line(led, now=None, cap=None, hours=2.0):
    """One line for `keeper status`: the share of the offered job places that did work in the last two hours."""
    from . import routing
    now = time.time() if now is None else now
    if cap is None:
        d = routing.load()
        cap = int(d["parallel"][routing.choice(d)["mode"]])
    held = [id(t) for t in routing.running(led)]
    live = {i for i, t in led.items() if id(t) in held}
    used, offered = place_use(led, now, cap, hours, live)
    return f"job places used in the last {hours:g} h: {round(100 * used / offered) if offered else 0} % ({used} of {offered} place-minutes)"


@contextlib.contextmanager
def lock(now=None):
    """One tick at a time (the timer and a hand-run tick must not both start a fix job). Yields True when held."""
    p = state_dir() / "keeper.lock"
    now = time.time() if now is None else now
    held = False
    try:
        _free_if_owner_gone(p, now)
        fd = os.open(str(p), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        held = True
    except (FileExistsError, OSError):
        pass
    try:
        yield held
    finally:
        if held:
            with contextlib.suppress(OSError):
                p.unlink()


# ---- the ports: everything the rules touch, so a test hands in fakes -------------------------------------------------

class HookPorts:
    """All that a session hook may use (hook_tick): the timer and the room. The rest is for the tick's own process."""

    def room(self, obj, detail):
        tasks._room(obj, detail)

    def timer_state(self):
        from ..zero import schedule
        self._listing = schedule.task_listing()   # ONE `schtasks /Query` per tick; timers_follow reuses it (G19.511)
        return schedule.scheduled(job=JOB, listing=self._listing)[0]

    def timer_on(self):
        return install()

    def timers_follow(self):
        from ..zero import schedule
        return schedule.follow_update(listing=getattr(self, "_listing", None))

    def timer_stale(self):
        return timer_stale()


def flip_title(files, rows):
    """G19.554: the title says DONE only for rows whose file reads state: DONE; the others are 'noted'."""
    def is_done(r):
        return any(r in rel and re.search(r"(?m)^state:\s*DONE", text) for rel, text in files.items())
    done = [r for r in rows if is_done(r)]
    noted = [r for r in rows if r not in done]
    parts = ([f"{', '.join(done)} DONE by their merged PRs"] if done else []) + ([f"{', '.join(noted)} noted, still open"] if noted else [])
    return "Plan: " + "; ".join(parts)


def _flip_folder(run, wt, branch, shelf):
    """-> git's answer after the folder of a plan change stands on its new branch: one made ahead, else all files written."""
    if shelf and shelf.take(wt):
        return run("git", "switch", "--quiet", "-c", branch, cwd=wt)
    return run("git", "worktree", "add", "-b", branch, wt, "origin/main")


def _flip_folder_ends(run, wt, base, shelf, root):
    """The folder goes back to the spares, or git forgets it and it is removed; its scratch place always goes."""
    from .. import scratch
    if not (shelf and shelf.back(wt)):
        run("git", "worktree", "remove", "--force", wt)
    with contextlib.suppress(Exception):
        scratch.clean([str(base)], claim=True, r=root)


def flip_pr(run, files, rows, stamp, root=None, shelf=None):
    """G15.19: the plan-file changes {repo-relative path: text} become ONE pull request ("Plan: ROWS DONE by their merged
    PRs") from a scratch worktree of origin/main; the main checkout is never written. -> (ok, plain line).
    G17.113: the folder carries this run's name and is removed when the run ends, pushed or not. From 2026-12-15 to
    2026-12-23 the folder the first run left refused all 44 later runs ("job plan-flip already exists", printed on the
    output nobody read), and no row the keeper judged done was ticked on main. A failed run loses nothing: the next
    pass works the same flips out again. `shelf` (spares.Shelf): the folder is a spare one and goes back there."""
    from .. import planrows
    from .. import scratch

    def said(r):                                         # git and Fieldkit refuse on either output
        return " ".join(((r.stderr or "") + " " + (r.stdout or "")).split())[-200:]
    try:
        base = scratch.new("plan-flip-" + stamp, purpose="plan rows ticked by their merged PRs", r=root)[0]
    except (scratch.Refused, OSError) as e:
        return False, f"no scratch folder: {e}"[:220]
    wt = str(base / "wt")
    try:
        run("git", "fetch", "origin", "main")
        r = _flip_folder(run, wt, "plan/flip-" + stamp, shelf)
        if r.returncode:
            return False, "worktree: " + said(r)
        for rel, text in files.items():
            dest = Path(wt) / rel
            if dest.is_file() or re.search(r"-step\d+\.md$", rel):   # G19.565: a step row is new on main
                dest.write_text(text, encoding="utf-8")
        title = flip_title(files, rows)
        planrows.tidy(wt)             # G19.232: a DONE row lies in docs/plan/done, or the push gate refuses the shipment
        run("git", "add", "-A", cwd=wt)
        if not run("git", "status", "--porcelain", cwd=wt).stdout.strip():
            return True, "origin/main already has these flips"
        c = run("git", "commit", "-m", title, cwd=wt)
        if c.returncode:
            return False, "commit: " + said(c)
        r = run(sys.executable, "-m", "fieldkit", "ship", "push", "--auto", cwd=wt)
        return r.returncode == 0, ("PR opened: " + title) if r.returncode == 0 else "ship push: " + said(r)
    finally:
        _flip_folder_ends(run, wt, base, shelf, root)



def detached(argv, cwd, out=None, env=None):
    """-> pid of `argv` started detached in `cwd` (the updated folder, never the checkout), no window, stdin closed.
    One copy for every detached start of the keeper (G17.57: five hand copies had drifted, one without cwd)."""
    out = subprocess.DEVNULL if out is None else out
    kw = {"stdin": subprocess.DEVNULL, "stdout": out, "stderr": out, "cwd": str(cwd)}
    if env is not None:
        kw["env"] = env
    kw.update({"creationflags": fkproc.BACKGROUND} if os.name == "nt" else {"start_new_session": True})
    return fkproc.Popen(argv, **kw).pid

def _pr_text(r):
    """Every word of a pull request that may name a plan row: title, body, branch, commit messages."""
    commits = [c for c in (r.get("commits") or []) if isinstance(c, dict)]
    return "\n".join([str(r.get(k) or "") for k in ("title", "body", "headRefName")]
                     + [f"{c.get('messageHeadline') or ''}\n{c.get('messageBody') or ''}" for c in commits])


NET_LOCK_WAIT_S = 60            # nobody waits for the keeper: 2026-12-24 it gave up on the net's lock after a hook's 5 s,
                                # and what it had to tell Zero was said to nobody


NOTE_BRANCH = "plan/flip-"          # the keeper's own plan bookkeeping (`_ship_flips`)


def _keeper_note(r):
    return str(r.get("headRefName") or "").startswith(NOTE_BRANCH)


def _row_file_held(r, path):
    """G19.554: does open request `r` hold the row whose file is `path`? A worker's request holds every row file it
    changes. The keeper's own bookkeeping request holds only the rows it CLOSES (their file moves to docs/plan/done/):
    a note "part merged in PR N" on a row that stays open is no work on it.
    2026-12-29: request 4395 noted 17 part-done rows at 12:04 and merged at 12:42. For those 38 minutes all 17 rows
    read "its pull request waits for the merge (pull request 4395)" and four of eight job places stood empty; the
    round after the merge started five jobs on them at once."""
    if path.startswith("docs/plan/done/"):
        return True
    return path.startswith("docs/plan/rows/") and not _keeper_note(r)


class Ports(HookPorts):
    """The real ports. A test passes its own object with the same method names."""

    def __init__(self, repo=None):
        from ..core import settings
        self.repo = str(repo or settings.state_root())
        self._gh = None

    # tasks
    def job_records(self):                               # rule dead_jobs: the ledger as written, not yet judged
        return tasks.ledger()

    def job_alive(self, pid):
        from . import jobpid
        return jobpid._pid_alive(pid)

    def job_born(self, pid, how):
        from ..core import proc as coreproc
        return coreproc.create_time(pid, how)

    def _inbox_sig(self):
        """Name, size and time of each cable note and of the ledger file: the source of ingest(). Reads no note."""
        from ..peers import link
        d, out = link.home() / "inbox", []
        if d.is_dir():
            with os.scandir(d) as it:
                out = sorted((e.name, e.stat().st_size, e.stat().st_mtime_ns) for e in it)
        with contextlib.suppress(OSError):
            st = tasks.ledger_path().stat()
            out.append(("ledger", st.st_size, st.st_mtime_ns))
        return repr(out)

    def ledger(self):
        with contextlib.suppress(Exception):
            sig = self._inbox_sig()
            if sig != getattr(self, "_ingested", None):      # no new cable note and no new ledger line: nothing to take in
                tasks.ingest()
                self._ingested = sig      # taken BEFORE the read: a note that lands during it is a change at the next look
            tasks.collect_jobs(tasks.ledger())
        led = tasks.ledger()
        tasks.settle(led)
        self.checks_start(led)
        return led

    def checks_start(self, led):
        """Start the check of each ended job that waits for one, as far as there are free places, each in its own process:
        the round never waits for a reviewer. This is the one place that starts them; every other reader only looks."""
        from . import routing
        for t in led.values():
            if not t.get("awaits_check") or tasks.being_checked(t["id"]):
                continue
            if not routing.admit(led)[0]:
                return                                 # every place is taken: the next round looks again
            self.check_start(t["id"])
            t["checking"] = True                       # counted as a taken place from here on

    def check_start(self, tid):
        argv = [sys.executable, "-c", "import sys; from fieldkit.lifecycle import tasks; tasks.check_ended(sys.argv[1])", tid]
        log = tasks.state_dir() / "judging" / f"{tid}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "ab") as out:                   # a check that breaks says why there
            return detached(argv, updated_folder(self.repo), out=out)

    def start(self, brief, **kw):
        kw["cwd"] = kw.get("cwd") or self.repo
        return tasks.start(brief, by="the keeper (automatic timer)", **kw)

    def work_left(self, t):
        """-> why a died/blocked task has work to resume ('' when there is nothing): a HANDOFF.md or a dirty worktree."""
        from ..core import settings
        wt = t.get("worktree") or ""
        if not wt or not Path(wt).is_dir():
            return ""
        for h in (settings.state_root() / "state" / "jobs" / t["id"] / "work" / "HANDOFF.md", Path(wt) / "HANDOFF.md"):
            if h.is_file():
                return f"HANDOFF {h}"
        r = fkproc.run(["git", "-C", wt, "status", "--porcelain"], capture_output=True, text=True, timeout=60)
        return "uncommitted work in the worktree" if r.returncode == 0 and r.stdout.strip() else ""

    def checkpoint_status(self, t):
        from ..autopilot import checkpoint
        from ..core import settings
        return checkpoint.load(settings.state_root() / "state" / "jobs" / t["id"] / "work").get("status", "")

    def finding(self, text):
        from ..github import findings
        findings.add_roadblock(text[:120], text, 1.0, "idle")

    def handoff_of(self, t):
        from ..core import settings
        for h in (settings.state_root() / "state" / "jobs" / t["id"] / "work" / "HANDOFF.md",
                  Path(t.get("worktree") or "-") / "HANDOFF.md"):
            if h.is_file():
                return str(h)
        return ""

    train_green = ()               # open PRs with the train label and green CI (set by prs())

    def settings_doctor(self):
        from ..method import shipdoctor
        return shipdoctor.start_if_stale("all-repositories", ["--all"])

    def gaps_daily(self):                                  # G11.45: this computer against a fresh install
        from .. import gaps
        from ..core import settings
        return gaps.daily(settings.state_root() / "state" / "gaps")

    def gaps_due(self):
        from .. import gaps
        from ..core import settings
        return gaps.due(settings.state_root() / "state" / "gaps")

    def gaps_gone(self, ids):                              # asked before a job is paid for a gap (slotfill)
        from .. import gaps
        from ..core import settings
        return gaps.close_repaired(settings.state_root() / "state" / "gaps", ids)

    def held_builds(self):
        from ..thermal import buildguard
        return buildguard.ready()

    def half_written(self):
        from ..core import heldfile, settings
        from . import onewalk
        roots = [settings.state_root() / "state", Path.home() / ".fieldkit"]
        if not onewalk.ready(roots):
            return None                                    # folders are left to read: the next round goes on
        heldfile.settle_parked()                           # G19.317: a parked NAME.new goes in place once its holder is gone
        return heldfile.sweep_half_written(roots)

    # GitHub
    def gh(self):
        if self._gh is None:
            from ..method import train
            self._gh = train.GH(self.repo)
        return self._gh

    PRS_MAX = 1000                 # the long horizon: 1,000 PRs queued; a list this long was cut, and tick() says so

    def prs(self):
        g = self.gh()
        self._runs_now = self._unfinished = self._newest = self._known_of = self._last_runs = None      # a new list of PRs is a new pass: the rest is asked again
        from . import slotfill
        for name in ("open_prs", "row_requests"):        # worked out from an older list
            slotfill.round_forget(name)
        ask = ("pr", "list", "-R", g.slug, "--state", "open", "--limit", str(self.PRS_MAX), "--json",
               "number,title,headRefName,headRefOid,isDraft,mergeStateStatus,mergeable,autoMergeRequest,labels,statusCheckRollup")
        try:                                             # G19.132: one list, `row_requests_listed` reads its files
            rows = g._json(*ask[:-1], ask[-1] + ",files")
            slotfill.round_keep(("open_prs",), {"rows": rows or []})
        except Exception:  # noqa: BLE001 - too much for one answer (1,000 requests with their files): the list as before
            rows = g._json(*ask)
        self._whole_rollups(g, rows or [])
        self._rollups = {r.get("headRefOid"): r.get("statusCheckRollup") for r in rows or []}
        self.train_green = self._train_green(g, rows or [])
        return rows

    CUT = 100                      # `gh pr list` gives at most this many checks per request: a list this long was cut

    WHOLE_KEEP = 50                # newest heads whose settled whole answer is kept on disk

    @staticmethod
    def _settled(checks):
        """True when no check of the list is still running: only such an answer cannot change for the same head."""
        done = {"SUCCESS", "FAILURE", "ERROR", "NEUTRAL", "SKIPPED", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STALE"}
        return bool(checks) and all(c.get("status") == "COMPLETED" or c.get("state") in done for c in checks)

    def _read_whole(self, g, r):
        from . import slotfill
        key = ("whole_rollup", g.slug, r["number"], str(r.get("headRefOid") or ""))   # G19.511: once a round per head
        if slotfill.round_kept(key) is not None:
            return slotfill.round_kept(key)
        try:
            whole = g._json("pr", "view", str(r["number"]), "-R", g.slug, "--json", "statusCheckRollup") or {}
            return slotfill.round_keep(key, whole.get("statusCheckRollup") or []) or []
        except Exception:  # noqa: BLE001 - not known: no verdict from a cut list, never green
            return []

    def _whole_rollups(self, g, rows):
        """G19.479: a list answer of CUT checks is a cut answer; read that one pull request whole (`gh pr view`).
        G19.508: a settled whole answer is kept by head (13 `gh pr view` a round came from here), the newest WHOLE_KEEP.
        2026-12-30: the file of 4.5 MB was read at every look, with no pull request open. It is read only for a cut answer,
        and holds only heads that are still open."""
        cut = Ports._cut_ones(rows)
        if not cut:
            return
        kept, before = Ports._still_open(Ports._kept_whole(), rows)
        for r in cut:
            oid = str(r.get("headRefOid") or "")
            r["statusCheckRollup"] = kept.pop(oid, None) or Ports._read_whole(None, g, r)
            if oid and Ports._settled(r["statusCheckRollup"]):
                kept[oid] = r["statusCheckRollup"]          # newest last
        if list(kept) != before:
            with contextlib.suppress(OSError):
                (state_dir() / "rollups-whole.json").write_text(
                    json.dumps(dict(list(kept.items())[-Ports.WHOLE_KEEP:])), encoding="utf-8", newline="\n")

    @staticmethod
    def _cut_ones(rows):
        return [r for r in rows if len(r.get("statusCheckRollup") or ()) >= Ports.CUT]

    @staticmethod
    def _still_open(kept, rows):
        """-> (the kept answers whose head is still in the open list, the heads that stand on disk)."""
        still = {str(r.get("headRefOid") or "") for r in rows}
        return {oid: checks for oid, checks in kept.items() if oid in still}, list(kept)

    @staticmethod
    def _kept_whole():
        try:
            return json.loads((state_dir() / "rollups-whole.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def pr_now(self, n):
        """-> how the pull request stands at this moment (state, head, mergeable), {} when GitHub does not say."""
        g = self.gh()
        with contextlib.suppress(Exception):
            return g._json("pr", "view", str(n), "-R", g.slug, "--json", "state,headRefOid,mergeable") or {}
        return {}

    def pr_body(self, n):
        g = self.gh()
        return (g._json("pr", "view", str(n), "-R", g.slug, "--json", "body") or {}).get("body") or ""

    def _train_green(self, g, rows):
        """-> numbers of open, non-draft PRs that carry the train label and whose list answer shows green CI."""
        from ..method import batch, train
        label = batch.train_label()
        out = []
        for r in rows:
            if r.get("isDraft") or not any(x.get("name") == label for x in r.get("labels") or []):
                continue
            runs = train.rollup_runs(r.get("statusCheckRollup"))
            if runs and train.ci_verdict(runs, r.get("headRefOid") or "", slug=g.slug)[0] == "green":
                out.append(r["number"])
        return out

    def ci_state(self, sha):
        from ..method import train
        g = self.gh()
        lists = getattr(self, "_rollups", None) or {}
        known = train.rollup_verdict(lists.get(sha), sha, g.slug)
        if known:                                  # the list answer settles red and pending
            return known
        runs = train.rollup_runs(lists.get(sha))   # green only when no run of this commit is under way again
        again = self._runs_of(sha, len(lists)) if runs else None
        if again is None:
            return g.ci_state(sha)                 # not in the list, or few requests: two questions about this one
        return train.ci_verdict(runs, sha, workflows=again, slug=g.slug)

    LAST_RUNS = 200                # runs of every kind that one question brings: about eleven hours on 2026-12-30
    _RUN_ID = re.compile(r"/actions/runs/(\d+)")
    _last_runs = None

    def _newest_runs(self):
        """-> the newest LAST_RUNS runs, finished or not, by one question a round; a list that failed is empty."""
        g = self.gh()
        with self._asking:
            if self._last_runs is None:
                self._last_runs = []
                with contextlib.suppress(Exception):     # not read: nothing is proven by it, the older questions are asked
                    self._last_runs = g._json("run", "list", "-R", g.slug, "--limit", str(self.LAST_RUNS), "--json",
                                              "databaseId,name,status,createdAt,headSha") or []
            return self._last_runs

    def _listed_runs(self, sha):
        """-> the runs of head `sha` among the newest ones. None when that list does not hold EVERY run named by the
        checks of this head: an older run started again would be missing from it, so it proves nothing."""
        checks = (getattr(self, "_rollups", None) or {}).get(sha) or ()
        ids = {i for c in checks for i in self._RUN_ID.findall(str(c.get("detailsUrl") or ""))}
        if not ids:
            return None
        mine = [r for r in self._newest_runs() if r.get("headSha") == sha]
        return mine if ids <= {str(r.get("databaseId")) for r in mine} else None

    def _runs_of(self, sha, requests):
        """-> the runs of `sha` that say whether one is under way again; None: ask about this head alone."""
        mine = self._listed_runs(sha)
        if mine is not None or requests <= self.FEW:
            return mine
        again = self.unfinished_runs()
        return None if again is None else [r for r in again if r.get("headSha") == sha]

    def update_branch(self, n, head):
        return self.gh().update_branch(n, head)

    def main_head(self):
        """-> the commit GitHub's main is on, asked once per round and again after a rule changed something; "" unreadable."""
        from . import slotfill
        g = self.gh()
        key = ("remote_main", "head", g.slug)
        return slotfill.round_kept(key) or slotfill.round_keep(key, g.base_head())

    def combo_clash(self, n, head, depth):               # rule combo_guard (F4): -> what main changed that the PR also touches
        """[] = proven clear for this main and this head; None = GitHub did not say, so nothing is proven."""
        from . import combo
        g = self.gh()
        main = self.main_head()
        base = g.merge_base("main", head) if main else ""
        if not base:
            return None
        if base == main:
            return []
        mine, theirs = g.files(n), g.changed_between(base, main)
        return combo.clash(mine, theirs, depth) if mine and theirs else None

    def master_copy(self):                               # rule master_copy
        from .. import masterplan
        return masterplan.refresh_copy()

    def installed_sync(self):                            # rule installed_sync
        from ..core import installed
        tree = installed.locate_cached()                 # asked by a Python of its own at most once a day
        if not tree or not (Path(tree) / ".git").exists():
            return None
        if installed.level_with_remote(tree):            # G19.132: GitHub's main is what the tree holds: no fetch
            return {"tree": str(tree), "verdict": "OK", "quick": True}
        row = installed.inspect(tree, fetch=True)
        return installed.sync(tree, fetch=False) if row["verdict"] == "BEHIND" else row

    def folders_clean(self):                             # rule job_folders
        """Remove the folders of finished jobs, of every project, in a process of its own: git looks into each, and the
        round never waits. Its own beat (the rule's every_min) and its own lock: the ten-minute stamp of a status read
        is not asked, or a person who reads the job list makes this pass leave with nothing done. Below-normal priority,
        git children too: deleting 32 folders of 5,000 files must not make a 5400 rpm laptop unusable. The pass is a
        loop of its own (worktrees.reap_pass): it records what it and its git children cost and rests that long."""
        argv = [sys.executable, "-c", "import sys; from fieldkit.lifecycle import worktrees; "
                                      "worktrees.reap_pass(sys.argv[1])", str(self.repo)]
        return detached(argv, updated_folder(self.repo))

    _timer_texts = None

    def timers_failing(self):                            # rule timer_failed
        from ..zero import schedule
        texts, self._timer_texts = self._timer_texts, None     # G19.132: the listing timers_move just read, used once
        return schedule.failing(texts=texts)

    def timers_move(self):                               # rule timer_failed: first onto the updated copy
        from ..core.installed import updated_folder
        from ..zero import schedule
        self._timer_texts = schedule.timer_texts()
        return schedule.move_timers(self.repo, updated_folder(), scratch=Path(self.repo) / "state" / "coordination",
                                    texts=self._timer_texts)

    def rules_follow(self):
        """New code is in the main checkout: the rules, hooks and skills of every agent follow in a process of their own.
        Only a hand-typed `fieldkit sync --apply` did it, so on 2026-12-24 five agents still had old rules."""
        return detached([sys.executable, "-c", "from fieldkit.core import sync; sync.rules_row(); sync.portable_row()"],
                        updated_folder(self.repo))

    def checkout_rows(self, apply=True):                 # rule stale_checkout (G13.12)
        from ..core import installed, sync
        rows = []
        for r in sync.repos():
            try:
                if installed.level_with_remote(r):       # G19.132: nothing arrived: no fetch, no git questions
                    rows.append({"repo": str(r), "ok": True, "verdict": "IN-SYNC", "quick": True})
                    continue
                row = sync.never_upstream(r) or sync.state(r, fetch=installed.needs_fetch(r))    # no fetch can give this branch an upstream
                rows.append(sync.apply(row) if apply and row.get("verdict") == "BEHIND" else row)
            except Exception as exc:  # noqa: BLE001 - one unreadable checkout never stops the others
                rows.append({"repo": str(r), "ok": False, "verdict": "ERROR", "why": str(exc)[:160]})
        if any(x.get("verdict") == "TAKEN" and Path(x["repo"]) == Path(self.repo) for x in rows):
            self.rules_follow()
        return rows

    def main_state(self):                                # rule main_red
        from ..method import mainred
        return mainred.read(self.gh())

    # the batch (rule batch_join)
    RUNS_MAX = 1000                # runs in progress at one moment: the runners bound it far below this
    _runs_now = None

    def runs_in_progress(self):
        """-> every run GitHub lists as in progress: ONE question for all the PRs of a pass (G18.70: it was one question
        per waiting PR, 0.8 s each on a quiet line, so 1,000 queued PRs made every pass 13 minutes longer). Kept while
        this object lives, which is one pass (`_tick` makes its own Ports); `prs()` forgets it."""
        if self._runs_now is None:
            self._runs_now = self._runs("in_progress")
        return self._runs_now

    def _runs(self, status):
        g = self.gh()
        return g._json("run", "list", "-R", g.slug, "--status", status, "--limit", str(self.RUNS_MAX),
                       "--json", "databaseId,name,status,createdAt,headSha") or []

    FEW = 3                        # up to here two questions about each request are cheaper than the five lists
    _unfinished = None

    def unfinished_runs(self):
        """-> every run that has not ended, or None when that is not known for sure (a list failed or was cut). Five
        questions for all requests together (2026-12-24: 48 programs of one round, two for each green request).
        In progress is asked last: a run that starts between two questions is in the later list."""
        with self._asking:
            if self._unfinished is None:
                lists = []
                with contextlib.suppress(Exception):     # a list that fails: each request is asked about alone
                    for status in ("requested", "waiting", "pending", "queued", "in_progress"):
                        lists.append(self._runs(status))
                    self._runs_now = lists[-1]
                whole = len(lists) == 5 and max(map(len, lists)) < self.RUNS_MAX
                self._unfinished = sum(lists, []) if whole else False
            return None if self._unfinished is False else self._unfinished

    @staticmethod
    def _run_start(r):
        """-> the epoch a run was created at, or None when GitHub's row has no readable time (then nothing is skipped)."""
        import datetime as _dt
        try:
            return _dt.datetime.fromisoformat(str(r.get("createdAt")).replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None

    def stuck_runs(self, pr, after_min=None, now=None):
        """-> ids of runs of this PR's CURRENT head in progress (never just queued) for over after_min (keeper.yaml).
        Also sets self.stuck_recheck[(number, head)] = the epoch before which asking again cannot find a stuck run
        (an in-progress run turns stuck only at its start + after_min), or None when the head has no run in progress
        (queued, not started or ended: no wait can be kept, a run may open before the next pass, and looking again
        asks GitHub nothing more). Reads the pass's one list (`runs_in_progress`), never GitHub per PR."""
        from ..method import batchwatch
        now = time.time() if now is None else now
        after = batchwatch.STUCK_AFTER_MIN if after_min is None else after_min
        listed = self._listed_runs(pr["headRefOid"])
        mine = [r for r in (self.runs_in_progress() if listed is None else listed)
                if r.get("headSha") == pr["headRefOid"] and r.get("status") == "in_progress"]
        ids = batchwatch.stuck(mine, now=now, after_min=after)
        wait = None
        for r in mine:
            if r["databaseId"] not in ids:
                with contextlib.suppress(ValueError):
                    t = time.mktime(time.strptime(str(r.get("createdAt"))[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
                    wait = min(wait, t + after * 60) if wait is not None else t + after * 60
        self.stuck_recheck = getattr(self, "stuck_recheck", {})
        self.stuck_recheck[(pr["number"], pr["headRefOid"])] = wait
        return ids

    def ghost_jobs(self, run_id, limit_min=360):
        """-> [(job name, minutes)] of jobs GitHub still lists as in_progress past its own per-job limit (360 min).
        PROOF, not age: GitHub ends every job at that limit, so a job still 'running' past it is a ghost
        (2026-12-15: PR 1711's test (windows-latest) 'ran' 416 min and held the release gate all evening)."""
        import datetime as _dt
        g = self.gh()
        d = g._json("api", f"repos/{g.slug}/actions/runs/{run_id}/jobs") or {}
        out, now = [], time.time()
        for j in d.get("jobs") or []:
            if j.get("status") != "in_progress" or not j.get("started_at"):
                continue
            age = now - _dt.datetime.fromisoformat(j["started_at"].replace("Z", "+00:00")).timestamp()
            if age > limit_min * 60:
                out.append((j.get("name") or "?", int(age // 60)))
        return out

    def ghost_runs(self, pr, limit_min=360):
        """-> [(run id, ghost jobs)] for this PR's CURRENT head, whatever the run's own status: a run GitHub calls
        completed can still list a job as in_progress (2026-12-15, PR 1711), so the run status is never trusted.
        A run younger than the limit is not asked for its jobs: no job runs longer than its run exists (G18.70)."""
        g = self.gh()
        runs = g._json("run", "list", "-R", g.slug, "--branch", pr["headRefName"], "--limit", "10", "--json",
                       "databaseId,headSha,createdAt") or []
        out, now = [], time.time()
        for r in runs:
            if r.get("headSha") == pr["headRefOid"] and r.get("databaseId"):
                born = self._run_start(r)
                if born is not None and now - born < limit_min * 60:
                    continue
                jobs = self.ghost_jobs(r["databaseId"], limit_min)
                if jobs:
                    out.append((r["databaseId"], jobs))
        return out

    def rerun_run(self, run_id):
        g = self.gh()
        rc, _, err = g._gh("run", "rerun", str(run_id), "-R", g.slug)
        return rc == 0, (err or "").strip()[:120]

    def comment(self, n, body):
        return self.gh().comment(n, body)

    def open_revert(self, sha, pr, line):                # rule main_red (G12.5): a revert PR of the one merge that broke main
        from ..method import batch
        r = batch.revert_merge(self.repo, batch.BatchGH(self.repo), sha, pr, line)
        return r.get('ok'), r.get('next', '')

    def rerun_failed(self, sha):
        return self.gh().rerun_failed(sha)

    def batch_alive(self, pid):
        from ..method import ci_wake
        return ci_wake.pid_alive(pid)

    def batch_born(self, pid):
        from ..core import proc as coreproc
        return coreproc.create_time(pid)

    def batch_start(self):
        from ..method import batchwatch
        return batchwatch.start(self.repo)

    def batch_prepare(self):
        from ..method import batchwatch
        return batchwatch.start(self.repo, marker=False)

    def train_running(self):                             # rule train_run: the train's own lock (a live pid), never an age
        from ..method import train
        return train.running(self.repo)

    def train_start(self):                               # rule train_run: `fieldkit ship train` detached, no model
        argv = [sys.executable, "-m", "fieldkit", "ship", "train"]
        try:
            pid = detached(argv, updated_folder(self.repo), env={**os.environ, "FIELDKIT_BUDGET": "off"})
            with contextlib.suppress(Exception):
                from ..core import procs
                procs.record(pid, "ship-train", "fieldkit ship train started by the keeper (rule train_run)")
            return {"ok": True, "pid": pid}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}

    def mark_ready(self, n, pr=None):                    # rule ready_done; pr: the round's list row, no `gh pr view`
        from ..method import train
        if pr and pr.get("headRefOid") and pr.get("headRefName") and not pr.get("isDraft"):
            return train.ready_known(n, self.gh(), pr)
        return train.ready(self.repo, n, self.gh(), remote=True)

    def merge_start(self, n):                            # rules clean_merge, job_truth: the rule has waited, so --direct
        argv = [sys.executable, "-m", "fieldkit", "ship", "ci-wait", str(n), "--merge", "--direct"]
        try:
            return {"ok": True, "pid": detached(argv, updated_folder(self.repo))}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}

    # the throughput alarm (rule throughput)
    def _slug(self):
        from ..core import sync
        return sync._slug(self.repo)

    def throughput(self, now, after_min):
        from ..method import batch, throughput
        slug = self._slug()
        with contextlib.suppress(Exception):                 # gh down: the train's own journal still says
            throughput.note_merge(slug, self._main_date(slug))
        return throughput.stall(slug, now, after_min, batch.read_journal(self.repo, last=2000), self.train_green)

    def _main_date(self, slug):
        """-> the time of GitHub's newest commit on main. That commit is the one this folder has (asked once a round):
        its time cannot change, so it is kept until main moves."""
        from ..core import installed
        from . import mainkept

        def ask():
            return self.gh()._json("api", f"repos/{slug}/commits/main")["commit"]["committer"]["date"]
        return mainkept.ask(self.repo, "date", ask) if installed.nothing_new_on_main(self.repo) else ask()

    def stall_brief(self, found, plan, title):
        from ..method import throughput
        from ..method import batch
        return throughput.brief(self._slug(), found, plan, title, batch.read_journal(self.repo))

    def stall_inbox(self, title, why):
        from ..autopilot import inbox
        return inbox.add(title, why, "fk train", kind="failed")

    def failed_log(self, sha):
        return self.gh().failed_log(sha)

    def start_pending(self):
        from . import costguard
        return costguard.start_pending()

    # strikes
    def _strikes(self):
        """G17.53: the strikes file is read once per round (and again when its size or time changed: count_red wrote it);
        red_fix, clean_merge and the rest ask it once per open PR."""
        from ..method import strikes
        from . import slotfill
        p = strikes.path()
        try:
            st = p.stat()
            stamp = (st.st_mtime_ns, st.st_size)
        except OSError:
            stamp = None
        return slotfill._once(("strikes", str(p), stamp), strikes.load)

    def parked(self, branch):
        return self._strikes()["parked"].get(branch)

    def own_red_heads(self, branch):
        return [r["head"] for r in self._strikes()["strikes"].get(branch, {}).get("rounds", [])]

    def count_red(self, branch):
        from ..method import ship, strikes
        env = ship.ship_env()                            # G19.234: the same login as every other gh call of the keeper
        return strikes.check(branch, fetch=lambda b: strikes.runs_from_gh(b, env),
                             logger=lambda r: strikes.run_log(r, env=env), inbox=lambda *a, **k: None)

    def inbox_settled(self, n):
        """True when owner item n exists and is no longer open (done or closed); an unknown item is still waiting."""
        from ..autopilot import inbox
        return any(str(it.get("n", it.get("id"))) == str(n) for it in inbox.items(None) if it.get("state") != "open")

    def inbox_answered(self, n):
        """True when owner item n is approved or no longer open; an unknown item is still waiting."""
        from ..autopilot import inbox
        return any(str(it.get("n", it.get("id"))) == str(n) and (it.get("state") != "open" or it.get("approved"))
                   for it in inbox.items(None))

    # approved inbox items (rule approved_stale)
    def plan_row_texts(self):
        from . import approvedgap
        from ..core.rulesroot import rules_root
        return approvedgap.row_texts(rules_root(Path(__file__).resolve().parents[2]))

    def approved_inbox(self):
        from ..autopilot import inbox
        return [it for it in inbox.items("open") if it.get("approved")]

    def zero_job(self, n, brief, line):
        """Record the job in Zero's anchor ledger and send Zero the note. -> (sent, why not)."""
        from ..zero import anchor, net
        with anchor.Lock():                              # waits 10 s at most, takes a dead holder's lock over
            data = anchor.load()
            data["job"][f"inbox-{n}"] = {"brief": brief, "state": "ordered (approved, not done)"}
            anchor.save(data)
        seat = net.zero_of(net.load_net())
        if not seat:
            return False, "no Zero on the net"
        try:
            net.send(f"keeper@{net.machine()}", f"{line}. Your job now: brief {brief}", to=seat)
        except Exception as e:  # noqa: BLE001 - the next pass tries again
            return False, f"{type(e).__name__}: {e}"
        return True, ""

    def zero_job_done(self, n):
        from ..zero import anchor
        with anchor.Lock():
            data = anchor.load()
            job = data["job"].get(f"inbox-{n}")
            if job:
                job["state"] = "done"
                anchor.save(data)

    # slot fill (fieldkit/lifecycle/slotfill.py)
    def plan_files(self):
        """-> (master plan 1 from the Zero anchor, an old MASTER-PLAN-STATUS-*.md or ; only its counts use it)."""
        from ..zero import anchor
        master = ""
        with contextlib.suppress(Exception):
            master = (anchor.load().get("plan") or [""])[0]
        found = sorted((Path(self.repo) / "state" / "coordination").glob("MASTER-PLAN-STATUS-*.md"))
        return master, str(found[-1]) if found else ""

    def ship_flips(self, files, rows):
        """Hand the plan changes to a process of their own (flipship): the loop does not wait for the push."""
        from . import flipship
        return flipship.start(self.repo, files, rows, lambda argv: detached(argv, updated_folder(self.repo)))

    def permanence(self, now=None):
        """What the scan of the work folders found, read by a process of its own (permscan); None = no new answer yet."""
        from . import permscan
        return permscan.findings(self.repo, lambda argv: detached(argv, updated_folder(self.repo)))

    def join_conflict(self, pr):
        """Main joined into the branch of `pr` and sent, by a program (G19.480). -> (ok, plain words)."""
        from . import conflictjoin
        return conflictjoin.join(self.repo, pr)

    def ship_flips_now(self, files, rows):
        """The rows no open Plan PR names yet go to flip_pr: one pull request from a scratch worktree. -> (ok, plain line)."""

        repo = str(self.repo)

        # G19.132: the shipment's folder lives a few minutes: its checkout hook does not compile all 1,271 files of it
        env = dict(os.environ, FIELDKIT_COMPILE_LATER="1")

        def run(*a, cwd=repo):
            return fkproc.run(list(a), cwd=cwd, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              timeout=600, moving=True, env=env)
        g = self.gh()
        open_prs = g._json("pr", "list", "-R", g.slug, "--state", "open", "--search", "Plan: in:title", "--json", "title,headRefName") or []
        blob = " ".join(str(x.get("title")) for x in open_prs if isinstance(x, dict))
        rows = [r for r in rows if not re.search(rf"(?<![\w.]){re.escape(r)}(?![\w.])", blob)]
        if not rows:
            return True, "an open Plan PR already names these rows"
        from . import spares
        return flip_pr(run, files, rows, time.strftime("%Y%m%d-%H%M%S"), shelf=spares.Shelf(repo))

    def plan_rows(self):
        """Open rows straight from the one master plan (anchor, plan 1) and docs/plan/rows; no status file."""
        from . import slotfill
        master = self.plan_files()[0]
        text = ""
        with contextlib.suppress(OSError):
            text = Path(master).read_text(encoding="utf-8") if master else ""
        self.fetch_main()
        on_main = slotfill.git_main_text(self.repo, master) if master else None   # W8: GitHub is the truth, not this checkout
        if on_main is not None:
            text = on_main
        # the row files are read from origin/main WHEREVER the plan table lives: the table of this project is a file
        # outside the repository, so `on_main` was None and the rows came from the checkout, which is behind main for
        # up to an hour (2026-12-22: rows merged DONE were given to new jobs). The checkout only when main is unreadable.
        files = Path(self.repo) / slotfill.ROWS_REL
        file_rows = slotfill.main_file_rows(self.repo)
        if file_rows is None:
            file_rows = slotfill.file_rows(files) if files.is_dir() else []
        # G15.2: each gap the daily look wrote (state/gaps/rows, untracked) is an open row too; a tracked file wins
        from ..core import settings
        found = settings.state_root() / "state" / "gaps" / "rows"
        extra = slotfill.file_rows(found) if found.is_dir() else []
        return slotfill.merge_rows(slotfill.still_open_plan(self.repo, slotfill.master_rows(text)), extra + file_rows)

    _fetched_at = 0.0

    def fetch_main(self):
        """W8: one `git fetch origin main` per keeper tick (at most one a minute), and none while GitHub's main is the one
        fetched last; a failure leaves the last known origin/main."""
        if time.time() - self._fetched_at < 60:
            return
        self._fetched_at = time.time()
        from ..core import installed
        with contextlib.suppress(Exception):
            if installed.nothing_new_on_main(self.repo):
                return
            fkproc.run(["git", "-C", str(self.repo), "fetch", "origin", "main"], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL, timeout=300)

    def main_at(self):
        """-> the commit origin/main is on, "" when git does not say. Read from git's files; git is asked when they do not say."""
        from ..core import installed
        from . import worktrees
        self.fetch_main()
        known = installed.commit_of(self.repo, "refs/remotes/origin/main")
        if known:
            return known
        rc, out = worktrees._git(self.repo, "rev-parse", "origin/main")
        return out.strip() if rc == 0 else ""

    def on_main(self, commit="", paths=()):
        """Is a proof a job names on origin/main of this project (slotfill.on_main)? Asked after the round's one fetch."""
        from . import slotfill
        self.fetch_main()
        return slotfill.on_main(self.repo, commit, paths)

    def row_left_partly(self, row, sha):
        """Does origin/main still call the row PARTLY, as new as its merged pull request (rowproof.left_partly)?"""
        from . import rowproof
        self.fetch_main()
        return rowproof.left_partly(self.repo, row, sha)

    def row_hits(self, row):
        """W8: -> short ids of merged commits on origin/main naming the row id as a whole word (no model)."""
        from . import slotfill
        return slotfill.git_row_hits(self.repo, row)

    def plan_problem(self):
        from . import slotfill
        return slotfill.plan_problem(self.plan_files()[0], self.plan_rows())

    def plan_row_text(self, row):
        master = self.plan_files()[0]
        if not master or not Path(master).is_file():
            return ""
        from . import slotfill
        i, ln = slotfill.plan_line(Path(master).read_text(encoding="utf-8"), row)
        return ln

    def write_brief(self, name, text):
        d = Path(self.repo) / "state" / "briefs"
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(text, encoding="utf-8")
        return d / name

    _asking = threading.Lock()                           # several rules ask from threads: the list is read once
    _newest = None

    def newest_prs(self):
        """-> the kept copy of the pull requests, whatever their state (prmirror.Copy): one question for a whole pass.
        When the list cannot be read it is empty and not whole, and each one is asked alone."""
        g = self.gh()
        with self._asking:
            if self._newest is None:
                self._newest = self._prs_changed(g)
            return self._newest

    @staticmethod
    def _prs_changed(g):
        """-> the kept copy after ONE question for what changed (lifecycle/prmirror.py)."""
        from . import prmirror
        try:
            return prmirror.refresh(g._json, g.slug)
        except Exception:  # noqa: BLE001 - gh down or the copy unreadable: each is asked alone, as before
            return prmirror.Copy(g.slug)

    def pr_states(self):
        """-> {number: OPEN, MERGED or CLOSED} of `newest_prs`."""
        return self.newest_prs().states()

    def truth_lookup(self, t):                           # rule job_truth
        from . import jobtruth
        return jobtruth.lookup(t, self.newest_prs())      # one text for every job of the round, not a table of 4,700 rows

    def row_requests(self):
        """-> {plan row: number of the open pull request that changes its file}; one question (1.1 s for 39 of them),
        asked NOW: a start rests on it."""
        g = self.gh()
        return self._rows_held(g._json("pr", "list", "-R", g.slug, "--state", "open", "--limit", str(self.PRS_MAX),
                                       "--json", "number,title,headRefName,files") or [])

    def row_requests_listed(self):
        """The same from the open list this round already read (G19.132); asked when the round keeps none: the read
        failed, or a rule changed something since."""
        from . import slotfill
        kept = slotfill.round_kept(("open_prs",))
        return self._rows_held(kept["rows"]) if kept else self.row_requests()

    _ROW_ID = re.compile(r"(?<![\w.])G\d+\.\d+(?![\w]|\.\w)")

    def _rows_held(self, rows):
        """A parked request holds no row: nobody works on it. It holds the row files it changes and (G19.474) the row
        ids its title or commits name."""
        held = {Path(f["path"]).stem: r["number"] for r in rows if not self.parked(r.get("headRefName") or "")
                for f in r.get("files") or [] if _row_file_held(r, f["path"])}
        for rid, n in self._rows_named([r for r in rows if not _keeper_note(r)]).items():
            held.setdefault(rid, n)
        return held

    def _rows_named(self, rows):
        """2026-12-27: a request built G19.470 without its file; a second paid job built it again.
        The list of open requests never asks for commits: with them GitHub refused the whole question (1,000,000
        nodes, limit 500,000) and no plan row started for 15 minutes on 2026-12-28. A caller that has them may pass them."""
        named = {}
        for r in rows:
            if self.parked(r.get("headRefName") or ""):
                continue
            said = [r.get("title") or ""] + [c.get("messageHeadline") or "" for c in r.get("commits") or []]
            for rid in self._ROW_ID.findall(" ".join(said)):
                named.setdefault(rid, r["number"])
        return named

    def pr_merged(self, n):
        """One question per pull request and pass, whoever asks. 2026-12-23: 25 rows of one job asked 25 times about the
        same pull request, 149 questions for 31 of them, 158 s of the pass."""
        from . import slotfill
        return slotfill._once(("pr", str(n)), lambda: self._ask_pr(n))

    PR_FINAL_KEEP = 300            # newest MERGED/CLOSED answers kept on disk (G19.508: they never change)

    def _ask_pr(self, n):
        path = state_dir() / "pr-final.json"
        try:
            kept = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kept = {}
        if str(n) in kept:
            return kept[str(n)]
        r = self._finished_read(n)
        state = r.get("state") or ""
        out = {"merged": state == "MERGED", "state": state, "sha": (r.get("mergeCommit") or {}).get("oid") or "", "text": _pr_text(r)}
        if state in ("MERGED", "CLOSED"):
            kept[str(n)] = out
            with contextlib.suppress(OSError):
                path.write_text(json.dumps(dict(list(kept.items())[-self.PR_FINAL_KEEP:])), encoding="utf-8", newline="\n")
        return out

    def _finished_read(self, n):
        """G19.518 step 7: the round's ONE list of finished pull requests first, one `gh pr view` only for a number it lacks."""
        from . import slotfill
        listed = slotfill._once(("pr_closed_list",), self._closed_list) or {}
        got = listed.get(int(n)) if str(n).isdigit() else None
        g = self.gh()
        return got or g._json("pr", "view", str(n), "-R", g.slug, "--json", "state,mergeCommit,title,body,headRefName,commits") or {}

    CLOSED_LIST = 40               # newest finished pull requests read in one call; older ones are asked alone
    GH_NODES_A_REQUEST = 10101     # what GitHub counts for one pull request with its commits and their authors
    GH_NODES_MAX = 500000          # GitHub refuses a question that could return more

    def _closed_list(self):
        """G19.552, 2026-12-29: with 150 in one call GitHub answered "requests up to 1,000,000 possible nodes" and the
        whole rule plan_flip failed 15 times from 08:40 to 11:46. No merged row was handed back as work: 20 rows stood
        as "waits for the merge" behind pull requests merged up to seven hours before, with 6 of 8 places empty. A
        refused list is no list: each number is then asked alone, as before the list existed."""
        g = self.gh()
        try:
            rows = g._json("pr", "list", "-R", g.slug, "--state", "closed", "--limit", str(self.CLOSED_LIST),
                           "--json", "number,state,mergeCommit,title,body,headRefName,commits")
        except Exception:  # noqa: BLE001 - GitHub refused or is down: the round goes on, one question a number
            return {}
        return {r["number"]: r for r in rows if isinstance(r, dict) and isinstance(r.get("number"), int)} if isinstance(rows, list) else {}

    def run_log(self, run):
        """G19.555: the kept logs of GitHub run `run` for a job that named it; the keeper has the sign-in, a job has none."""
        from . import runlogs
        return runlogs.fetch(run, self.gh().slug)

    def run_state(self, n):
        g = self.gh()
        return (g._json("run", "view", str(n), "-R", g.slug, "--json", "conclusion") or {}).get("conclusion") or ""

    def wake_zero(self, text):
        from . import prwake
        pw = prwake.Ports()
        zero = pw.zero()
        if not zero:
            raise RuntimeError("no Zero on the net")
        from ..zero import net
        net.LOCK_WAIT_S = NET_LOCK_WAIT_S
        note = pw.send(zero, text)
        cause = "slots-idle" if text.startswith("SLOTS IDLE") else "slots-empty" if text.startswith("SLOTS EMPTY") else ""
        if cause and note:                                # G19.245: a read mark on this note is no action (alarmladder)
            try:
                from ..github import alarmladder
                alarmladder.told(cause, text[:200], str(note), time.time())
            except Exception:  # noqa: BLE001 - the note went out; the diary may fail
                pass

    # the queue
    def queue(self, rel):
        p = Path(rel)
        p = p if p.is_absolute() else Path(self.repo) / rel
        import yaml
        try:
            return load_yaml(p.read_text(encoding="utf-8")) or []
        except (OSError, yaml.YAMLError):
            return []

    def admit(self, led, on=None):
        from . import routing
        return routing.admit(led, on)

    def free_slots(self, led):
        """-> how many jobs may still start now (cap minus running), read from routing.admit's own words."""
        import re as _re
        ok, why = self.admit(led, None)
        m = _re.search(r"(\d+) of (\d+) running", why or "")
        return max(0, int(m.group(2)) - int(m.group(1))) if m else (1 if ok else 0)

    # the room, the owner's hook file, the timer
    # the agent net (rule silent_child)
    def stations(self):
        from ..zero import net
        st = net.load_stations()["stations"]
        z = net.zero_of(net.load_net())
        return {k: v for k, v in st.items() if k != z}

    def has_wait(self, station):
        """True when a ci-wait marker of this station's session has a live process (it is waiting, not silent)."""
        import json as _j
        from ..method import ci_wake
        sid = station.split(":", 1)[-1].split("@", 1)[0]
        for f in ci_wake.waits_dir().glob("pr-*.json"):
            try:
                m = _j.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if str(m.get("session") or "").startswith(sid) and ci_wake.pid_alive(m.get("pid")):
                return True
        return False

    def progress(self):
        from .. import masterplan, plan_progress
        line = plan_progress.refresh(self.repo)
        from . import jobtruth                            # G15.4: done jobs that reached main, never the raw "done" count
        line = "\n".join(x for x in (line, jobtruth.last_line()) if x)
        try:                       # P77: a second list in the project is said once per tick, never acted on
            rc, lines = masterplan.check(self.repo)
            return line if rc == 0 else f"{line}\n{lines[0]}"
        except Exception:  # noqa: BLE001 - the gate never stops the keeper
            return line

    def watch_findings(self, led):
        return watch.findings(led, notes=(), stalled_min=60)   # a worker thinking for 20 minutes is not stalled

    def watch_act(self, found, led, unsaid=()):
        return watch.act(found, led=led, unsaid=unsaid)

    def timer_off(self):
        return remove()


JOB = {"task": "Fieldkit keeper", "unit": "fieldkit-keeper", "label": "com.fieldkit.keeper", "loop": "keeper tick",
       "args": ["-m", "fieldkit", "keeper", "tick", "--scheduled"], "every": 5,
       "limit": 0,    # never stopped on time: a pass that starts jobs takes minutes (IgnoreNew + keeper.lock stop overlap)
       "what": "fieldkit keeper tick: moves open work on (update-branch, fix job, restart, queue, wake Zero) with no model"}


def _plan(remove_=False):
    from ..core import settings
    from ..zero import schedule
    if remove_:
        return schedule.remove_plan(job=dict(JOB, every=load()["every_min"]))
    from ..capture.switch import python_exe
    return schedule.plan(python=python_exe(), root=settings.state_root(), job=dict(JOB, every=load()["every_min"]))


def install(apply_fn=None):
    """-> "installed" | "not-this-platform" | "skipped (...)" | "ERROR ...". A schedule problem never stops a task from starting."""
    if os.environ.get("FIELDKIT_KEEPER_NO_SCHEDULE"):
        return "skipped (FIELDKIT_KEEPER_NO_SCHEDULE)"
    try:
        from ..zero import schedule
        steps = _plan()
        if not steps:
            return "not-this-platform"
        return "installed" if (apply_fn or (lambda s: schedule.apply(s, say=lambda *_: None)))(steps) == 0 else "ERROR install failed"
    except Exception as exc:  # noqa: BLE001
        return f"ERROR {type(exc).__name__}: {str(exc)[:100]}"


def timer_stale(plan_fn=None):
    """True when the installed timer's files differ from what this version writes (or are missing): an update reaches
    every machine that already has the keeper, not only a first install. A machine with no timer files says False."""
    try:
        steps = (plan_fn or _plan)()
    except Exception:  # noqa: BLE001
        return False
    from ..zero import schedule
    return schedule.differs(steps)


def remove(apply_fn=None):
    if os.environ.get("FIELDKIT_KEEPER_NO_SCHEDULE"):
        return "skipped (FIELDKIT_KEEPER_NO_SCHEDULE)"
    try:
        from ..zero import schedule
        steps = _plan(remove_=True)
        if not steps:
            return "not-this-platform"
        (apply_fn or (lambda s: schedule.apply(s, say=lambda *_: None)))(steps)
        return "removed"
    except Exception as exc:  # noqa: BLE001
        return f"ERROR {type(exc).__name__}: {str(exc)[:100]}"


def ensure_timer(port=None):
    """Called by `task start` after a real launch: the keeper timer is there while a task runs. -> the install answer."""
    try:
        if (port or Ports()).timer_state():
            return "already"
    except Exception:  # noqa: BLE001
        pass
    return install()


# ---- the rules -------------------------------------------------------------------------------------------------------

def _act(rule, key, what, ok=True):
    return {"rule": rule, "key": key, "what": what, "ok": ok}


def _stuck_look(p, cfg, st, ctx, pr):
    """-> ids of this head's stuck runs. While a run is in progress GitHub is not asked before that run's start + the
    limit: it cannot be stuck earlier. A queued run may start any time, and a head whose runs all ended may get a re-run
    or a later workflow on the same commit: both are asked at every tick, no answer is kept for them.
    The wait is kept in st['stuck_look'] per head, so a new commit is a new look (B021-06)."""
    key = f"stuck:{pr['number']}:{pr['headRefOid']}"
    look = st.setdefault("stuck_look", {})
    seen = look.get(key)
    if isinstance(seen, dict) and ctx["now"] < float(seen.get("recheck") or 0):   # an old saved 'settled' is ignored
        return []
    from ..method import batchwatch
    ids = p.stuck_runs(pr, after_min=float(cfg.get("stuck_after_min", batchwatch.STUCK_AFTER_MIN)))
    rc = getattr(p, "stuck_recheck", {})
    if (pr["number"], pr["headRefOid"]) in rc:
        wait = rc[(pr["number"], pr["headRefOid"])]
        if wait is None:
            look.pop(key, None)
        else:
            look[key] = {"recheck": wait}
    return ids


def _batch_try(p, sig):
    """What one start of the train tries: these heads on this commit of main. 2026-12-24: main moved under a green
    batch, and the same four waited 30 min more for a try that could succeed at once."""
    return f"{sig} on {p.main_at() if hasattr(p, 'main_at') else ''}"


def _batch_pause(cfg, d):
    """Minutes before the same try is made again. A pull request alone was told to wait `company_min` for others: after
    that it goes. 2026-12-24: 3214 was told 10 minutes and nobody asked again for 30."""
    from ..method import batch
    pause = float(cfg.get("again_after_min", 30))
    return min(pause, float(batch.policy().get("company_min", 0))) if len(d["waiting"]) == 1 else pause


def _red_fix_takes(p, pr):
    """True when rule_red_fix will start a repair job for this red PR (same filter as that rule)."""
    branch = pr["headRefName"]
    return not pr.get("isDraft") and branch.startswith(BRANCHES) and not p.parked(branch)


def _wake_red(p, ctx, pr, failed):
    """A red PR no repair job can take (draft, parked, other branch) is said to Zero; rule_red_fix ends the others (wakes.yaml)."""
    if _red_fix_takes(p, pr):
        return
    n, head = pr["number"], pr["headRefOid"]
    ctx["wake"].append({"key": f"batchred:{n}:{head}", "state": "RED",
                        "line": f"PR {n} ({pr['headRefName']}) is red at {head[:8]}: {', '.join(sorted(failed))[:140] or 'see its log'}",
                        "next": f"send it back to its session or `fieldkit strikes check {pr['headRefName']}`"})


def rule_batch_join(p, cfg, st, ctx):
    """2+ green PRs wait with auto-merge on and one is BEHIND main: ONE `fieldkit ship batch run` (collect, build, one PR,
    auto-merge, wait) instead of one update-branch and one CI per PR (docs/METHODS.md 45, 46). Never while a batch is in
    flight; parked branches never; a red PR is told its failing test ids once per head (batch collect leaves it out); a
    run stuck over stuck_after_min is cancelled and re-run once per head."""
    from ..method import batchwatch
    out, prs, now = [], ctx["prs"], ctx["now"]
    batching = cfg.get("run", True)
    alive = getattr(p, "batch_alive", None)
    d = batchwatch.decide(prs, parked=p.parked, now=now, alive=alive, green=lambda sha: ctx["ci"](sha)[0] == "green",
                          red=lambda sha: ctx["ci"](sha)[0] == "red")
    with contextlib.suppress(Exception):
        batchwatch.observe(prs if batching else [], parked=p.parked, now=now)   # [] forgets: no hook line
    ctx["batch_hold"] = set(d["behind"]) if batching and len(d["waiting"]) >= 2 else set()
    waiting = batchwatch.waiting_of(prs, p.parked)
    held, said = _waits_for_main(p, st, ctx)
    out += said
    for pr in waiting:                                   # a red PR goes back to its own session, never into a batch
        n, head = pr["number"], pr["headRefOid"]
        key = f"batchred:{n}:{head}"
        if key in st["done"] or n in held or ctx["ci"](head)[0] != "red" or not hasattr(p, "comment"):
            continue
        from ..method import strikes
        st["done"][key] = ctx["stamp"]
        log = p.failed_log(head)
        if strikes.infra(log) and hasattr(p, "rerun_failed"):   # a runner/infrastructure red (flaky): re-run its failed jobs once
            ok, ids, msg = p.rerun_failed(head)
            out.append(_act("batch_join", key, f"PR {n} red at {head[:8]} by infrastructure ({strikes.infra(log)[:60]}): failed jobs re-run once" +
                            ("" if ok else f" (FAILED {msg[:80]})"), ok))
            continue
        note = batchwatch.red_note if batching else batchwatch.red_note_auto
        ok, _ = p.comment(n, note(n, head, strikes.failed_tests(log)))
        out.append(_act("batch_join", key, f"PR {n} is red at {head[:8]}: {'not batched' if batching else 'GitHub will not merge it'}, "
                        "its failing tests were posted on the PR", ok))
        _wake_red(p, ctx, pr, strikes.failed_tests(log))
    ghost, looked = st.setdefault("ghost_runs", {}), st.setdefault("ghost_looked", {})
    for h in [h for h in looked if h not in {x["headRefOid"] for x in waiting}]:
        looked.pop(h)                                    # a head no longer waiting is forgotten: the state stays small
    for pr in waiting if hasattr(p, "ghost_runs") else []:  # a job past GitHub's own limit: proof, re-run it
        head = pr["headRefOid"]
        if ctx["ci"](head)[0] in ("green", "red") or ctx["now"] - float(looked.get(head, 0)) < 1800:
            continue                                     # finished heads cost nothing; a pending head is read twice an hour
        looked[head] = ctx["now"]
        for rid, jobs in p.ghost_runs(pr, float(cfg.get("job_limit_min", 360))):
            if str(rid) in ghost:
                continue
            ghost[str(rid)] = {"at": ctx["now"], "pr": pr["number"], "job": jobs[0][0], "min": jobs[0][1]}
    for rid, g in list(ghost.items()):                   # never cancelled (keeper rule): a re-run, which GitHub
        if g.get("rerun") or g.get("said") or not hasattr(p, "rerun_run"):   # allows once the run has ended
            continue
        ok, err = p.rerun_run(rid)
        if ok:
            g["rerun"] = ctx["now"]
            out.append(_act("batch_join", f"ghost:{rid}", f"PR {g['pr']}: run {rid} re-run: {g.get('job')} listed as running "
                            f"{g.get('min')} min, past GitHub's own job limit (proof, not age)", True))
        else:
            g["said"] = ctx["now"]                       # the run itself still says running: Zero is told once, nothing cancelled
            ctx["wake"].append({"key": f"ghost:{rid}", "state": "GHOST",
                                "line": f"PR {g['pr']}: run {rid} job {g.get('job')} listed as running {g.get('min')} min, past "
                                        f"GitHub's 360 min limit; re-run refused ({err[:80]})",
                                "next": f"fk gh pr {g['pr']}"})
    live = {f"stuck:{x['number']}:{x['headRefOid']}" for x in waiting}
    st["stuck_look"] = {k: v for k, v in (st.get("stuck_look") or {}).items() if k in live}   # a head that is gone is forgotten
    for pr in waiting if hasattr(p, "stuck_runs") else []:   # a long run is SAID once per head, never cancelled
        key = f"stuck:{pr['number']}:{pr['headRefOid']}"
        if key in st["done"]:
            continue
        ids = _stuck_look(p, cfg, st, ctx, pr)
        if ids:
            st["done"][key] = ctx["stamp"]
            out.append(_act("batch_join", key, f"PR {pr['number']}: run(s) {', '.join(map(str, ids))} in progress over "
                            f"{int(cfg.get('stuck_after_min', batchwatch.STUCK_AFTER_MIN))} min: left running (a queue of "
                            "hundreds of PRs is slow, not stuck; each job's own time limit ends a real hang)", True))
    if not batching:
        _green_unmerged(cfg, st, ctx, waiting)
        return out
    if d["action"] != "run":
        return out
    return out + _batch_go(p, cfg, st, d, waiting, now)


def _prepare_go(p, st, d, waiting):
    """G19.476: a tested batch is on CI and green pull requests wait: start the second `batch run` once per tested head and
    green set. It finds the queue held and only joins the next batch (batch.prepare_alone); the marker stays the holder's."""
    nums = set(d["waiting"])
    green = sorted(f"{x['number']}@{x['headRefOid'][:8]}" for x in waiting if x["number"] in nums)
    sig = f"{d.get('a_head', '')[:8]}|" + ",".join(green)
    if st.get("prepare_last") == sig or not hasattr(p, "batch_prepare"):
        return []
    st["prepare_last"] = sig
    r = p.batch_prepare()
    return [_act("batch_join", "prepare:" + sig, f"{d['why']}: second `fieldkit ship batch run` " +
                 (f"started (pid {r.get('pid')})" if r.get("ok") else f"NOT started ({r.get('error')})"), bool(r.get("ok")))]


def _batch_go(p, cfg, st, d, waiting, now):
    """Start the one batch run for the green pull requests `d` says to run, once per set (and main) within the pause.
    A decision that names a tested batch (`a_head`) starts the preparation of the next one instead."""
    if d.get("a_head"):
        return _prepare_go(p, st, d, waiting)
    sig = ",".join(f"{x['number']}@{x['headRefOid'][:8]}" for x in sorted(waiting, key=lambda x: x["number"]) if x["number"] in d["waiting"])
    tried = _batch_try(p, sig)
    last = st.setdefault("batch_last", {})
    if last.get("sig") == tried and now - float(last.get("at") or 0) < _batch_pause(cfg, d) * 60:
        return []                                        # this very green set was tried a moment ago: wait (a PR turning green makes a new set)
    st["batch_last"] = {"sig": tried, "at": now}
    r = p.batch_start()
    return [_act("batch_join", "batch:" + sig, f"{d['why']}: `fieldkit ship batch run` " +
                 (f"started (pid {r.get('pid')})" if r.get("ok") else f"NOT started ({r.get('error')})"), bool(r.get("ok")))]


TRAIN_LOOK = "keeper train look"      # its own loop in loops.jsonl: its cost rests only itself


def train_look(p=None, cfg=None, now=None):
    """What a resting keeper still does: green pull requests and no batch under way -> start the batch run. Nothing else
    of a round. 2026-12-26: a round of 309 CPU-seconds rested 43 minutes and nothing else started the merge train: no
    merge for 51 minutes with 10 pull requests queued. -> the actions taken."""
    rc = (cfg or load())["rules"].get("batch_join", {})
    now = time.time() if now is None else now
    if not (rc.get("enabled") and rc.get("run", True)):
        return []
    p = p or Ports()
    with lock(now) as held:
        if not held:
            return []
        st = load_state()
        d, waiting = _green_waiting(p, now)
        out = _batch_go(p, rc, st, d, waiting, now) if d["action"] == "run" else []
        if out:
            save_state(st)
            journal(p, out, now)
        return out


def _green_waiting(p, now):
    """-> (what batchwatch decides for the open pull requests, those that wait). Each head's CI is read once."""
    from ..method import batchwatch
    prs, cache = p.prs(), {}

    def ci(sha):
        if sha not in cache:
            cache[sha] = p.ci_state(sha)[0]
        return cache[sha]
    d = batchwatch.decide(prs, parked=p.parked, now=now, alive=getattr(p, "batch_alive", None), born=getattr(p, "batch_born", None),
                          green=lambda sha: ci(sha) == "green", red=lambda sha: ci(sha) == "red")
    return d, batchwatch.waiting_of(prs, p.parked)


MAIN_LOOK = "keeper main look"        # its own loop in loops.jsonl: its cost rests only itself


def main_look(p=None, cfg=None, now=None):
    """What a resting keeper still does for main: a red main whose failed part was not run again yet -> the one re-run
    (mainred.rerun_look), nothing else of a round. -> the actions taken."""
    from ..method import mainred
    rc = (cfg or load())["rules"].get("main_red", {})
    now = time.time() if now is None else now
    p = p or Ports()
    if not rc.get("enabled"):
        return []
    with lock(now) as held:
        if not held:
            return []
        st = load_state()
        out = mainred.rerun_look(p, rc, st, {"now": now})
        if out:
            save_state(st)                 # the re-run is remembered: one per red run, never one per look
            journal(p, out, now)
        return out


RED_LOOK = "keeper red look"          # its own loop in loops.jsonl: its cost rests only itself


def _ci_once(p):
    """-> ci(sha) -> (state, why): each head's checks are read once per look; a failed read is "none", never red."""
    cache = {}

    def ci(sha):
        if sha not in cache:
            try:
                cache[sha] = p.ci_state(sha)
            except Exception as e:  # noqa: BLE001 - not read is not red
                cache[sha] = ("none", str(e)[:80])
        return cache[sha]
    return ci


def _red_rule(p, rc, cfg, now):
    """The rule red_fix for the red pull requests of now, under the keeper's lock. -> the actions taken."""
    st, led = load_state(), p.ledger()
    prs, ci = p.prs(), _ci_once(p)
    if not any(ci(pr["headRefOid"])[0] == "red" for pr in prs):
        return []
    ctx = {"led": led, "prs": prs, "ci": ci, "now": now, "stamp": _stamp(now), "hours": cfg["hours"], "wake": [],
           "retry": [], "actions": [], "watch": [], "dry": False, "own": st.setdefault("own", {}),
           "model_jobs_per_day": cfg.get("model_jobs_per_day", MODEL_JOBS_PER_DAY)}
    out = rule_red_fix(p, rc, st, ctx) or []
    for k in ctx["retry"]:
        st["done"].pop(k, None)
    save_state(st)                               # a judged head is remembered: judged once, never once per look
    if out:
        journal(p, out, now)
    return out


def red_look(p=None, cfg=None, now=None):
    """What a resting keeper still does for a red pull request: the rule red_fix (whose red it is, then its repair job;
    a conflicting one is joined with main), when a job place is free. 2026-12-28 02:45: 14 finished changes stood red
    for up to 16 hours; a round came once in 45 minutes and no shorter look read them. -> the actions taken."""
    cfg = cfg or load()
    rc = cfg["rules"].get("red_fix", {})
    now = time.time() if now is None else now
    p = p or Ports()
    if not rc.get("enabled") or not getattr(p, "free_slots", None):
        return []
    with lock(now) as held:
        if not held:
            return []
        if not p.free_slots(p.ledger()) > 0:         # no place for a repair job: GitHub is not even asked
            return []
        return _red_rule(p, rc, cfg, now)


FLIP_LOOK = "keeper flip look"        # its own loop in loops.jsonl: its cost rests only itself


def flip_look(p=None, cfg=None, now=None):
    """What a resting keeper still does for the plan: a row whose job ended with a merged pull request is ticked off,
    or noted as a part, so the row is work again (rule plan_flip, nothing else of a round). 2026-12-28 01:08: twelve
    rows stood as "waits for the merge" behind pull requests merged up to three hours before, six of eight job places
    were free, and the keeper rested 32 minutes more. -> the actions taken."""
    cfg = cfg or load()
    rc = cfg["rules"].get("plan_flip", {})
    now = time.time() if now is None else now
    p = p or Ports()
    if not rc.get("enabled"):
        return []
    with lock(now) as held:
        if not held:
            return []
        st = load_state()
        from . import slotfill as _sf
        with _sf.one_round():                # 2026-12-30: 15 of the 19 programs of a look asked git the same thing again
            out = rule_plan_flip(p, rc, st, {"led": p.ledger(), "now": now}) or []
        if out:
            save_state(st)                 # a ticked row is remembered: the free-place look after it starts its next step
            journal(p, out, now)
        return out


SLOT_LOOK = "keeper slot look"        # its own loop in loops.jsonl: its cost rests only itself


def _retries(st, now):
    """`fk queue retry` asks through a file (no lost update): taken in at a round and at a resting keeper's look for free
    places. 2026-12-28 04:14: Zero freed twelve rows with six of eight places free; the answer was "applied at the
    keeper's next tick", and a round came once in 45 minutes."""
    from . import slotfill as _sf
    if _sf.apply_retry_requests(st, now):
        save_state(st)
        _sf.clear_retry_requests()


def slot_look(p=None, cfg=None, now=None):
    """What a resting keeper still does for the job places: a free place -> the starters of a pass (refill), nothing
    else of a round. 2026-12-27 15:17: a round of 236 CPU-seconds rested 33 minutes; seven of eight places stood free
    with 128 plan rows open, and the pass asked for at a job's end (G18.115) rested too. -> the actions taken."""
    cfg = cfg or load()
    now = time.time() if now is None else now
    p = p or Ports()
    if not getattr(p, "free_slots", None):
        return []
    with lock(now) as held:
        if not held:
            return []
        st = load_state()
        _retries(st, now)                              # a row Zero freed starts at this look, not at the next round
        led = p.ledger()
        if p.free_slots(led) <= 0:
            return []
        ctx = {"led": led, "prs": [], "ci": lambda sha: ("none", "not read by the slot look"), "now": now,
               "stamp": _stamp(now), "hours": cfg["hours"], "wake": [], "retry": [], "actions": [], "watch": [],
               "dry": False, "own": st.setdefault("own", {}),
               "model_jobs_per_day": cfg.get("model_jobs_per_day", MODEL_JOBS_PER_DAY)}
        from . import slotfill as _sf
        from ..hog import registry as _hog
        ctx["cost_stop_s"] = _hog.spent_s() + _hog.look_allowance_s()   # G19.462 step 4: starts are limited by measured cost
        with _sf.one_round():                # G19.503: one list of pull request states, not one `gh pr view` per row
            refill(p, cfg, st, ctx)          # (2026-12-28: 98 of 312 programs of one slot look)
        if ctx["actions"]:
            save_state(st)
            journal(p, ctx["actions"], now)
        return ctx["actions"]


SLOT_START = "keeper slot look: jobs started"       # what starting jobs cost: written down, never a rest of the look
JOB_STARTED = re.compile(r"task T-\S+ started")


def started_a_job(actions):
    """True when one of a look's actions started a job (the words every starter of a pass writes)."""
    return any(a.get("ok", True) and JOB_STARTED.search(a.get("what") or "") for a in actions)


def _resting_part(name, look, work="", rests=True):
    """One look of a resting keeper, billed and rested under its own name. -> True when it ran and found nothing to do.
    Never raises.

    `work`: the name a look that STARTED JOBS is billed under. 2026-12-27 18:11: the look for free places started five
    jobs; that cost 183 CPU-seconds in 531 programs (the work folders of the jobs), and the look then rested 25
    minutes for it. The jobs ended at 18:17 and one of eight places worked until the whole pass of 18:36. A look that
    starts nothing costs 6 CPU-seconds. Starting a job is the work, not the looking: it is written down under its own
    name (`hog check` still sees it) and the look rests only for what looking costs.

    `rests=False` (the free-place look, owner 2026-12-29: "we do not need the rest"): the look runs at every pass.
    A look that cost 21 CPU-seconds rested 3 minutes on 12 threads and would rest 17 on 2 cores, with places
    empty. What still limits it: the cost allowance of the starts (cost_stop_s) and the machine's full line."""
    from ..hog import registry as _hog
    if rests and _hog.rest_left(name):
        return False
    _hog.count_children()
    did, answered = [], False
    try:
        did = list(look())
        answered = True
        for a in did:
            print(f"keeper {a['rule']}: {a['what']}")
    except Exception as e:  # noqa: BLE001 - GitHub or git did not answer: the next timer run asks again
        print(f"{name}: failed ({type(e).__name__}: {str(e)[:160]})")
    _hog.note_loop(work if work and started_a_job(did) else name, part=True)     # its own cost only
    return answered and not did


MERGE_MARK = "merge-asked"       # written by the merge train at a merge, taken once by the next resting look


def merge_done(ask=None, env=None):
    """A change just merged: the rows it finishes and the places they held are looked at now, not at the timer's next
    beat. 2026-12-29: 17 finished rows waited 38 minutes after their merge for the row pass, and four of eight job
    places stood empty meanwhile. The merge train calls this where it writes "merged"; the mark lets the row pass run
    while its own rest still lasts. -> True when the scheduler took the order. Never raises."""
    try:
        if hook_off(dict(os.environ if env is None else env)):
            return False
        (state_dir() / MERGE_MARK).write_text(str(time.time()), encoding="utf-8")
        from ..zero import schedule
        return bool((ask or schedule.run_now)(JOB, resting_ok=True))
    except Exception:  # noqa: BLE001 - the merge is done; the timer's next beat still looks
        return False


def merge_asked():
    """True once after a merge asked for the row pass: the mark is taken."""
    mark = state_dir() / MERGE_MARK
    if not mark.is_file():
        return False
    with contextlib.suppress(OSError):
        mark.unlink()
    return True


def _resting_look():
    """The scheduled run of a resting keeper: a red main, green pull requests, merged plan rows and free job places never
    wait for the rest to end. When nothing moved since a pass that found nothing to do, one question is all it asks
    (quietlook.py)."""
    from . import quietlook
    _resting_part(MAIN_LOOK, lambda: main_look())
    p, now = quietlook.Shared(Ports()), time.time()
    sig = quietlook.moved(p, now)
    if not sig:
        return
    from ..github import inproc
    with inproc.allowed():
        quiet = _four_looks(p)
    if all(quiet):
        quietlook.nothing_to_do(sig, now)


def _four_looks(p):
    """-> for each look of a resting keeper: True when it ran and found nothing to do."""
    return [
        _resting_part(TRAIN_LOOK, lambda: p.after(train_look(p))),
        _resting_part(FLIP_LOOK, lambda: p.after(flip_look(p)), rests=not merge_asked()),     # a merge never waits; a row it frees starts in this same run
        _resting_part(RED_LOOK, lambda: p.after(red_look(p))),       # before the free-place look: a finished change's repair goes first
        _resting_part(SLOT_LOOK, lambda: slot_look(p), SLOT_START, rests=False)]


def _green_unmerged(cfg, st, ctx, waiting):
    """GitHub merges a green auto-merge PR in minutes. One that stays is a stall nobody else sees: Zero, once per head."""
    from ..method import batch
    now, seen = ctx["now"], st.setdefault("green_since", {})
    keys = set()
    for pr in waiting:
        head = pr["headRefOid"]
        waits = batch.in_train(pr) and not pr.get("autoMergeRequest")   # the train's to merge, not GitHub's yet
        if waits or pr.get("mergeStateStatus") == "DIRTY" or ctx["ci"](head)[0] != "green":
            continue                                     # a conflict is pr_events', a red is red_fix's
        key = f"{pr['number']}:{head}"
        keys.add(key)
        if now - seen.setdefault(key, now) >= float(cfg.get("stall_after_min", 30)) * 60:
            ctx["wake"].append({"key": f"unmerged:{key}", "state": "STALE",
                                "line": f"PR {pr['number']} ({pr['headRefName']}) is green with auto-merge on and still not merged",
                                "next": "fieldkit ship doctor"})
    st["green_since"] = {k: v for k, v in seen.items() if k in keys}


def _queue_busy(p, ctx):
    """G19.145: one queue run per round: a train runs, or the batch was just started this round."""
    return p.train_running() or any(a.get("rule") == "batch_join" and a.get("ok", True) for a in ctx.get("actions", []))


def rule_train_run(p, cfg, st, ctx):
    """G12.2 (2026-12-20: ~60 finished PRs sat all night because nothing ever typed `fieldkit ship train`): a PR that
    declared itself final (label fieldkit-ready), not a draft, not parked, with green CI, and no train running -> ONE
    detached `fieldkit ship train`. No model. A running train is never stopped, however old: its own lock (a live pid)
    is the proof; a second tick only waits. The same set of PR heads is not started again within again_after_min."""
    from ..method import train as _train
    ready = [pr for pr in ctx["prs"] if not pr.get("isDraft") and not p.parked(pr.get("headRefName") or "")
             and any((x or {}).get("name") == _train.LABEL for x in pr.get("labels") or [])
             and ctx["ci"](pr["headRefOid"])[0] == "green"]
    # G17.110: a green PR inside the merge train's window is the merge train's (train.train_takes leaves it), so a
    # run started for it found nothing and ended, every again_after_min. Counted from the pass that first saw it green.
    first = st.setdefault("train_green", {})
    keys = {f"{pr['number']}:{pr['headRefOid'][:10]}": pr for pr in ready}
    for k in [k for k in first if k not in keys]:
        del first[k]
    ready = [pr for k, pr in keys.items() if ctx["now"] - first.setdefault(k, ctx["now"]) >= train_wait_s(pr, ctx)]
    if not ready:
        return []
    if _queue_busy(p, ctx):
        return []                                           # said by the run itself; never killed, never doubled
    sig = ",".join(sorted(f"{pr['number']}:{pr['headRefOid'][:10]}" for pr in ready))
    seen = st.setdefault("train_run", {})
    if seen.get("sig") == sig and ctx["now"] - seen.get("at", 0) < float(cfg.get("again_after_min", 30)) * 60:
        return []
    r = p.train_start()
    seen.update(sig=sig, at=ctx["now"])
    return [_act("train_run", f"train:{sig[:60]}", f"{len(ready)} finished PR(s) wait and no train runs: `fieldkit ship train` started " +
                 (f"(pid {r.get('pid')})" if r.get("ok") else f"NOT started ({r.get('error')})"), bool(r.get("ok")))]


def _retry_sent(repo, r):
    """G19.273: run one due record again through the gates -> True sent, False failed, None not ours to send here."""
    from ..method import ship
    if r.get("kind") == "tag":
        res = ship.push_tag(repo, r.get("ref", ""))
    elif r.get("kind") == "branch" and ship.git(repo, "branch", "--show-current").stdout.strip() == r.get("ref"):
        res = ship.push(repo)
    else:
        return None
    return bool(res.get("ok"))


def rule_push_retry(p, cfg, st, ctx):
    """G19.273: a push or tag push the network refused is run again here, through the same gates. A branch not checked
    out here waits for its own session. ONE act says GitHub is unreachable once a record is an hour old."""
    from ..method import ship
    acts, told = [], st.setdefault("push_retry_told", [])
    for r in ship.due_retries(p.repo, ctx["now"]):
        key, sent = f"{r.get('kind')}:{r.get('ref')}", _retry_sent(p.repo, r)
        if sent:
            acts.append(_act("push_retry", f"push_retry:{key}", f"{key} sent on the second try"))
        elif sent is False and ctx["now"] - float(r.get("first_at") or ctx["now"]) > 3600 and key not in told:
            told.append(key)
            acts.append(_act("push_retry", f"push_retry_down:{key}", f"GitHub cannot be reached for pushes: {key} waits"))
    return acts


def rule_base_waits(p, cfg, st, ctx):
    """G19.272: a pull request held because its base required no check is run again once the base requires both."""
    from ..method import ship
    return [_act("base_waits", f"base_waits:{ln}", ln) for ln in ship.rearm_base_waits(p.repo)]


def rule_settings_doctor(p, cfg, st, ctx):
    """G11.45: the nightly look at every repository's settings (detached; its own once-a-day stamp)."""
    start = getattr(p, "settings_doctor", None)
    return [_act("settings_doctor", "settings_doctor", "fieldkit ship doctor --all started")] if start and start() else []


def rule_gaps(p, cfg, st, ctx):
    """G11.45: once a day `fieldkit gaps` compares this computer with a fresh install; each NEW gap is written as a plan row
    file in state/gaps/rows/ and said once. Nothing is stopped or changed; Zero turns the files into tracked rows.
    It is a chore: it waits for a round of its own, and one round does one part of it (gaps/turns.py)."""
    fn, is_due = getattr(p, "gaps_daily", None), getattr(p, "gaps_due", None)
    if is_due and not (is_due() and own_turn(ctx, "gaps")):
        return []
    new = fn() if fn else []
    return [_act("gaps", "gaps:" + ",".join(new)[:80], f"{len(new)} new gap(s) between this computer and a fresh install: "
                 "state/gaps/rows/ (fieldkit gaps rows --write makes them plan rows)")] if new else []


def rule_place_day(p, cfg, st, ctx):
    """G19.240: once a day the share of job places used over 24 h is kept (30 days); a low day with open rows gets one repair row."""
    from . import routing, slotfill
    now = ctx["now"]
    if now - st.get("place_day_at", 0) < 24 * 3600:
        return []
    st["place_day_at"] = now
    led = ctx["led"]
    d = routing.load()
    cap = int(d["parallel"][routing.choice(d)["mode"]])
    held = [id(t) for t in routing.running(led)]
    live = {i for i, t in led.items() if id(t) in held}
    used, offered = place_use(led, now, cap, 24.0, live)
    pct = round(100 * used / offered) if offered else 0
    rows = len(slotfill.without_alarm_row(slotfill.startable_today(p.plan_rows(), now))) if getattr(p, "plan_rows", None) else 0
    st["place_days"] = (st.get("place_days") or []) + [{"at": now, "pct": pct, "rows": rows, "used": used, "offered": offered}]
    st["place_days"] = st["place_days"][-30:]
    if pct >= PLACE_TARGET or not rows:
        return []
    why = slotfill.idle_reasons(p, st, ctx)
    write_gap_row(slotfill.PLACE_ROW, "OPEN (job places used below target, NOT started)",
                  f"Job places used over 24 h: {pct} % (target {PLACE_TARGET} %) with {rows} open row(s). Reasons rows wait: {why}")
    return [_act("place_day", f"place_day:{int(now // 86400)}", f"job places used {pct} % over 24 h with {rows} open row(s): repair row written")]


def _unfinished_check(ctx):
    """True when the round's open list shows a check that has not ended: only then is GitHub asked about held jobs."""
    return any(c.get("status") not in (None, "COMPLETED") for r in ctx.get("prs") or [] for c in r.get("statusCheckRollup") or [])


def _held_lines(p, st, ctx):
    """The HELD lines of the unfinished runs not said before; a failed read says nothing (the next round asks again)."""
    from ..github import ghcore, why
    gh = ghcore.reader()
    slug = getattr(p, "slug", None) or why._slug(p.repo)[0]
    try:
        d, _w = gh.json("api", f"repos/{slug}/actions/runs?status=in_progress&per_page=30")
    except Exception:  # noqa: BLE001 - not read: say nothing, ask next round
        return []
    seen = {tuple(k) for k in st.get("held_seen", [])}
    out = []
    for r in (d or {}).get("workflow_runs") or []:
        out += why.held_in_run(gh, slug, r["id"], seen, root=p.repo, now=ctx["now"])
    st["held_seen"] = [list(k) for k in sorted(seen, key=str)][-200:]
    return out


def rule_held_ci(p, cfg, st, ctx):
    """G19.230: a CI job that is HELD (fieldkit gh why) is said once per job, with its whole line, as the keeper's own
    action. No unfinished check in the round's open list: no question to GitHub."""
    if not _unfinished_check(ctx):
        return []
    return [_act("held_ci", line, line) for line in _held_lines(p, st, ctx)]


def rule_ci_orphans(p, cfg, st, ctx):
    """G19.271: once a day a CI result nobody reads (a wake line untaken for an hour, a handed pull request still open)
    becomes one keeper finding each (`fieldkit gh findings`). Which ones are open stands in the round's one list: asked one
    by one it was 174 `gh` calls and 40 CPU-seconds on 2026-12-30, for eight open requests (G19.132)."""
    from ..method import ci_wake
    now = ctx["now"]
    if now - st.get("ci_orphans_at", 0) < 24 * 3600:
        return []
    st["ci_orphans_at"] = now
    open_now = {pr.get("number") for pr in ctx.get("prs") or ()}
    n = ci_wake.report(ci_wake.orphans(now=now, state_fn=lambda num: "OPEN" if num in open_now else "ENDED"))
    return [_act("ci_orphans", f"ci_orphans:{n}", f"{n} CI result(s) with no reader: findings written")] if n else []


def rule_park_ends(p, cfg, st, ctx):
    """G19.320: a parked branch whose newest head is new (no own round judged it) and green leaves the park by program:
    one line in the strikes ledger (strikes.release_green). Reads the open pull requests the round already holds."""
    from ..method import strikes
    out = []
    for pr in ctx.get("prs") or ():
        br, head = pr.get("headRefName") or "", pr.get("headRefOid") or ""
        if p.parked(br) and strikes.release_green(br, head, ctx["ci"](head)[0] == "green"):
            out.append(_act("park_ends", f"park_ends:{br}:{head[:10]}", f"{br} was parked; head {head[:10]} is new and green: park ended"))
    return out


def rule_lost_prs(p, cfg, st, ctx):
    """G19.295: once a day the closed pull requests whose commits main lacks (`batch.lost_heads`) each get ONE repair row
    (reopen it, or record why it was closed) and a `lost-handled` journal line, so it is never started twice."""
    from ..method import batch
    now = ctx["now"]
    if now - st.get("lost_day_at", 0) < 24 * 3600:
        return []
    if not own_turn(ctx, "lost_prs"):
        return []
    st["lost_day_at"] = now
    gh = batch._status_gh(p.repo)
    if gh is None:
        return []
    found = batch._lost_or_why(gh, p.repo)
    done = {(x.get("pr"), x.get("head")) for x in batch.read_journal(p.repo, kinds=("lost-handled",)) if x.get("kind") == "lost-handled"}
    out = []
    for x in found["lost"]:
        if (x["pr"], x["head"]) in done:
            continue
        write_gap_row(f"G19.295-lost-pr-{x['pr']}", "OPEN (a closed pull request main lacks, NOT started)",
                      f"Pull request #{x['pr']} was closed without a merge and its head {x['head'][:9]} has {x['ahead']} commit(s) "
                      "main lacks. Reopen it (a new pull request from that head, CI as always), or record on it why it was closed on "
                      "purpose. Done when `fieldkit ship batch status` no longer lists it as LOST.")
        batch.journal(p.repo, "lost-handled", pr=x["pr"], head=x["head"])
        out.append(_act("lost_prs", f"lost_prs:{x['pr']}", f"closed pull request #{x['pr']} lacks {x['ahead']} commit(s) on main: repair row written"))
    return out


def rule_mandate_ask(p, cfg, st, ctx):
    """G19.268: a mandate nothing else covers, inside its warning window: ONE inbox item for the renewal, asked once."""
    from ..autopilot import inbox
    from ..mandate import upkeep
    if ctx["now"] - st.get("mandate_ask_at", 0) < 24 * 3600:
        return []                                   # looked today: the mandate files are read once a day, not every round
    st["mandate_ask_at"] = ctx["now"]
    keys = upkeep.ask_renewal_once(st.setdefault("mandate_asked", {}), inbox.add)
    return [_act("mandate_ask", f"mandate_ask:{k}", f"renewal asked once: {k}") for k in keys]


def rule_half_written(p, cfg, st, ctx):
    """Once a day the temporary files of programs that died while writing are taken away (core/heldfile.py)."""
    fn, now = getattr(p, "half_written", None), ctx["now"]
    if not fn or now - st.get("half_written_at", 0) < 24 * 3600:
        return []
    if not own_turn(ctx, "half_written"):
        return []
    before, st["half_written_at"] = st.get("half_written_at", 0), now
    got = fn()
    if got is None:                                      # folders are left to read: it stays due for the next round
        st["half_written_at"] = before
        return []
    n, size = got
    return [_act("half_written", f"half_written:{n}", f"{n} temporary file(s) of ended programs taken away, "
                 f"{size / 1e6:.0f} MB")] if n else []


def rule_own_load(p, cfg, st, ctx):
    """G19.521 step 4: when Fieldkit's own programs pass the written megabyte budget, say so once, with the three largest.
    One table read per 30 minutes; said again only after it was within the budget and went over again."""
    now = ctx["now"]
    if now - st.get("own_load_at", 0) < 1800 or not own_turn(ctx, "own_load"):
        return []
    st["own_load_at"] = now
    from ..who import footprint
    from ..who.started import live_table
    words = footprint.alarm_words(footprint.groups(live_table()))
    was, st["own_load_over"] = st.get("own_load_over", False), bool(words)
    return [_act("own_load", f"own_load:{int(now // 86400)}", words)] if words and not was else []


def rule_held_builds(p, cfg, st, ctx):
    """G19.276: a build the heat guard or the fan check refused was written down (thermal/buildguard.write_hold). Once
    the governor is up and the fan status fresh, it is started again, detached, with its own command and folder; the
    record goes only after the start worked, so a failed start is tried again at the next pass."""
    fn = getattr(p, "held_builds", None)
    acts = []
    for rec in (fn() if fn else []):
        try:
            pid = detached(rec["argv"], rec["cwd"])
            Path(rec["path"]).unlink(missing_ok=True)
        except (OSError, KeyError, ValueError) as e:
            acts.append(_act("held_builds", f"held_builds:fail:{rec.get('label')}", f"held build {rec.get('label')} not started: {e}", ok=False))
            continue
        acts.append(_act("held_builds", f"held_builds:{rec.get('label')}", f"held build {rec.get('label')} started (pid {pid}): the governor is up"))
    return acts


def rule_master_copy(p, cfg, st, ctx):
    """The owner's copy of the master plan (plan.master_copy) follows the rows with no person: written again when
    the rows changed, said once per new text. It went 3 h stale on 2026-12-15 because only a hand `fk master render`
    wrote it. No copy path set: nothing happens."""
    fn = getattr(p, "master_copy", None)
    row = fn() if fn else None
    if not row or not row.get("written"):
        return []
    return [_act("master_copy", "master_copy:" + row.get("sha", "")[:12], f"owner's master plan copy rewritten: {row.get('path')}")]


def rule_installed_sync(p, cfg, st, ctx):
    """W3: the installed Fieldkit (what every hook runs) follows origin/main with no person: fetch, and when BEHIND,
    `installed.sync` (fast-forward only). Said once per target sha; a FAIL is retried on the next tick."""
    fn = getattr(p, "installed_sync", None)
    row = fn() if fn else None
    moved = row and (row.get("action") == "moved" or row.get("verdict") in ("BEHIND", "SYNCED"))   # a good sync ends OK
    if not row or not (moved or row.get("ok") is False):
        return []
    from ..core import installed
    key = f"installed:{(row.get('main') or '')[:10]}:{bool(row.get('ok'))}"
    if row.get("ok") is False:
        ctx["retry"].append(key)
    if st.setdefault("done", {}).get(key):
        return []
    st["done"][key] = ctx["now"]
    return [_act("installed_sync", key, installed.sync_line(row), bool(row.get("ok")))]

def rule_stale_checkout(p, cfg, st, ctx):
    """G13.12: a checkout that stays on old code while jobs keep starting from it. Every tick: fast-forward each BEHIND
    clean checkout to the newest green main commit (sync.apply: never dirty, never reset, never a red commit). A
    checkout still not level after stale_after_min (dirty, diverged, CI unreadable, a build holds it) is told to Zero
    ONCE per (repo, target); it is never killed, reset or taken over. Level again: the clock is cleared."""
    read = getattr(p, "checkout_rows", None)
    rows = read() if read else []
    done = st.setdefault("done", {})
    after = float(cfg.get("stale_after_min", 30)) * 60
    out = []
    for row in rows or []:
        repo = str(row.get("repo") or "")
        since_key = f"stale_checkout_since:{repo}"
        behind = row.get("verdict") in ("BEHIND", "DIVERGED", "ERROR", "TAKEN-PART")
        if row.get("verdict") in ("TAKEN", "TAKEN-PART") and row.get("ok") is not False:
            out.append(_act("stale_checkout", f"taken:{repo}:{row.get('upstream_sha', '')[:10]}",
                            f"{Path(repo).name}: fast-forwarded to green main"))
        if not behind:
            done.pop(since_key, None)
            continue
        first = float(done.setdefault(since_key, ctx["now"]))
        if ctx["now"] - first < after:
            continue
        key = f"stale_checkout:{repo}:{(row.get('upstream_sha') or '')[:10]}:{row.get('verdict')}"
        ctx["wake"].append({"key": key, "state": "STALE",
                            "line": f"checkout {Path(repo).name} is {row.get('verdict')} for {int((ctx['now'] - first) // 60)} min: {row.get('why', '')}"[:300],
                            "next": f'fieldkit sync --repo "{repo}" --apply'})
        # G15.46: behind for repair_after_min (default 60): ONE repair job, no inbox item, once per target
        if ctx["now"] - first >= float(cfg.get("repair_after_min", 60)) * 60 and getattr(p, "start", None) \
                and key not in done:
            bp = _brief_dir() / f"stale-checkout-{Path(repo).name}.md"
            bp.write_text(f"# Repair a stale checkout\n\n{repo} is {row.get('verdict')}: {row.get('why', '')}\n\n"
                          f"1. Run: fieldkit sync --repo \"{repo}\" --apply\n"
                          "2. If it refuses, fix the cause in the source with a test (a dirty file, CI unreadable) "
                          "and send it through the normal PR route.\n", encoding="utf-8")
            a = _start(p, "stale_checkout", key, bp, f"repair job for the stale checkout {Path(repo).name}", ctx,
                       model=cfg.get("model", "sonnet"))
            if "no free slot" not in a["what"]:
                done[key] = ctx["now"]
            out.append(a)
    return out

def rule_job_folders(p, cfg, st, ctx):
    """The folder of a finished job goes once its work is on GitHub. Only a person who read the job list started that, so a
    run nobody looks at kept them all: 585 folders, 27 GB (2026-12-22). worktrees.reap decides, folder by folder."""
    clean = getattr(p, "folders_clean", None)
    if not clean or ctx["now"] - float(st.get("folders_cleaned_at") or 0) < float(cfg.get("every_min", 10)) * 60:
        return []
    st["folders_cleaned_at"] = ctx["now"]
    clean()
    return []


def rule_job_needs(p, cfg, st, ctx):
    """G19.265: the keeper makes the GitHub reads a job wrote into its needs.txt (lifecycle/needs.py). Asked are the jobs
    that run and those that ran in the round before (a question written in the last minute); 2026-12-30: 3,770 folders
    of finished jobs were opened in every round for the same six old files."""
    from . import needs, tasks
    from ..core import settings
    g = p.gh()

    def ask(kind, n):
        if kind == "artifact":
            from .. import proc
            return needs.fetch_artifact(cur[0], n, lambda a: (lambda r: (r.returncode, r.stdout))(
                proc.run(["gh", *a, "-R", g.slug], capture_output=True, text=True, timeout=300, moving=True)))
        if kind == "run":
            return g._json("run", "view", n, "-R", g.slug, "--json", "status,conclusion,name,headBranch")
        return g._json("pr", "view", n, "-R", g.slug, "--json", "state,mergeCommit,title,headRefName")
    cur = [None]
    running = sorted(k for k, t in p.ledger().items() if t.get("status") in tasks.LIVE)
    for job in sorted({*running, *st.get("needs_of", [])}):
        cur[0] = Path(settings.state_root()) / "state" / "jobs" / job
        needs.answer_folder(cur[0], ask)
    st["needs_of"] = running
    return []


def _timers_due(cfg, st, ctx):
    old = ctx["now"] - float(st.get("timers_read_at") or 0) >= float(cfg.get("every_min", 30)) * 60
    return old and own_turn(ctx, "timer_failed")


def rule_timer_failed(p, cfg, st, ctx):
    """A timer of ours that ends with a fault does nothing and nobody sees it (2026-12-18 to 22: all of them, for four
    days). Every every_min the last result of each is read; a failure is told to Zero once, a repaired one is forgotten."""
    read = getattr(p, "timers_failing", None)
    told, fresh, moved = st.setdefault("timers_failed", {}), {}, []
    if read and _timers_due(cfg, st, ctx):
        moved = [n for n in (p.timers_move() if hasattr(p, "timers_move") else []) if n not in st.get("timers_moved", [])]
        st["timers_moved"] = (st.get("timers_moved", []) + moved)[-40:]
        found = dict(read() or [])
        fresh = {n: c for n, c in found.items() if told.get(n) != c}
        st["timers_read_at"], st["timers_failed"] = ctx["now"], found
    for n, c in st["timers_failed"].items():
        ctx["wake"].append({"key": f"timer_failed:{n}:{c}", "state": "FAILED",
                            "line": f"the timer {n} ends with code {c}: it does no work",
                            "next": "read state/liveness/last-crash.txt; repair the cause in the source"})
    return [_act("timer", "moved", f"runs the updated copy: {n}", "NOT" not in n) for n in moved] + [
        _act("timer_failed", f"timer_failed:{n}:{c}", f"the timer {n} ends with code {c}", False) for n, c in fresh.items()]


def rule_throughput(p, cfg, st, ctx):
    """No merge for after_min while the merge train has work (method/throughput.py): once per stall, one room
    line, one item in the agent ledger and one headless diagnosis job."""
    read = getattr(p, "throughput", None)
    found = read(ctx["now"], float(cfg.get("after_min", 45))) if read else None
    if not found:
        return []
    seen = st.setdefault("stall", {})
    if seen.get("id") != found["id"]:
        seen.clear()
        seen["id"] = found["id"]
    key, out = f"stall:{found['id']}", []
    line = f"THROUGHPUT ALARM: no merge for {found['min']} min with {len(found['queue'])} PR(s) queued"
    if not seen.get("said"):
        seen["said"] = True
        p.stall_inbox("Merges stalled: the merge train does not move", line + " (fk train)")
        out.append(_act("throughput", key, line))
    if not seen.get("job"):
        bp = _brief_dir() / f"stall-{found['id']}.md"
        bp.write_text(p.stall_brief(found, cfg.get("plan", "G12.1"), OWN_TITLE), encoding="utf-8")
        out += _stall_job(p, cfg, seen, found, key, bp, ctx)
    return out


def _stall_job(p, cfg, seen, found, key, bp, ctx):
    """One diagnosis job for one stall. A full house, or a stall not proven yet, is asked again next round, said once."""
    a = _start(p, "throughput", key, bp, "diagnosis job for the stalled merges", ctx, facts=found, model=cfg.get("model", "sonnet"))
    if a.get("unproven"):
        new, seen["unproven"] = seen.get("unproven") != a["what"], a["what"]
        return [a] if new else []
    if "no free slot" not in a["what"]:                  # a refusal is said once
        seen["job"] = True
    return [a]


def _start_with_no_pr(p, t, st, ctx):
    """A job that said done with no pull request and no passing acceptance is started again, once."""
    from . import jobtruth
    key = f"truth:{t['id']}:nopr"
    if key in st["done"] or not t.get("brief"):
        return []
    st["done"][key] = ctx["stamp"]
    if jobtruth.superseded(ctx["led"], t):   # G18.113: a later job of the same brief answers for the work now
        return []
    if str(t.get("again") or "").startswith("job_truth:"):       # it was the second look, and a new job has a new id:
        return []                                                # one finished row was started again every hour (2026-12-24)
    why = f"job_truth: {t['id']} said done with no PR and no passing acceptance"
    a = _start(p, "job_truth", key, t["brief"], why, ctx, again=why)
    if a.get("capped") and not a.get("unproven"):        # a job that is not needed is not asked about again tomorrow
        _queue_capped(t, key, st, ctx)
    return [a]


def _queue_capped(t, key, st, ctx):
    """A cap queues, it never drops: the job is asked about again when the oldest counted start leaves its 24 h window."""
    del st["done"][key]
    spent = [r.get("at", 0) for r in (ctx.get("own") or {}).values()
             if r.get("rule") in UNASKED and ctx["now"] - r.get("at", 0) < 86400]
    st.setdefault("truth_capped", {})[t["id"]] = min(spent, default=ctx["now"]) + 86400


def _still_queued(st, done, now):
    """-> ids of the done jobs still waiting for the daily limit; an entry goes when its time or its job has passed."""
    ids = {t["id"] for t in done}
    st["truth_capped"] = {i: at for i, at in (st.get("truth_capped") or {}).items() if at > now and i in ids}
    return st["truth_capped"]


def rule_job_truth(p, cfg, st, ctx):
    """G15.4: a job that said done and whose PR is not merged after after_min: green PR -> `ship ci-wait N --merge`; red or
    conflicting -> one repair job; no PR and no passing acceptance -> restarted once with --again. Once per PR head, once per
    job; nothing is killed, nothing repeats, an unreadable GitHub is skipped (unknown is not 'no PR')."""
    from . import jobtruth
    out = []
    settled = st.setdefault("truth_settled", {})
    for t, prs in _truth_answers(p, cfg, st, ctx):
        if prs is None:
            continue
        kind, ok = jobtruth.classify(t, prs)
        if kind == "merged":
            settled[t["id"]] = ctx["stamp"]              # merged stays merged: GitHub is not asked again at every pass
        if ok or kind in ("merged", "acceptance failed"):
            continue
        if kind == "no PR":
            out += _start_with_no_pr(p, t, st, ctx)
            continue
        for pr in prs:
            if pr["state"] != "OPEN":
                continue
            key = f"truth:{pr['url']}:{pr.get('head') or ''}"
            if key in st["done"]:
                continue
            if train_wait_s(next((x for x in ctx.get("prs") or [] if x.get("number") == pr["number"]), None), ctx):
                continue                                 # G18.83: the merge train's; `ship train` takes it after the limit
            st["done"][key] = ctx["stamp"]
            green = ctx["ci"](pr.get("head") or "")[0] == "green"
            if green and getattr(p, "merge_start", None):
                r = p.merge_start(pr["number"]) or {}
                out.append(_act("job_truth", key, f"{t['id']} said done, PR {pr['number']} still open and green: ci-wait --merge "
                                + (f"started (pid {r.get('pid')})" if r.get("ok") else f"NOT started: {r.get('error')}"), r.get("ok", False)))
            else:
                bp = _brief_dir() / f"truthfix-{t['id']}.md"
                bp.write_text(f"# Repair the PR of job {t['id']} so it merges\n\nPR {pr['url']} is open, CI red or conflicting "
                              f"(head {(pr.get('head') or '')[:10]}). Fix only that, never weaken a test, "
                              "then push with the ship command.\n\nPLAN ITEM: G15.4\n", encoding="utf-8")
                out.append(_start(p, "job_truth", key, bp, f"repair job for {pr['url']} ({t['id']} said done)", ctx,
                                  again=f"repair of the PR of {t['id']}"))
    return out


def _truth_answers(p, cfg, st, ctx):
    """-> [(job, its PRs)] for each job whose word is still open, GitHub asked a few at a time. A job already started
    again for having no PR is not asked about: the newer job answers for it (40 jobs asked one by one took 153 s)."""
    from concurrent.futures import ThreadPoolExecutor
    from . import jobtruth
    after = float(cfg.get("after_min", 60)) * 60
    done = jobtruth.done_jobs(ctx["led"], cfg.get("since", jobtruth.SINCE))
    held = _still_queued(st, done, ctx["now"])
    jobs = [t for t in done
            if t["id"] not in held and ctx["now"] - (watch._t(t.get("reported")) or watch._t(t.get("at"))) >= after
            and t.get("on") in (None, "here") and t["id"] not in st["truth_settled"]
            and f"truth:{t['id']}:nopr" not in st["done"]]
    with ThreadPoolExecutor(max_workers=4) as pool:      # they wait on GitHub, not on the processor
        return list(zip(jobs, pool.map(getattr(p, "truth_lookup", None) or jobtruth.lookup, jobs)))


def rule_start_pending(p, cfg, st, ctx):
    """G14.47: a note whose fresh job found no place is started when one is free. No session is ever retired here: idle
    time alone is no proof that a session is finished (audit B021-03; `fieldkit costguard sweep` is the person's own)."""
    start = getattr(p, "start_pending", None)
    done = start() if start else []
    if not done:
        return []
    return [_act("start_pending", f"pending:{int(ctx['now']) // 60}", f"started {len(done)} waiting note(s) as fresh jobs")]


def rule_behind_update(p, cfg, st, ctx):
    out = []
    for pr in ctx["prs"]:
        n, head = pr["number"], pr["headRefOid"]
        if pr.get("isDraft") or pr.get("mergeStateStatus") != "BEHIND" or not pr.get("autoMergeRequest"):
            continue
        if n in ctx.get("batch_hold", ()):               # 2+ wait: the batch joins them, one update-branch each would restart every CI
            continue
        key = f"behind:{n}:{head}"
        if key in st["done"] or ctx["ci"](head)[0] != "green":
            continue
        ok, msg = p.update_branch(n, head)
        st["done"][key] = ctx["stamp"]
        out.append(_act("behind_update", key, f"PR {n} was green and BEHIND main: update-branch " + ("sent" if ok else f"FAILED ({msg[:100]})"), ok))
    return out


def _combo_clear(p, st, depth):
    """-> (GitHub's main now, the record of requests proven clear against that ONE main; a new main or depth starts it empty)."""
    clear = st.setdefault("combo_clear", {})     # G19.132: two commits never change
    main_head = getattr(p, "main_head", None)
    main = main_head() if main_head else ""
    if clear.get("main") != main or clear.get("depth") != depth:
        clear.clear()
        clear.update(main=main, depth=depth, heads=[])
    return main, clear


def _combo_candidate(pr, key, st, ctx):
    """A CLEAN request with auto-merge on and green CI that was not asked about at this head."""
    if pr.get("isDraft") or pr.get("mergeStateStatus") != "CLEAN" or not pr.get("autoMergeRequest"):
        return False
    return key not in st["done"] and ctx["ci"](pr["headRefOid"])[0] == "green"


def rule_combo_guard(p, cfg, st, ctx):
    """F4: a CLEAN PR with auto-merge on and green CI whose files (or folders) main changed since its CI ran gets
    update-branch once per head: its CI then tests the real combination before GitHub merges it. Others are not touched."""
    out, depth = [], int(cfg.get("depth", 2))
    for pr in ctx["prs"]:
        n, head = pr["number"], pr["headRefOid"]
        key = f"combo:{n}:{head}"
        if not _combo_candidate(pr, key, st, ctx):
            continue
        main, clear = _combo_clear(p, st, depth)
        if main and head in clear["heads"]:
            continue                             # 2026-12-26: two questions per green request in every round, same answer
        probe = getattr(p, "combo_clash", None)
        hit = probe(n, head, depth) if probe else []
        if not hit:
            if main and hit is not None:
                clear["heads"].append(head)
            continue
        ok, msg = p.update_branch(n, head)
        st["done"][key] = ctx["stamp"]
        out.append(_act("combo_guard", key, f"PR {n} is green but main changed {', '.join(hit[:3])} since its CI ran: update-branch "
                        + ("sent, CI tests the combination" if ok else f"FAILED ({msg[:100]})"), ok))
    return out


def train_wait_s(pr, ctx=None):
    """G18.83: the seconds a pull request that carries the train label is left to the merge train before the keeper
    merges it alone (batch.yaml train.direct_after_min, the one number). 0: no label, no key, or the train is off.
    Without end while a batch is in its tests: 2026-12-24 03:07, four requests went in alone 45 minutes after they were
    green, clashed with the batch of 33 that carried them, and its half hour of tests began again."""
    if os.environ.get("FIELDKIT_TRAIN") == "off":
        return 0.0
    from ..method import batch
    limit = batch.train_cfg().get("direct_after_min")
    if isinstance(limit, bool) or not isinstance(limit, (int, float)) or not batch.in_train(pr or {}):
        return 0.0
    from ..method import batchwatch
    ctx = ctx or {}
    if batchwatch.inflight(ctx.get("prs") or [], red=lambda sha: ctx["ci"](sha)[0] == "red"):
        return float("inf")
    return float(limit) * 60


def rule_clean_merge(p, cfg, st, ctx):
    """P59 merge sweeper: a PR that is CLEAN, has auto-merge on and green CI, and is STILL open after after_min minutes (GitHub
    did not re-fire its auto-merge, e.g. after a ruleset was restored) is merged by `fieldkit ship ci-wait N --merge` (inside
    the mandate: merge on green CI), detached, once per head. A PR that is not green, behind or draft is never touched."""
    after = float(cfg.get("after_min", 10)) * 60
    seen, out, live = st.setdefault("clean_seen", {}), [], set()
    for pr in ctx["prs"]:
        n, head = pr["number"], pr["headRefOid"]
        if pr.get("isDraft") or pr.get("mergeStateStatus") != "CLEAN" or not pr.get("autoMergeRequest"):
            continue
        key = f"clean:{n}:{head}"
        live.add(key)
        first = seen.setdefault(key, ctx["now"])
        if ctx["now"] - first < max(after, train_wait_s(pr, ctx)) or key in st["done"] or ctx["ci"](head)[0] != "green":
            continue
        start = getattr(p, "merge_start", None)
        r = start(n) if start else None
        if r is None:
            continue
        st["done"][key] = ctx["stamp"]
        out.append(_act("clean_merge", key, f"PR {n} was CLEAN with auto-merge on and green CI for {int((ctx['now'] - first) / 60)} min: "
                        "fieldkit ship ci-wait --merge " + (f"started (pid {r.get('pid')})" if r.get("ok") else f"NOT started: {r.get('error')}"),
                        r.get("ok", False)))
    for k in [k for k in seen if k not in live]:
        del seen[k]
    return out


def rule_ready_done(p, cfg, st, ctx):
    """G15.46 item 6 (2026-12-16 06:20: 19 green PRs waited, their jobs ended before `ship ready`): an open, green,
    not-draft PR with no fk-queue label whose job ended `done` (same branch in the task ledger) is declared ready, once
    per head. Never a PR whose job is still running, failed or died; never a red or draft PR."""
    out = []
    done = {t.get("branch") for t in ctx["led"].values() if t.get("status") == "done" and t.get("branch")}
    for pr in ctx["prs"]:
        n, head = pr["number"], pr["headRefOid"]
        key = f"ready:{n}:{head}"
        if pr.get("isDraft") or pr["headRefName"] not in done or key in st["done"]:
            continue
        if any(x.get("name") == "fk-queue" for x in pr.get("labels") or []) or ctx["ci"](head)[0] != "green":
            continue
        r = getattr(p, "mark_ready", lambda n, pr=None: None)(n, pr)
        if r is None:
            continue
        st["done"][key] = ctx["stamp"]
        out.append(_act("ready_done", key, f"PR {n}: green and its job ended done, so it was declared ready "
                        + ("(the merge train takes it)" if r.get("ok") else f"NOT declared: {r.get('error') or r.get('state')}"),
                        r.get("ok", False)))
    return out


def _brief_dir():
    d = state_dir() / "briefs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _plan_of(led, branch):
    """The plan id of the job that made `branch` (its ledger row), '' when none says."""
    for t in sorted(led.values(), key=lambda x: x.get("at") or x.get("reported") or "", reverse=True):
        if t.get("branch") == branch and t.get("plan"):
            return t["plan"]
    return ""


def _plan_for(p, cfg, ctx, pr):
    """The plan row of a repair: an OPEN one that its job, its title or its commits name. A commit to a guard file is
    refused without one, and the row every such brief named before was long done (2026-12-24: a finished merge of main
    was thrown away for it). The proof that commit needs stays asked for."""
    from ..autopilot import hardlines
    from . import worktrees
    job, branch, repo = _plan_of(ctx["led"], pr["headRefName"]), pr["headRefName"], getattr(p, "repo", None)
    rc, said = worktrees._git(repo, "log", "--format=%B", f"origin/main..origin/{branch}") if repo else (1, "")
    text = f"{job}\n{pr.get('title') or ''}\n{said if rc == 0 else ''}"
    return hardlines.MASTER_ID.search(text) and hardlines._master_row(text) or job or cfg.get("plan", "G11.44")


def _held_in(p, branch):
    """-> the folder whose checkout holds `branch`, or ''. git gives a branch to one folder at a time."""
    from . import worktrees
    repo = getattr(p, "repo", None)
    rc, said = worktrees.worktree_list(repo) if repo else (1, "")
    for block in said.split("\n\n") if rc == 0 else []:
        lines = block.splitlines()
        if f"branch refs/heads/{branch}" in lines:
            return lines[0].removeprefix("worktree ")
    return ""


REPAIR_ROUND = "repair-round"


def fix_brief(pr, plan, tests, log_tail, left=None, model=None):
    from ..method import strikes
    left = strikes.LIMIT - 1 if left is None else left
    tries = (f"This is try {strikes.LIMIT - left + 1} of {strikes.LIMIT} on the current model: if the fix fails CI again by "
             "its own fault the next stronger allowed model takes over; the branch is parked only when the strongest "
             "allowed model failed too." if left > 0 else
             f"The current model used its {strikes.LIMIT} tries" + (f"; you ({model}) are the next stronger model." if model
             else "; no stronger model is allowed now."))
    names = "\n".join(f"- {t}" for t in sorted(tests)) or "- (no pytest ids in the log: read the tail below)"
    from . import slotfill
    return (f"# Fix the red CI of PR {pr['number']} ({pr['headRefName']}) at {pr['headRefOid'][:8]}, generated by the keeper\n\n"
            f"The head {pr['headRefOid'][:10]} of branch {pr['headRefName']} failed CI by its own change (strikes counted it).\n"
            f"Failing tests:\n{names}\n\nLog tail:\n```\n" + "\n".join(log_tail[-25:]) + "\n```\n\n"
            f"First step (cookbook procedure {REPAIR_ROUND}): run each failing test's body alone, with a time limit of 60 seconds, and quote what it printed before you change anything.\n"
            f"Do: `git fetch origin {pr['headRefName']} && git switch -C {pr['headRefName']} origin/{pr['headRefName']}`, fix the cause "
            "(never weaken the test), run only the tests that failed; " + slotfill.PUSH_ALONE + ". " + HELD + " " + tries + "\n"
            f"PLAN ITEM: {plan}\n")


CUT_SEEN_S = 1800              # GitHub may show the old end of a run for a while after it was started again


def _waits_for_main(p, st, ctx):
    """The red pull requests whose only fault is a red main, decided once per round (method/mainred.waits_for_main)."""
    from ..method import mainred
    red = [pr for pr in ctx["prs"] if not pr.get("isDraft") and pr["headRefName"].startswith(BRANCHES)
           and not p.parked(pr["headRefName"]) and ctx["ci"](pr["headRefOid"])[0] == "red"]
    cut, said = _run_cut_again(p, st, ctx, red)
    held, out = mainred.waits_for_main(p, st, ctx, [pr for pr in red if pr["number"] not in cut])
    return held | cut, said + out


def _run_cut_again(p, st, ctx, red):
    """-> (numbers of the red pull requests whose run was only cancelled, actions). Their jobs run again once per head:
    nothing failed, so there is nothing to repair. Cut a second time (a job over its own time limit ends so too): the
    usual path takes it."""
    from ..method import train
    if "cut" in ctx:                                     # two rules ask in one round
        return ctx["cut"], []
    cut, out = ctx.setdefault("cut", set()), []
    again = st["cut_runs"] = {k: at for k, at in st.get("cut_runs", {}).items() if ctx["now"] - at < 7 * 86400}
    for pr in red if hasattr(p, "rerun_failed") else []:
        n, head = pr["number"], pr["headRefOid"]
        key = f"cut:{n}:{head}"
        if not ctx["ci"](head)[1].startswith(train.CUT) or ctx["now"] - again.get(key, ctx["now"]) > CUT_SEEN_S:
            continue
        cut.add(n)
        if key in again:
            continue
        ok, _, msg = p.rerun_failed(head)
        if ok:
            again[key] = ctx["now"]
        out.append(_act("red_fix", key, f"PR {n}: its run at {head[:8]} was cancelled, no test failed: "
                        + ("the stopped jobs run again" if ok else f"starting them again FAILED ({msg[:80]}), tried again next round"), ok))
    return cut, out


# G19.234: GitHub cannot be read. One finding, kept in one small marker, not one failure line each pass.
def gh_blind(st, ctx, err):
    """Note that GitHub could not be read. -> one failed action the first time, nothing while it stays so."""
    ctx["gh_blind"] = True
    if st.get("gh_blind"):
        return []
    st["gh_blind"] = {"at": ctx["stamp"], "cause": " ".join(str(err).split())[:160], "hidden": ghhidden.gh_hidden()}
    return [_act("gh", "unreadable", _blind_line(st["gh_blind"]), False)]


def gh_settle(st, ctx, gh_err):
    """End of a pass: the PR list unread is noted; a pass in which every read worked drops the marker."""
    if gh_err:
        return gh_blind(st, ctx, gh_err)
    if not ctx.get("gh_blind"):
        m = st.pop("gh_blind", None)
        if m:
            return [_act("gh", "recovered", _recovered_line(m, ctx["stamp"]))]
    return []


def _recovered_line(m, stamp):
    """GitHub reads work again: the window from the first unreadable pass to this one, measured (G11.45-places-low)."""
    fmt = "%Y-%m-%d %H:%M:%S"
    try:
        mins = int((time.mktime(time.strptime(stamp, fmt)) - time.mktime(time.strptime(m.get("at", ""), fmt))) // 60)
        span = f"{mins} min"
    except (ValueError, OverflowError):
        span = "an unknown time"
    return f"GH-RECOVERED at {stamp}: GitHub reads work again after {span} (unreadable since {m.get('at')})."


def _blind_line(m):
    step = ("fk keeper tick   (outside the unattended run: it hides the GitHub login)" if m.get("hidden")
            else "gh auth status   then: fk keeper tick")
    return (f"GH-BLIND since {m.get('at')}: the keeper cannot read GitHub ({m.get('cause')}); red pull requests are not "
            f"judged and none is called green. NEXT: {step}")


def gh_blind_text():
    """-> the standing GitHub finding in one line, or '' (read by `fk gh findings`)."""
    m = load_state().get("gh_blind")
    return _blind_line(m) if m else ""


def _count_unwatched(p, st, ctx, pr):
    """A red head nobody counted is judged now. -> actions. When GitHub cannot be read it is asked again next pass, and
    the other heads of this pass are not tried."""
    n, head, branch = pr["number"], pr["headRefOid"], pr["headRefName"]
    ckey = f"counted:{branch}:{head}"
    if ckey in st["done"] or ctx.get("gh_blind"):
        return []
    try:
        p.count_red(branch)
    except Exception as e:  # noqa: BLE001 - unproven stays a finding
        if str(e).startswith("gh "):
            return gh_blind(st, ctx, e)
        st["done"][ckey] = ctx["stamp"]
        return [_act("red_fix", ckey, f"PR {n} red: strikes could not judge it ({str(e)[:80]})", False)]
    st["done"][ckey] = ctx["stamp"]
    return []


RED_HOUR_S = 3600


def _say_red_hour(st, ctx, pr):
    """G19.488 step 4: an own-red pull request that stood RED_HOUR_S with no repair job started is written once as a repair
    row (plain words, one per pull request) that the keeper reads as open work. The clock starts when the head was first
    seen red here; a new head starts it again. -> True when the row was written."""
    seen = st.setdefault("red_seen", {})
    key = f"{pr['number']}:{pr['headRefOid']}"
    if len(seen) > 500:
        seen.clear()
    first = seen.setdefault(key, ctx["now"])
    if ctx["now"] - first < RED_HOUR_S:
        return False
    return write_gap_row(f"G19.488-red-hour-pr{pr['number']}", "OPEN (a red pull request stood an hour with no repair job, NOT started)",
                         f"PR {pr['number']} ({pr['headRefName']}) has been red for over an hour and no repair job started for it.\n\n"
                         "Find why the rule red_fix did not start its job and repair the cause. Done when a repair job runs on it.")


def rule_red_fix(p, cfg, st, ctx):
    from ..method import strikes
    held, out = _waits_for_main(p, st, ctx)
    for pr in ctx["prs"]:
        n, head, branch = pr["number"], pr["headRefOid"], pr["headRefName"]
        if pr.get("isDraft") or not branch.startswith(BRANCHES) or p.parked(branch):
            continue
        if ctx["ci"](head)[0] != "red" or n in held:
            continue
        key = f"fix:{branch}:{head}"
        if key in st["done"]:
            continue
        if head not in p.own_red_heads(branch):
            out += _count_unwatched(p, st, ctx, pr)      # ci-wait counts reds; nobody was waiting: the same judge now
            if p.parked(branch):
                out.append(_act("red_fix", key, f"PR {n} ({branch}) parked: its own red failed on every model allowed now (strikes); judged again when its head or main changes (park_ends), or by a stronger model"))
                continue
            # G19.522: a red nobody could prove is no note to Zero: the fix job below judges it (a whole run is read there)
        if _no_job_needed(p, pr, ctx):
            continue                                     # its own job is at work and sees the red; looked at again next pass
        _say_red_hour(st, ctx, pr)
        plan = _plan_for(p, cfg, ctx, pr)                # a red PR is plan work: no job row is no reason to wait
        log = p.failed_log(head)
        bp = _brief_dir() / f"fix-pr{n}-{head[:8]}.md"
        kw, left, up = {}, strikes.LIMIT - 1, None
        try:                                             # the ladder climbs after LIMIT own reds on one model
            rounds = (strikes.load().get("strikes", {}).get(branch) or {}).get("rounds", [])
            step = strikes.ladder_step(rounds)
            if step:
                left = max(0, strikes.LIMIT - step["own"])
                if step["next"] and not step["same"]:
                    up = step["next"]
                    kw["model"] = up                     # the spend guard decides; a refusal is a named line below
        except Exception:  # noqa: BLE001 - the ladder is advice
            pass
        bp.write_text(fix_brief(pr, plan, strikes.failed_tests(log), log, left, up), encoding="utf-8")
        st["done"][key] = ctx["stamp"]
        out.append(_start_repair(p, pr, key, bp, f"fix job for red PR {n} ({branch}, {head[:8]})", ctx, **kw))
    return out + _conflict_repairs(p, cfg, st, ctx)


HELD = ("If git says the branch is already used by another folder, make no second branch (its push is refused, or it opens a "
        "second pull request): `fieldkit task report` blocked, with that folder's path.")


def _let_go(pr, ctx):
    """The folders of ended jobs that still stand on the branch of `pr` let it go: only HEAD is written there."""
    from . import worktrees
    for t in ctx["led"].values():
        d = t.get("worktree")
        if d and _branch_in(d) == pr["headRefName"] and not tasks.is_live(t, ctx["now"], None):
            worktrees._git(d, "update-ref", "--no-deref", "HEAD", "HEAD")


def _joined_by_tool(p, pr, key, st, ctx):
    """G19.480: before any repair job, a program brings main into the branch and sends it (conflictjoin.join), once per
    head. 2026-12-27 23:39: of nine conflicting finished changes two needed only `ship update` and `ship push --auto`;
    each had been given a paid job. -> (sent, the action to write down or None)."""
    join = getattr(p, "join_conflict", None)
    if not join or "join:" + key in st["done"]:
        return False, None
    _let_go(pr, ctx)
    if _held_in(p, pr["headRefName"]):
        return False, None                               # a session's folder has the branch: asked again next round
    st["done"]["join:" + key] = ctx["stamp"]
    ok, said = join(pr)
    what = f"PR {pr['number']} ({pr['headRefName']}) conflicts with main: " + (said if ok else f"no program could join it ({said}); a repair job is next")
    return ok, _act("conflict_join", key, what, True)


def _start_repair(p, pr, key, bp, what, ctx, **kw):
    """Start a job on the branch of `pr`. The folders of ended jobs that still stand on it let it go first: git gives a
    branch to one folder at a time. 2026-12-24: the job could not take the branch, made up `repair/...`, about 15 pushes
    were refused in five hours and some fixes came back as a second pull request. Only HEAD is written: the files, the
    index and the commits of that folder stay as they are. A branch still held (a session's folder) starts no job: 28 of
    185 repair jobs in a week were paid to say only that. It is looked at again each round."""
    _let_go(pr, ctx)
    if folder := _held_in(p, pr["headRefName"]):
        ctx["retry"].append(key)
        return _act("red_fix", key, f"{what}: not started, {folder} has this branch open; there: `fk ship update`, then "
                    "`fk ship push --auto`", False)
    return _start(p, "red_fix", key, bp, what, ctx, **kw)


def conflict_brief(pr, plan):
    from . import slotfill
    return (f"# Repair PR {pr['number']} ({pr['headRefName']}): it conflicts with main, generated by the keeper\n\n"
            f"Do: `git fetch origin && git switch -C {pr['headRefName']} origin/{pr['headRefName']} && git merge origin/main`, "
            "resolve the conflicts keeping both sides' intent (never weaken a test or a guard); " + slotfill.PUSH_ALONE +
            f"; then `fieldkit ship ci-wait {pr['number']} --merge` in the background. {HELD}\n"
            f"PLAN ITEM: {plan}\n")


def _branch_in(worktree):
    """-> the branch a worktree stands on, read from its files (no program is started), or ''."""
    try:
        git = Path(worktree) / ".git"
        if git.is_file():
            git = Path(worktree, git.read_text(encoding="utf-8").split("gitdir:", 1)[1].strip())
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
    except (OSError, IndexError, UnicodeDecodeError):
        return ""
    return head.removeprefix("ref: refs/heads/") if head.startswith("ref: ") else ""


def _job_on_pr(led, n, now, alive=None, branch=""):
    """-> the live job that already works on PR `n`: its title or brief names it, or its worktree stands on the PR's
    branch; else ''. 2026-12-22: PR 2290 got a second repair job while its first one was still at work, and PR 2347 while
    the job that made it was merging main into it. Not marked done: a dead job's PR is repaired next pass."""
    rx = re.compile(rf"\bpr[ #-]*{n}\b", re.I)
    return next((t["id"] for t in (led or {}).values() if t.get("status") == "started" and tasks.is_live(t, now, alive)
                 and (rx.search(f"{t.get('title') or ''} {Path(str(t.get('brief') or '')).stem}")
                      or (branch and t.get("worktree") and _branch_in(t["worktree"]) == branch))), "")


def _open_conflicts(p, prs):
    """The open pull requests that GitHub calls conflicting with main, of branches the keeper may repair."""
    return [pr for pr in prs if not pr.get("isDraft") and pr["headRefName"].startswith(BRANCHES) and not p.parked(pr["headRefName"])
            and (pr.get("mergeStateStatus") == "DIRTY" or pr.get("mergeable") == "CONFLICTING")]


def _moved_on(p, pr, conflict=False):
    """True when the list this pass began with is old news about this pull request: merged, closed, pushed again, or its
    conflict is gone. Asked right before a repair job starts, never for a job that does not. 2026-12-24: a pass read the
    list at 00:25 and at 00:45 started three jobs for conflicts that were repaired at 00:33. No answer: the list counts."""
    ask = getattr(p, "pr_now", None)
    now = (ask(pr["number"]) if ask else None) or {}
    return bool(now) and (now.get("state") != "OPEN" or now.get("headRefOid") != pr["headRefOid"]
                          or conflict and now.get("mergeable") != "CONFLICTING")


def _no_job_needed(p, pr, ctx, conflict=False):
    return (bool(_job_on_pr(ctx["led"], pr["number"], ctx["now"], branch=pr["headRefName"])) or pr["number"] in _riding(p, ctx)
            or _moved_on(p, pr, conflict))


def _riding(p, ctx):
    """-> the PRs an open batch carries: they merge with it, so a repair job would be paid for finished work (2026-12-24:
    3011 and 3059). A batch that is red or in conflict carries nobody: `batch run` closes it and joins again, so it gets no job
    of its own either (five were paid for that, 20-23 December). An unreadable list holds no repair back."""
    from ..method import batch
    from . import slotfill
    out = set()
    for b in filter(batch.is_batch_pr, ctx["prs"]):
        out.add(b["number"])
        if b.get("mergeable") == "CONFLICTING" or ctx["ci"](b["headRefOid"])[0] == "red":
            continue
        with contextlib.suppress(Exception):
            body = slotfill._once(("batch body", b["number"], b["headRefOid"]), lambda n=b["number"]: p.pr_body(n))
            out.update(json.loads(batch.MARK.search(body)[1])["members"])
    return out


CONFLICT_TRIES = 3   # G19.480: a job that ended and left the head unchanged is offered again, up to this many times per head


def _conflict_repairs(p, cfg, st, ctx):
    """Keeper item 2 (2026-12-16): a PR that conflicts with main is plan work like a row: a repair job starts from a free
    slot, once per head, and the daily cap of jobs nobody asked for does not apply. A conflict that is gone when the job
    would start (the branch moved, or it joins main on this computer) starts nothing and is looked at again."""
    from . import prwake
    out, gone = [], prwake.joiner(p.repo) if getattr(p, "repo", None) else (lambda pr: "")
    for pr in _open_conflicts(p, ctx["prs"]):
        n, head, branch = pr["number"], pr["headRefOid"], pr["headRefName"]
        key = f"conflict:{branch}:{head}"
        tries = st.setdefault("conflict_tries", {})
        if tries.get(key, 1 if key in st["done"] else 0) >= CONFLICT_TRIES or _no_job_needed(p, pr, ctx, conflict=True):
            continue
        if gone(pr):
            continue
        sent, said = _joined_by_tool(p, pr, key, st, ctx)
        out += [said] if said else []
        if sent:
            continue                                     # the new head is read by the next round like any other
        bp = _brief_dir() / f"conflict-pr{n}-{head[:8]}.md"
        bp.write_text(conflict_brief(pr, _plan_for(p, cfg, ctx, pr)), encoding="utf-8")
        st["done"][key] = ctx["stamp"]
        tries[key] = tries.get(key, 0) + 1
        a = _start_repair(p, pr, key, bp, f"repair job for conflicting PR {n} ({branch}, {head[:8]})", ctx)
        out.append(a)
        if a["ok"]:
            after_start(p, ctx)
    return out


MODEL_JOBS_PER_DAY = 4  # not measured (G19.250); a cost limit on wake jobs, config key model_jobs_per_day
WAKE_PER_DAY_DEFAULT = 0      # G19.263: a missing key means none (a model costs money); said in the log, never silent
OWN_TITLE = "Decide what only a model can:"                # the title of a wake job, also of one started before `own` was kept
UNASKED = ("died_restart", "job_truth", "wake", "pr_events", "throughput", "stale_checkout")  # model jobs nobody asked for; queue_start is work the owner queued


def own_job(st, t):
    """Did the keeper itself start this task? Its end is said, never answered with another model job (2026-12-08: a wake
    job ended blocked, that counted as a new finding, and it woke the next one, every hour, on the owner's quota)."""
    return bool(t) and (t.get("id") in (st.get("own") or {}) or OWN_TITLE in (t.get("title") or ""))


START_GAP_S = 3                                          # seconds between two starts of one pass (the start lock serializes them anyway)


def _pause():
    time.sleep(START_GAP_S)


def persist(st):
    """Save the keeper state NOW (write-ahead). A pass that is cut off (power, a kill, an error) must never forget a
    job it already started: 2026-12-14 the same rows were started 2-3 times because state was saved only at the end."""
    with contextlib.suppress(Exception):
        save_state(st)


def after_start(p, ctx):
    """One job of this pass has started: re-read the ledger so the next admit() counts it, and wait a few seconds."""
    try:
        ctx["led"] = p.ledger()
    except Exception:  # noqa: BLE001 - the next admit() then judges by the old ledger; start() refuses a full room itself
        pass
    _pause()


def _not_proven(p, rule, key, brief, what, ctx, facts):
    """-> (the refusal or None, the review). A job nobody asked for costs the person money: the fault is proven first, without
    a model (selfrepair.py, owner 2026-12-31). `capped`: said once, not at every round; `waits`: the rule itself did not fail."""
    from . import selfrepair
    if rule not in UNASKED:
        return None, None
    rev = selfrepair.review(p, rule, key, ctx, facts)
    if rev["go"]:
        selfrepair.ask_for_verdict(rev, brief)
        return None, rev
    return dict(_act(rule, key, f"{what}: not started, nothing was spent: {rev['why']}", False), capped=True, waits=True,
                unproven=True), None


def _over_limit(rule, key, what, ctx):
    """-> the refusal when the jobs nobody asked for have used the day's limit, else None."""
    own, limit = ctx.get("own"), int(ctx.get("model_jobs_per_day", MODEL_JOBS_PER_DAY))
    if own is not None and rule in UNASKED:
        spent = sum(1 for r in own.values() if r.get("rule") in UNASKED and ctx["now"] - r.get("at", 0) < 86400)
        if spent >= limit:
            return dict(_act(rule, key, f"{what}: not started, {spent} model job(s) nobody asked for in 24 h (limit {limit}); "
                             "it stays for Zero or the owner", False), capped=True)
    return None


def _note_start(rev, rule, key, tid, brief, ctx, model):
    """Count the job that has just started, and keep the review it stood on for the person."""
    own = ctx.get("own")
    if own is not None:
        own[tid] = {"rule": rule, "key": key, "at": ctx["now"]}
    if rev:
        from . import selfrepair
        spent = sum(1 for r in (own or {}).values() if r.get("rule") in UNASKED and ctx["now"] - r.get("at", 0) < 86400)
        selfrepair.started(rev, rule, key, tid, brief, ctx, max(1, spent), int(ctx.get("model_jobs_per_day", MODEL_JOBS_PER_DAY)), model)


def _start(p, rule, key, brief, what, ctx, facts=None, **kw):
    """The one door for every model job of the keeper: a job nobody asked for needs a proven fault, and the daily limit."""
    from . import routing
    refused, rev = _not_proven(p, rule, key, brief, what, ctx, facts)
    refused = refused or _over_limit(rule, key, what, ctx)
    if refused:
        return refused
    try:
        rec = p.start(str(brief), **kw)
    except routing.ModeRefused as e:
        ctx["retry"].append(key)                         # no free slot, or the computer is hot: the next tick tries again
        if "starts when it cools" in str(e):             # thermal/budget.py: say it in the one plain line
            return dict(_act(rule, key, f"{what}: {str(e)[:140]}", False), waits=True)
        ctx.setdefault("refused_why", {})[rule] = " ".join(str(e).split())   # the refusal's own words, whole (`keeper status`)
        return dict(_act(rule, key, f"{what}: no free slot ({str(e)[:80]})", False), waits=True)
    except Exception as e:  # noqa: BLE001 - refusals are named, never retried blind
        return _act(rule, key, f"{what}: not started ({type(e).__name__}: {str(e)[:120]})", False)
    if rec.get("id"):
        _note_start(rev, rule, key, rec["id"], brief, ctx, kw.get("model") or "the usual model")
    return _act(rule, key, f"{what}: task {rec.get('id')} {rec.get('status')}", rec.get("status") == "started")


def _root(st, t):
    return st["roots"].get(t["id"]) or t.get("hash") or t["id"]


OWNER_WAIT = re.compile(r"\binbox \[?\d+|\bPARKED\b|\bwaits? (?:on|for) (?:the )?owner|\bowner['’]s (?:command|word|choice)",
                        re.I)


def waits_on_owner(t):
    """A blocked job whose report says it waits on the owner (an inbox line, PARKED) has nothing a second run can do:
    a restart only redoes its steps (I-59, 2026-12-11: Stage D blocked on inbox 423 was resumed and ran again)."""
    return t.get("status") == "blocked" and bool(OWNER_WAIT.search(t.get("note") or ""))


FINAL_ROWS = re.compile(r"\bROWS:(?:\s+[\w.]+=\w+)+\s*\Z")


def finished_with_rows(t):
    """A blocked job whose note ends with a `ROWS: G1.1=done G1.2=open` line did its reading and said what is left:
    it is a finished job (2026-12-14: two such jobs were restarted and redid the same work). Its open rows go back to
    the slot filler, not to a second run of the same brief."""
    return t.get("status") == "blocked" and bool(FINAL_ROWS.search(t.get("note") or ""))


def job_checkpoint_done(p, t):
    """Keeper item 4: True when the job's work/CHECKPOINT.json says status done (a finished job the ledger called died)."""
    read = getattr(p, "checkpoint_status", None)
    try:
        return (read(t) if read else "") == "done"
    except Exception:  # noqa: BLE001 - unreadable: not proof of done
        return False


INBOX_NO = re.compile(r"\binbox \[?(\d+)", re.I)


def _note_owner_wait(st, key, t):
    """Remember which owner item a blocked job waits on, so each pass can read it again (G19.262)."""
    for n in INBOX_NO.findall(t.get("note") or "")[:1]:
        st.setdefault("owner_wait", {})[key] = int(n)


def _reopen_owner_waits(p, st):
    """G19.262 W5: a job parked on an owner item is read again every pass; when that item is no longer open the mark
    clears and the job is restarted by the rule below. A reader that cannot tell leaves the wait as it is."""
    settled = getattr(p, "inbox_settled", None)
    for key, n in list((st.get("owner_wait") or {}).items()):
        try:
            if settled and settled(int(n)):
                st["done"].pop(key, None)
                del st["owner_wait"][key]
        except Exception:  # noqa: BLE001 - unreadable: the item still counts as open
            continue


def _reopen_parked(p, st, now):
    """G19.262 W32: a job parked after two deaths keeps its cause (st parked_why); each pass asks slotfill.released
    whether what the cause names is over (a pull request merged, a row done), and a cause no program can read gets one
    look a day: work_left. Over: the parked mark and the restart count clear, so the root gets its restart again."""
    from . import slotfill
    for root, w in list((st.get("parked_why") or {}).items()):
        try:
            over = slotfill.released(p, "", w.get("why") or "")
            if not over and now - w.get("looked", 0) >= 86400:
                w["looked"] = now
                over = "" if p.work_left({"id": w.get("job"), "worktree": w.get("worktree")}) else "nothing is left to resume"
        except Exception:  # noqa: BLE001 - unreadable: the job stays parked
            continue
        if over:
            for k in ("parked", "parked_why"):
                st.get(k, {}).pop(root, None)
            st["restarts"].pop(root, None)
            st["done"].pop(w.get("key"), None)


def rule_died_restart(p, cfg, st, ctx):
    out, limit = [], int(cfg.get("max_restarts", 1))
    _reopen_owner_waits(p, st)
    _reopen_parked(p, st, ctx["now"])
    for t in ctx["led"].values():
        if (t.get("status") not in ("died", "blocked") and not (t.get("status") == "failed" and t.get("accept_failed"))) \
                or t.get("on") != "here" or watch.closed(t):
            continue
        key = f"restart:{t['id']}"
        if key in st["done"]:
            continue                                     # answered in an earlier round: asked before the ledger is searched
        ended = watch._t(t.get("reported")) or watch._t(t.get("at"))
        if ctx["now"] - ended > ctx["hours"] * 3600 or watch._followed(t, ctx["led"]):
            continue
        if OWN_TITLE in (t.get("title") or "") or (st.get("own") or {}).get(t["id"], {}).get("rule") == "wake":
            continue                                     # a wake job gets one try
        if job_checkpoint_done(p, t):                    # item 4: CHECKPOINT.json says done: finished, never restarted
            st["done"][key] = ctx["stamp"]
            continue
        if waits_on_owner(t):                            # I-59: its next step is the owner's, not a second runner
            st["done"][key] = ctx["stamp"]
            _note_owner_wait(st, key, t)
            out.append(_act("died_restart", key, f"{t['id']} blocked on the owner: not restarted ({(t.get('note') or '')[:80]})",
                            False))
            continue
        if finished_with_rows(t):                        # finished, rows left over: the slot filler takes them
            st["done"][key] = ctx["stamp"]
            out.append(_act("died_restart", key, f"{t['id']} finished with open rows: not restarted, its rows go back to the slot filler",
                            False))
            continue
        clean = f"clean:{t['id']}"
        if clean in st["done"]:
            continue                                     # G14.47: a stopped job's worktree no longer changes; ask git once, not every tick
        why = p.work_left(t)
        if not why:
            st["done"][clean] = ctx["stamp"]
            continue                                     # nothing to resume: wake (watch.findings reports it)
        root = _root(st, t)
        if st["restarts"].get(root, 0) >= limit:
            st["done"][key] = ctx["stamp"]
            st["parked"][root] = ctx["stamp"]
            st.setdefault("parked_why", {})[root] = {"why": str(why), "key": key, "job": t["id"], "worktree": t.get("worktree"), "looked": ctx["now"]}
            out.append(_act("died_restart", key, f"{t['id']} died again after its restart: parked, no third try ({why})"))
            continue
        try:
            text = Path(t["brief"]).read_text(encoding="utf-8").strip()
        except (OSError, KeyError):
            continue
        h = p.handoff_of(t)
        note = (f"\n\nRESUME (keeper, {ctx['stamp']}): task {t['id']} {t['status']} before it finished. Its worktree {t['worktree']} "
                f"still holds its work ({why}). Read " + (f"{h}" if h else "its git log and status") +
                " first, carry on from there in that worktree, do not start over, commit what passes.")
        if t.get("accept_failed"):                       # G15.4: said done, its acceptance command failed: once more, with the output
            note += f"\nYour last report of done FAILED its acceptance command. Fix this, then report done again:\n{t.get('note') or ''}"
        plan = t.get("plan") or ""
        if plan and "PLAN ITEM" not in text:
            note += f"\nPLAN ITEM: {plan}"
        bp = _brief_dir() / f"resume-{t['id']}.md"
        bp.write_text(text + note + "\n", encoding="utf-8")
        wt = Path(t["worktree"])
        st["done"][key] = ctx["stamp"]
        title = jobcard.plain_title(text, t.get("title"))[0] or f"Resume the job {t['id']} that stopped early"
        a = _start(p, "died_restart", key, bp, f"restarted {t['id']} ({t['status']}, {why})", ctx, again=f"keeper resume of {t['id']} ({t['status']})", title=title,
                   worktree=lambda repo, tid, _w=wt: (_w, f"resumed worktree of {t['id']}"))
        if a["ok"]:
            st["restarts"][root] = st["restarts"].get(root, 0) + 1
            m = re.search(r"task (T-\S+) ", a["what"])
            if m:
                st["roots"][m.group(1)] = root
        elif not a.get("capped"):                        # at the daily limit it is said once, not at every pass
            st["done"].pop(key, None)
        out.append(a)
    return out


_plan_id = watch.plan_id


def rule_sent_back(p, cfg, st, ctx):
    """G17.111: a job the reviewer sent back (status failed, verdict send_back) gets ONE more round by itself, with the
    reviewer's finding written into its brief. Read from the ledger on 2026-12-23: 12 jobs ended that way in 21 hours
    and no rule followed them (died_restart takes a failed job only when its acceptance command failed, and only with
    work left in its folder; these folders were gone, their work was on GitHub). Three had no later job at all, one for
    17 hours. Not followed here: a job whose plan row got a later job that runs or ended done (the row filler gives an
    open row out again and names the reviewer's finding), a keeper wake job (one try), a second send-back of the same
    root (said once: Zero reads the finding). It is ordered work that is not finished, so the daily limit of jobs
    nobody asked for does not count it; a full computer makes it wait for the next pass, nothing is dropped."""
    out, limit = [], int(cfg.get("max_rounds", 1))
    for t in list(ctx["led"].values()):
        if t.get("status") != "failed" or t.get("verdict") != "send_back" or t.get("accept_failed") \
                or t.get("on") != "here" or watch.closed(t):
            continue
        ended = watch._t(t.get("reported")) or watch._t(t.get("at"))
        if ctx["now"] - ended > ctx["hours"] * 3600 or watch._followed(t, ctx["led"]):
            continue
        if OWN_TITLE in (t.get("title") or "") or (st.get("own") or {}).get(t["id"], {}).get("rule") == "wake":
            continue
        key = f"sentback:{t['id']}"
        if key in st["done"]:
            continue
        pid = _plan_id(t)
        if pid and any(o["id"] != t["id"] and _plan_id(o) == pid and o.get("status") in ("started", "done")
                       and watch._t(o.get("at")) >= watch._t(t.get("at")) for o in ctx["led"].values()):
            st["done"][key] = ctx["stamp"]                # a later job took the row: it carries the finding
            continue
        why = str(t.get("verdict_why") or "").strip() or "the reviewer gave no reason; read the report"
        root = _root(st, t)
        if limit <= st["restarts"].get(root, 0):           # the rounds this job's first brief already had
            st["done"][key] = ctx["stamp"]
            out.append(_act("sent_back", key, f"{t['id']} was sent back again after its second round: no third by itself, "
                            f"Zero reads the finding ({why[:120]})", False))
            continue
        try:
            text = Path(t["brief"]).read_text(encoding="utf-8").strip()
        except (OSError, KeyError):
            st["done"][key] = ctx["stamp"]
            out.append(_act("sent_back", key, f"{t['id']} was sent back and its brief is gone ({t.get('brief')}): "
                            f"no second round by itself, Zero reads the finding ({why[:120]})", False))
            continue
        where = ", ".join(x for x in (f"pull request {t['pr']}" if t.get("pr") else "",
                                      f"branch {t['branch']}" if t.get("branch") else "") if x)
        note = (f"\n\nROUND 2 (keeper, {ctx['stamp']}): the reviewer sent task {t['id']} back. This is NOT a new job: the "
                "work above was done once and judged unfinished. The first job's folder is gone; its work is on GitHub"
                + (f" ({where})" if where else "") + ". Start from the newest main, read what was merged or pushed, and "
                "repair exactly what the reviewer found. Do not start over, do not widen the job.\n"
                f"THE REVIEWER FOUND:\n{why}\n"
                + (f"THE WHOLE REPORT: {t['note_file']}\n" if t.get("note_file") else "")
                + "Done means: the finding is repaired, proven the way the brief asks, and named in your report.")
        if pid and "PLAN ITEM" not in text:
            note += f"\nPLAN ITEM: {pid}"
        bp = _brief_dir() / f"round2-{t['id']}.md"
        bp.write_text(text + note + "\n", encoding="utf-8")
        st["done"][key] = ctx["stamp"]
        title = jobcard.plain_title(text, t.get("title"))[0] or f"Second round of the job {t['id']} the reviewer sent back"
        a = _start(p, "sent_back", key, bp, f"second round for {t['id']} (the reviewer sent it back: {why[:80]})", ctx,
                   again=f"the reviewer sent {t['id']} back", title=title)
        if a["ok"]:
            st["restarts"][root] = st["restarts"].get(root, 0) + 1
            m = re.search(r"task (T-\S+) ", a["what"])
            if m:
                st["roots"][m.group(1)] = root
        out.append(a)                                     # no free place: _start asks again at the next pass; a named
    return out                                            # refusal is said once (never retried blind)


def rule_waiting_start(p, cfg, st, ctx):
    """Start the jobs that `task start` saved, oldest first, as many as there are free slots in one pass; a job that is still refused never holds up the next. It leaves the list only when it runs,
    or when the ledger says the same brief already ran; every other answer keeps it for the next pass."""
    from . import tasks, waiting
    out = []
    for it in waiting.items():
        name = it.get("title") or it["brief_name"]
        try:
            rec = p.start(it["brief"], **it["args"])
        except (tasks.AlreadyStarted, tasks.AlreadyDone) as e:
            waiting.remove(it["key"])
            out.append(_act("waiting_start", it["key"], f"waiting job {name}: {str(e)[:120]}", False))
            continue
        except Exception as e:  # noqa: BLE001 - still refused: it stays, and the reason is said once
            why = f"{type(e).__name__}: {str(e)[:120]}"
            if it.get("said") != why:
                waiting.said(it["key"], why)
                out.append(_act("waiting_start", it["key"], f"waiting job {name} still waits ({why})", False))
            continue
        ok = rec.get("status") == "started"
        if ok:
            waiting.remove(it["key"])
        out.append(_act("waiting_start", it["key"], f"waiting job {name}: task {rec.get('id')} {rec.get('status')}", ok))
        if ok:
            after_start(p, ctx)                          # the next one is admitted (or refused: "no free slot", it stays)
    return out

def rule_slot_fill(p, cfg, st, ctx):
    from . import slotfill
    if ctx.get("dry"):                               # G19.456 step 5: a dry look starts no job
        return [_act("slot_fill", "dry", "dry run: the slot-fill rule starts nothing", False)]
    return slotfill.rule_slot_fill(p, cfg, st, ctx)

def rule_step_cut(p, cfg, st, ctx):
    from . import stepcut
    return stepcut.rule(p, cfg, st, ctx)

def rule_plan_flip(p, cfg, st, ctx):
    from . import flipship, slotfill
    return flipship.rule(p, cfg, st, ctx, slotfill.rule_plan_flip)

def _brief_rewritten(p, brief, ran):
    """Is the brief file newer than the start of its newest job, as the ledger wrote it, and does none of
    its jobs run? Not the time the pass began: 2026-12-24 three briefs were written one second
    into a pass that started them, and all three looked rewritten."""
    if not ran or any(t.get("status") in tasks.LIVE for t in ran):
        return False
    stamp = max(str(t.get("at") or "") for t in ran)
    bp = Path(str(brief))
    bp = bp if bp.is_absolute() else Path(getattr(p, "repo", ".")) / bp
    try:
        return bp.stat().st_mtime > time.mktime(time.strptime(str(stamp), "%Y-%m-%d %H:%M:%S"))
    except (OSError, ValueError):
        return False


def _leave_queue(p, cfg, brief):
    from . import slotfill
    path = Path(getattr(p, "repo", ".")) / cfg.get("file", "state/coordination/QUEUE.yaml")
    try:
        keep = [x for x in slotfill.read_lines(path) if x != str(brief)]
        path.write_text("".join(f"- {x}\n" for x in keep), encoding="utf-8")
    except OSError:
        pass


def rule_queue_start(p, cfg, st, ctx):
    from . import slotfill
    why = ctx.setdefault("why", [])
    for it in slotfill.norm_queue(p.queue(cfg.get("file", "state/coordination/QUEUE.yaml"))):
        key = f"queue:{it['brief']}"
        name = Path(str(it["brief"])).name
        ran = slotfill.ran_from(ctx["led"], name)
        if key in st["done"]:
            why.append(f"queued {it['brief']}: skipped, already done")
            continue
        if key in st["queue"]:
            refused = str(st["queue"][key]).startswith("refused ")
            if not refused and _brief_rewritten(p, it["brief"], ran):
                # queued again with a new round written in it, and no job of it runs: start again
                why.append(f"queued {it['brief']}: file is newer than its last start, started again")
            elif ran and all(t.get("status") == "done" for t in ran):
                _leave_queue(p, cfg, it["brief"])         # G17.95: its job ended well: the brief leaves the file
                why.append(f"queued {it['brief']}: job done, taken out of the queue")
                continue
            elif ran:                                     # a job of this brief is in the ledger: died_restart owns it
                why.append(f"queued {it['brief']}: skipped, started {st['queue'][key]} (job {ran[-1].get('id')} {ran[-1].get('status')})")
                continue
            elif refused:
                why.append(f"queued {it['brief']}: skipped, {st['queue'][key]}; fix the brief, then `fk queue retry`")
                continue
            st["queue"].pop(key)                          # a new round, or no job ever existed (a cut-off start): try again
        ids = slotfill._row_ids_of_brief(it["brief"])
        busy = [r for r in ids if slotfill._live(ctx["led"], r) or slotfill.ledger_jobs(ctx["led"], r) and any(
            t.get("status") == "started" for t in slotfill.ledger_jobs(ctx["led"], r))]
        if busy:
            why.append(f"queued {it['brief']}: skipped, row {', '.join(busy)} already runs")
            continue
        ok, why_no = p.admit(ctx["led"], it.get("on", it.get(True)))
        if not ok:
            ctx["retry"].append(key)
            return [_act("queue_start", key, f"queued {it['brief']}: no free slot ({why_no[:100]})", False)]
        bp = Path(it["brief"])
        bp = bp if bp.is_absolute() else Path(getattr(p, "repo", ".")) / bp
        a = _start(p, "queue_start", key, bp, f"started queued brief {it['brief']}", ctx, on=it.get("on", it.get(True)), title=it.get("title"),
                   **({"plan": it["plan"]} if it.get("plan") else {}))
        if a.get("capped"):
            why.append(f"queued {it['brief']}: waits, daily limit of unasked jobs used; tried again next tick")
            ctx["retry"].append(key)
            return [a]
        if a["ok"]:
            st["queue"][key] = ctx["stamp"]
        elif "not started" in a["what"]:                 # a refusal is remembered with its reason, said every tick, never retried blind
            st["queue"][key] = "refused " + a["what"].split("not started", 1)[1].strip(" ()")[:120]
        return [a]                                        # one per tick: the router sees the new job next time
    return []


def rule_silent_child(p, cfg, st, ctx):
    """A worker holding an order from Zero that went quiet, or reported `rotating`: Zero is woken (room + hook file)."""
    after = float(cfg.get("silent_after_min", 30)) * 60
    for station, rec in p.stations().items():
        o = rec.get("order")
        if not o or o.get("closed"):
            continue
        rep = rec.get("report") or {}
        if rep.get("status") == "done":
            continue
        if rep.get("status") == "rotating":
            brief = rep.get("brief") or "(no brief found: `fieldkit rotate handover` was not run)"
            ctx["wake"].append({"key": f"rotating:{station}:{o['id']}", "state": "ROTATING",
                                "line": f"{station} is rotating (order {o['id']}: {str(o.get('objective'))[:80]}); successor brief {brief}",
                                "next": f"start the visible successor from {brief} (start_session user_asked, fresh; never a card, never headless): "
                                        "budget.py WHY_VISIBLE"})
            continue
        last = max(float(rec.get("last") or 0), float(rec.get("room_last") or 0), float(rep.get("at") or 0), float(o.get("at") or 0))
        if ctx["now"] - last < after or p.has_wait(station):
            continue
        words = (rep.get("text") or "(no report yet)")[:120]
        ctx["wake"].append({"key": f"silent:{station}:{o['id']}", "state": "SILENT",
                            "line": f"{station} silent since {time.strftime('%H:%M', time.localtime(last))}, last words: {words}",
                            "next": f"fieldkit zero send --to {station} \"status?\"; if no answer, start its relief"})
    return []


def rule_prompt_hung(p, cfg, st, ctx):
    """A Fieldkit program waiting at --More-- with no console is proof nobody can press a key: stop it by PID, log the
    proof, tell Zero once. Proof only, never age (an old process that is not proven hung is left alone)."""
    from .. import hung
    found = (getattr(p, "hung_scan", None) or hung.scan)()
    if not found:
        return []
    done = (getattr(p, "hung_stop", None) or hung.stop)(found)
    for h in done:
        ctx["wake"].append({"key": f"hung:{h['pid']}", "state": "HUNG",
                            "line": f"stopped pid {h['pid']}: {h['proof']}" + (" (old code)" if h.get("stale") else ""),
                            "next": "none: the next tick starts it again with the current code"})
    return [_act("prompt_hung", f"hung:{h['pid']}", f"stopped pid {h['pid']}: {h['proof']}", bool(h.get("stopped"))) for h in done]

WAKE_URGENCY = ("RED", "FAILED", "HUNG", "STALLED", "UNHANDLED", "DIED", "SILENT", "ROTATING", "GHOST", "STALE")
WAKE_LINES = 4   # Cowan 2001: Zero holds four things; the rest is counted, never dropped (the next tick says what stays open)


def _wake_note(new):
    """Pure: the one sorted note to Zero, most urgent first, at most WAKE_LINES findings, each cut at 140 characters.
    A finding marked `whole` comes first and is not cut: the failed jobs of main are a list Zero must read to its end
    (G19.174). The rest is counted in the last words (G19.233)."""
    rank = lambda f: (not f.get("whole"), WAKE_URGENCY.index(f["state"]) if f.get("state") in WAKE_URGENCY else len(WAKE_URGENCY))  # noqa: E731
    ordered = sorted(new, key=rank)
    first = ordered[:WAKE_LINES]
    more = len(ordered) - len(first)
    return "WAKE (keeper): " + " | ".join(f["line"] if f.get("whole") else f["line"][:140] for f in first) \
        + (f" | +{more} more stay queued in state/keeper" if more else "")


def _ended_by_job(f, cfg):
    """G19.524: an unhandled job that the headless wake job ends (its state is in cfg states): Zero is not told of it."""
    return f["state"] == "UNHANDLED" and "UNHANDLED" in (cfg.get("states") or ())


def _unsaid(found, cfg):
    """G19.524: the keys of the findings a job ends: the room line does not name them."""
    return [f["key"] for f in found if _ended_by_job(f, cfg)]


def _zero_poke(p, new, cfg):
    """G19.524: the call that tells Zero, or None. Findings a headless wake job ends are not said."""
    told = [f for f in new if not _ended_by_job(f, cfg)]
    send = getattr(p, "wake_zero", None)
    return (lambda: send(_wake_note(told))) if send and told else None


def rule_wake(p, cfg, st, ctx):
    """Whatever a rule could not decide, plus watch's findings no rule handled. Said at once; a headless job when old."""
    out, found = [], list(ctx["wake"])
    handled = {a["key"].split(":", 1)[1] for a in ctx["actions"] if a["rule"] == "died_restart"}
    for f in ctx["watch"]:
        if f["state"] == "UNREAD" or f["id"] in handled or (f["state"] in ("DIED", "UNHANDLED") and ctx["led"].get(f["id"], {}).get("status") in ("died", "blocked") and f"restart:{f['id']}" in st["done"]):
            continue
        found.append({"key": f"{f['state'].lower()}:{f['id']}", "state": f["state"], "line": f["line"], "next": f["next"]})
    keys = {f["key"] for f in found}
    st["wake"] = {k: v for k, v in st["wake"].items() if k in keys}          # a finding that went away is forgotten
    new = [f for f in found if f["key"] not in st["wake"]]
    for f in found:
        st["wake"].setdefault(f["key"], ctx["now"])
    if new and not ctx["dry"]:
        with contextlib.suppress(Exception):
            p.watch_act([{"state": f["state"] if f["state"] in ("UNHANDLED", "DIED", "STALLED") else "STALLED", "id": f["key"],
                          "line": f["line"], "next": f["next"]} for f in found], ctx["led"],
                        unsaid=_unsaid(found, cfg))  # G19.524: the room line names what Zero is told
        out += [_act("wake", f["key"], "needs a model, said in the room and Zero's hook file: " + f["line"][:160]) for f in new]
        # G19.524: an unhandled job is ended by the headless wake job below (wakes.yaml ends_by: job): no line to Zero for it
        poke = _zero_poke(p, new, cfg)  # item 3: a hook file is read only when Zero takes a turn; the net note starts one
        if poke:
            try:
                poke()
            except Exception as e:  # noqa: BLE001 - no Zero on the net: said once; the headless job below is the real waker
                out.append(_act("wake", "poke:" + new[0]["key"], f"Zero could not be reached ({type(e).__name__}: {str(e)[:80]}): "
                                "a headless job starts when the finding is old enough", False))
    after = float(cfg.get("headless_after_min", 45)) * 60
    red_after = float(cfg.get("red_after_min", 5)) * 60  # item 3: a red PR waits one keeper tick for Zero, then the keeper acts
    day = _wake_day(cfg, st, ctx, out)
    spent = sum(1 for v in st["woken"].values() if ctx["now"] - (watch._t(v) or 0) < 86400)
    for f in found:
        age = ctx["now"] - st["wake"][f["key"]]
        if f["key"].startswith(("rotating:", "silent:", "stale:", "approved:")):
            continue                                      # Zero decides these: a visible successor, never a headless model (WHY_VISIBLE)
        red = f["key"].startswith("red-")                 # a red PR is plan work: sooner, and outside the daily cap
        if age < (red_after if red else after) or f["key"] in st["woken"]:
            continue
        if own_job(st, ctx["led"].get(f["key"].split(":", 1)[-1])):
            st["woken"][f["key"]] = "own job"             # said above; a job about a job about a job is the loop
            continue
        states = cfg.get("states")                        # owner 2026-12-15 (inbox 532): only alarms that block work start a job
        if states is not None and f["state"] not in states:
            continue                                      # said above; an information-only alarm waits for Zero
        if _last_place_for_main(st, ctx, int(cfg.get("reserve_for_main_red", 0))):
            out.append(_act("wake", f["key"], f"main is red: the last model job of the day is kept for its fix; {f['key']} stays for Zero", False))
            continue                                      # not marked woken: it may start once main is green again
        if spent >= day and not red:                      # a model costs money: the cap is per day, the rest stays said, not started
            out.append(_act("wake", f["key"], f"{day} headless wake jobs in 24 h: {f['key']} stays for Zero or the owner", False))
            st["woken"][f["key"]] = "capped"
            st.setdefault("capped_at", {})[f["key"]] = ctx["now"]
            continue
        a = _wake_job(p, cfg, st, ctx, f, age, red)
        spent += int(not red and not a.get("unproven"))
        out.append(a)
    return out


def _wake_job(p, cfg, st, ctx, f, age, red):
    """Write the brief of one finding and ask for its job. A fault not proven, or over the limit, is asked again in 24 hours."""
    bp = _brief_dir() / f"wake-{re.sub(r'[^A-Za-z0-9._-]+', '_', f['key'])}.md"
    bp.write_text(f"# Decide what only a model can: {f['key']}, generated by the keeper\n\n"
                  f"Nobody acted for {int(age / 60)} minutes on this finding:\n\n{f['line']}\n\nSuggested next step: {f['next']}\n\n"
                  "Do the smallest thing that moves the work on (or park it with the reason), then `fieldkit task report` your result.\n"
                  f"PLAN ITEM: {cfg.get('plan', 'P9')}\n", encoding="utf-8")
    a = _start(p, "red_fix" if red else "wake", f["key"], bp, f"woke a headless {cfg.get('model', 'sonnet')} job for {f['key']}", ctx,
               facts=f, model=cfg.get("model", "sonnet"))
    st["woken"][f["key"]] = "capped" if a.get("capped") else ctx["stamp"]
    if a.get("capped"):
        st.setdefault("capped_at", {})[f["key"]] = ctx["now"]
    return a


def rule_self_repair(p, cfg, st, ctx):
    """The person is told what the keeper started by itself, why, and how it ended (selfrepair.yaml holds the words). The
    line wakes the chat window (zero/listen.py), at most twice for each job."""
    from . import selfrepair
    lines = selfrepair.round_end(ctx["led"])
    return [_act("self_repair", "told", f"woke Zero: {selfrepair.TOLD} (`fk rsi repairs`)")] if lines else []


def _wake_day(cfg, st, ctx, out):
    """G19.263: the daily wake limit (a missing key means none (fail closed), said once per pass) and the reopening of
    findings capped more than 24 h ago: a cap queues a finding for the next window, it never drops it."""
    if "max_per_day" in cfg:
        day = int(cfg["max_per_day"])
    else:
        day = WAKE_PER_DAY_DEFAULT
        out.append(_act("wake", "config", f"max_per_day is missing in keeper.yaml: using the default {day}: no headless wake job starts until it is set", False))
    at = st.setdefault("capped_at", {})
    for k in [k for k, v in st["woken"].items() if v == "capped" and ctx["now"] - at.get(k, 0) >= 86400]:
        del st["woken"][k]
        at.pop(k, None)
    return day


def _last_place_for_main(st, ctx, reserve):
    """True while main is red and starting one more unasked job would leave fewer than `reserve` of the shared daily
    limit (model_jobs_per_day) for main's fix. Owner 2026-12-15, inbox 532: a red main comes before every alarm."""
    if reserve <= 0 or (st.get("main") or {}).get("state") != "red":
        return False
    own, limit = ctx.get("own") or {}, int(ctx.get("model_jobs_per_day", MODEL_JOBS_PER_DAY))
    spent = sum(1 for r in own.values() if r.get("rule") in UNASKED and ctx["now"] - r.get("at", 0) < 86400)
    return spent + 1 > limit - reserve


def _unnamed_approved(p, items, st, ctx):
    """G19.550 step 3: approved, old, and no plan row names it: counted in the state and said by name."""
    texts = getattr(p, "plan_row_texts", None)
    if not texts:
        return
    from . import approvedgap
    gap = approvedgap.unnamed(items, texts(), ctx["now"], since=lambda i: watch._t(i.get("approved_at")) or watch._t(i.get("added")))
    st["unnamed_approved"] = gap
    for n in gap:
        ctx["wake"].append({"key": f"approved-unnamed:{n}", "state": "APPROVED", "line": f"inbox {n} APPROVED and no plan row names it",
                            "next": f"write a plan row that names inbox {n}, or `fieldkit inbox done {n} NOTE`"})


def rule_notice_pairs(p, cfg, st, ctx):
    """G19.558 step 2: two records that disagree, found in the keeper's pass with no model and no new question to GitHub.
    The merged pull requests come from the kept copy (prmirror, cfg slug); the open and ended jobs from Zero's anchor
    ledger; the rows from the row files. Each pair found opens its mistake record once (notice.record)."""
    from ..method import notice
    from ..core.rulesroot import rules_root
    slug = str(cfg.get("slug") or "")
    if not slug:
        return [_act("notice_pairs", "slug", "no slug in keeper.yaml: merged-pull-request pairs not read", False)]
    root = rules_root(Path(__file__).resolve().parents[2])
    found = _notice_kept(root, slug)
    opened = notice.record(found)
    # ok: a pair found is the rule working. ok False reads as "the rule failed" (cookbook/watch.failing_rules).
    return [_act("notice_pairs", f["id"], f["what_happened"]) for f in found if f["id"] in opened]


def _notice_kept(root, slug):
    """The pairs, worked out again only when a row file, a merge, the anchor or a job list changed."""
    from ..method import notice
    from ..zero import anchor
    from . import filekept, tasks
    rows = Path(root) / "docs" / "plan" / "rows"
    merged = _merged_in_copy(slug)                   # the copy's file is new in every round, what it says about merges is not
    files = [__file__, notice.__file__, anchor.__file__, anchor.folder() / "ledger.json", rows,
             *sorted(rows.glob("*.md")), *tasks.ledger_files()]
    return filekept.ask(f"notice_pairs:{slug}", files, lambda: _notice_findings(notice.rows_of(root), merged), beside=merged)


def _merged_in_copy(slug):
    """Pull request numbers the kept copy of `slug` says are MERGED (no question to GitHub)."""
    from . import prmirror
    return {n for n, state in prmirror.kept(slug).states().items() if state == "MERGED"}


def _notice_findings(rows, merged):
    """The two pair kinds, from the row states, the merged set and Zero's anchor ledger."""
    from ..method import notice
    from ..zero import anchor
    data = anchor.load()
    ended = [k for k, v in (data.get("job") or {}).items()
             if str(v.get("state") or "").split(" ")[0].rstrip(":;,.").lower() in anchor.ENDED]
    open_ids = list(anchor.open_jobs(anchor.jobs(data, {})).keys())
    return notice.merged_waiting(rows, merged) + notice.job_closed_open(open_ids, ended)


def rule_approved_stale(p, cfg, st, ctx):
    """An inbox item the owner APPROVED and nobody marked done after after_h hours becomes a Zero job (anchor ledger,
    with a brief) and one net note to Zero. 2026-12-10: items 414 and 415 were approved, had no command, so `a` ran
    nothing and no one owned them. A note that cannot be sent is tried again at the next pass; never a headless model."""
    read = getattr(p, "approved_inbox", None)
    if not read:
        return []
    out, items = [], read()
    waiting = {f"approved:{it['n']}" for it in items}
    for key in [k for k in st["done"] if k.startswith("approved:") and k not in waiting]:
        p.zero_job_done(int(key.split(":", 1)[1]))        # the item was closed: so is Zero's job
        st["done"].pop(key)
    after = float(cfg.get("after_h", 1)) * 3600
    for it in items:
        since = watch._t(it.get("approved_at")) or watch._t(it.get("added"))
        if not since or ctx["now"] - since < after:
            continue
        n, key = it["n"], f"approved:{it['n']}"
        bp = _brief_dir() / f"approved-{n}.md"
        line = f"inbox {n} APPROVED and not done for {int((ctx['now'] - since) / 3600)} h: {it.get('title', '')[:100]}"
        ctx["wake"].append({"key": key, "state": "APPROVED", "line": line,
                            "next": f"give {bp} to a session, then `fieldkit inbox done {n}`"})
        if key in st["done"]:
            continue
        bp.write_text(f"# Do inbox item {n}, which the owner approved: {it.get('title', '')}\n\n{it.get('why', '')}\n\n"
                      + (f"Command: `{it['command']}`\n" if it.get("command") else "The item has no command: do what it describes.\n")
                      + f"When it is done and checked, run `fieldkit inbox done {n}`.\nPLAN ITEM: {cfg.get('plan', 'P59')}\n",
                      encoding="utf-8")
        ok, msg = p.zero_job(n, str(bp), line)
        if ok:
            st["done"][key] = ctx["stamp"]
        out.append(_act("approved_stale", key, line + (": Zero job recorded, note sent" if ok else f": note NOT sent ({msg[:80]})"), ok))
    _unnamed_approved(p, items, st, ctx)
    return out


def _permanence_again(st, ctx):
    """No new scan to read: what the last one found is said again, so no finding is dropped."""
    ctx["wake"].extend(dict(w) for w in st.get("permanence_wake") or [])
    return []


def rule_permanence(p, cfg, st, ctx):
    """UNPUSHED or UNMERGED work older than stale_after_h (fieldkit/lifecycle/permanence.py): said in the room and in
    Zero's hook file, so Zero finishes it ("not mine" is no outcome). Never a headless model, never an action."""
    from . import permanence
    hours = float(cfg.get("stale_after_h", permanence.STALE_HOURS))
    # G18.71: the scan took 28-74 s and found nothing new in 11 of 12 passes: it runs every every_min minutes; between
    # scans the entries of the last one are said again from the state file, so no finding is dropped.
    last = st.get("permanence_scanned_at")       # none yet: the first pass scans, whatever the clock says
    if last is not None and ctx["now"] - last < float(cfg.get("every_min", 30)) * 60:
        return _permanence_again(st, ctx)
    scan = getattr(p, "permanence", None) or (lambda now: permanence.scan(now=now, keeper=True))
    findings = scan(now=ctx["now"])
    if findings is None:                         # its own process is still reading: the last findings are said again
        return _permanence_again(st, ctx)
    wake = []
    for f in permanence.stale(findings, hours):
        key = f"stale:{f['kind'].lower()}:{Path(f['root']).name}:{f['branch']}"
        wake.append({"key": key, "state": f["kind"], "line": f"{f['kind']} {f['age_h']} h old: {f['root']} [{f['branch']}] {f['detail']}",
                     "next": f["next"]})
    st["permanence_scanned_at"] = ctx["now"]
    st["permanence_wake"] = wake
    ctx["wake"].extend(dict(w) for w in wake)
    return []


def _one_folder_each(folders):
    """-> the folders, each repository once: a work folder shares its list of work folders with the main checkout, and the
    folder check walked that whole list twice (2026-12-30: 57 `git status` in one round, 19 processor seconds)."""
    from ..core import installed
    first = {}
    for f in folders:
        first.setdefault(os.path.normcase(str(installed.common_of(f) or f)), f)
    return list(first.values())


def own_turn(ctx, name):
    """One chore a round: the parts that run now and then once met in one round (2026-12-31: three of them, 12 seconds of a
    2010 processor where a round without them is 4). The first that is due has the round; another stays due for the next."""
    return ctx.setdefault("chore", name) == name


def _has_its_turn(cfg, st, ctx, name):
    """True when this job of every `every_h` hours is due and no other chore has the round."""
    last = float((st.get("done") or {}).get(f"{name}_at") or 0)
    rests = last and ctx["now"] - last < float(cfg.get("every_h", 24)) * 3600
    return not rests and own_turn(ctx, name)


TIDY_FOLDERS = 2   # work folders read in one round: one `git status` is 0.4 s of a 2010 processor (measured 2026-12-31, 30 folders 11.3 s)


TIDY_AGAIN_S = 7 * 86400   # a still work folder is read again after a week: an edit git was not told of is said within the "older than a week" the folder clean-up works with (not measured)


def _tidy_start(repos, known, now):
    """A new walk: a folder that stood still since it was read keeps its answer, the others are read. A folder git no longer
    lists is dropped, so the record stays as long as the list."""
    from ..tidy import inventory
    listed = [f for repo in repos for f in inventory.folders(repo)]
    kept = {f: known[f] for f in listed
            if f in known and now - known[f][1] < TIDY_AGAIN_S and not inventory.moved_since(f, known[f][1])}
    return {"left": [f for f in listed if f not in kept], "read": kept}


def _tidy_keep(st, read):
    """The walk is over: keep each answer with its time. -> {folder: number of changed paths}."""
    before = (st.get("done") or {}).get("tidy_status_at") or 0      # a plain number: a walk begun by 0.12.8, after this moment
    st["tidy_known"] = {f: v if isinstance(v, list) else [v, before] for f, v in read.items()}
    return {f: v[0] for f, v in st["tidy_known"].items()}


def _tidy_walk(st, repos, now):
    """Read the next work folders. -> {folder: number of changed paths} once all were read, else None: the next round goes on.
    What was read stays in `tidy_known` as [number, when]: 358 folders at two a round were 15 hours for a look that is due
    every two, so every round paid for two reads and the look never rested (2026-12-31)."""
    from ..tidy import inventory
    walk = st.get("tidy_walk") or _tidy_start(repos, st.get("tidy_known") or {}, now)
    turn, walk["left"] = walk["left"][:TIDY_FOLDERS], walk["left"][TIDY_FOLDERS:]
    for folder in turn:
        with contextlib.suppress(inventory.Unverified):        # not readable now: the snapshot asks it again and says why
            walk["read"][folder] = [inventory.dirty(folder), now]
    st["tidy_walk"] = walk if walk["left"] else {}
    return None if walk["left"] else _tidy_keep(st, walk["read"])


def _tidy_reports(st, now):
    """-> one report per repository, or None while work folders are still to be read."""
    from ..core import sync
    from ..tidy import cli as tidy_cli, inventory as tidy_inv
    repos, reports = _one_folder_each(sync.repos()), []
    read = _tidy_walk(st, repos, now)
    if read is None:
        return None
    for repo in repos:
        try:
            data = tidy_inv.snapshot(repo, counted=read)
            reports.append({"repo": str(repo), "verdict": tidy_cli.headline(data["open"]), "open": data["open"]})
        except Exception as exc:  # noqa: BLE001
            reports.append({"repo": str(repo), "verdict": "TIDY 1 open", "open": [f"NOT VERIFIED: {exc}"]})
    return reports


def rule_tidy(p, cfg, st, ctx):
    """Run `fieldkit tidy status` every every_h hours and tell Zero when anything is stale. Never mutates."""
    every_s = float(cfg.get("every_h", 2)) * 3600
    last = float((st.get("done") or {}).get("tidy_status_at") or 0)
    if last and (ctx["now"] - last) < every_s:
        return []
    fn = getattr(p, "tidy_status", None)
    reports = fn() if fn else _tidy_reports(st, ctx["now"])
    if reports is None:
        return []                                        # more folders to read: the next round goes on
    st.setdefault("done", {})["tidy_status_at"] = ctx["now"]
    for rep in reports or []:
        verdict = rep.get("verdict") or ""
        if verdict and verdict != "TIDY OK":
            repo_path = str(rep.get("repo") or p.repo)
            name = Path(repo_path).name
            detail = "; ".join((rep.get("open") or [])[:3])
            ctx["wake"].append({
                "key": f"tidy:{name}",
                "state": "STALE",
                "line": f"{verdict} in {name}: {detail}" if detail else f"{verdict} in {name}",
                "next": f'fieldkit tidy plan --repo "{repo_path}"',
            })
    return []


def rule_price_check(p, cfg, st, ctx):
    """P78: once a day compare the price table's dates with the 30-day limit (profiles.check_prices) and tell Zero once per
    finding, so it becomes a plan row. Reads only; a price is never changed here (a person re-reads the official page)."""
    if not _has_its_turn(cfg, st, ctx, "price_check"):
        return []
    st.setdefault("done", {})["price_check_at"] = ctx["now"]
    from . import profiles
    for i, text in enumerate(profiles.check_prices()):
        ctx["wake"].append({"key": f"price:{i}:{text[:60]}", "state": "STALE", "line": f"model price: {text}",
                            "next": "fk profile check   (then add a plan row to re-read the page)"})
    from ..tokens import session_cost
    said = st.setdefault("done", {}).setdefault("unpriced_said", {})        # said once per name; forgotten only when a price row exists
    now_unpriced = session_cost.unpriced_models_since(24)
    # a row in another provider's table, or for another date or speed, does not price this name: still unpriced = still said
    for name in [n for n in said if n not in now_unpriced and session_cost.has_price_row(n)]:
        del said[name]
    for name in now_unpriced:                                # a new model name runs under its upper bound until a row exists
        if name in said:
            continue
        said[name] = ctx["now"]
        ctx["wake"].append({"key": f"unpriced:{name}", "state": "STALE",
                            "line": f"model {name} has no price yet: its calls count at the dearest row of the provider's table",
                            "next": "re-read the provider's price page, add the row to fieldkit/tokens/prices.json"})
    return []


def rule_inbox_clean(p, cfg, st, ctx):
    """Clean the link inbox, the done owner items and the room log once a day (peers/link_clean.py): read notes only,
    moved to an archive, never deleted; an unread note or an open owner item is never touched."""
    if not _has_its_turn(cfg, st, ctx, "inbox_clean"):
        return []
    st.setdefault("done", {})["inbox_clean_at"] = ctx["now"]
    from ..peers import link_clean
    rows = link_clean.run_all(int(cfg.get("days", 14)), apply=True)
    moved = sum(r.get("old", 0) + r.get("duplicates", 0) for r in rows)
    return [_act("inbox_clean", "inbox_clean", "; ".join(link_clean.lines(rows))[:300], True)] if moved else []


def rule_device_pending(p, cfg, st, ctx):
    """A release step skipped because its one device was off (fieldkit/cookbook/pending.py): when the device answers,
    start ONE headless job that finishes it (build, verify, upload, SUMS, page note). Said once; a waiting device is
    never an error and never expires (long horizon)."""
    from ..cookbook import pending
    ready = [i for i in pending.open_items() if pending.probe(i)]
    if not ready:
        return []
    item = ready[0]                       # one job per tick; the others wait for the next tick (a Mac builds one thing at a time)
    brief = Path(pending.folder()) / f"{item['id']}.brief.md"
    brief.write_text("# " + item["brief"] + "\n\nDevice: " + item["device"] + " answers now. Build the package, verify it "
                     "(starts, no dyld error, minimum OS 10.13), upload it to the same release, update SHA256SUMS, and remove the "
                     "page note (" + item["note"] + "). When done, set the pending item " + item["id"] + " to done." + "\n", encoding="utf-8")
    r = fkproc.run([sys.executable, "-m", "fieldkit", "task", "start", str(brief)], capture_output=True, text=True, timeout=120)
    ok = r.returncode == 0
    if ok:
        pending.mark(item["id"], "started", item["note"])
    return [_act("device_pending", item["id"], f"{item['device']} answers: finishing job {'started' if ok else 'FAILED to start (retry next tick)'}", ok)]


def rule_progress(p, cfg, st, ctx):
    """Is the plan shrinking or growing (fieldkit plan progress)? Refreshed each tick; said in the room, so Zero sees it,
    when the numbers changed and at most every every_h hours."""
    read = getattr(p, "progress", None)
    last = st.get("progress") or {}
    if ctx["now"] - float(last.get("read") or last.get("at") or 0) < float(cfg.get("every_h", 1)) * 3600:
        return []                                        # read less than every_h ago: the plan costs seconds to read
    if not own_turn(ctx, "progress"):
        return []
    line = read() if read else ""
    if not line:
        return []
    if last.get("line") == line:                         # nothing new to say, but it was read: the next look is in every_h
        st["progress"] = dict(last, read=ctx["now"])
        return []
    st["progress"] = {"line": line, "at": ctx["now"]}
    return [_act("progress", "progress", line)]


def rule_roadmap(p, cfg, st, ctx):
    """G17.34: refresh each roadmap page of state/roadmaps.yaml that is older than every_min (15). Reads only (git, `gh pr list`,
    plan rows); no model. A page that could not be refreshed carries its own "NOT REFRESHED since" line, and is said once here."""
    from ..roadmap import cli as roadmap
    out = []
    for r in roadmap.tick(now=ctx["now"]):
        if r["refreshed"] and r["stale"] and st.setdefault("roadmap", {}).get(r["job"]) != "stale":
            out.append(_act("roadmap", r["job"], f"roadmap {r['job']}: NOT REFRESHED (first line of {r['out']} says why)", False))
        if r["refreshed"]:
            st.setdefault("roadmap", {})[r["job"]] = "stale" if r["stale"] else "ok"
    return out


def rule_pr_events(p, cfg, st, ctx):
    """G11.42: each dispatcher hold, red and merge reaches its PR's owner once (prwake.py)."""
    from . import prwake
    return prwake.rule_pr_events(p, cfg, st, ctx)


def rule_zero_heartbeat(p, cfg, st, ctx):
    """G11.42: Zero is woken once for a merge stall or for finished jobs (prwake.py)."""
    from . import prwake
    return prwake.rule_zero_heartbeat(p, cfg, st, ctx)


def rule_kpi(p, cfg, st, ctx):
    from ..github import kpi          # G12.2: a detached `fk kpi --compute` when the saved answer is old
    return kpi.rule_kpi(p, cfg, st, ctx)


def rule_ci_reuse(p, cfg, st, ctx):
    """G12.4: reuse 0 on 3 re-pushed PR runs in a row, for a reason other than 'sources changed': one alarm to Zero
    per reason (method/cireuse.py). Reads only; no model; no time limit."""
    from ..method import cireuse
    return cireuse.rule_ci_reuse(p, cfg, st, ctx)


def rule_goals(p, cfg, st, ctx):
    """G19.551: the project's live goal number for the prompt hook, a reached goal filed as a floor, one alarm per floor
    that fell (method/projectgoal.py). Reads files in this process; no program, no model."""
    from ..method import projectgoal
    return projectgoal.rule_goals(p, cfg, st, ctx)


def rule_milestone_aar(p, cfg, st, ctx):
    """G15.47: a draft after-action review at each milestone; said once in Zero's hook file; no model (aarwake.py)."""
    from . import aarwake
    return aarwake.rule_milestone_aar(p, cfg, st, ctx)


def rule_main_red(p, cfg, st, ctx):
    """G3: a red main gets one fix job that names the merges (method/mainred.py)."""
    from ..method import mainred
    return mainred.rule_main_red(p, cfg, st, ctx)


def rule_enforcement(p, cfg, st, ctx):
    """G15.4: every tick, did each enforcement the keeper owns really happen? The cookbook audit must pass and no rule's
    last journal line may be a failure; each finding is said once by the wake rule (cookbook/watch.py). Reads only."""
    from ..cookbook import audit, watch
    rules = cfg_rules(cfg)
    res = audit.kept(rules)
    enabled = {k for k, v in rules.items() if not isinstance(v, dict) or v.get("enabled", True)}
    ctx["wake"] += watch.findings(watch.tail(state_dir() / "keeper.jsonl"), res, enabled, st.get("rule_fails"))
    return []


def cfg_rules(cfg):
    """The whole rule table. A round hands a rule only its own block (rc), so that one reads keeper.yaml."""
    return cfg.get("rules") or load()["rules"]


#: the rule table: name (keeper.yaml) -> function. Order matters: the wake rule runs last and reads what the others left.
# The order is the priority. A red main first, then the jobs already ordered: they stood 20th, so a free slot stayed empty
# for 18 minutes while the pass looked after everything else (2026-12-22).
def rule_launcher_missing(p, cfg, st, ctx):
    """G19.238: a launcher (fk, fieldkit, pfind) missing with its .held copy beside it is said ONCE as an inbox item per
    missing set; the set is remembered in st, so an unchanged state is never written again."""
    from ..autopilot import inbox
    from ..core import launcher_guard
    lines = launcher_guard.held_problems()
    key = "|".join(lines)
    if key == st.get("launcher_missing", ""):
        return []
    st["launcher_missing"] = key
    if not lines:
        return []
    inbox.add("A launcher is missing from the Python scripts folder", "\n".join(lines),
              lines[0].split("Fix: ", 1)[-1], kind="hardline")
    return [_act("launcher_missing", "launcher_missing", lines[0])]


RULES = {
    "main_red": rule_main_red,
    "waiting_start": rule_waiting_start,
    "batch_join": rule_batch_join,
    "dead_jobs": rule_dead_jobs,
    "plan_flip": rule_plan_flip,
    "step_cut": rule_step_cut,
    "job_truth": rule_job_truth,
    "master_copy": rule_master_copy,
    "installed_sync": rule_installed_sync,
    "stale_checkout": rule_stale_checkout,
    "timer_failed": rule_timer_failed,
    "job_folders": rule_job_folders,
    "job_needs": rule_job_needs,
    "kpi": rule_kpi,
    "goals": rule_goals,
    "ci_reuse": rule_ci_reuse,
    "throughput": rule_throughput,
    "start_pending": rule_start_pending,
    "train_run": rule_train_run,
    "behind_update": rule_behind_update,
    "combo_guard": rule_combo_guard,
    "clean_merge": rule_clean_merge,
    "ready_done": rule_ready_done,
    "red_fix": rule_red_fix,
    "died_restart": rule_died_restart,
    "sent_back": rule_sent_back,
    "queue_start": rule_queue_start,
    "slot_fill": rule_slot_fill,
    "silent_child": rule_silent_child,
    "prompt_hung": rule_prompt_hung,
    "approved_stale": rule_approved_stale,
    "notice_pairs": rule_notice_pairs,
    "permanence": rule_permanence,
    "pr_events": rule_pr_events,
    "zero_heartbeat": rule_zero_heartbeat,
    "settings_doctor": rule_settings_doctor,
    "push_retry": rule_push_retry,
    "base_waits": rule_base_waits,
    "gaps": rule_gaps,
    "half_written": rule_half_written,
    "own_load": rule_own_load,
    "held_builds": rule_held_builds,
    "mandate_ask": rule_mandate_ask,
    "place_day": rule_place_day,
    "lost_prs": rule_lost_prs,
    "launcher_missing": rule_launcher_missing,
    "ci_orphans": rule_ci_orphans,
    "held_ci": rule_held_ci,
    "park_ends": rule_park_ends,
    "tidy": rule_tidy,
    "inbox_clean": rule_inbox_clean,
    "device_pending": rule_device_pending,
    "price_check": rule_price_check,
    "roadmap": rule_roadmap,
    "progress": rule_progress,
    "milestone_aar": rule_milestone_aar,
    "enforcement": rule_enforcement,
    "wake": rule_wake,
    "self_repair": rule_self_repair,       # last: it tells the person what this round started by itself
}


def is_open(p, cfg, led, prs, st):
    """Is anything open: a running task, a PR of a mandate branch not parked, an unstarted queue item?"""
    if any(t.get("status") in ("started", "waiting-auth") for t in led.values()):
        return True
    if any(not pr.get("isDraft") and pr["headRefName"].startswith(BRANCHES) and not p.parked(pr["headRefName"]) for pr in prs):
        return True
    if (cfg["rules"].get("silent_child") or {}).get("enabled"):
        with contextlib.suppress(Exception):
            if any(r.get("order") and not r["order"].get("closed") and (r.get("report") or {}).get("status") != "done"
                   for r in p.stations().values()):
                return True                                # a worker holds an order from Zero: keep watching it
    if (cfg["rules"].get("approved_stale") or {}).get("enabled"):
        with contextlib.suppress(Exception):
            if p.approved_inbox():
                return True                                # approved, not done: the clock is running
    main = st.get("main") or {}
    if (cfg["rules"].get("main_red") or {}).get("enabled") and (main.get("pending") or main.get("state") == "red"):
        return True                                        # the full suite runs on main after the merge: watch it end
    if (cfg["rules"].get("waiting_start") or {}).get("enabled"):
        from . import waiting
        if waiting.items():
            return True                                    # a saved job: the timer stays until it has started
    q = cfg["rules"].get("queue_start") or {}
    if q.get("enabled"):
        from . import slotfill
        if any(f"queue:{i['brief']}" not in st["queue"] for i in slotfill.norm_queue(p.queue(q.get("file", "state/coordination/QUEUE.yaml")))):
            return True
    if (cfg["rules"].get("slot_fill") or {}).get("enabled"):
        with contextlib.suppress(Exception):
            from . import slotfill
            return bool(slotfill.startable(p.plan_rows()))        # open plan rows: the timer stays until the plan is done
    return False


ALARM_AFTER_S = 600  # not measured (G19.250); the alarm only speaks, it stops no work; config key slots_alarm_s


def alarm_file():
    return state_dir() / "slots-alarm.json"


def slots_alarm_text():
    """-> the standing alarm line (slots empty while work exists), or '' (read by `fk gh findings`, Zero's hook, sitrep)."""
    try:
        return json.loads(alarm_file().read_text(encoding="utf-8")).get("line", "")
    except (OSError, ValueError):
        return ""


ALARM_ACT_S = 3600      # one repeat of the empty-pool note (slotfill.REWAKE_MIN): said twice, nothing changed
PLACE_TARGET = 80       # percent of job places used over 24 h


def alarm_unacted(st, ctx):
    """True when the alarm has stood ALARM_ACT_S with no job started. An acknowledgement is never read as an action."""
    return ctx["now"] - st.get("slots_empty_since", ctx["now"]) >= ALARM_ACT_S


def write_gap_row(name, state, text):
    """One repair row in state/gaps/rows/ (the keeper reads it as an open row); never a second one of the same name."""
    from .. import planrows
    from ..core import heldfile, settings
    f = settings.state_root() / "state" / "gaps" / "rows" / f"{name}.md"
    if f.is_file():
        return False
    from .. import parkswitch
    if parkswitch.hold(name, f"{state}: {text}"):
        return False
    f.parent.mkdir(parents=True, exist_ok=True)
    heldfile.write_text(f, planrows.render({"state": state, "plan": planrows.DEFAULT, "text": text}))
    return True


def write_unacted_row(line, now):
    from .slotfill import ALARM_ROW
    return write_gap_row(ALARM_ROW, "OPEN (an empty-places alarm nobody acted on, NOT started)",
                         f"{line}\n\nFind why no row can start and repair the cause. Done when a job starts.")


def alarm_row_over():
    """The alarm ended, so its repair row ends with it: a row left behind is started again and paid for."""
    from ..core import settings
    from .slotfill import ALARM_ROW
    with contextlib.suppress(OSError):
        (settings.state_root() / "state" / "gaps" / "rows" / f"{ALARM_ROW}.md").unlink()


def act_on_unacted_alarm(st, ctx):
    line = slots_alarm_text()
    if line and alarm_unacted(st, ctx):
        write_unacted_row(line, ctx["now"])


def empty_why(p, st, ctx):
    """-> the true end of the SLOTS EMPTY line: what the keeper starts, or that no row can start and why, in counts.
    2026-12-27: the line said "19 startable row(s) ... the keeper starts them this tick" for hours while slot_fill's
    own words were "cannot start a row: all 17 open row(s) wait". An alarm that promises the repair is read as
    "handled"; this one names the wait, so its reader knows the next move is theirs."""
    from . import slotfill
    said = str(st.get("slots_next") or "")
    if said.startswith("cannot start now") or said.startswith("no open row"):
        return f"no row starts now: {said}"          # G19.244: the starter's own words, never a promise beside them
    if "cannot start a row" not in said:
        return "the keeper starts them this tick"
    try:
        why = slotfill.idle_reasons(p, st, ctx)
    except Exception:  # noqa: BLE001 - the counts are a help, the alarm itself must go out
        why = ""
    return f"NO ROW CAN START, each one waits: {why or said}. No plan row starts by itself: free the rows (fk queue retry ROW --why WORDS)"


def _rows_that_can_start(p, st, ctx):
    """-> how many open rows a free place could serve: 0 when each one waits for the owner, the release, a day, a merge
    or its own job (`slotfill.only_outside`). 2026-12-30: this alarm stood for 35 minutes over 17 such rows and asked
    for a repair nobody could make."""
    from . import slotfill
    if slotfill.none_can_start(st):
        return 0
    rows = len(slotfill.without_alarm_row(slotfill.startable(p.plan_rows()))) if getattr(p, "plan_rows", None) else 0
    if rows and "cannot start a row" in str(st.get("slots_next") or ""):
        slotfill.idle_reasons(p, st, ctx)                 # writes the counts by reason into the state
        return 0 if slotfill.only_outside(st.get("idle_counts")) else rows
    return rows


def slots_alarm(p, cfg, st, ctx):
    """Keeper item 6: slots empty for over 10 minutes while startable rows or red/conflicting PRs exist is a finding that
    cannot be missed: a file `fk gh findings` exits 3 on, and a wake line first in Zero's hook file. The slot_fill and
    red_fix rules of the same tick are what fix it; the alarm stays until a slot is busy or the work is gone."""
    try:
        free = p.free_slots(ctx["led"]) if getattr(p, "free_slots", None) else (1 if p.admit(ctx["led"], None)[0] else 0)
        rows = _rows_that_can_start(p, st, ctx)
    except Exception:  # noqa: BLE001 - an unreadable plan is slot_fill's own alarm
        return
    reds = sum(1 for pr in ctx["prs"] if not pr.get("isDraft") and pr["headRefName"].startswith(BRANCHES)
               and (ctx["ci"](pr["headRefOid"])[0] == "red" or pr.get("mergeStateStatus") == "DIRTY"))
    if not (free > 0 and (rows or reds)):
        st.pop("slots_empty_since", None)
        with contextlib.suppress(OSError):
            alarm_file().unlink()
        alarm_row_over()
        return
    since = st.setdefault("slots_empty_since", ctx["now"])
    started = max((s for s in (watch._t(t.get("at")) or 0 for t in ctx["led"].values()) if s <= ctx["now"]), default=0)
    if started > since:
        # 2026-12-23: "SLOTS EMPTY 60 min: 4 free slots" while 15 jobs had started in that hour. This look comes before
        # the starters of its own pass, so it met a free place every time and never began to count again.
        since = st["slots_empty_since"] = started
    if ctx["now"] - since <= float(cfg.get("slots_alarm_s", ALARM_AFTER_S)):
        return
    line = (f"SLOTS EMPTY: no job started for {int((ctx['now'] - since) // 60)} min: {free} free slot(s), {rows} open row(s), {reds} red or "
            f"conflicting PR(s); {empty_why(p, st, ctx)} (fk queue)")
    with contextlib.suppress(OSError):
        alarm_file().write_text(json.dumps({"line": line, "since": since}), encoding="utf-8")
    ctx["wake"].insert(0, {"key": "slots-empty", "state": "STALLED", "line": line, "next": "fk queue; fk keeper tick"})


SLOW_RULE_CPU_S = 1.0
SLOW_RULE_WALL_S = 20         # a note in the state file, nothing is stopped


STARTS_FIRST = ("main_red", "waiting_start")      # these run before anything that reads the CI of every open PR
REFILL_EVERY_S = 60                               # how often a long pass looks again for a place that came free


TURN_WITH = UNASKED + ("red_fix",)                  # the rules that start a repair nobody ordered


def queue_waits(p, cfg, st):
    """True when the queue file holds a brief the keeper has never started."""
    rc = cfg["rules"].get("queue_start") or {}
    if not rc.get("enabled"):
        return False
    from . import slotfill
    try:
        briefs = slotfill.norm_queue(p.queue(rc.get("file", "state/coordination/QUEUE.yaml")))
    except Exception:  # noqa: BLE001 - an unreadable queue file changes no order; rule_queue_start says why
        return False
    return any(f"queue:{it['brief']}" not in st["done"] and f"queue:{it['brief']}" not in st["queue"] for it in briefs)


def turn_order(names, own, waits):
    """-> the order of the rules for this pass. The queue of ordered work stands behind the repair rules, so while red
    pull requests kept coming every free place went to a repair (2026-12-23: 15 queued briefs, none started in 45
    minutes, each pass said "no free slot"). They take turns: when a queued brief waits and the newest job the keeper
    started did not come from the queue, the queue is asked before the repairs in this pass. Nothing is dropped: the
    repair takes the place after that one."""
    names = list(names)
    if not waits or "queue_start" not in names:
        return names
    newest = max((own or {}).values(), key=lambda r: r.get("at", 0), default={})
    at = names.index("queue_start")
    before = [i for i, r in enumerate(names) if r in TURN_WITH and i < at]
    if newest.get("rule") == "queue_start" or not before:
        return names
    names.insert(before[0], names.pop(at))
    return names


def read_ci(cache, prs, ask):
    """Fill `cache` with the CI state of every open PR, a few at a time (one per processor, 4 at most)."""
    from concurrent.futures import ThreadPoolExecutor
    want = [s for s in dict.fromkeys(pr.get("headRefOid") for pr in prs
                                   if not pr.get("isDraft") and str(pr.get("headRefName") or "").startswith(BRANCHES))
            if s and s not in cache]

    def one(sha):
        try:
            return sha, ask(sha)
        except Exception as e:  # noqa: BLE001 - one unreadable PR never hides the others
            return sha, ("none", str(e)[:80])
    if want:
        with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1, len(want))) as pool:
            cache.update(pool.map(one, want))


REFILL_WITH = ("waiting_start", "died_restart", "queue_start", "slot_fill")   # the starters, in the order of a pass


def repair_refused(actions):
    """True when a repair nobody ordered asked for a place in these actions and was told there is none."""
    return any(a.get("rule") in TURN_WITH and not a.get("ok") and "no free slot" in str(a.get("what")) for a in actions)


KEPT_FOR_REPAIR = "the last free job place is kept for a repair that found none in the pass before"


def kept_for_repair(p, st, ctx):
    """True when the free place is left to a repair that found none in the pass before. The repair keeps ONE place,
    never all of them (2026-12-27 16:36-17:03: seven of eight places stood free behind one waiting repair)."""
    newest = max((ctx.get("own") or {}).values(), key=lambda r: r.get("at", 0), default={})
    for_repair = bool(st.get("repair_waits")) and newest.get("rule") not in TURN_WITH
    held = for_repair and p.free_slots(ctx["led"]) <= 1
    if held:
        st["slots_next"] = KEPT_FOR_REPAIR             # the status line never names a row that is not starting
    return held


def _allowance_spent(name, ctx):
    """True (and said once in the actions) when a slot look that started a job has used its CPU allowance: one job
    always starts, more only within the allowance (G19.462 step 4); a pass has no `cost_stop_s`."""
    if not ctx.get("cost_stop_s") or not started_a_job(ctx["actions"]):
        return False
    from ..hog import registry as _hog
    if _hog.spent_s() < ctx["cost_stop_s"]:
        return False
    ctx["actions"].append(_act(name, "refill", "no more jobs in this look: it used its CPU allowance; the next look goes on", True))
    return True


def _starter_on(name, rc, waiting):
    """A starter that is switched on, is a rule, and (waiting_start) has a saved job to start."""
    return bool(rc.get("enabled")) and name in RULES and (name != "waiting_start" or bool(waiting.items()))


def refill(p, cfg, st, ctx):
    """A pass can last many minutes (git and GitHub answer slowly) and a job can end in the middle of it: that place is
    taken now, not at the next pass (2026-12-22: places stood empty up to 35 minutes). First the jobs `task start`
    saved; then a job that died with work left, the owner's queue and the open plan rows, in the order of a pass
    (2026-12-23, 08:30-10:30: a job lasted 6.5 minutes, a place was filled from the plan once per pass, every 15
    minutes: 286 of 480 place-minutes were used). A repair that found no place in the pass before keeps its turn: until
    one started, a place that comes free is left for it, as before this change."""
    from . import slotfill, waiting
    if not getattr(p, "free_slots", None):
        return
    for_repair = kept_for_repair(p, st, ctx)
    names = [n for n in turn_order(REFILL_WITH, ctx.get("own"), queue_waits(p, cfg, st)) if n == "waiting_start" or not for_repair]
    for name in names:
        rc = cfg["rules"].get(name) or {}
        if not _starter_on(name, rc, waiting):
            continue
        if _allowance_spent(name, ctx):
            return
        had = len(ctx["actions"])
        try:
            ctx["led"] = p.ledger()
            if p.free_slots(ctx["led"]) > 0:
                ctx["actions"] += (rule_waiting_start if name == "waiting_start" else RULES[name])(p, rc, st, ctx)
            else:
                return
        except Exception as e:  # noqa: BLE001 - the pass goes on; the next look or the next pass starts it
            ctx["actions"].append(_act(name, "refill", f"looking for a free place failed: {type(e).__name__}: {str(e)[:120]}", False))
        slotfill.round_changed(ctx["actions"][had:])     # G19.132


def _refill_after_flip(name, new, p, cfg, st, ctx):
    """G19.554 step 5: a row that a merge just freed (rule plan_flip ticked it) starts now, not at the next look."""
    if name == "plan_flip" and any(a.get("ok") for a in new or ()):
        refill(p, cfg, st, ctx)


def between_rules(p, cfg, st, ctx):
    """One look between two rules, and what the looks of this pass cost: `between` in the state file, next to
    `slow_walls`. 2026-12-24: a pass took 54 minutes, its slow rules 26; nothing said where the rest went."""
    t0 = time.monotonic()
    try:
        _look_between(p, cfg, st, ctx)
    finally:
        looks, spent = ctx.get("between", (0, 0.0))
        ctx["between"] = (looks + 1, spent + time.monotonic() - t0)
        st["between"] = {"looks": ctx["between"][0], "seconds": round(ctx["between"][1])}


BETWEEN_LIST_S = 120


def _between_prs(p, ctx):
    """The PR list of a look between rules (G19.508 step 2). One `gh pr list` is kept for the next look while the
    round has added no action since and it is under BETWEEN_LIST_S old; any action or a later time asks again."""
    kept = ctx.get("between_list")
    n, t = len(ctx["actions"]), time.monotonic()
    if kept and kept[0] == n and t - kept[1] < BETWEEN_LIST_S:
        return kept[2]
    prs = p.prs()
    ctx["between_list"] = (n, t, prs)
    return prs


def _look_between(p, cfg, st, ctx):
    """The two things a long pass may not make wait: a free job place, and green PRs with no batch under way
    (2026-12-23: a batch closed at 21:47, the pass lasted until 21:59, 69 green PRs waited for the next one). The PR list
    is read again here: the pass's own list still shows the batch that has closed."""
    refill(p, cfg, st, ctx)
    rc = cfg["rules"].get("batch_join") or {}
    if not (rc.get("enabled") and rc.get("run", True) and "batch_join" in RULES):
        return
    from . import slotfill
    had = len(ctx["actions"])
    try:
        fresh = dict(ctx, prs=_between_prs(p, ctx))
        ctx["actions"] += RULES["batch_join"](p, rc, st, fresh)
    except Exception as e:  # noqa: BLE001 - GitHub did not answer: the next look asks again
        ctx["actions"].append(_act("batch_join", "between", f"looking for a batch failed: {type(e).__name__}: {str(e)[:120]}", False))
    slotfill.round_changed(ctx["actions"][had:])         # G19.132: the batch rule changed something, or broke halfway


RULE_FAIL_WAKE = 3


def note_rule_run(st, ctx, name, error):
    """G19.563: count the rounds in a row a rule ended with "rule failed". At RULE_FAIL_WAKE one wake says it, with the
    rule's name and the error's first line; the fourth and later rounds say nothing more; the first pass sets it to 0.
    (2026-12-29: rule plan_flip failed 15 rounds in three hours and no alarm said so.)"""
    fails = st.setdefault("rule_fails", {})
    if not error:
        fails.pop(name, None)
        return
    fails[name] = n = fails.get(name, 0) + 1
    if n == RULE_FAIL_WAKE:
        ctx["wake"].append({"key": f"rulefail:{name}:{ctx.get('stamp', n)}", "state": "FAILED",
                            "line": f"keeper rule {name} failed {n} rounds in a row: {error.splitlines()[0]}",
                            "next": f"read the rule's error (fieldkit keeper status), then repair keeper.rule_{name}"})


def tick(p=None, cfg=None, now=None, dry=False):
    from . import slotfill as _sf0
    from ..github import inproc
    _sf0.round_begin()
    try:
        with inproc.allowed():                         # the round asks GitHub by itself: a `gh` costs a slow laptop half a second
            return _tick(p, cfg, now, dry)
    finally:
        _sf0.round_end()


def _tick(p=None, cfg=None, now=None, dry=False):
    """One pass. -> {"actions": [...], "open": bool, "timer": ..., "held": bool}. Never raises."""
    p = p or Ports()
    cfg = cfg or load()
    now = time.time() if now is None else now
    with lock(now) as held:
        if not held:
            return {"actions": [], "open": True, "timer": "", "held": False, "note": "another tick is running",
                    "holder": lock_holder()}
        st = load_state()
        from . import slotfill as _sf
        _retries(st, now)
        led = p.ledger()
        try:
            prs = p.prs()
            gh_err = ""
            most = getattr(p, "PRS_MAX", 0)              # a port with no real number there has no known limit
            cut = isinstance(most, int) and 0 < most <= len(prs or [])
        except Exception as e:  # noqa: BLE001 - gh down or signed out: the task rules still run
            prs, gh_err, cut = [], f"gh unreadable: {str(e)[:120]}", False
        cache = {}

        def ci(sha):
            if sha not in cache:
                try:
                    cache[sha] = p.ci_state(sha)
                except Exception as e:  # noqa: BLE001
                    cache[sha] = ("none", str(e)[:80])
            return cache[sha]
        try:
            watched = p.watch_findings(led)
        except Exception:  # noqa: BLE001
            watched = []
        ctx = {"led": led, "prs": prs, "ci": ci, "now": now, "stamp": _stamp(now), "hours": cfg["hours"], "wake": [],
               "retry": [], "actions": [], "watch": watched, "dry": dry, "own": st["own"],
               "model_jobs_per_day": cfg.get("model_jobs_per_day", MODEL_JOBS_PER_DAY)}
        if cut:
            ctx["actions"].append(_act("gh", "list cut", f"the open PR list was cut at {most}: the older ones were not read "
                                       "in this pass", False))
        if dry:
            found = [f["line"] for f in watched] + [a["what"] for a in ctx["actions"]]
            if (cfg["rules"].get("batch_join") or {}).get("enabled") and cfg["rules"]["batch_join"].get("run", True):
                from ..method import batchwatch          # a dry run says what the batch rule WOULD do (it once said "nothing to move on")
                d = batchwatch.decide(prs, parked=p.parked, now=now, alive=getattr(p, "batch_alive", None), born=getattr(p, "batch_born", None),
                                      green=lambda sha: ci(sha)[0] == "green", red=lambda sha: ci(sha)[0] == "red")
                if len(batchwatch.waiting_of(prs, p.parked)) >= 2 or d["action"] == "run":
                    found.append(f"batch_join would {'RUN `fieldkit ship batch run`' if d['action'] == 'run' else 'wait'}: {d['why']} "
                                 f"(waiting {d['waiting']}, BEHIND {d['behind']})")
            return {"actions": [], "open": is_open(p, cfg, led, prs, st), "timer": "", "held": True, "dry": True,
                    "findings": found, "gh": gh_err}
        alarmed, looked = False, time.monotonic()
        from ..hog.registry import mark                  # loops.jsonl names the costly rules of EVERY round, also a scheduled one
        mark("look")
        for name in turn_order(RULES, st["own"], queue_waits(p, cfg, st)):
            fn = RULES[name]
            if not alarmed and name not in STARTS_FIRST:
                # after the ordered jobs have started: this reads the CI of every open PR (2026-12-22: 37 reads one after
                # another stood before the first start)
                alarmed = True
                mark("between")                          # each step has its own name in loops.jsonl (G19.132)
                refill(p, cfg, st, ctx)                  # a free place is taken before the slow rules (2026-12-23: the
                looked = time.monotonic()                # first start came 4 min 43 s into the pass, behind plan_flip's 193 s)
                mark("refill")
                read_ci(cache, prs, lambda sha: p.ci_state(sha))
                mark("read_ci")
                slots_alarm(p, cfg, st, ctx)
                act_on_unacted_alarm(st, ctx)
                mark("slots_alarm")
            rc = cfg["rules"].get(name) or {}
            if not rc.get("enabled"):
                continue
            mark("between")
            cpu0, wall0, had = time.process_time(), time.monotonic(), len(ctx["actions"])
            failed = ""
            try:
                new = fn(p, rc, st, ctx)
                ctx["actions"] += new
                if any(a.get("ok") and "start" in str(a.get("what", "")) for a in new or ()):
                    save_state(st)                       # G17.94: a pass cut off later still remembers this start
                _refill_after_flip(name, new, p, cfg, st, ctx)
            except Exception as e:  # noqa: BLE001 - one broken rule never stops the others
                ctx["actions"].append(_act(name, name, f"rule failed: {type(e).__name__}: {str(e)[:140]}", False))
                failed = f"{type(e).__name__}: {str(e)[:140]}"
            note_rule_run(st, ctx, name, failed)
            _sf.round_changed(ctx["actions"][had:])      # G19.132: it did something, or broke halfway: GitHub is asked again
            used = time.process_time() - cpu0
            mark(name)
            if used >= SLOW_RULE_CPU_S:                  # the next profile names the cost without a new run
                st.setdefault("slow_rules", {})[name] = round(used, 1)
            else:
                st.get("slow_rules", {}).pop(name, None)
            waited = time.monotonic() - wall0            # git and gh are child programs: their time is not in the CPU count
            if waited >= SLOW_RULE_WALL_S:
                st.setdefault("slow_walls", {})[name] = round(waited)
            else:
                st.get("slow_walls", {}).pop(name, None)
            if name not in STARTS_FIRST and time.monotonic() - looked >= REFILL_EVERY_S:
                between_rules(p, cfg, st, ctx)
                mark("look_between")
                looked = time.monotonic()
        for k in ctx["retry"]:
            st["done"].pop(k, None)
        st["repair_waits"] = repair_refused(ctx["actions"])   # read by refill() in the next pass: the repair's turn
        note_repair_why(st, ctx)
        open_ = is_open(p, cfg, led, prs, st) or any(k not in st["woken"] for k in st["wake"])
        st["ticked"], st["open"] = now, bool(open_)          # the hook's pulse and watchdog read these (hook_tick)
        timer = ""
        if not open_ and not gh_err:
            timer = p.timer_off()
            ctx["actions"].append(_act("timer", "off", f"nothing open: timer {timer}"))
        elif open_:
            # the tick that found nothing open removed the timer; a tick from a session hook that finds new work puts it
            # back, else the loop stops when that session goes quiet (2026-12-06: timer OFF, PRs BEHIND for hours)
            with contextlib.suppress(Exception):
                if not p.timer_state():
                    timer = p.timer_on()
                    ctx["actions"].append(_act("timer", "on", f"open work and no timer: timer {timer}"))
                elif getattr(p, "timer_stale", None) and p.timer_stale():
                    timer = p.timer_on()                 # an update changed the timer (2026-12-14: no 5-minute stop)
                    ctx["actions"].append(_act("timer", "refresh", f"the installed timer was an older version: {timer}"))
                for name in p.timers_follow() if hasattr(p, "timers_follow") else ():
                    ctx["actions"].append(_act("timer", "refresh", f"written again after an update: {name}"))
        ctx["actions"] += gh_settle(st, ctx, gh_err)
        from . import forget
        forget.ended(st, led, prs, now, unread=(gh_err, cut))    # the state file holds no mark nothing can ask for
        save_state(st)
        journal(p, ctx["actions"], now)
        return {"actions": ctx["actions"], "open": open_, "timer": timer, "held": True, "why": ctx.get("why", [])}


def journal(p, actions, now=None):
    """Every action: a line in the keeper log and (but for its own timer) in the room, so `keeper did X at HH:MM` is
    visible to every session."""
    now = time.time() if now is None else now
    with open(state_dir() / "keeper.jsonl", "a", encoding="utf-8", newline="\n") as f:
        for a in actions:
            f.write(json.dumps(dict(a, at=_stamp(now)), ensure_ascii=False) + "\n")
    for a in actions:
        if a["rule"] == "timer" and a.get("ok", True):    # its own clock: in the log, no news for a session
            continue
        with contextlib.suppress(Exception):
            p.room("keeper", f"keeper did {a['rule']}: {a['what']}"[:300])


def last_actions(n=10):
    from ..core import filecache
    try:
        lines = filecache.tail_lines(state_dir() / "keeper.jsonl", n)
    except OSError:
        return []
    return [json.loads(x) for x in lines if x.strip().startswith("{")]


# ---- the loop that cannot die: every agent's hook runs a due tick and restarts a dead timer -----------------------------

DUE_S = 300          # a tick is due when the last one is this old
DEAD_S = 1800        # the timer counts as dead when nothing ticked for this long while work is open


REFILL_STRIPS = ("FIELDKIT_JOB_DIR",)  # G19.311: what `task report` removes before it asks hook_off (the job itself carries it)


def hook_off(env):
    """True when a hook starts no keeper pass here: switched off, inside a job, or on a computer that only tests (pytest,
    a CI runner) unless the test says FIELDKIT_KEEPER_HOOK=on. 2026-12-23, main red (run 51315273834): the end-to-end
    install test ran the installed hooks on a CI runner; the hook started a real pass in the background; that pass saw
    the tested checkout behind GitHub's main and moved it forward in the middle of the test, so the file installed a few
    seconds before no longer matched the source. A runner is nobody's computer: no pass looks after it."""
    flag = env.get("FIELDKIT_KEEPER_HOOK")
    testing = env.get("PYTEST_CURRENT_TEST") or env.get("GITHUB_ACTIONS") == "true" or str(env.get("CI") or "").lower() in ("true", "1")
    return flag == "off" or bool(env.get("FIELDKIT_JOB_DIR")) or bool(testing and flag != "on")


def _timer_restarted(p, minutes):
    try:
        why = "timer ACTIVE but silent" if p.timer_state() else "timer OFF"
    except Exception:  # noqa: BLE001 - the restart below is what matters
        why = "timer state unreadable"
    res = p.timer_on()
    line = (f"KEEPER WATCHDOG: no keeper tick for {minutes} min while PRs/jobs are open ({why}); timer restart: {res}; "
            "a tick was started from this hook. Check `fieldkit keeper status`.")
    with contextlib.suppress(Exception):
        p.room("keeper", line[:300])
    return line


def _by_scheduler(argv):
    """Start the due pass the way its timer does. An unattended run hides the GitHub login (FIELDKIT_AUTOPILOT=1); a pass
    started from its hook would inherit that and read GitHub as nobody (G19.234). The scheduler's pass has the real one."""
    from ..zero import schedule
    schedule.run_now(JOB)


def hook_start(spawn, env):
    """-> how a hook starts a due pass: the caller's own way; through the scheduler inside an unattended run; else None
    (hook_tick starts it itself). The hook is never switched off for an unattended run: in a months-long run with only
    such sessions nothing else starts a due pass or restarts a dead timer."""
    if spawn or env.get("FIELDKIT_AUTOPILOT") != "1":
        return spawn
    return _by_scheduler


def hook_tick(now=None, spawn=None, port=None):
    """Called by every session's hook (rotate hook_line: prompt, Stop, mid-turn). Cheap: one small file read.
    1. last tick >= DUE_S ago (or never): run `keeper tick --scheduled` detached, at most once per DUE_S (marker),
       so the loop runs with no timer and no agent deciding.
    2. WATCHDOG: last tick >= DEAD_S ago while the last tick saw open work: the timer is restarted (install) once per
       DEAD_S, and the returned line is loud. -> a line for the session, or ''. Never raises."""
    if hook_off(os.environ):
        return ""
    try:
        spawn = hook_start(spawn, os.environ)
        now = time.time() if now is None else now
        st = load_state()
        last = float(st.get("ticked") or 0)
        if last and now - last < DUE_S:
            return ""
        from ..hog import registry as _hog
        if _hog.rest_left("keeper tick", now):
            return ""                                  # resting is not dead: no start, no alarm
        mark = state_dir() / "hook-spawn.json"
        try:
            spawned = float(json.loads(mark.read_text(encoding="utf-8")).get("at") or 0)
        except (OSError, ValueError, TypeError):
            spawned = 0.0
        line = ""
        if not spawned or now - spawned >= DUE_S:
            mark.write_text(json.dumps({"at": now}), encoding="utf-8")
            argv = [sys.executable, "-m", "fieldkit", "keeper", "tick", "--scheduled"]
            if spawn:
                spawn(argv)
            else:
                # stays inline, not keeper.detached: the churn gate reads this hook-path start by its name
                kw = {"cwd": updated_folder(), "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
                kw.update({"creationflags": fkproc.BACKGROUND} if os.name == "nt" else {"start_new_session": True})
                from ..core import procs
                procs.record(fkproc.Popen(argv, **kw).pid, "keeper-tick", "a due keeper tick started by a session hook (hook_tick)")
            if last and now - last >= DEAD_S and st.get("open"):
                line = _timer_restarted(port or HookPorts(), int((now - last) / 60))
        return line
    except Exception:  # noqa: BLE001 - a hook never breaks the session
        return ""


# ---- Zero's own guard: a Stop hook ------------------------------------------------------------------------------------

def stop_guard(led=None, timer=None, now=None):
    """-> a warning line when a turn ends with jobs in flight and no keeper timer active, else ''. A watcher of the
    session's own is not provable from here, so the timer is the proof: with it, nothing waits on a model turn."""
    try:
        led = tasks.ledger() if led is None else led
        running = [t["id"] for t in led.values() if t.get("status") == "started"]
        if not running:
            return ""
        on = Ports().timer_state() if timer is None else timer
        if on:
            return ""
        return (f"KEEPER WARN: {len(running)} job(s) in flight ({', '.join(running[:3])}) and no keeper timer is active: "
                "nothing wakes anyone when they end. Run `fieldkit keeper install` (or start a background `fieldkit task watch ID`).")
    except Exception:  # noqa: BLE001 - a Stop hook must never break the session
        return ""


# ---- the command ------------------------------------------------------------------------------------------------------

def alarm_screen_lines():
    """G19.470 step 3: the standing empty-places alarm as the same three plain lines the notice shows (what, numbers,
    what to say to the model), for a person who reads the terminal with no model. '' when no alarm stands."""
    line = slots_alarm_text()
    if not line:
        return ""
    from ..github import alarmscreen
    title, lines = alarmscreen.three_lines("slots-empty", line)
    return "\n".join(["!! " + title] + ["   " + x for x in lines if x]) + "\n"


def place_day_line(st):
    """G19.554 step 6: the one standing number of job places, from the daily rule's record (place-minutes used of offered)."""
    days = (st.get("place_days") or [])[-30:]
    if not days:
        return "job places, last 24 h: not counted yet (the daily rule writes the first day)"
    last = days[-1]
    avg = round(sum(d["pct"] for d in days) / len(days))
    return (f"job places, last counted day: {last['pct']} % ({last.get('used', '?')} of {last.get('offered', '?')} place-minutes); "
            f"target {PLACE_TARGET} %; {len(days)}-day average {avg} %")


def _status(as_json):
    led = tasks.ledger()
    from ..hog import registry as _hog
    from . import approvedgap
    port = Ports()
    d = {"timer": port.timer_state(), "running": [t["id"] for t in led.values() if t.get("status") == "started"],
         "last": last_actions(5), "rest": _hog.rest_line("keeper tick")}
    print(json.dumps(d, indent=1, ensure_ascii=False) if as_json else
          f"keeper timer {'ACTIVE' if d['timer'] else 'OFF'}; {places_line(led)}\n{place_use_line(led)}\n{place_day_line(load_state())}\n" +
          alarm_screen_lines() + _status_notes(led, port) + capped_line(load_state()) + approvedgap.line(load_state().get('unnamed_approved')) + repair_wait_line(load_state()) +
          (d["rest"] + "\n" if d["rest"] else "") +
          "\n".join(f"  {x['at']} {x['rule']}: {x['what']}" for x in d["last"]) + "\nNEXT: fieldkit keeper tick --dry-run")
    return 0


def _repairs(as_json):
    from . import selfrepair
    print(selfrepair.report(as_json))
    return 0


LOOKS = {"status": _status, "repairs": _repairs}         # they only read


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit keeper", description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=["tick", "status", "repairs", "install", "remove"])
    ap.add_argument("--dry-run", action="store_true", help="tick: read and say what is open, change nothing")
    ap.add_argument("--scheduled", action="store_true", help="tick: run by the timer (prints only actions)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(sys.argv[1:] if argv is None else argv)
    if a.action in ("install", "remove"):
        r = install() if a.action == "install" else remove()
        print(f"keeper timer: {r}\nNEXT: fieldkit keeper status")
        return 0 if not r.startswith("ERROR") else 1
    if a.action in LOOKS:
        return LOOKS[a.action](a.json)
    if a.scheduled and not a.dry_run:
        from ..hog import registry as _hog
        left = _hog.rest_left("keeper tick")
        if left:                                       # the last round used its share of the processor: the timer looks again
            print(f"keeper: resting {left} s more, the last round cost more than its share of the processor")
            _resting_look()                            # green pull requests never wait for the rest to end
            return 0
        _hog.count_children()                          # the round pays for the git and gh it starts, not only for itself
    try:
        r = tick(dry=a.dry_run)
    except Exception as e:  # noqa: BLE001 - the timer run never ends in an error code: the next tick is in 5 minutes
        with contextlib.suppress(Exception):
            journal(Ports(), [_act("keeper", "tick", f"tick crashed: {type(e).__name__}: {str(e)[:160]}", False)])
        print(f"keeper: tick crashed ({type(e).__name__}: {str(e)[:160]})")
        return 0 if a.scheduled else 1
    if a.scheduled and r.get("held", True):
        with contextlib.suppress(Exception):
            from ..hog import registry as _hog
            _hog.note_loop("keeper tick")              # what this run cost: `hog check` counts it like any process
    if r.get("held") is False and a.scheduled:
        print("keeper: a previous tick is still running (its PID is alive): this run ends at once")
        return 0
    if a.json:
        print(json.dumps(r, indent=1, ensure_ascii=False))
    elif r.get("held") is False:
        print(busy_pass_line(r))
        print("NEXT: fieldkit keeper status")
    elif r["actions"] or not a.scheduled:
        print("\n".join([f"keeper {x['rule']}: {x['what']}" for x in r["actions"]] + [f"keeper: {x}" for x in r.get("findings") or []]
                        + [f"keeper why: {x}" for x in r.get("why") or []]) or
              ("keeper: " + ("open work, nothing to move on" if r["open"] else "nothing open")))
        print("NEXT: fieldkit keeper status")
    if a.scheduled:
        return 0          # a refused action ("no free slot", "already done") is logged and said; it is no failure of the timer run
    return 3 if any(not x["ok"] for x in r["actions"]) else 0


if __name__ == "__main__":
    sys.exit(main())
