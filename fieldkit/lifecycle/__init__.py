# Version: 1.0.0 · updated 26-10-26
"""Zero friction: nothing waits on the owner's click, and finished or idle sessions do not sit eating CPU and RAM.

    fieldkit friction [--here] [--json]          everything that can wait on a person, here and on every peer over
                                                 the cable; one line each with the fix; exit 0 none, 1 some
    fieldkit friction ack KEY [KEY ...]          a line that is handled (state/lifecycle/friction-ack.json)
    fieldkit friction jobs [--since DATE] [--json]   owner actions per job, counted, with each cause (target 0;
                                                 WARN above it; exit 3 when any): what DID wait on the owner
    fieldkit task start BRIEF.md [--on DEVICE] [--cwd DIR] [--wall MIN] [--title T]
                                                 a headless job (no human talks to it, or the app refused a
                                                 visible session): autopilot here, the peer's link listener
                                                 with --on. A side job otherwise starts as a visible desktop
                                                 session (start_session user_asked, fresh), never a card
    fieldkit task start --on DEVICE --run --tree DIR [--artefact GLOB] [--wall MIN] -- LINE
                                                 no AI: a build or test line run on a copy of DIR there, the
                                                 worker's signed result checked by `task status`
    fieldkit task watch [--once] [--act]         Z1 NO PASSIVE WAITING: UNHANDLED / STALLED / DIED tasks, exit 3 (watch.py)
    fieldkit task status [--json]                every task, with the reports that came back (here and over the cable)
    fieldkit task start BRIEF.md --model sonnet --accept "CMD"   worker model; done only on a reviewer pass + CMD
    fieldkit task report ID --status done|failed|blocked [--branch B] [--pr URL] [--note TEXT]
                                                 the job's own report: ledger, ROOM line, Board row
    fieldkit sessions sweep [--idle-minutes N] [--keep ID] [--json]
                                                 finished / idle desktop sessions with their measured RAM and CPU,
                                                 for the command post to archive; exit 1 when one is to archive;
                                                 a finished one without its Board row says so
    fieldkit sessions hidden [--stop|--sitrep ID] [--json]   desktop sessions the owner cannot see or stop: why, last
                                                 words, the exact next step; writes nothing into the app's records
    fieldkit roundup sitreps|handover|retire     read every open session from disk, brief it, list the ones to archive;
                                                 wakes nobody
    fieldkit board check|add [SESSION ... | --missing] [--date D]
                                                 every finished session has its row in PLAN.md (plan R3)
    fieldkit sessions protocol [--task ID] [--headless] [--no-code] the done protocol every brief ends with
    fieldkit sessions rule [--install PATH ... | --all]   the standing rule block in the agents' instruction files
    fieldkit sessions doctor                    rule files, the desktop session store, the link, the ledger
    fieldkit sessions tag --check [--here]      every live session (here and the peers') whose title lacks its
                                                 machine's tag ([VAIO-LNX]); exit 1 if any (fieldkit/peers/machine.py)

Owner, 2026-10-26 (verbatim): "i have noticed the other linux machine asked for my approval. this should not have
happened. We want zero friction. Long horizon tasks run unattended and will typically not have anyone waiting 5 days
in front of the computer for those moments when an approval might be needed. We need to fix that part of the problem
on both sides, actually on all the sides involved in the process."

Zero tokens when quiet: plain code, no model. Read-only on the desktop app's files and transcripts. The only network
is the household link (cable, HMAC-signed) to the peers the owner paired.
"""
import argparse
import json
import os
import sys
from pathlib import Path

_LAZY = ("friction", "owner_actions", "protocol", "routing", "sweep", "tasks")


def __getattr__(name):
    """F3.4: the hooks import one module of this package; the commands' modules load only when a command asks."""
    if name in _LAZY:
        import importlib
        return importlib.import_module("." + name, __name__)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _gb(n):
    return f"{n / 2**30:.2f} GB"


def cmd_friction(argv):
    from . import friction, owner_actions
    if argv[:1] == ["jobs"]:
        return owner_actions.main(argv[1:])
    ap = argparse.ArgumentParser(prog="fieldkit friction", description=friction.__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", nargs="?", choices=["check", "ack", "local"], default="check")
    ap.add_argument("keys", nargs="*")
    ap.add_argument("--here", action="store_true", help="this computer only (no peers)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.action == "ack":
        if not a.keys:
            print("friction ack KEY [KEY ...]: the key is in --json output")
            return 2
        friction.ack(a.keys)
        print(f"acknowledged {len(a.keys)}")
        return 0
    result = friction.audit(peers=not a.here and a.action != "local")
    n = sum(len(r) for _, r in result)
    if a.json:
        print(json.dumps([{"where": w, "rows": r} for w, r in result], indent=1, ensure_ascii=False))
    else:
        print("\n".join(friction.lines(result)))
    return 1 if n else 0


def _wait(a, why):
    """Save a refused `task start` for the keeper (lifecycle/waiting.py)."""
    from . import waiting
    waiting.add(a.arg, why, on=a.on, cwd=a.cwd, wall=a.wall, title=a.title, again=a.again, plan=a.plan, model=a.model,
                accept=a.accept, allow_expensive=a.allow_expensive, pin=a.pin, agent=a.agent, thinking=a.thinking,
                require_choice=True, difficulty=a.difficulty)
    print(f"WAITING  {why}\n  It is saved and starts by itself; `fieldkit task status` shows it.")

#: a status read reaps finished job worktrees at most this often: each check runs git in every one of them (39 s for
#: 63 worktrees, relapse audit 2026-12-21); a worktree left a few minutes longer costs nothing
REAP_EVERY_S = 600


def _reap_now(worktrees, repo, now=None, stamp=None):
    """-> worktrees.reap(repo), or an empty result when it ran less than REAP_EVERY_S ago (a stamp file)."""
    import time
    from .tasks import state_dir
    now = time.time() if now is None else now
    stamp = Path(stamp or state_dir() / "reap.stamp")    # with the ledger; state_root()/lifecycle was a new folder in the checkout
    try:
        if now - stamp.stat().st_mtime < REAP_EVERY_S:
            return {"removed": [], "kept": [], "told": []}
    except OSError:
        pass
    try:
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(str(now), encoding="utf-8")
    except OSError:
        pass
    return worktrees.reap(repo)


def _say_started(rec, as_json):
    """What `task start` prints of its record. G19.171: a weak acceptance command is said to whoever starts the job."""
    if as_json:
        print(json.dumps(rec, indent=1, ensure_ascii=False))
        return
    from . import acceptline
    print(f"TASK {rec['id']}  {rec['status']} on {rec['on']} model {rec.get('model') or '-'} ({rec.get('how')}): "
          f"{rec.get('answer') or rec.get('log') or rec.get('runbook') or ''}")
    weak = acceptline.general_warning(rec.get("accept"))
    if weak:
        print(f"WARNING  {weak}")


def cmd_task(argv):
    from . import joblease, routing, tasks
    ap = argparse.ArgumentParser(prog="fieldkit task", description=tasks.__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["start", "status", "report", "watch", "lint", "stop", "lease", "adapters", "truth"])
    ap.add_argument("arg", nargs="?", help="start: the brief file; report: the task id")
    ap.add_argument("more", nargs="*", help="watch: more task ids")
    ap.add_argument("--on", help="start, stop, status: a device of the household (the job runs there, over the cable)")
    ap.add_argument("--owner-order", action="store_true", help="stop --on: the owner orders a job another station "
                                                               "started stopped (a real terminal only; logged)")
    ap.add_argument("--cwd", help="start here: the folder the job works in (default: this one)")
    ap.add_argument("--wall", type=int, default=0,
                    help="minutes after which the job is stopped; default 0 = never while it works (a stuck one is still found)")
    ap.add_argument("--title", help="start: the job in plain words (default: the brief's first heading)")
    ap.add_argument("--all", action="store_true", help="status: every ended job, not only the newest")
    ap.add_argument("--since", help="truth: only jobs ended on or after this date (YYYY-MM-DD)")
    ap.add_argument("--for", dest="for_", choices=["small"], help="lint: also check the brief for a small model "
                    "(one command per step, exact push command, PR branch said, an IF REFUSED line)")
    ap.add_argument("--plan", help="start, lint: the plan item (a row id of docs/plan/rows; `fk master` lists them) the brief serves")
    ap.add_argument("--agent", help="start: the coding agent to run (antigravity, agy, gemini, codex, gorilla-opencode, claude)")
    ap.add_argument("--model", help="start: the worker's specific model (e.g. hydrogen, argon, carbon, o4-mini, sonnet)")
    ap.add_argument("--thinking", help="start: the reasoning/thinking level (lowest, low, medium, high, max)")
    ap.add_argument("--difficulty", choices=["normal", "hard", "extreme"],
                    help="start: how hard the job is (default normal = cheap; hard = Opus-class; extreme needs the owner's allow)")
    ap.add_argument("--pin", action="store_true", help="start: keep --model exactly; the router does not go down from it")
    ap.add_argument("--allow-expensive", action="store_true", help="start: let the worker be an expensive model")
    ap.add_argument("--accept", help="start: the acceptance command; done needs a passing reviewer verdict on it")
    ap.add_argument("--again", nargs="?", const=True, default=False, metavar="WHY",
                    help="start: even though the same brief is started and unfinished; with WHY (8+ characters, "
                         "logged) also when it is already done (I-59: a step never runs twice by accident)")
    ap.add_argument("--dropped", metavar="WHY", help="stop: an owner decision made the job needless; the keeper never "
                                                     "restarts it or its row (G19.214)")
    ap.add_argument("--unpark", metavar="ID", help="start: owner only; a parked branch or PR the brief names may be "
                                                   "tried again (logged in state/parked.json)")
    ap.add_argument("--status", choices=list(tasks.STATUSES[1:]))
    ap.add_argument("--branch", default="")
    ap.add_argument("--pr", default="")
    ap.add_argument("--note", default="")
    ap.add_argument("--run", action="store_true", help="start --on: no AI, the line after -- on --tree there "
                                                       "(`fieldkit ARGS`, or a build or test program)")
    ap.add_argument("--tree", help="start --run: the folder the line works on (sent first)")
    ap.add_argument("--artefact", action="append", default=[], help="start --run: a glob to send back (repeat)")
    ap.add_argument("--project", default="Gorilla.Fieldkit", help="start --run: the repository the mandate names")
    ap.add_argument("--once", action="store_true", help="watch: look once (default: look every --every s until a task needs you)")
    ap.add_argument("--act", action="store_true", help="watch: ping silent peers, add owner-inbox lines, write the findings Zero's hook reads")
    ap.add_argument("--stalled", type=int, default=10, help="watch: minutes of silence that make a running task STALLED")
    ap.add_argument("--hours", type=int, default=24, help="watch: an ended task older than this is history")
    ap.add_argument("--every", type=int, default=60, help="watch: seconds between looks")
    ap.add_argument("--scheduled", action="store_true", help="watch: run by the timer (once, prints only findings)")
    ap.add_argument("--schedule", action="store_true", help="watch: show the 5-minute timer (with --apply: install it)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--remove", action="store_true", help="watch: remove the timer")
    ap.add_argument("--json", action="store_true")
    line = []
    if "--" in argv:
        i = argv.index("--")
        argv, line = argv[:i], argv[i + 1:]
    a = ap.parse_args(argv)
    if a.action == "start":
        from . import onestart
        onestart.at_start("task", job=str(a.arg or ""))
    if a.action == "start" and a.run:
        try:
            rec = tasks.start_run(line, a.on, a.tree, a.project, a.artefact, a.wall or 1440, again=a.again)
        except (ValueError, tasks.AlreadyStarted) as e:
            print(f"NOT STARTED  {e}")
            return 3 if isinstance(e, tasks.AlreadyStarted) else 2
        for w in ([] if a.json else rec.get("warnings") or []):
            if w.startswith("WASTEFUL"):               # P35: said once, never a refusal
                print(w)
        print(json.dumps(rec, indent=1, ensure_ascii=False) if a.json else
              f"TASK {rec['id']}  {rec['status']} on {rec['on']} ({rec['how']}): job {rec['job'] or '-'}: "
              f"{rec['answer']}\nNEXT: fieldkit task status (done or failed once the worker's signed result is here)")
        return 0 if rec["status"] == "started" else 3
    if a.action == "lease":                            # I-59: who holds which job and worktree now
        if a.json:
            print(json.dumps([dict(r, live=joblease.live(r)[0]) for r in joblease.all_leases()
                              if not r.get("released")], indent=1, ensure_ascii=False))
        else:
            print("\n".join(joblease.lines()) + "\nNEXT: a LIVE job is never started twice; a STALE one is taken over "
                  "by the next start (logged in state/lifecycle/leases.jsonl)")
        return 0
    if a.action == "lint":
        from . import brieflint
        try:
            text = Path(a.arg).read_text(encoding="utf-8")
        except (OSError, TypeError):
            print("task lint BRIEF.md [--plan ID]")
            return 2
        found = brieflint.lint(text, a.cwd or os.getcwd(), a.plan, need_question=True)
        if a.for_ == "small":
            from . import smallbrief
            found = found + smallbrief.check(text)
        print("\n".join(f"{sev.upper()}  {m}" for sev, m in found) or f"OK  plan id and length (~{brieflint.tokens(text)} tokens)")
        return 3 if found else 0
    if a.action == "start":
        if not a.arg:
            print("task start BRIEF.md --agent AGENT --model MODEL --thinking LEVEL [--on DEVICE]")
            return 2
        if not a.on:                                   # prepare first, execute second (P9); a peer prepares for itself
            from ..core import prepare
            if not prepare.gate(a.arg):
                print("NOT STARTED  prepare is not READY (above)")
                return 3
        try:
            rec = tasks.start(a.arg, on=a.on, cwd=a.cwd, wall=a.wall, title=a.title, again=a.again, plan=a.plan,
                              model=a.model, accept=a.accept, allow_expensive=a.allow_expensive, unpark=a.unpark,
                              pin=a.pin, agent=a.agent, thinking=a.thinking, require_choice=True, need_question=True, need_accept=True,
                              difficulty=a.difficulty)
        except routing.ModeRefused as e:               # heat, slot or mode: saved, never dropped; the keeper starts it
            _wait(a, str(e))
            return 3
        except (routing.ModelParked, tasks.DefectOpen) as e:   # these need a decision; waiting would not change them
            print(f"NOT STARTED  {e}")
            return 3
        except (tasks.AlreadyStarted, tasks.Parked, joblease.Held) as e:
            print(f"NOT STARTED  {e}")
            from .. import refusals              # a refusal repeated becomes a defect row (plan R14)
            refusals.record("task", f"not started: {e}")
            return 3
        except ValueError as e:
            print(f"NOT STARTED  {e}")
            from .. import refusals
            refusals.record("task", f"not started: {e}")
            return 2
        try:                                           # G13.11 part 10: once per machine, when Zero is off
            from ..zero import switch
            tip = switch.tip()
            if tip:
                print(tip)
        except Exception:  # noqa: BLE001
            pass
        if rec["status"] == "not-started" and str(rec.get("answer", "")).startswith("no worktree"):
            _wait(a, rec["answer"])
            return 3
        _say_started(rec, a.json)
        if rec["status"] == "started":
            try:
                from . import watchguard
                watchguard.note_start(rec["id"])
                if os.environ.get("FIELDKIT_AUTOWATCH", "on") != "off":   # G15.4: nobody has to remember the watcher
                    watchguard.start_watcher(rec["id"])
            except Exception:  # noqa: BLE001 - a note that cannot be written never stops a job
                pass
            if not a.json:
                print(f"NEXT: fieldkit task watch {rec['id']}   (run it in the background: a headless job never wakes this session)")
        return 0 if rec["status"] == "started" else 3
    if a.action == "report":
        if not (a.arg and a.status):
            print("task report ID --status done|failed|blocked [--branch B] [--pr URL] [--note TEXT]")
            return 2
        if a.status == "done":                         # G15.4: done needs the work on GitHub, green or pending, not red
            from . import batchrows, donegate
            a.branch = donegate.no_branch(a.branch)
            why = (batchrows.refusal(tasks.ledger().get(a.arg), a.note) or donegate.refusal(a.branch, a.pr)
                   or donegate.open_row_refusal(tasks.ledger().get(a.arg), a.branch, a.pr, a.note))
            if why:
                print(f"NOT REPORTED  {why}")
                from .. import refusals
                refusals.record("task", f"not reported done: {why}")
                return 3
        try:
            rec = tasks.report(a.arg, a.status, a.branch, a.pr, a.note)
        except tasks.E2EMissing as e:
            print(f"NOT REPORTED  {e}")
            from .. import refusals
            refusals.record("task", f"not reported done: {e}")
            return 3
        except tasks.BeingJudged as e:
            print(f"NOT RECORDED YET  {e}")
            return 0
        print(f"TASK {rec['id']}  {rec['status']}" + (f"  verdict {rec['verdict']}: {rec['verdict_why']}"
                                                       if rec.get("verdict") else ""))
        from . import keeper                           # G18.115: the place this job leaves is filled now, not at the timer's
        if not keeper.hook_off({k: v for k, v in os.environ.items() if k not in keeper.REFILL_STRIPS}):     # next beat
            from ..zero import schedule
            schedule.run_now(keeper.JOB, resting_ok=True)   # the scheduler starts the pass as the timer does, never this
            # job; asked also while the round rests: a resting pass still fills the place this job leaves (G19.545)
        if a.status == "done" and rec["status"] == "done":    # G15.4: old open plan rows this change touched, said once
            from . import donegate
            for line in donegate.old_rows_lines(a.branch):
                print(line)
        return 0 if rec["status"] == a.status else 3
    if a.action == "truth":                            # G15.4: done = reached main (lifecycle/jobtruth.py)
        from . import jobtruth
        return jobtruth.main((["--json"] if a.json else []) + (["--since", a.since] if getattr(a, "since", None) else []))
    if a.action == "stop":
        if not a.arg:
            print("task stop ID: stops the task's runner and its worker (process group and worktree)")
            return 2
        from . import jobadapters, taskstop
        t = tasks.ledger().get(a.arg)
        if a.on:                                       # G11.17: the far listener stops it and sends the evidence
            from ..peers import link
            code = link.stop_remote((t or {}).get("peer_job") or a.arg, a.on, a.owner_order, as_json=a.json)
            if code == 0 and t and t.get("status") == "started":
                tasks.report(a.arg, "failed", note=f"closed by task stop --on {a.on}")
            return code
        if not t:
            print(f"task stop: no task {a.arg}")
            return 2
        ev = jobadapters.stop(dict(t, agent=t.get("agent") or "claude"))     # the one registry (agent_jobs.yaml)
        if t.get("status") == "started" and ev.get("ok"):
            tasks.report(a.arg, "failed", note="closed by task stop")
        taskstop.mark_dropped(tasks, a.arg, t, a.dropped)
        print(json.dumps(ev, indent=1) if a.json else jobadapters.evidence_line(ev))
        print("NEXT: " + ("a process survived the forced kill: look at it by PID" if ev.get("left") else
                          "fieldkit task status"))
        return 0 if ev.get("ok") else 3
    if a.action == "adapters":                         # G11.17: every agent's jobs, one registry
        from . import jobadapters
        return jobadapters.main(["--json"] if a.json else [])
    if a.action == "status" and a.on:                  # G11.17: the jobs the cable started on that computer
        from ..peers import link
        r = link.call({"verb": "task-list"}, timeout=30, device=a.on)
        if a.json or not r.get("ok"):
            print(json.dumps(r, indent=1, ensure_ascii=False))
            return 0 if r.get("ok") else 3
        print(f"JOBS on {r.get('host') or a.on}: {len(r.get('jobs') or [])}")
        for j in r.get("jobs") or []:
            print(f"  {j.get('id')}  {j.get('agent')}  PID {j.get('pid')}  {'alive' if j.get('alive') else 'ended'}  "
                  f"{j.get('status')}  from {j.get('from_host') or '?'}  task {j.get('task') or '-'}  {j.get('worktree')}")
        print(f"NEXT: fieldkit task stop JOB --on {a.on}")
        return 0
    if a.action == "watch":
        from . import watch
        if a.more:
            a.arg = ",".join([x for x in [a.arg] + a.more if x])
        return watch.run_marked(a)
    new = tasks.ingest()
    done = tasks.collect_jobs(tasks.ledger())          # run jobs whose signed result came back
    from . import worktrees
    led = tasks.ledger()
    tasks.settle(led, merged=tasks.budgeted_merged())    # judged first; GitHub asked 20 s in all (G18.25)
    gone = _reap_now(worktrees, a.cwd or os.getcwd())    # job worktrees whose work is on origin
    resumed = tasks.resume_waiting(led)                  # P9 f: a job that waited for the claude login goes on
    tasks.attach_owner_actions(led)
    led = _scope(a, led)
    if a.json:
        from . import waiting
        saved = [{"id": r["key"], "status": "waiting", "title": r.get("title") or r.get("brief_name"),
                  "why": r.get("why"), "brief": r.get("brief"), "place": i}
                 for i, r in enumerate(_saved_for(a, waiting), 1)]   # G14.104
        print(json.dumps(list(led.values()) + saved, indent=1, ensure_ascii=False))
    else:
        print("\n".join(tasks.lines(led, everything=a.all)))
        from . import waiting
        saved = waiting.lines()
        if saved:
            print(f"{len(saved)} saved job(s) waiting to start by themselves:")
        for line in saved:
            print(line)
        for tid in resumed:
            print(f"{tid}: resumed - the claude login works again (it waited as waiting-auth)")
        if new:
            print(f"{len(new)} report(s) came over the cable")
        if done:
            print(f"{len(done)} run job result(s) checked")
        for line in gone.get("told", []):
            print(line)
        for w, why in gone["kept"]:
            print(f"worktree kept: {w} ({why})")
    return 0


def _scope(a, led):
    """G19.227: `task status ID` answers for ID alone, never the whole ledger; an unknown ID says so and exits 1."""
    if a.action != "status" or not a.arg:
        return led
    from . import tasks
    one = led.get(a.arg) or tasks.find(a.arg)
    if not one:
        print(json.dumps({"id": a.arg, "error": "no such task"}) if a.json else f"no such task: {a.arg}")
        print("NEXT: fieldkit task status")
        raise SystemExit(1)
    return {a.arg: one}


def _saved_for(a, waiting):
    return [] if a.action == "status" and a.arg else waiting.items()


def main(argv=None, prog="fieldkit sessions"):
    from . import protocol, sweep
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["friction"]:
        return cmd_friction(argv[1:])
    if argv[:1] == ["task"]:
        return cmd_task(argv[1:])
    if argv[:1] == ["roundup"]:                   # read the open sessions without waking them (I-51)
        from . import roundup
        return roundup.main(argv[1:])
    if argv[:1] == ["hidden"]:                    # sessions the owner cannot see or stop (lifecycle/hidden.py)
        from . import hidden
        return hidden.main(argv[1:])
    if argv[:1] == ["procs"]:                     # every AI process here: provider, headless or not, who, spend (G14.109)
        from . import aiprocs
        return aiprocs.main(argv[1:])
    if argv[:1] == ["board"]:                     # every finished session leaves its Board row (plan R3)
        from . import board
        return board.main(argv[1:])
    if argv[:1] == ["tag"]:                       # session titles carry their machine's tag (peers/machine.py)
        from ..peers import machine
        return machine.sessions_main(argv[1:])
    if argv[:1] == ["agent-sessions"]:            # merge sessions: agent-sessions -> sessions
        from ..sessioncontrol import engine as sessions_engine    # the Rust reader answers, the old one only as fallback
        return sessions_engine.agent_sessions_main(argv[1:])
    if argv[:1] == ["sessions-nested"]:           # merge sessions: sessions-nested -> sessions
        from . import nested
        return nested.main(argv[1:])
    if argv[:1] == ["session-review"]:            # merge sessions: session-review -> sessions
        from .. import session_review
        return session_review.main(argv[1:])
    ap = argparse.ArgumentParser(prog=prog, description="\n\n".join(__doc__.split("\n\n")[:2]),
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("sweep", help="retire sessions that are finished")
    s.add_argument("--idle-minutes", type=int)
    s.add_argument("--keep", action="append", default=[])
    s.add_argument("--interval", type=float, default=1.0, help="CPU is measured over this many seconds (0: not)")
    s.add_argument("--json", action="store_true")
    p = sub.add_parser("protocol", help="print the done protocol a brief ends with")
    p.add_argument("--task")
    p.add_argument("--headless", action="store_true")
    p.add_argument("--no-code", action="store_true", help="a job that changed no code: only clean-up and exit")
    r = sub.add_parser("rule", help="install the standing rule block for agents")
    r.add_argument("--install", nargs="*", metavar="PATH")
    r.add_argument("--all", action="store_true", help="install into every agent's global file that exists")
    sub.add_parser("doctor", help="check rule files, session store and ledger")
    sub.add_parser("agent-sessions", add_help=False, help="list, find, read and export coding agent sessions")
    sub.add_parser("sessions-nested", add_help=False, help="check and protect nested side sessions from archive")
    sub.add_parser("session-review", add_help=False, help="find and export saved agent conversations to Markdown")
    a = ap.parse_args(argv)
    cmd = a.cmd or "sweep"
    if cmd == "sweep":
        cfg = sweep.config()
        if getattr(a, "idle_minutes", None):
            cfg["idle_minutes"] = a.idle_minutes
        rows = sweep.sweep(interval=getattr(a, "interval", 1.0), cfg=cfg, keep=tuple(getattr(a, "keep", [])))
        if getattr(a, "json", False):
            print(json.dumps({"summary": sweep.summary(rows), "opus_idle": sweep.opus_lines(rows), "rows": rows}, indent=1, ensure_ascii=False))
        else:
            for x in rows:
                cpu = "-" if x["cpu_pct"] is None else f"{x['cpu_pct']:.0f}%"
                print(f"{x['state'].upper():<9} {x['id'][:14]}  {_gb(x['rss']):>9} {cpu:>5}  "
                      f"{x['title'][:50]:<50} {x['why']}" + (f"\n          fix: {x['fix']}" if x["fix"] else "")
                      + (f"\n          no Board row: fieldkit board add {x['cli']}" if x.get("board") == "missing"
                         else ""))
            print(sweep.summary(rows))
            for ln in sweep.opus_lines(rows):
                print(ln)
        return 3 if sweep.totals(rows)["finished"] else 0        # 3 = findings (AGENTS.md); 1 is an error
    if cmd == "protocol":
        print(protocol.done_protocol(a.task, a.headless, code=not a.no_code), end="")
        return 0
    if cmd == "rule":
        if a.install is None and not a.all:
            print(protocol.rule_text(), end="")
            return 0
        paths = list(a.install or [])
        if a.all:
            paths += [str(p) for p in protocol.rule_files().values() if p.is_file()]
        for x in paths:
            print(f"{protocol.install_rule(x):<8} {x}")
        return 0
    if cmd == "doctor":
        return doctor()
    return 2


def doctor():
    from . import protocol, tasks
    from . import desktop
    ok = True
    print("lifecycle 1.0.0 doctor")
    for name, path in protocol.rule_files().items():
        here = path.is_file()
        good = protocol.rule_present(path)
        if here and not good:
            ok = False
        print(f"  [{'ok' if good or not here else 'NO'}] rule in {name}: {path}"
              + ("" if good else " (agent not installed here)" if not here else
                 f" - fieldkit sessions rule --install {path}"))
    stores = desktop.store_dirs()
    print(f"  [{'ok' if stores else '--'}] desktop session store: {', '.join(map(str, stores)) or 'none (no Claude desktop app here)'}")
    try:
        from ..peers import link
        h = link.household()
        reg, why = link.approvals()
        print(f"  [{'ok' if h else '--'}] household: {len(link.others(h)) if h else 0} peer(s); link.yaml: {why}"
              + (f", allow_start {reg.get('allow_start')}" if reg else ""))
    except Exception as e:  # noqa: BLE001
        print(f"  [--] link: {e}")
    print(f"  [ok] ledger: {tasks.ledger_path()} ({len(tasks.ledger())} task(s))")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
