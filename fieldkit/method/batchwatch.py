# Version: 1.0.0 · updated 26-12-06
"""The batch decision: when PRs wait BEHIND each other, the harness joins them, nobody has to remember to.

One pure judge, three callers (the owner, 2026-12-06: deterministic workflows run by themselves, "the harness, not the
agent's memory, must do the batching"):

    keeper tick (rule batch_join)   every 5 minutes while PRs are open
    ship push --auto                right after it turned auto-merge on, when it sees 2+ PRs waiting
    rotate hook line                a session is told, with the exact command, when PRs were BEHIND for over 15 minutes

What happened: `ship push --auto` left PRs 840 845 843 846 with auto-merge on; every merge made the others BEHIND and
nothing joined them for hours. The old keeper rule (behind_update) updated the branches one by one, which restarts every
CI and is the very serial queue the batch exists to remove; `keeper tick --dry-run` changes nothing, so it said "nothing
to move on".

decide() -> {"action": "run" | "none", "why", "waiting": [PR numbers], "behind": [PR numbers]}:
    run     2+ open PRs have auto-merge on (not draft, not a batch branch, not parked) and at least one is BEHIND main
            (eager=True, used right after a push: 2+ waiting is enough) and no batch is in flight
            THE TRAIN (batch.yaml train, 2026-12-14): a PR with the train label waits for this rule alone, so BEHIND is
            not asked, and ONE such PR is enough (`batch run` switches its auto-merge on)
    none    otherwise, with the reason. A batch in flight (an open night/batch- PR, or a live marker of ours younger than
            inflight_h) is never doubled.
start() runs `fieldkit ship batch run` detached (collect + build + one PR + auto-merge + wait; the mandate door is
ship push inside it) and writes the marker. A PR whose own CI is red is never batched: batch collect leaves it out with
the reason, and tell_red() posts the failing test ids on that PR once per head so its owner session reads them.
stuck() finds runs in progress longer than stuck_after_min; the keeper reports them once per head and never cancels.
"""
import contextlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from .. import proc as fkproc

BEHIND_HINT_S = 15 * 60
STUCK_AFTER_MIN = 90   # PR CI takes 20-40 min, longer when many PRs share the runners (owner 2026-12-11: runs cancelled at 30 min held every PR)
INFLIGHT_H = 4
BATCH_OPEN = "a batch PR is open"


def _dir():
    from ..lifecycle import keeper
    return keeper.state_dir()


def waiting_of(prs, parked=lambda b: False):
    """The PRs a batch could take by their own declaration: open, not draft, auto-merge on or the train label, not a
    batch branch, not parked."""
    from . import batch
    return [p for p in prs if isinstance(p, dict) and not p.get("isDraft") and (p.get("autoMergeRequest") or batch.in_train(p))
            and not str(p.get("headRefName") or "").startswith("night/batch-") and not parked(p.get("headRefName") or "")]


BORN_SLACK_S = 2    # not a wait: the marker is written right after the run starts, so the run is never born later


def another_program(m, born=None):
    """The marker's process number now belongs to a program started AFTER the marker was written: the run is gone and
    the system gave its number away. 2026-12-28: the run marked at 07:46 (pid 7860) stopped at 07:58; at 08:03 a job
    window got number 7860. "Alive" was true, so no batch run was started; it would have stayed so for INFLIGHT_H."""
    try:
        from ..core import proc as coreproc
        b = (born or coreproc.create_time)(int(m.get("pid")))
    except (OSError, ValueError, TypeError):
        return False                                     # not read: never called gone on a guess
    return b is not None and b > float(m.get("at") or 0) + BORN_SLACK_S


def _run_lives(m, alive, born):
    """The marker's run still works: its number is in use, by the program the marker was written for."""
    return bool(alive(m.get("pid"))) and not another_program(m, born)


def _process_reads(alive, born):
    """The two reads of the process table go together: a caller that brings its own `alive` (the keeper's platform,
    a test) brings its own `born` too, or none is read. Else a made-up process number is looked up on the real
    computer (GitHub's Linux machine has a process 7, born at its start: the first send of this repair was red)."""
    if alive is None:
        from . import ci_wake
        return ci_wake.pid_alive, born
    return alive, born or (lambda pid: None)


def _tested(prs):
    """G19.569: a DRAFT batch pull request is the next bundle, tested beside the open one: it is no train in the way."""
    return [p for p in prs if not (isinstance(p, dict) and p.get("isDraft"))]


def inflight(prs, now=None, alive=None, red=None, born=None):
    """-> why a batch is already running ('' when none): an open batch PR, or our own marker with a live process."""
    now = time.time() if now is None else now
    from . import batch
    for p in _tested(prs):
        if not isinstance(p, dict) or not str(p.get("headRefName") or "").startswith("night/batch-"):
            continue
        # a train batch that FAILED (red, or in conflict) blocks nothing: `batch run` closes it. A queued one waits.
        if batch.is_batch_pr(p) and (p.get("mergeable") == "CONFLICTING" or (red and red(p.get("headRefOid")))):
            continue
        return BATCH_OPEN
    try:
        m = json.loads((_dir() / "batch-inflight.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    alive, born = _process_reads(alive, born)
    if now - float(m.get("at") or 0) < INFLIGHT_H * 3600 and _run_lives(m, alive, born):
        return f"batch run pid {m.get('pid')} started {time.strftime('%H:%M', time.localtime(float(m.get('at') or 0)))}"
    return ""


def decide(prs, *, parked=lambda b: False, now=None, alive=None, eager=False, green=None, red=None, born=None):
    """green(head sha) -> bool: count only the PRs `batch collect` would take (it refuses a red or pending one)."""
    now = time.time() if now is None else now
    wait = [p for p in waiting_of(prs, parked) if green is None or green(p.get("headRefOid"))]
    nums = sorted(p["number"] for p in wait)
    behind = sorted(p["number"] for p in wait if p.get("mergeStateStatus") == "BEHIND")
    rep = {"waiting": nums, "behind": behind}
    from . import batch
    train = [p["number"] for p in wait if batch.in_train(p) and not p.get("autoMergeRequest")]
    if len(wait) < 2 and not train:
        return dict(rep, action="none", why=f"{len(wait)} {'' if green is None else 'green '}PR(s) wait with auto-merge on: nothing to join")
    if not behind and not eager and not train:
        return dict(rep, action="none", why="none of them is BEHIND main yet")
    busy = inflight(prs, now, alive, red, born)
    if busy:
        return _busy_answer(rep, prs, busy, len(wait))
    if train:
        return dict(rep, action="run", why=f"{len(wait)} green PR(s) wait for the train" +
                    (": one branch, one CI, one merge" if len(wait) > 1 else ": it goes alone"))
    return dict(rep, action="run", why=f"{len(wait)} PRs wait with auto-merge on" +
                (f", {len(behind)} BEHIND main" if behind else "") + ": one branch, one CI, one merge")


def _busy_answer(rep, prs, busy, n):
    """G19.476: a tested batch is out: the next one is JOINED now (never opened), not after the merge (`a_head` says so)."""
    if busy != BATCH_OPEN:
        return dict(rep, action="none", why=f"never two batches at once: {busy}")
    a = next((p for p in prs if isinstance(p, dict) and str(p.get("headRefName") or "").startswith("night/batch-")), None)
    return dict(rep, action="run", a_head=(a or {}).get("headRefOid") or "open",   # never empty: the keeper reads it as "a tested batch is out"
                why=f"{n} green PR(s) wait while the tested batch is on CI: the next batch is built now")


def _mark(repo, pid, now, marker):
    if marker:   # the preparing run never overwrites the marker of the run that holds the queue
        (_dir() / "batch-inflight.json").write_text(json.dumps({"pid": pid, "at": now, "repo": str(repo)}), encoding="utf-8")


def command(repo=None):
    return "fieldkit ship batch run" + (f' --repo "{repo}"' if repo else "")


def start(repo, spawn=None, now=None, marker=True):
    """Run the batch detached; the marker keeps a second one from starting. -> {"ok", "pid"|"error"}.
    It stands in the folder that follows every merge (installed.updated_folder), never in `repo`: `python -m fieldkit`
    takes the code of the folder it stands in, and on 2026-12-23 the train ran the working folder's code, 81 commits
    old, so three merged train repairs did not run. The repository is named by --repo."""
    now = time.time() if now is None else now
    argv = [sys.executable, "-m", "fieldkit", "ship", "batch", "run", "--repo", str(repo)]
    try:
        if spawn:
            pid = spawn(argv)
        else:
            from ..core import heldfile, installed
            log = _dir() / RUN_LOG
            with contextlib.suppress(OSError):
                if log.stat().st_size > RUN_LOG_CAP:              # bounded: two files of the cap and one run, never more
                    heldfile.replace_quiet(log, log.with_suffix(".prev.log"))
            with contextlib.ExitStack() as held:                   # G18.90: a run that ends early leaves what it said
                try:
                    out = held.enter_context(open(log, "ab", buffering=0))   # every recent run, one after the other
                    out.write(time.strftime("== run started %Y-%m-%d %H:%M:%S UTC\n", time.gmtime(now)).encode())
                except OSError:
                    out = subprocess.DEVNULL                       # the log is held by a program: the run still starts
                kw = {"stdin": subprocess.DEVNULL, "stdout": out, "stderr": subprocess.STDOUT,
                      "cwd": str(installed.updated_folder(default=repo)),
                      "env": {**os.environ, "FIELDKIT_BUDGET": "off"}}   # no reader at a key: never a page that waits
                if os.name == "nt":
                    kw["creationflags"] = fkproc.BACKGROUND
                else:
                    kw["start_new_session"] = True
                pid = fkproc.Popen(argv, **kw).pid
            with contextlib.suppress(Exception):
                from ..core import procs
                procs.record(pid, "batch-run", "fieldkit ship batch run started by the keeper / ship push --auto")
        _mark(repo, pid, now, marker)
        return {"ok": True, "pid": pid}
    except Exception as e:  # noqa: BLE001 - a courtesy start never breaks the caller
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}


RUN_LOG, RUN_LOG_CAP = "batch-run.log", 200_000


def last_run(alive=None):
    """-> {"pid", "alive", "log", "tail"} of the newest started run, None when none was started. `tail` is what the run
    said last: the final 2,000 bytes of its output at most, never the whole file. 2026-12-23: the run of 12:20 was
    gone with no journal row and its output had gone to the null device, so nobody could say why."""
    try:
        pid = int(json.loads((_dir() / "batch-inflight.json").read_text(encoding="utf-8"))["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if alive is None:
        from . import ci_wake
        alive = ci_wake.pid_alive
    log, tail, wrote = _dir() / RUN_LOG, [], None
    with contextlib.suppress(OSError), open(log, "rb") as f:
        start = max(0, log.stat().st_size - 2000)
        f.seek(start)
        lines = f.read().decode("utf-8", "replace").splitlines()
        if start and lines:
            lines = lines[1:]                  # G19.450: the seek lands inside a line; its first piece is a cut line
        tail, wrote = lines[-5:], os.path.getmtime(log)
    return {"pid": pid, "alive": bool(alive(pid)), "log": str(log), "tail": tail, "wrote": wrote}


def observe(prs, parked=lambda b: False, now=None):
    """Remember since when 2+ waiting PRs have been BEHIND (the hook line reads it; no network in a hook)."""
    now = time.time() if now is None else now
    f = _dir() / "behind.json"
    d = decide(prs, parked=parked, now=now, alive=lambda pid: False)
    if not d["behind"] or len(d["waiting"]) < 2:
        f.unlink(missing_ok=True)
        return None
    try:
        since = float(json.loads(f.read_text(encoding="utf-8")).get("since"))
    except (OSError, ValueError, TypeError):
        since = now
    f.write_text(json.dumps({"since": since, "waiting": d["waiting"], "behind": d["behind"]}), encoding="utf-8")
    return since


def hook_line(now=None, after_s=BEHIND_HINT_S):
    """-> one line for a session's context when PRs have been BEHIND for over 15 minutes and no batch runs, else ''."""
    try:
        now = time.time() if now is None else now
        d = json.loads((_dir() / "behind.json").read_text(encoding="utf-8"))
        age = now - float(d["since"])
        if age < after_s or inflight([], now):
            return ""
        return (f"BATCH WAIT: PR(s) {', '.join(map(str, d.get('behind') or []))} have been BEHIND main for {int(age / 60)} min "
                f"({len(d.get('waiting') or [])} wait with auto-merge on). Run now: {command()} "
                "(joins them into one branch, one CI, one merge; the keeper timer does it too: `fieldkit keeper status`).")
    except Exception:  # noqa: BLE001 - a courtesy line
        return ""


def stuck(runs, now=None, after_min=STUCK_AFTER_MIN):
    """-> ids of runs `in_progress` for longer than after_min. `runs`: gh run list rows (databaseId, status, createdAt).
    A `queued` run is waiting for a free runner, not stuck: cancelling it only sends it to the back of the queue
    (2026-12-11: 20 PRs queued over 30 min were cancelled and read as red by their sessions)."""
    now = time.time() if now is None else now
    out = []
    for r in runs or []:
        if r.get("status") != "in_progress":
            continue
        try:
            t = time.mktime(time.strptime(str(r.get("createdAt"))[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
        except ValueError:
            continue
        if now - t > after_min * 60 and r.get("databaseId"):
            out.append(r["databaseId"])
    return out


def _red(first, last, tests):
    names = ", ".join(sorted(tests)) or "no pytest id in the log: read `gh pr checks`"
    return f"{first} Failing tests: {names}. Fix them on this branch and `fieldkit ship push --auto`; {last}"


def red_note_auto(n, head, tests):
    """The same note where nothing batches (G11.45): GitHub merges on green, so a red PR waits for its owner."""
    return _red(f"fieldkit: PR {n} is red at {head[:10]}, so GitHub does not merge it.",
                "it merges by itself when green.", tests)


def red_note(n, head, tests):
    return _red(f"fieldkit batch: PR {n} is not joined into a batch because its own CI is red at {head[:10]}.",
                "it joins the next batch.", tests)
