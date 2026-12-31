# Version: 1.0.0 · updated 26-10-30
"""fieldkit task watch (plan Z1): UNHANDLED, STALLED and DIED are found, acted on once, and shown to Zero."""
import argparse
import json
import time

from fieldkit.lifecycle import tasks, watch
from fieldkit.zero import schedule

NOW = time.mktime(time.strptime("2026-10-30 12:00:00", "%Y-%m-%d %H:%M:%S"))


def at(minutes_ago):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(NOW - minutes_ago * 60))


def task(tid, status="started", on="here", ago=60, **kw):
    return {"id": tid, "status": status, "on": on, "at": at(ago), "title": f"job {tid}", "hash": "h" + tid,
            "brief": "/b.md", **kw}


def find(led, **kw):
    return {f["id"]: f["state"] for f in watch.findings(led, now=NOW, alive=kw.pop("alive", lambda p: True), **kw)}


def test_blocked_without_follow_up_is_unhandled():
    led = {"T-1": task("T-1", "blocked", on="vaio", reported=at(40), note="stuck")}
    assert find(led) == {"T-1": "UNHANDLED"}


def test_a_later_task_of_the_same_brief_handles_it():
    led = {"T-1": task("T-1", "blocked", ago=90, reported=at(80)),
           "T-2": {**task("T-2", ago=30), "hash": "hT-1"}}
    assert "T-1" not in find(led, stalled_min=999)


def test_old_ended_task_is_history():
    assert find({"T-1": task("T-1", "failed", ago=60 * 30, reported=at(60 * 29))}) == {}


def test_done_task_is_not_a_finding():
    assert find({"T-1": task("T-1", "done", reported=at(5))}) == {}


def test_silent_running_task_is_stalled_and_a_report_or_log_resets_it(tmp_path):
    log = tmp_path / "log"
    log.write_text("x")
    old = NOW - 3600
    import os
    os.utime(log, (old, old))
    led = {"T-1": task("T-1", ago=60, log=str(log))}
    assert find(led, stalled_min=10) == {"T-1": "STALLED"}
    os.utime(log, (NOW - 60, NOW - 60))                   # the log grew a minute ago
    assert find(led, stalled_min=10) == {}
    led["T-1"]["reported"] = at(1)
    assert find({"T-1": {**led["T-1"], "log": None}}, stalled_min=10) == {}


def test_a_note_from_the_peer_counts_as_a_sign_of_life():
    led = {"T-1": task("T-1", on="vaio", ago=60)}
    notes = [{"from_host": "vaio", "text": "working", "at": at(2)}]
    assert find(led, notes=notes) == {}
    assert find(led) == {"T-1": "STALLED"}


def test_dead_process_without_report_is_died_not_stalled():
    led = {"T-1": task("T-1", pid=99999, ago=20)}
    assert find(led, alive=lambda p: False) == {"T-1": "DIED"}


def test_died_task_with_a_follow_up_is_quiet():
    led = {"T-1": task("T-1", pid=1, ago=30), "T-2": {**task("T-2", ago=5), "hash": "hT-1"}}
    assert "T-1" not in find(led, alive=lambda p: p == 2 or False, stalled_min=999)


def test_row_job_with_a_later_job_on_the_same_plan_row_is_followed():
    a = {**task("T-1", "failed", ago=30), "plan": "G17.1", "hash": "a", "title": "one"}
    b = {**task("T-2", ago=5), "part_of": "G17.1: row", "hash": "b", "title": "two"}
    c = {**task("T-3", "died", ago=30), "plan": "G9.1", "hash": "c", "title": "three"}
    assert watch._followed(a, {"T-1": a, "T-2": b})
    assert not watch._followed(c, {"T-1": a, "T-2": b, "T-3": c})


def test_wake_jobs_of_one_shared_plan_id_are_judged_alone():
    def w(i, ago):
        return {**task(i, "died", ago=ago), "plan": "P9", "hash": i, "title": "Decide what only a model can: PR " + i}
    one, two = w("1", 30), {**w("2", 5), "status": "started"}
    assert not watch._followed(one, {"1": one, "2": two})


def test_wake_job_is_followed_by_a_later_wake_job_on_a_new_head_of_the_same_pull_request():
    def w(i, key, ago):
        return {**task(i, "died", ago=ago), "plan": "P9", "hash": i, "title": f"Decide what only a model can: {key}, generated"}
    old, new = w("1", "batchred:77:abc1234", 30), w("2", "batchred:77:def5678", 5)
    other = w("3", "batchred:88:abc1234", 5)
    led = {"1": old, "2": new, "3": other}
    assert watch._followed(old, led)
    assert not watch._followed(old, {"1": old, "3": other})


def _ended_rows(*names):
    return lambda r: r in names


def test_a_job_of_several_rows_is_handled_when_each_is_finished_or_given_again():
    """G17.112: 7f0c7a had rows G17.29, G18.61 and P135; later jobs took two, the third was DONE; it stayed listed."""
    a = {**task("T-1", "blocked", ago=60), "plan": "G17.29", "brief": "/x/row-G17.29-G18.61-P135.md"}
    b = {**task("T-2", "blocked", ago=30), "plan": "G17.29", "brief": "/x/row-G17.29-G18.61.md"}
    led = {"T-1": a, "T-2": b}
    assert watch.handled(a, led, _ended_rows("P135"), lambda t: False)
    assert not watch.handled(a, led, _ended_rows(), lambda t: False)          # P135 waits on somebody
    assert not watch.handled(b, led, _ended_rows("P135"), lambda t: False)    # the newest job of a row stays listed


def test_a_repair_job_is_handled_once_its_pull_request_left_the_open_list(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_NEXTORDER_HOME", str(tmp_path))
    def saved(minutes_ago, *prs):
        (tmp_path / "open-prs.json").write_text(json.dumps({"at": NOW - minutes_ago * 60, "prs": {p: "" for p in prs}}))
    wake = {**task("T-1", "blocked", ago=60, reported=at(50)), "plan": "P9",
            "title": "Decide what only a model can: PR 2635"}
    red = {**task("T-2", "blocked", ago=60, reported=at(50)), "title": "Repair red pull request 2526 (row G18.31)"}
    saved(5, "2635")
    assert not watch.handled(wake, {"T-1": wake}) and watch.handled(red, {"T-2": red})
    saved(55)                                                                  # read before the job ended: proves nothing
    assert not watch.handled(red, {"T-2": red})


def test_the_watch_lists_only_what_is_not_handled(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_NEXTORDER_HOME", str(tmp_path))
    monkeypatch.setattr(watch, "_row_ended", _ended_rows("G1.1"))
    led = {"T-1": {**task("T-1", "blocked", ago=60, reported=at(50)), "brief": "/x/row-G1.1.md"},
           "T-2": {**task("T-2", "blocked", ago=60, reported=at(50)), "brief": "/x/row-G2.1.md"}}
    assert find(led) == {"T-2": "UNHANDLED"}


def test_the_room_is_read_only_while_a_job_runs(tmp_path, monkeypatch):
    """2026-12-30: with no job running every keeper round still read the last megabyte of the room."""
    monkeypatch.setenv("FIELDKIT_NEXTORDER_HOME", str(tmp_path))
    reads = []
    monkeypatch.setattr(watch, "room_last", lambda: reads.append(1) or {"wt-x": NOW - 60})
    watch.findings({"T-1": task("T-1", "blocked", ago=60, reported=at(50))}, now=NOW, alive=lambda *a: True)
    assert not reads
    runs = {**task("T-2", ago=600), "worktree": str(tmp_path / "wt-x")}
    assert not [f for f in watch.findings({"T-2": runs}, now=NOW, alive=lambda *a: True) if f["state"] == "STALLED"] and reads


def test_a_finished_or_dropped_row_file_is_ended_and_an_open_one_is_not(tmp_path, monkeypatch):
    from fieldkit import planrows
    monkeypatch.setattr(planrows, "path_of", lambda ident, root=None: tmp_path / f"{ident}.md")
    for ident, state in (("G1.1", "DONE"), ("G1.2", '"DROPPED: not needed"'), ("G1.3", "PARTLY: PR 9 DONE")):
        (tmp_path / f"{ident}.md").write_text(f"---\nstate: {state}\nplan: x\n---\ntext\n", encoding="utf-8")
    assert [watch._row_ended(i) for i in ("G1.1", "G1.2", "G1.3", "G1.4")] == [True, True, False, False]


def test_act_writes_inbox_pings_once_and_hook_shows_it(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path))
    led = {"T-1": task("T-1", "blocked", on="vaio", reported=at(40)), "T-2": task("T-2", on="vaio", ago=60)}
    found = watch.findings(led, now=NOW, alive=lambda p: True)
    inbox, pings, rooms = [], [], []
    kw = dict(ping=lambda d, t: pings.append((d, t)) or {"ok": True}, inbox_add=lambda *a, **k: inbox.append((a, k)),
              led=led, now=NOW, room=lambda *a: rooms.append(a))
    done = watch.act(found, **kw)
    assert pings == [("vaio", "T-2")] and len(inbox) == 1 and "fieldkit task start /b.md --again" in inbox[0][1]["command"]
    assert rooms and len(done) == 2
    watch.act(found, **{**kw, "now": NOW + 60})            # the next run: no second ping, no second room line
    assert pings == [("vaio", "T-2")] and len(rooms) == 1
    assert len(inbox) == 1                                 # G17.53: an item filed last pass is not added again
    monkeypatch.setattr(watch, "slots_line_safe", lambda now=None: "")
    lines = watch.hook_lines(now=NOW + 120)
    assert len(lines) == 2 and lines[0].startswith("TASK WATCH") and "T-1" in lines[0]
    assert watch.hook_lines(now=NOW + 7200) == []          # an old run says nothing


def run(led, **kw):
    a = argparse.Namespace(once=True, act=False, stalled=10, hours=24, every=1, scheduled=False, schedule=False,
                           apply=False, remove=False, json=False)
    a.__dict__.update(kw)
    return watch.main(a, ledger=led, notes=[])


def test_exit_code_3_on_a_finding_and_0_when_quiet(monkeypatch, capsys):
    monkeypatch.setattr(tasks, "ingest", lambda: [])
    monkeypatch.setattr(tasks, "collect_jobs", lambda t: [])
    monkeypatch.setattr(watch.time, "time", lambda: NOW)
    assert run({"T-1": task("T-1", "failed", reported=at(5))}) == 3
    assert "UNHANDLED T-1" in capsys.readouterr().out
    assert run({}) == 0


def test_schedule_plan_uses_its_own_unit_every_5_minutes():
    lx = schedule.plan("linux", python="/py", root="/r", home="/h", job=schedule.WATCH)
    assert "fieldkit-task-watch.timer" in lx[-1][1][-1] and "task watch --act --scheduled" in lx[0][2]
    assert "OnCalendar=*:0/5" in lx[1][2]
    w = schedule.plan("win32", python="py", root="/r", job=schedule.WATCH)
    assert "PT5M" in w[0][2] and "Fieldkit task watch" in w[1][1]
    assert "PT15M" in schedule.plan("win32", python="py", root="/r")[0][2]       # the comms check is unchanged


def note(n, minutes_ago, text="[FROM Linux #3] [NEEDS YOU]\nphase 3 is ready", **kw):
    return {"n": n, "kind": "message", "at": at(minutes_ago), "from_host": "vaio", "text": text, **kw}


def test_a_needs_you_note_unread_for_ten_minutes_is_an_unread_finding():
    """Plan C7 (inbox 204): an idle session never reads the cable; Zero is told to poke it."""
    got = find({}, notes=[note(5, 12)], read_upto=0)
    assert got == {"note-5": "UNREAD"}
    line = watch.findings({}, now=NOW, notes=[note(5, 12)], read_upto=0)[0]
    assert "NEEDS YOU" in line["line"] and "send_message" in line["next"]


def test_a_fresh_read_or_plain_note_is_not_an_unread_finding():
    assert find({}, notes=[note(5, 3)], read_upto=0) == {}                       # younger than the wait
    assert find({}, notes=[note(5, 30)], read_upto=5) == {}                      # already read
    assert find({}, notes=[note(5, 30, text="[FROM Linux #3]\nfyi")], read_upto=0) == {}   # not a NEEDS YOU note
    assert find({}, notes=[note(5, 30, handed="claude")], read_upto=0) == {}     # handed to a session


def test_b4_a_watch_with_ids_sees_only_those_tasks():
    led = {"T-old": task("T-old", "failed", reported=at(30), note="Zero 13's job"),
           "T-mine": task("T-mine", "blocked", reported=at(5), note="stuck")}
    assert find(led) == {"T-old": "UNHANDLED", "T-mine": "UNHANDLED"}
    assert find(led, ids={"T-mine"}) == {"T-mine": "UNHANDLED"}
    assert find(led, ids={"T-none"}) == {}


def test_b4_a_task_closed_by_hand_is_history():
    led = {"T-1": task("T-1", "failed", reported=at(30), note="closed by Zero 13: superseded, PR #208 merged"),
           "T-2": task("T-2", "not-started", reported=at(30), closed=True),
           "T-3": task("T-3", "failed", reported=at(30), note="tests failed")}
    assert find(led) == {"T-3": "UNHANDLED"}


def test_b4_the_cli_id_reaches_findings(monkeypatch):
    seen = {}
    monkeypatch.setattr(tasks, "ingest", lambda: [])
    monkeypatch.setattr(tasks, "collect_jobs", lambda led: None)
    monkeypatch.setattr(watch, "findings", lambda led, **kw: seen.update(kw) or [])
    a = argparse.Namespace(arg="T-1, T-2", stalled=10, hours=24, act=False, json=False, scheduled=True)
    assert watch._once(a, {}, [])[0] == 0 and seen["ids"] == {"T-1", "T-2"}


def test_c1_a_watch_on_ids_returns_when_they_end_done(monkeypatch, capsys):
    """C1 (2026-10-31): `task watch ID` kept sleeping after its task ended DONE; Zero read `task status` by hand."""
    monkeypatch.setattr(tasks, "ingest", lambda: [])
    monkeypatch.setattr(tasks, "collect_jobs", lambda led: None)
    monkeypatch.setattr(tasks, "settle", lambda led, alive=None: None)
    led = {"T-1": task("T-1", status="done", ago=5), "T-2": task("T-2", ago=5)}
    led["T-2"]["at"] = time.strftime("%Y-%m-%d %H:%M:%S")         # running and fresh: not STALLED
    a = argparse.Namespace(arg="T-1,T-2", stalled=10, hours=24, act=False, json=False, scheduled=False)
    assert watch._once(a, led, []) == (0, False)            # T-2 still runs: keep watching
    led["T-2"]["status"] = "done"
    assert watch._once(a, led, []) == (0, True)             # both ended: wake, exit 0
    assert "ENDED T-1 done" in capsys.readouterr().out
    assert watch.ended({}, {"T-typo"}) == ["UNKNOWN T-typo: no such task in the ledger"]


def test_a_worker_active_in_its_worktree_is_not_stalled(tmp_path):
    # I-08 (2026-11-11): a worker committing was flagged silent 120 min because only the runbook log was read
    import os
    wt = tmp_path / "wt"
    wt.mkdir()
    (wt / "x.py").write_text("1")
    led = {"T-1": task("T-1", ago=120, worktree=str(wt))}
    old = NOW - 3 * 3600
    os.utime(wt, (old, old))
    assert find(led) == {"T-1": "STALLED"}
    os.utime(wt, (NOW - 60, NOW - 60))
    assert find(led) == {}
    os.utime(wt, (old, old))
    gd = tmp_path / "gd"
    gd.mkdir()
    (gd / "HEAD").write_text("ref")
    os.utime(gd / "HEAD", (NOW - 60, NOW - 60))
    (wt / ".git").write_text(f"gitdir: {gd}\n")
    os.utime(wt, (old, old))
    os.utime(wt / ".git", (old, old))
    assert find(led) == {}                                         # a commit/checkout in its git dir counts too
