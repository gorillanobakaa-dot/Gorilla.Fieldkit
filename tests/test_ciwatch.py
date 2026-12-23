"""Lessons-loop G11.23 c and d: one shared CI board per computer; a red main stops the line."""
import json
import os

import pytest

from fieldkit.method import ciwatch as cw


@pytest.fixture(autouse=True)
def _dir(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_CIWATCH_DIR", str(tmp_path / "watch"))


def test_head_states_trust_only_what_the_runs_say():
    def row(sha, status, conclusion=None):
        return {"headSha": sha, "status": status, "conclusion": conclusion}
    got = cw.head_states([row("a", "completed", "success"), row("a", "in_progress"), row("b", "completed", "failure"),
                          row("b", "completed", "success"), row("c", "completed", "skipped"), row("d", "completed", "cancelled")])
    assert got == {"a": "pending", "b": "red", "c": "green", "d": "open"} and cw.head_states(None) == {}


def test_the_board_never_asks_for_every_check_of_every_pull_request():
    """2026-12-23, 93 open: GitHub refused that question every time, so no board was kept and every push asked again."""
    import json
    from types import SimpleNamespace
    asked = []

    def run(cmd, **kw):
        asked.append(" ".join(cmd))
        prs = [{"number": 5, "headRefOid": "h", "headRefName": "x"}, {"number": 6, "headRefOid": "old", "headRefName": "y"}]
        rows = [{"headSha": "h", "status": "queued", "conclusion": None, "workflowName": "tests", "event": "push", "databaseId": 1}]
        return SimpleNamespace(returncode=0, stdout=json.dumps(prs if cmd[1] == "pr" else rows), stderr="")
    b = cw.fetch("o/r", run)
    assert not any("statusCheckRollup" in c for c in asked)
    assert (b["prs"]["5"]["state"], b["prs"]["6"]["state"]) == ("pending", "open")
    assert cw.pr_hint(dict(b, fresh=True), 6, "old") == "", "a state that is not known is looked at exactly"


def test_the_push_gate_asks_about_main_only_and_uses_a_fresh_board():
    asked = []

    def ask():
        asked.append(1)
        return {"state": "green"}
    assert cw.main_now("o/r", now=lambda: 1000.0, ask=ask)["main"] == {"state": "green"} and asked == [1]
    cw.board("o/r", now=lambda: 1000.0, fetcher=lambda s: {"slug": s, "prs": {}, "main": {"state": "red"}})
    assert cw.main_now("o/r", now=lambda: 1010.0, ask=ask)["main"]["state"] == "red" and asked == [1]
    assert cw.main_now("o/r", now=lambda: 1000.0 + cw.TTL_S, ask=ask)["main"]["state"] == "green" and asked == [1, 1]


def test_main_state_reads_the_newest_commit_only():
    runs = [{"headSha": "new", "status": "completed", "conclusion": "failure", "workflowName": "tests", "event": "push"},
            {"headSha": "new", "status": "completed", "conclusion": "success", "workflowName": "e2e", "event": "push"},
            {"headSha": "old", "status": "completed", "conclusion": "success", "workflowName": "tests", "event": "push"}]
    assert cw.main_state(runs) == {"sha": "new", "state": "red", "failed": ["tests"], "run_ids": []}
    assert cw.main_state(runs[2:])["state"] == "green"
    assert cw.main_state([])["state"] == "unknown"


def test_many_waiters_one_poll():
    polls = []
    t = [1000.0]

    def fetcher(slug):
        polls.append(slug)
        return {"slug": slug, "prs": {"5": {"head": "h", "state": "pending"}}, "main": {"state": "green"}}
    for _ in range(20):                                   # 20 waiters inside one TTL
        b = cw.board("o/r", now=lambda: t[0], fetcher=fetcher)
        assert b["fresh"] and cw.pr_hint(b, 5, "h") == "pending"
    assert len(polls) == 1
    t[0] += cw.TTL_S + 1                                  # the board is old: the next caller polls once more
    cw.board("o/r", now=lambda: t[0], fetcher=fetcher)
    assert len(polls) == 2


def test_someone_else_polling_means_read_the_old_board_never_a_second_poll(tmp_path):
    t = 1000.0
    cw.board("o/r", now=lambda: t, fetcher=lambda s: {"prs": {}, "main": {"state": "green"}})
    f = cw._file("o/r")
    f.with_suffix(".lock").write_text("other", encoding="utf-8")
    b = cw.board("o/r", now=lambda: t + 100, fetcher=lambda s: pytest.fail("polled while another poller held the lock"))
    assert not b["fresh"] and b["main"]["state"] == "green"


@pytest.mark.parametrize("text, age, alive, taken", [
    ("4242", 0, False, True),                              # the owner is gone: taken at once, whatever the age
    ("4242", cw.LOCK_STALE_S * 100, True, False),          # a slow live owner keeps an old lock
    ("", 0, False, False),                                 # no PID yet: the owner may be about to write it
    ("", cw.LOCK_STALE_S + 5, True, True)])                # no PID for long: a crash; it never blocks polling forever
def test_a_dead_pollers_lock_is_taken_over(monkeypatch, text, age, alive, taken):
    from fieldkit.lifecycle import jobpid
    real = jobpid.lock_left
    monkeypatch.setattr(jobpid, "lock_left", lambda path, empty_s: real(
        path, empty_s, pid_alive=lambda pid: alive, create_time=lambda pid, how: None))
    f = cw._file("o/r")
    f.parent.mkdir(parents=True)
    lock = f.with_suffix(".lock")
    lock.write_text(text, encoding="utf-8")
    old = os.path.getmtime(lock) - age
    os.utime(lock, (old, old))
    b = cw.board("o/r", fetcher=lambda s: {"prs": {}, "main": {"state": "green"}})
    assert b["fresh"] is taken and lock.exists() is not taken


def test_the_poll_lock_names_its_owner(tmp_path):
    lock = tmp_path / "x.lock"
    assert cw._take_lock(lock) and lock.read_text(encoding="utf-8") == str(os.getpid())
    assert not cw._take_lock(lock)                         # this process is alive


def test_github_trouble_keeps_the_old_board_and_never_raises():
    b = cw.board("o/r", fetcher=lambda s: {"error": "HTTP 403: rate limit"})
    assert not b["fresh"] and "403" in b["error"]


def test_hint_is_only_given_for_a_fresh_board_and_the_same_head():
    b = {"fresh": True, "prs": {"5": {"head": "h", "state": "pending"}}}
    assert cw.pr_hint(b, 5, "h") == "pending"
    assert cw.pr_hint(b, 5, "other") == ""
    assert cw.pr_hint(dict(b, fresh=False), 5, "h") == ""
    assert cw.pr_hint({"fresh": True, "prs": {"5": {"head": "h", "state": "green"}}}, 5, "h") == ""


def test_a_red_main_warns_and_never_refuses_and_tells_zero_once():
    """Owner, inbox 433 (2026-12-11): a red main warns with the red run and the fix of main; the push goes on."""
    told, said = [], []
    red = lambda: {"main": {"state": "red", "sha": "abcdef1234567", "failed": ["tests"]}}
    assert cw.main_red_gate(".", board_fn=red, branch_fn=lambda r: "g/feature", tell=lambda *a: told.append(a),
                            say=said.append) is None                         # never a refusal
    assert said and "main is RED at abcdef123456" in said[0] and "fix/main-" in said[0] and told
    assert cw.main_red_warning(".", board_fn=red, branch_fn=lambda r: "g/feature", tell=lambda *a: None)
    assert cw.main_red_warning(".", board_fn=red, branch_fn=lambda r: "fix/main-onestart", tell=told.append) is None
    green = lambda: {"main": {"state": "green"}}
    assert cw.main_red_gate(".", board_fn=green, branch_fn=lambda r: "g/x", tell=told.append) is None
    unknown = lambda: {}
    assert cw.main_red_gate(".", board_fn=unknown, branch_fn=lambda r: "g/x", tell=told.append) is None


def test_a_red_only_in_a_main_only_job_never_stops_the_line():
    """2026-12-10: `durations` (push to main only, records timings) hit the hourly GitHub limit; main went 'red' and
    the gate refused every branch, though no branch could inherit it."""
    told = []
    red = lambda jobs: (lambda: {"main": {"state": "red", "sha": "abc", "failed": ["tests"], "failed_jobs": jobs}})
    adv = lambda: {"durations"}
    assert cw.main_red_warning(".", board_fn=red(["durations"]), branch_fn=lambda r: "g/x", tell=told.append,
                               advisory=adv) is None and not told
    assert cw.main_red_warning(".", board_fn=red(["durations", "shard (ubuntu-latest, 3)"]), branch_fn=lambda r: "g/x",
                               tell=lambda *a: told.append(a), advisory=adv)
    assert cw.main_red_warning(".", board_fn=red([]), branch_fn=lambda r: "g/x", tell=lambda *a: None, advisory=adv)
    assert "durations" in cw.main_only_jobs()             # the data names it


def test_main_state_keeps_the_red_run_ids_for_the_job_names():
    runs = [{"headSha": "s", "status": "completed", "conclusion": "failure", "workflowName": "tests", "event": "push",
             "databaseId": 9}]
    assert cw.main_state(runs)["run_ids"] == [9]


def test_zero_is_told_once_per_red_commit(monkeypatch):
    sent = []
    monkeypatch.setattr(cw.fkproc, "run", lambda argv, **k: sent.append(argv))
    assert cw._tell_zero("abc123def456", ["tests"], ".")
    assert not cw._tell_zero("abc123def456", ["tests"], ".")
    assert len(sent) == 1 and "zero" in sent[0] and "send" in sent[0]


def test_ci_wait_reads_the_board_instead_of_polling_while_checks_run(monkeypatch):
    from fieldkit.method import train
    calls = {"ci": 0, "sleep": 0}

    class G:
        def __init__(self):
            self.run = train.fkproc.run                  # an instance attribute, as on the real GH (a class one binds)

        def board(self):
            return {"fresh": True, "prs": {"7": {"head": "h", "state": "pending" if calls["sleep"] < 4 else "green"}}}
        def ci_state(self, sha):
            calls["ci"] += 1
            return ("pending", "") if calls["ci"] == 1 else ("green", "ok")
        def pr(self, n):
            return {"state": "OPEN", "headRefOid": "h"}
        def wait_checks(self, n, timeout):
            raise AssertionError("per-PR polling while the board answers")
    clock = [0.0]

    def sleep(s):
        calls["sleep"] += 1
        clock[0] += s
    state, _ = train.wait_green(G(), 7, "h", 3600, sleep=sleep, clock=lambda: clock[0])
    assert state == "green" and calls["ci"] == 2           # exact reads: the first, and once the board says done


def test_main_runs_come_through_the_cached_core_in_gh_run_list_shape(monkeypatch):
    """W3: the board's REST half reads through ghcore (ETag: an unchanged list is free); a reader that cannot answer
    returns None so the board asks gh exactly as before."""
    from fieldkit.method import ciwatch as cw
    monkeypatch.delenv("FIELDKIT_GH", raising=False)

    class R:
        def json(self, *a):
            assert a[1] == "repos/acme/App/actions/runs?branch=main&per_page=20"
            return {"workflow_runs": [{"head_sha": "abc", "status": "completed", "conclusion": "failure",
                                       "name": "tests", "event": "push", "id": 9}]}, ""
    rows = cw.main_runs_cached("acme/App", reader=R())
    assert rows == [{"headSha": "abc", "status": "completed", "conclusion": "failure", "workflowName": "tests",
                     "event": "push", "databaseId": 9}]
    assert cw.main_state(rows)["state"] == "red"

    class Down:
        def json(self, *a):
            return None, "HTTP 401: no token"
    assert cw.main_runs_cached("acme/App", reader=Down()) is None
    monkeypatch.setenv("FIELDKIT_GH", "fake-gh")
    assert cw.main_runs_cached("acme/App", reader=R()) is None


def test_a_main_run_replaced_by_a_newer_merge_is_not_red():
    """G18.52: every newer merge cancels the waiting main run. The board called that commit red and told Zero to assign
    a fix of main (seen 2026-12-23 at d928d9411, a run with no job at all). A cancelled main run is red only when one
    of its jobs failed before the cancel; a run that failed outright stays red without asking."""
    import json
    from types import SimpleNamespace
    from fieldkit.method import ciwatch as cw
    row = {"headSha": "s", "status": "completed", "conclusion": "cancelled", "workflowName": "tests", "event": "push",
           "databaseId": 7}
    assert cw.main_state([row])["state"] == "replaced"
    assert cw.main_state([dict(row, conclusion="failure")])["state"] == "red"
    assert cw.main_state([row, dict(row, conclusion="failure", workflowName="e2e", databaseId=8)])["state"] == "red"

    def gh_with(job_names):
        asked = []

        def run(cmd, **kw):
            asked.append(cmd)
            out = "[]" if cmd[1] == "pr" else json.dumps([row]) if cmd[1] == "run" else json.dumps(job_names)
            return SimpleNamespace(returncode=0, stdout=out, stderr="")
        return run, asked
    run, asked = gh_with([])
    main = cw.fetch("acme/App", run)["main"]
    assert main["state"] == "pending" and "replaced" not in main, main
    assert any("actions/runs/7/jobs" in " ".join(c) for c in asked), "the jobs of the cancelled run are read"
    assert cw.main_red_warning(".", board_fn=lambda: {"main": main}, branch_fn=lambda r: "feat/x",
                               tell=lambda *a: 1 / 0) is None
    run, _ = gh_with(["shard (ubuntu-latest, 2)"])
    main = cw.fetch("acme/App", run)["main"]
    assert (main["state"], main["failed"], main["failed_jobs"], main["run_ids"]) == \
        ("red", ["tests"], ["shard (ubuntu-latest, 2)"], [7]), main
