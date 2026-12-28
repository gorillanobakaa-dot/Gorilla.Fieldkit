"""One job runs once (bug I-59, owner 2026-12-11) and one wake per session (I-58): the job lease, one writer per
worktree, the same brief never run twice by accident, notes for Zero reaching the current Zero, "stalled" meaning
stalled, and a burst of notes waking a session once. Every refusal is proven to fire (and tests/no_double_jobs_mutations.yaml
proves each would be caught if it stopped firing). Fake processes and clocks, tmp folders, no model, no cable."""
import json
import socket
import time

import pytest

from fieldkit.lifecycle import joblease, keeper, tasks, watch
from fieldkit.peers import ear_wake
from fieldkit.zero import channels as ch
from fieldkit.zero import net

NOW = 1_800_000_000.0
HOST = socket.gethostname()


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))
    (tmp_path / "lc").mkdir()
    return tmp_path


def up(pid):
    return lambda p: p == pid


DEAD = lambda p: False                                    # noqa: E731


# ---------------------------------------------------------------- 1. one lease per job

def test_a_live_lease_refuses_a_second_runner_of_the_job(tmp_path):
    joblease.take("T-1", 4242, tmp_path / "wt", "h1", now=NOW, alive=up(4242))
    with pytest.raises(joblease.Held, match="held by job T-1"):
        joblease.check(job="T-1", now=NOW + 60, alive=up(4242))
    lines = (tmp_path / "lc" / "leases.jsonl").read_text(encoding="utf-8")
    assert '"kind": "refused"' in lines


def test_a_stale_lease_is_taken_over_and_logged(tmp_path):
    joblease.take("T-1", 4242, tmp_path / "wt", "h1", now=NOW, alive=up(4242))
    rec = joblease.take("T-2", 5151, tmp_path / "wt", "h1", now=NOW + 60, alive=DEAD)
    assert rec["took_over"] == ["T-1"]
    assert joblease.read("T-1")["released"]
    log = [json.loads(x) for x in (tmp_path / "lc" / "leases.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(x["kind"] == "takeover" and x["job"] == "T-1" and "is gone" in x["why"] for x in log)


def test_a_live_pid_here_holds_until_its_wall_budget_ends():
    rec = {"job": "T-1", "pid": 7, "host": HOST, "since": NOW, "beat": NOW, "wall": 60}
    assert joblease.live(rec, NOW + 50 * 60, alive=up(7))[0]                 # a long command: still held
    assert not joblease.live(rec, NOW + (60 + joblease.SLACK_MIN + 1) * 60, alive=up(7))[0]


def test_a_job_proven_to_run_holds_its_lease_past_every_clock():
    """2026-12-22: after its time budget a job that still worked lost its worktree to a second runner."""
    import os
    from fieldkit.lifecycle import jobpid
    mine = {"job": "T-1", "pid": os.getpid(), "born": jobpid.birth(os.getpid()), "host": HOST, "since": NOW, "beat": NOW,
            "wall": 60}
    assert joblease.live(mine, NOW + 30 * 86400)[0]
    assert not joblease.live(dict(mine, born=dict(mine["born"], create_time=1.0)), NOW + 60)[0]      # another program


def test_a_lock_is_broken_only_when_its_holder_is_gone(tmp_path):
    import os
    from fieldkit.lifecycle import jobpid
    p = tmp_path / "x.lock"

    def lock(text, age_s):
        p.write_text(text)
        os.utime(p, (time.time() - age_s,) * 2)
        return p
    born = lambda at: lambda pid, how=None: at      # noqa: E731
    old = time.time() - 90000
    assert not jobpid.lock_left(lock("7", 86400), pid_alive=up(7), create_time=born(old))        # slow, not dead
    assert jobpid.lock_left(lock("7", 0), pid_alive=DEAD, create_time=born(None))                # gone: at once
    assert jobpid.lock_left(lock("7", 86400), pid_alive=up(7), create_time=born(time.time()))    # its number was given away
    assert not jobpid.lock_left(lock("", 5)) and jobpid.lock_left(lock("", 60))                  # no PID in it
    assert not jobpid.lock_left(tmp_path / "none")


def test_no_default_puts_a_clock_on_a_job():
    import inspect
    from fieldkit.lifecycle import antigravity_harness, costguard
    assert inspect.signature(antigravity_harness.dispatch_task).parameters["wall"].default == 0
    assert int(costguard.policy()["fresh"]["wall_min"]) == 0


def test_a_far_lease_is_never_dropped_for_silence_alone():
    rec = {"job": "T-1", "pid": 7, "host": "OTHER-PC", "since": NOW, "beat": NOW, "wall": 60}
    assert joblease.live(rec, NOW + 60, alive=DEAD)[0]
    ok, why = joblease.live(rec, NOW + (joblease.STALE_MIN + 1) * 60, alive=DEAD)
    assert ok and "silent is not dead" in why


def test_an_unknown_pid_state_is_held_never_guessed_free():
    def boom(p):
        raise OSError("no access")
    rec = {"job": "T-1", "pid": 7, "host": HOST, "since": NOW, "beat": NOW, "wall": 60}
    assert joblease.live(rec, NOW + 60, alive=boom)[0]


# ---------------------------------------------------------------- 2. one writer per worktree

def edit(path, sid="bbbbbbbb-2"):
    return {"tool_name": "Write", "tool_input": {"file_path": str(path)}, "session_id": sid, "cwd": str(path.parent)}


def test_a_second_session_writing_in_a_held_worktree_is_refused(tmp_path):
    wt = tmp_path / "wt-job-T-1"
    wt.mkdir()
    joblease.take("T-1", 4242, wt, "h1", now=NOW, alive=up(4242))
    deny = joblease.pretool(edit(wt / "a.py"), env={}, now=NOW + 60, alive=up(4242))
    reason = deny["hookSpecificOutput"]["permissionDecisionReason"]
    assert deny["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "ONE WRITER PER WORKTREE" in reason and "job T-1" in reason and "since" in reason


def test_the_jobs_own_worker_writes_and_its_session_is_recorded(tmp_path):
    wt = tmp_path / "wt-job-T-1"
    wt.mkdir()
    joblease.take("T-1", 4242, wt, "h1", now=NOW, alive=up(4242))
    env = {joblease.JOB_ENV: str(tmp_path / "jobs" / "T-1" / "work")}
    assert joblease.pretool(edit(wt / "a.py", "cccccccc-3"), env=env, now=NOW + 60, alive=up(4242)) is None
    assert joblease.read("T-1")["session"] == "cccccccc-3"
    assert joblease.pretool(edit(wt / "b.py", "cccccccc-3"), env={}, now=NOW + 90, alive=up(4242)) is None


def test_outside_a_held_worktree_or_after_the_job_nothing_is_refused(tmp_path):
    wt = tmp_path / "wt-job-T-1"
    wt.mkdir()
    joblease.take("T-1", 4242, wt, "h1", now=NOW, alive=up(4242))
    assert joblease.pretool(edit(tmp_path / "elsewhere.py"), env={}, now=NOW, alive=up(4242)) is None
    assert joblease.pretool(edit(wt / "a.py"), env={}, now=NOW, alive=DEAD) is None


def test_a_job_started_before_leases_still_holds_its_worktree(tmp_path):
    wt = tmp_path / "wt-job-T-0"
    wt.mkdir()
    (tmp_path / "wt-job-T-0.json").write_text(json.dumps({"pid": 99, "task": "T-0"}), encoding="utf-8")
    with pytest.raises(joblease.Held, match="process 99 runs"):
        joblease.check(worktree=wt, alive=up(99))
    joblease.check(worktree=wt, alive=DEAD)


# ---------------------------------------------------------------- 3. same brief, one job; the keeper's resume

def brief(tmp_path, text="Do the job.\nPLAN ITEM: G11.99\n", name="brief.md"):
    b = tmp_path / name
    b.write_text(text, encoding="utf-8")
    return b


def start(b, tmp_path, **kw):
    kw.setdefault("worktree", lambda r, t: (None, "test"))
    kw.setdefault("launch", lambda a: {"pid": 4242, "log": ""})
    kw.setdefault("title", f"Publish the local tools in the {b.stem} cards")
    return tasks.start(b, cwd=tmp_path, plan="G11.99", **kw)


@pytest.fixture
def quiet_start(monkeypatch):
    from fieldkit.lifecycle import brieflint, modelauth, models, routing
    monkeypatch.setattr(brieflint, "lint", lambda *a, **k: [])
    monkeypatch.setattr(models, "require", lambda m, *a, **k: m)
    monkeypatch.setattr(routing, "admit", lambda *a, **k: (True, ""))
    monkeypatch.setattr(modelauth, "check", lambda *a, **k: {"ok": True, "why": "test"})
    monkeypatch.setattr(tasks, "board", lambda *a, **k: None)
    monkeypatch.setattr(tasks, "_room", lambda *a, **k: None)


def test_a_finished_brief_is_refused_unless_again_why(tmp_path, quiet_start, monkeypatch):
    from fieldkit.peers import peers
    monkeypatch.setattr(peers, "pid_alive", DEAD)
    b = brief(tmp_path)
    first = start(b, tmp_path, now=NOW)
    tasks.report(first["id"], "done", branch="feat/x")
    with pytest.raises(tasks.AlreadyDone, match=f"already done: {first['id']}"):
        start(b, tmp_path, now=NOW + 60)
    with pytest.raises(tasks.AlreadyDone):
        start(b, tmp_path, now=NOW + 60, again=True)                        # a bare --again is not a reason
    with pytest.raises(tasks.AlreadyDone):                                   # the same plan row, other words
        start(brief(tmp_path, "Another brief.\nPLAN ITEM: G11.99\n", "b2.md"), tmp_path, now=NOW + 60)
    rec = start(b, tmp_path, now=NOW + 60, again="owner asked for a second run")
    assert rec["status"] == "started" and rec["again"] == "owner asked for a second run"


def test_a_new_stage_of_an_open_row_starts_a_done_row_refuses(tmp_path, quiet_start, monkeypatch):
    # G17.29 has many stages: a finished stage A must not refuse wave 2b (found by Zero 2026-12-21)
    from fieldkit.peers import peers
    monkeypatch.setattr(peers, "pid_alive", DEAD)
    rows = tmp_path / "docs" / "plan" / "rows"
    rows.mkdir(parents=True)
    (rows / "G11.99.md").write_text("---\nstate: OPEN\n---\nmany stages\n", encoding="utf-8")
    first = start(brief(tmp_path), tmp_path, now=NOW)
    tasks.report(first["id"], "done", branch="feat/a")
    rec = start(brief(tmp_path, "Stage two, other words.\nPLAN ITEM: G11.99\n", "b2.md"), tmp_path, now=NOW + 60)
    assert rec["status"] == "started"
    (rows / "G11.99.md").write_text("---\nstate: DONE (PR 1)\n---\nmany stages\n", encoding="utf-8")
    with pytest.raises(tasks.AlreadyDone):                                   # a DONE row still refuses
        start(brief(tmp_path, "Stage three.\nPLAN ITEM: G11.99\n", "b3.md"), tmp_path, now=NOW + 120)


def test_a_resume_waits_while_the_last_runner_holds_the_worktree(tmp_path, quiet_start, monkeypatch):
    from fieldkit.peers import peers
    wt = tmp_path / "wt-job-T-A"
    wt.mkdir()
    joblease.take("T-A", 4242, wt, "hA", now=NOW, alive=up(4242))
    monkeypatch.setattr(peers, "pid_alive", up(4242))
    launched = []
    with pytest.raises(joblease.Held, match="the worktree"):
        start(brief(tmp_path, "RESUME T-A\nPLAN ITEM: G11.98\n", "resume.md"), tmp_path, now=NOW + 60,
              again="keeper resume of T-A", worktree=lambda r, t: (wt, "resumed"),
              launch=lambda a: launched.append(a) or {"pid": 5151})
    assert launched == []
    monkeypatch.setattr(peers, "pid_alive", DEAD)                            # the runner exited: the resume goes
    rec = start(brief(tmp_path, "RESUME T-A\nPLAN ITEM: G11.98\n", "resume.md"), tmp_path, now=NOW + 120,
                again="keeper resume of T-A", worktree=lambda r, t: (wt, "resumed"),
                launch=lambda a: {"pid": 5151, "log": ""})
    assert rec["status"] == "started" and rec.get("took_over") == ["T-A"]


def test_a_live_runner_of_the_same_brief_holds_it(tmp_path, quiet_start, monkeypatch):
    from fieldkit.peers import peers
    monkeypatch.setattr(peers, "pid_alive", up(4242))
    b = brief(tmp_path)
    first = start(b, tmp_path, now=NOW)
    monkeypatch.setattr(tasks, "running_twin", lambda *a, **k: None)          # past the ledger's own wall window
    with pytest.raises(joblease.Held, match=first["id"]):
        start(b, tmp_path, now=NOW + 60)


def test_the_keeper_never_restarts_a_job_blocked_on_the_owner():
    assert keeper.waits_on_owner({"status": "blocked", "note": "D8 PARKED, waits on owner inbox 423"})
    assert keeper.waits_on_owner({"status": "blocked", "note": "needs inbox [423]"})
    assert not keeper.waits_on_owner({"status": "blocked", "note": "CI red, fix pending"})
    assert not keeper.waits_on_owner({"status": "died", "note": "inbox 423"})


# ---------------------------------------------------------------- 4. notes reach the current Zero

ZERO = "claude:aaaaaaaa@HOSTA"
OLD = "claude:11cbf8ae@HOSTA"
ME = "claude:bbbbbbbb@HOSTA"


@pytest.fixture
def anet(tmp_path, monkeypatch):
    (tmp_path / "coord").mkdir()
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    monkeypatch.setenv("FIELDKIT_AUTOPILOT_STATE", str(tmp_path / "autopilot"))
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))
    from fieldkit.autopilot import inbox, room
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "autopilot" / "inbox")
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")
    monkeypatch.setattr(net, "machine", lambda: "HOSTA")
    monkeypatch.setattr(net, "_key", lambda: None)
    monkeypatch.setattr(net, "ingest_cable", lambda *a, **k: 0)
    monkeypatch.setattr(ch, "default", lambda: [])
    from fieldkit.hub import client as hub
    monkeypatch.setattr(hub, "bridge_send", lambda e, env=None: False)
    net.open_net(OLD, channels=[], now=NOW, env={})
    net.handover(OLD, to=ZERO, channels=[], now=NOW + 10, env={})
    return tmp_path


def test_a_note_to_zero_resolves_to_the_current_zero_at_send_time(anet):
    for to in ("zero", "Zero", "zero@HOSTA"):
        e = net.send(ME, "report", to=to, channels=[], now=NOW + 60, wake=lambda *a: None)["entry"]
        assert e["to"] == ZERO and e["data"]["expect"] == [ZERO]


def test_a_note_to_a_superseded_zero_is_forwarded_and_logged(anet):
    e = net.send(ME, "report", to=OLD, channels=[], now=NOW + 60, wake=lambda *a: None)["entry"]
    assert e["to"] == ZERO and e["data"]["forwarded_from"] == OLD
    assert "lost the Zero seat" in e["data"]["forwarded_why"] and e["text"].startswith(f"[for {OLD}")


def test_a_note_to_an_ended_station_goes_to_zero(anet):
    gone = "claude:64c0ee96@HOSTA"
    st = net.load_stations()
    net.renew(st, gone, net.load_net(), NOW - 10 * 3600, via="hook")
    net.save_stations(st)
    e = net.send(ME, "report", to=gone, channels=[], now=NOW + 60, wake=lambda *a: None)["entry"]
    assert e["to"] == ZERO and e["data"]["forwarded_from"] == gone


def test_the_cli_send_of_a_station_goes_to_zero_not_to_everyone(anet, monkeypatch, capsys):
    monkeypatch.setattr(net, "send", lambda me, text, to, *a, **k: {"entry": {"id": "M-1", "to": to}, "pushed": []})
    assert net.main(["send", "stage", "done", "--as", "claude:bbbbbbbb"]) == 0
    assert "SENT M-1 to zero" in capsys.readouterr().out


def test_a_wake_line_is_shown_to_zero_alone():
    w = {"kind": "msg", "from": "ear-supervisor@HOSTA", "to": "*", "text": "WAKE local_1c0a M-1"}
    assert not net._addressed(w, ME)
    assert net._addressed(dict(w, to=ZERO), ZERO)
    assert not net._addressed(dict(w, to="claude:aaaaaaaa"), ZERO)


# ---------------------------------------------------------------- 5. stalled means stalled

def started(tmp_path, pid=4242):
    wt = tmp_path / "wt-job-T-S"
    return {"T-S": {"id": "T-S", "status": "started", "on": "here", "pid": pid, "at": "2027-01-15 08:00:00",
                    "worktree": str(wt), "title": "job"}}


def test_a_long_command_in_the_jobs_process_is_not_a_stall(tmp_path):
    led = started(tmp_path)
    t0 = watch._t("2027-01-15 08:00:00")
    rooms = {"wt-job-t-s": t0 + 60}
    f = watch.findings(led, now=t0 + 3600, alive=up(4242), rooms=rooms, running=lambda pid, since: True)
    assert not [x for x in f if x["state"] == "STALLED"]
    f = watch.findings(started(tmp_path), now=t0 + 3600, alive=up(4242), rooms=rooms,
                       running=lambda pid, since: False)
    assert [x["id"] for x in f if x["state"] == "STALLED"] == ["T-S"]


def test_a_room_line_of_the_job_is_a_sign_of_life(tmp_path):
    t0 = watch._t("2027-01-15 08:00:00")
    f = watch.findings(started(tmp_path), now=t0 + 3600, alive=up(4242), rooms={"wt-job-t-s": t0 + 3500},
                       running=lambda pid, since: False)
    assert not [x for x in f if x["state"] == "STALLED"]


def test_room_last_reads_the_folder_of_each_line():
    tail = ["2027-01-15 08:01:00\tcccccccc@wt-job-T-S\tsid\tcommit\tx", "garbage"]
    assert watch.room_last(tail) == {"wt-job-t-s": watch._t("2027-01-15 08:01:00")}


def test_command_running_needs_a_child_born_after_the_line():
    assert watch.command_running(7, 1000.0, children=[1200.0])
    assert not watch.command_running(7, 1000.0, children=[100.0])            # an old helper (an MCP server)
    assert not watch.command_running(7, 0, children=[1200.0])


# ---------------------------------------------------------------- I-58: one wake per session

def test_a_burst_of_notes_wakes_a_session_once(tmp_path, monkeypatch):
    monkeypatch.setattr(ear_wake, "woken_path", lambda: tmp_path / "ears" / "woken.json")
    burst = [{"station": "claude:d@H", "host_session": "local_1c0addeb", "id": f"M-{i}", "at": ""} for i in range(120)]
    monkeypatch.setattr(ear_wake, "scan", lambda now=None: ("claude:z@H", list(burst)))
    sent = []
    assert len(ear_wake.run(now=NOW, send=sent.append)) == 1
    assert sent == ["WAKE local_1c0addeb M-0 (+119 more notes)"]
    burst[:] = [dict(b, id=f"N-{i}") for i, b in enumerate(burst)]
    assert ear_wake.run(now=NOW + 60, send=sent.append) == [] and len(sent) == 1       # inside the window
    rate = json.loads((tmp_path / "ears" / "wake-rate.json").read_text(encoding="utf-8"))
    assert rate["local_1c0addeb"] == {"last": NOW, "sent": 1, "suppressed": 120}
    assert len(ear_wake.run(now=NOW + ear_wake.WAKE_WINDOW_S + 1, send=sent.append)) == 1


def test_one_pass_wakes_at_most_a_few_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(ear_wake, "woken_path", lambda: tmp_path / "ears" / "woken.json")
    many = [{"station": f"claude:{i}@H", "host_session": f"local_{i}", "id": f"M-{i}", "at": ""} for i in range(20)]
    monkeypatch.setattr(ear_wake, "scan", lambda now=None: ("claude:z@H", many))
    sent = []
    ear_wake.run(now=NOW, send=sent.append)
    assert len(sent) == ear_wake.MAX_WAKES_PER_RUN


def test_the_direct_wake_is_rate_limited_too(tmp_path, monkeypatch):
    monkeypatch.setattr(ear_wake, "woken_path", lambda: tmp_path / "ears" / "woken.json")
    assert ear_wake.allow("local_x", NOW)
    assert not ear_wake.allow("local_x", NOW + 5)
    assert ear_wake.load_rate()["local_x"]["suppressed"] == 1


def test_g19_262_a_job_marked_for_the_owner_starts_when_its_inbox_item_is_done():
    class P:
        closed = {423}
        def inbox_settled(self, n): return n in self.closed
    note = {"status": "blocked", "note": "D8 PARKED, waits on owner inbox 423"}
    assert keeper.INBOX_NO.search(note["note"]).group(1) == "423"                  # the case is there: the note names an item
    st = {"done": {"restart:T-1": "s", "restart:T-2": "s"}, "owner_wait": {"restart:T-1": 423, "restart:T-2": 424}}
    keeper._reopen_owner_waits(P(), st)
    assert "restart:T-1" not in st["done"] and "restart:T-1" not in st["owner_wait"]   # item 423 settled: the mark clears
    assert "restart:T-2" in st["done"] and st["owner_wait"] == {"restart:T-2": 424}    # item 424 still open: it stays



def test_g19_262_a_parked_job_is_read_again_and_restarts_when_its_cause_is_over(monkeypatch):
    from fieldkit.lifecycle import slotfill
    monkeypatch.setattr(slotfill, "pr_state", lambda p, n: "MERGED" if n == 77 else "OPEN")

    class P:
        def work_left(self, t): return "left"
    def w(why): return {"why": why, "key": "restart:T-1", "job": "T-1", "worktree": "x", "looked": 1000}
    st = {"done": {"restart:T-1": "s"}, "restarts": {"R1": 1, "R2": 1}, "parked": {"R1": "s", "R2": "s"},
          "parked_why": {"R1": w("waits for pull request 77"), "R2": w("waits for pull request 78")}}
    assert st["restarts"]["R1"] == 1                                                # the case is there
    keeper._reopen_parked(P(), st, 2000)
    assert "R1" not in st["parked"] and "R1" not in st["restarts"] and "restart:T-1" not in st["done"]
    assert "R2" in st["parked"] and "R2" in st["parked_why"]                        # PR 78 still open: stays parked
