"""G18.113: a plan row is looked at again right before its job starts, and before it gets its tries back.

2026-12-23: gap row G11.45-rules-principles-md got seven jobs in two and a half hours. Job three opened pull request
2722. Then the slot filler gave the row a "fresh look" (job four: "PR 2722 already green, no second PR opened") and the
job-truth rule started three older "done, no pull request" jobs again, one by one, an hour after each had ended. That
day 42 of 146 jobs named a pull request another job also named. The row is called F4 here."""
import pytest
from test_lifecycle_keeper import NOW
from test_slotfill import CFG, SlotFake

from fieldkit import gaps
from fieldkit.lifecycle import jobtruth, keeper, slotfill

PR = "https://github.com/o/r/pull/2722"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setattr(keeper, "_pause", lambda: None)
    return SlotFake(tmp_path)


def job(tmp, at, status="done", rows="F4", **kw):
    return {"status": status, "at": f"2026-11-12 {at}", "brief": str(tmp / f"row-{rows}.md"), "on": "here", **kw}


def the_day(tmp):
    """The ledger of the real row at 15:20: two jobs with no pull request, the job that opened 2722, one more with none."""
    return {"J1": job(tmp, "14:09:09", note="ran the install; no repo change"),
            "J2": job(tmp, "15:03:12", note="Machine-local fix, no code change, no PR."),
            "J3": job(tmp, "15:10:48", pr=PR, note="ROWS: F4=done:2722; the file is generated now"),
            "J4": job(tmp, "15:18:14", note="the install rewrote the file; no repo change needed")}


def state(env, word):
    env.merged = {2722: {"merged": word == "MERGED", "state": word, "sha": ""}}


# ---------------------------------------------------------------- the one question: is the row taken NOW?

def test_a_row_is_taken_while_a_job_runs_on_it(env, tmp_path):
    led = {"J1": job(tmp_path, "14:09:09", status="started")}
    assert slotfill.taken_now(env, led, "F4") == f"{slotfill.WAITS_RUNNING}: J1"
    assert slotfill.taken_now(env, led, "F5") == ""
    assert slotfill.taken_now(env, {"J1": {"status": "started", "plan": "F4", "at": "2026-11-12 14:09:09"}}, "F4") \
        == f"{slotfill.WAITS_RUNNING}: J1", "a job Zero started by hand with the row as its plan id holds the row too"


def test_a_row_is_taken_while_its_pull_request_is_open_whatever_later_jobs_with_no_pull_request_said(env, tmp_path):
    led = the_day(tmp_path)
    state(env, "OPEN")
    assert slotfill.taken_now(env, led, "F4") == slotfill.WAITS_MERGE
    state(env, "MERGED")
    assert slotfill.taken_now(env, led, "F4") == "", "merged: the plan-flip rule has the row, not this one"
    state(env, "CLOSED")
    assert slotfill.taken_now(env, led, "F4") == "", "closed without a merge: the row starts again"
    env.merged = {}
    assert slotfill.taken_now(env, led, "F4") == "", "a state that cannot be read takes no row"


def test_a_job_that_failed_after_the_pull_request_frees_the_row(env, tmp_path):
    led = {**the_day(tmp_path), "J5": job(tmp_path, "15:30:00", status="failed", note="verdict send_back: two mistakes")}
    state(env, "OPEN")
    assert slotfill.taken_now(env, led, "F4") == "", "the next job continues that pull request"


def test_a_job_of_several_rows_names_the_pull_request_row_by_row(env, tmp_path):
    led = {"J1": job(tmp_path, "14:00:00", rows="F4-F5", pr="https://github.com/o/r/pull/11",
                     note="ROWS: F4=done:11 F5=blocked:owner-step")}
    env.merged = {11: {"merged": False, "state": "OPEN", "sha": ""}}
    assert slotfill.taken_now(env, led, "F4") == slotfill.WAITS_MERGE
    assert slotfill.taken_now(env, led, "F5") == "", "11 is F4's pull request, not F5's"
    led["J1"]["note"] = "both rows done"
    assert slotfill.taken_now(env, led, "F4") == "", "a job of two rows that names no row: whose pull request is it?"
    assert slotfill.pr_of_row(job(tmp_path, "14:00:00", pr=PR), "F4") == 2722, "a job of one row may carry it in pr alone"


def test_tries_given_back_by_hand_win_over_an_older_pull_request(env, tmp_path):
    led = the_day(tmp_path)
    state(env, "OPEN")
    after = slotfill._epoch("2026-11-12 15:20:00")
    assert slotfill.taken_now(env, led, "F4", since=after) == "", "fk queue retry: jobs from before it do not count"
    assert slotfill.taken_now(env, led, "F4", since=slotfill._epoch("2026-11-12 15:05:00")) == slotfill.WAITS_MERGE


def test_a_pull_request_is_asked_once_in_a_pass_and_pr_waits_keeps_its_answers(env):
    asked = []
    env.pr_merged = lambda n: asked.append(n) or {"state": "OPEN"}
    assert slotfill.pr_state(env, 7) == "OPEN" and slotfill.pr_state(env, 7) == "OPEN" and asked == [7, 7]
    slotfill.round_begin()
    try:
        del asked[:]
        assert slotfill.pr_state(env, 7) == "OPEN" and slotfill.pr_waits(env, 7) and slotfill.pr_state(env, 7) == "OPEN"
        assert asked == [7], "one question per pull request per pass"
        assert slotfill.pr_state(env, 8) == "OPEN" and asked == [7, 8]
    finally:
        slotfill.round_end()
    env.pr_merged = lambda n: 1 / 0
    assert slotfill.pr_state(env, 9) == "" and slotfill.pr_waits(env, 9) is True, "unreadable: it waits, never a guess"
    env.pr_merged = lambda n: {"merged": True}
    assert slotfill.pr_state(env, 9) == "MERGED"
    env.pr_merged = lambda n: {"state": "CLOSED"}
    assert slotfill.pr_waits(env, 9) is False


# ---------------------------------------------------------------- the slot filler asks it right before the start

def run(env, rows, led_at_pass_start):
    st = {"rows": rows, "queue": [], "done": []}
    ctx = {"now": NOW + 60, "led": led_at_pass_start, "actions": [], "own": {}}
    slotfill.rule_slot_fill(env, CFG["rules"]["slot_fill"], st, ctx)
    return st


def test_a_row_whose_pull_request_opened_while_the_pass_ran_is_not_started(env, tmp_path):
    env.led = {"J3": job(tmp_path, "15:10:48", pr=PR, note="ROWS: F4=done:2722")}     # what the ledger says NOW
    state(env, "OPEN")
    st = run(env, {}, {})                                    # what the pass read when it began: no job at all
    assert [b.name for b, _ in env.started] == ["row-F5.md"], "F4 waits for its merge; the free slot goes to F5"
    assert st["slot_waits"]["F4"] == slotfill.WAITS_MERGE
    assert "F4" not in st["rows"] or not st["rows"]["F4"].get("tries"), "no try was used on F4"


def test_a_row_that_got_a_job_while_the_pass_ran_is_not_started_twice(env, tmp_path):
    env.led = {"J9": job(tmp_path, "15:16:00", status="started")}
    st = run(env, {}, {})
    assert [b.name for b, _ in env.started] == ["row-F5.md"]
    assert st["slot_waits"]["F4"] == f"{slotfill.WAITS_RUNNING}: J9"


def test_a_row_whose_job_runs_when_the_pass_begins_is_not_even_a_candidate(env, tmp_path):
    """The last look before a start would catch it too, but only after the row took the place of a free one."""
    env.led = {"J9": job(tmp_path, "15:16:00", status="started")}
    st = run(env, {}, dict(env.led))
    assert [b.name for b, _ in env.started] == ["row-F5.md"]
    assert st["slot_waits"]["F4"] == f"{slotfill.WAITS_RUNNING}: J9", "left out at the start, and the job is named"
    assert st["slots_next"] == "slot_fill starts row F5 next", "F4 is not even named as the next row: its job runs"


def test_a_free_row_still_starts(env):
    run(env, {}, {})
    assert [b.name for b, _ in env.started] == ["row-F4.md"], "nothing holds F4: the oldest open row starts, as before"


def test_no_fresh_look_for_a_row_whose_pull_request_waits(env, tmp_path):
    """Every try used and a slot idle: the row's tries were given back and a fourth job found the pull request green."""
    env.led = {**the_day(tmp_path),
               "K1": job(tmp_path, "13:00:00", status="failed", rows="F5", note="tests red"),
               "K2": job(tmp_path, "13:30:00", status="failed", rows="F5", note="tests red again")}
    state(env, "OPEN")
    used = {"tries": slotfill.MAX_TRIES, "at": NOW, "verify": NOW - 100}
    st = run(env, {"F4": {**used, "job": "J4"}, "F5": {**used, "job": "K2"}}, env.led)
    assert [b.name for b, _ in env.started] == ["row-F5.md"], "F5 gets the fresh look; F4's pull request waits"
    assert st["rows"]["F4"]["tries"] == slotfill.MAX_TRIES and not st["rows"]["F4"].get("reset_at")
    assert st["slot_waits"]["F4"] == slotfill.WAITS_MERGE
    state(env, "CLOSED")                                     # closed without a merge: now the row is looked at afresh
    del env.started[:]
    env.free = 5
    st = run(env, {"F4": {**used, "job": "J4"}, "F5": {**used, "job": "K2", "looked": "x"}}, env.led)
    assert [b.name for b, _ in env.started] == ["row-F4.md"], "one fresh look per free slot, the oldest first, as before"


def test_a_row_an_open_pull_request_changes_gets_no_job_whoever_sent_it(env):
    """2026-12-24, 01:03: a job got eleven rows a session had finished in two pull requests still in the merge line."""
    env.row_requests = lambda: {"F4": 2954}                  # no job in the ledger names the row
    st = run(env, {}, {})
    assert [b.name for b, _ in env.started] == ["row-F5.md"]
    assert st["slot_waits"]["F4"] == f"{slotfill.WAITS_MERGE} (pull request 2954)", "the idle line says why and names the request"


def test_a_request_opened_while_the_pass_ran_holds_its_row(env, monkeypatch):
    """2026-12-24: list read 06:00, pull request 3091 opened 06:01, a job for the same row started 06:03."""
    answers = [{}, {"F4": 3091}]
    monkeypatch.setattr(slotfill, "_ROUND", {})              # a keeper round: every other question is asked once
    env.row_requests = lambda: answers.pop(0) if answers else {"F4": 3091}
    st = run(env, {}, {})
    assert "row-F4.md" not in [b.name for b, _ in env.started]
    assert st["slot_waits"]["F4"] == f"{slotfill.WAITS_MERGE} (pull request 3091)"


def test_github_down_holds_no_row(env):
    env.row_requests = lambda: 1 / 0
    st = run(env, {}, {})
    assert env.started == [], "G19.481: a list that could not be read starts no row"
    assert "GitHub not read" in st["slot_waits"]["F4"]


def test_the_list_names_the_rows_of_every_open_request_but_a_parked_one(monkeypatch):
    asked = []

    class GH:
        slug = "o/r"

        def _json(self, *a):
            asked.append(a)
            return [{"number": 1, "headRefName": "a", "files": [{"path": "docs/plan/rows/G1.2.md"}, {"path": "docs/x.md"}]},
                    {"number": 2, "headRefName": "parked", "files": [{"path": "docs/plan/rows/G1.3.md"}]},
                    {"number": 3, "headRefName": "b", "files": None}]
    p = keeper.Ports(".")
    monkeypatch.setattr(p, "gh", lambda: GH())
    monkeypatch.setattr(p, "parked", lambda branch: branch == "parked")
    assert p.row_requests() == {"G1.2": 1} and len(asked) == 1


# ---------------------------------------------------------------- job truth: an older job is not started again

class Truth:
    def __init__(self):
        self.started = []

    truth_lookup = staticmethod(lambda t: [])                # GitHub read: no pull request for any of them

    def start(self, brief, **kw):
        self.started.append((brief, kw))
        return {"id": f"T-again{len(self.started)}", "status": "started"}


def old(i, at, status="done", brief="row-F4.md"):
    return {"id": i, "status": status, "at": f"2026-12-20 {at}", "reported": f"2026-12-20 {at}", "on": "here",
            "brief": brief, "title": i}


def truth_pass(led):
    import time
    p, st = Truth(), {"done": {}}
    now = time.mktime(time.strptime("2026-12-20 12:00:00", "%Y-%m-%d %H:%M:%S"))
    ctx = {"led": led, "now": now, "stamp": "s", "ci": lambda sha: ("green", ""), "retry": [], "own": None}
    keeper.rule_job_truth(p, {"after_min": 60, "since": "2026-12-19 00:00:00"}, st, ctx)
    return p, st


def test_an_older_no_pull_request_job_is_not_started_again_when_a_later_job_of_its_brief_answers():
    led = {"a": old("a", "01:00:00"), "b": old("b", "02:00:00"), "c": old("c", "03:00:00", status="started")}
    p, st = truth_pass(led)
    assert p.started == [], "a and b are older than the running job c of the same brief"
    assert jobtruth.superseded(led, led["a"]) == "c" and jobtruth.superseded(led, led["c"]) == ""
    led["c"]["status"] = "done"
    p, st = truth_pass(led)
    assert [b for b, _ in p.started] == ["row-F4.md"], "only the newest claim is checked again: one start, not three"
    assert "c said done with no PR" in p.started[0][1]["again"]


def test_a_later_job_that_failed_or_has_another_brief_answers_for_nothing():
    led = {"a": old("a", "01:00:00"), "b": old("b", "02:00:00", status="failed"),
           "z": old("z", "03:00:00", brief="other.md", status="started")}
    assert jobtruth.superseded(led, led["a"]) == ""
    p, _st = truth_pass(led)
    assert [b for b, _ in p.started] == ["row-F4.md"] and "a said done with no PR" in p.started[0][1]["again"]
    assert jobtruth.superseded({"a": {"id": "a", "at": "1"}, "b": {"id": "b", "at": "2", "status": "done"}}, {"id": "a", "at": "1"}) == "", \
        "jobs with no brief are nobody's later job"


# ---------------------------------------------------------------- a gap that is gone has no open row

def test_the_daily_look_moves_away_the_row_of_a_gap_that_is_gone(tmp_path, monkeypatch):
    """The row file of gap G11.45-rules-principles-md stayed in state/gaps/rows after the gap was repaired: an open
    plan row for good. Four more such files lay beside it."""
    monkeypatch.setattr(gaps, "ROWS", tmp_path / "none")
    here, gone = gaps._gap("skill", "still-here", "a skill", "ship it"), gaps._gap("rules", "principles", "a file", "ship it")
    found = [here, gone]
    monkeypatch.setattr(gaps, "scan", lambda home=None, bd=None: list(found))
    d = tmp_path / "s"
    assert sorted(gaps.daily(d, now=1000.0)) == sorted([here["id"], gone["id"]])
    found.remove(gone)                                       # a job repaired it: the look no longer finds the gap
    assert gaps.daily(d, now=1000.0 + 3600) == [] and (d / "rows" / f"{gone['id']}.md").is_file(), "too soon: no look"
    assert gaps.daily(d, now=1000.0 + 25 * 3600) == []
    assert not (d / "rows" / f"{gone['id']}.md").exists(), "no open row for a gap that is gone"
    assert (d / "closed" / f"{gone['id']}.md").is_file(), "moved, never deleted"
    assert (d / "rows" / f"{here['id']}.md").is_file(), "a gap that is still there keeps its row"
    found.append(gone)                                       # it came back: a new row, a day later
    assert gaps.daily(d, now=1000.0 + 50 * 3600) == [gone["id"]] and (d / "rows" / f"{gone['id']}.md").is_file()


def test_a_dropped_job_keeps_its_row_from_a_restart(env, tmp_path):
    """G19.214: the owner's decision dropped the job; the newest job of the row says so, so the row is taken."""
    led = {"J1": job(tmp_path, "14:09:09", status="failed", dropped="owner decided: built as is")}
    assert slotfill.taken_now(env, led, "F4") == f"{slotfill.WAITS_DROPPED}: owner decided: built as is"
    led["J2"] = job(tmp_path, "15:00:00", status="started")
    assert slotfill.taken_now(env, led, "F4").startswith(slotfill.WAITS_RUNNING), "a newer job lifts the drop"
    assert slotfill.taken_now(env, {"J1": job(tmp_path, "14:09:09", status="failed")}, "F4") == ""


# ------------------------------------------- G19.458: merged, and the row file on main still says "open"

AFTER = 1e12                                    # a moment after every job of the day
MARKS = [  # the keeper's record of the row, the last job's status, the state of its pull request -> does the row wait?
    ({"job": "J3"}, "done", "MERGED", True),
    ({"job": "J3", "tries": 2, "verified": 1.0}, "done", "MERGED", True),
    ({"job": "J3"}, "done", "OPEN", False),                     # taken_now holds that one, with its own reason
    ({"job": "J3"}, "done", "CLOSED", False),
    ({"job": "J3"}, "done", "", False),                         # GitHub cannot be read: no row is held on a guess
    ({"job": "J3"}, "failed", "MERGED", False),
    ({"job": "J3"}, "blocked", "MERGED", False),
    ({"job": "J3", "closed": 5.0}, "done", "MERGED", False),    # the marking rule has judged it
    ({"job": "J3", "evidence_checked": 5.0}, "done", "MERGED", False),
    ({"job": ""}, "done", "MERGED", False),                     # the rule freed the row: a part, or a request of another row
    ({}, "done", "MERGED", False),
    ({"job": "J3", "reset_at": AFTER}, "done", "MERGED", False),   # `fk queue retry` after that job wins
    ({"job": "J9"}, "done", "MERGED", False),                   # a job the ledger no longer holds
]


@pytest.mark.parametrize("mine,status,pr_state,waits", MARKS)
def test_g19_458_a_row_waits_for_its_mark_only_between_the_merge_and_the_pass_that_judges_it(env, tmp_path, mine, status,
                                                                                               pr_state, waits):
    led = {"J3": job(tmp_path, "15:10:48", status=status, pr=PR, note="ROWS: F4=done:2722")}
    env.merged = {2722: {"merged": pr_state == "MERGED", "state": pr_state, "sha": ""}} if pr_state else {}
    assert slotfill.waits_mark(env, led, mine) == (slotfill.WAITS_MARK if waits else "")


def test_g19_458_a_job_with_no_pull_request_holds_no_row(env, tmp_path):
    led = {"J3": job(tmp_path, "15:10:48", note="already on main; no pull request")}
    assert slotfill.waits_mark(env, led, {"job": "J3"}) == ""


def test_g19_458_the_look_for_free_places_starts_no_job_on_a_merged_row_and_says_why(env, tmp_path):
    """2026-12-27 18:06: the look gave five jobs to rows merged minutes before; G19.294's job answered "verified done"."""
    led = {"J3": job(tmp_path, "15:10:48", pr=PR, note="ROWS: F4=done:2722")}
    state(env, "MERGED")
    ctx, row, waits = {"led": led, "now": NOW}, {"row": "F4", "what": "a row"}, {}
    assert slotfill._still_free(env, ctx, [row], {"F4": {"job": "J3"}}, waits) == []
    assert waits == {"F4": slotfill.WAITS_MARK}
    assert slotfill._still_free(env, ctx, [row], {"F4": {"job": ""}}, {}) == [row], "judged a part: the row starts again"


# ---------------------------------------------------------------- G19.461: a job of several rows speaks row by row

SEVERAL = [("F5=blocked:not-reached", ["row-F5.md"], ""),            # not reached: the row is free, the next job takes it
           ("F5=partly:2722", [], slotfill.WAITS_MERGE),             # its first stage is in the open pull request
           ("F5=done:2722", [], slotfill.WAITS_MERGE),
           ("", [], slotfill.WAITS_MERGE)]                           # nothing said about the row: the job's one field counts


@pytest.mark.parametrize("said,started,waits", SEVERAL)
def test_g19_461_a_row_its_job_did_not_reach_does_not_wait_on_that_jobs_pull_request(env, tmp_path, said, started, waits):
    """2026-12-27: one job got seven rows, did one and said not-reached for six; all seven waited on pull request 3634."""
    env.led = {"J7": {"status": "done", "at": "2026-11-12 15:10:48", "plan": "F4", "on": "here", "pr": PR,
                      "note": f"ROWS: F4=done:2722 {said}"}}
    state(env, "OPEN")
    st = run(env, {"F4": {"job": "J7", "tries": 1, "at": NOW}, "F5": {"job": "J7", "tries": 1, "at": NOW}}, env.led)
    assert [b.name for b, _ in env.started] == started
    assert st["slot_waits"]["F4"] == slotfill.WAITS_MERGE, "the row the job did keeps waiting for its merge"
    assert st["slot_waits"].get("F5", "") == waits


def test_g19_461_the_word_about_the_row_comes_before_the_one_field_of_the_job():
    done = {"status": "done", "pr": PR}
    assert slotfill.own_request({**done, "note": "ROWS: F4=done:2722 F5=blocked:not-reached"}, "F5") == (0, False)
    assert slotfill.own_request({**done, "note": "ROWS: F4=done:2722 F5=partly:77"}, "F5") == (77, False)
    assert slotfill.own_request({**done, "note": "ROWS: F4=done F5=blocked:x"}, "F4") == (0, True), "done, no pull request"
    assert slotfill.own_request({**done, "note": "no row words"}, "F5") == (2722, True)
    assert slotfill.own_request({"status": "started", "pr": PR}, "F5") == (0, False)


def test_g19_461_a_row_its_job_did_not_reach_waits_for_no_mark_after_that_jobs_merge(env):
    """The same fault one step later: pull request 3634 merges, and six rows it never touched would wait for a mark."""
    led = {"J7": {"status": "done", "at": "2026-11-12 15:10:48", "pr": PR, "note": "ROWS: F4=done:2722 F5=blocked:not-reached"}}
    state(env, "MERGED")
    assert slotfill.waits_mark(env, led, {"job": "J7"}, "F4") == slotfill.WAITS_MARK
    assert slotfill.waits_mark(env, led, {"job": "J7"}, "F5") == ""


# ---------------------------------------------------------------- G19.472: a start is not a try

def passed(tmp, at, **kw):
    """A job of the rows F4 and F5 that did F4 and never reached F5."""
    return job(tmp, at, rows="F4-F5", note="ROWS: F4=partly:9 F5=blocked:not-reached", **kw)


def test_g19_472_a_row_its_jobs_never_reached_has_its_tries_left(tmp_path):
    """2026-12-27 21:13: 27 open rows read "all tries used" for a day; the ledger showed one to three real tries each."""
    led = {"J1": passed(tmp_path, "14:01:00"), "J2": passed(tmp_path, "14:31:00"), "J3": passed(tmp_path, "15:01:00"),
           "J4": job(tmp_path, "15:31:00", rows="F5", note="ROWS: F5=blocked:the test is red")}
    full = {"tries": slotfill.MAX_TRIES}
    assert slotfill.real_tries(led, "F5", full, 1) == 1, "three jobs never reached F5: one real try"
    assert slotfill.real_tries(led, "F4", full, 3) == slotfill.MAX_TRIES, "F4 was worked on each time: nothing is given back"
    assert slotfill.real_tries({}, "F5", full, 0) == slotfill.MAX_TRIES, "a ledger that forgot the jobs gives nothing back"
    assert slotfill.real_tries(led, "F5", {"tries": 2}, 3) == 3, "the ledger still raises a count the keeper lost"
    assert slotfill.real_tries(led, "F5", {**full, "reset_at": NOW + 9e9}, 0) == slotfill.MAX_TRIES, "jobs before the reset are not read"


def test_g19_472_a_job_that_died_before_a_model_ran_used_no_try(tmp_path):
    led = {"J1": job(tmp_path, "14:01:00", status="failed", rows="F5", model_ran=False)}
    assert slotfill.real_tries(led, "F5", {"tries": slotfill.MAX_TRIES}, 0) == slotfill.MAX_TRIES - 1


def test_g19_472_the_idle_line_tells_real_tries_from_starts(env, tmp_path):
    """Step 4: the line says "all tries used" only for rows whose real tries are used up."""
    led = {"J1": passed(tmp_path, "14:01:00"), "J2": passed(tmp_path, "14:31:00"), "J3": passed(tmp_path, "15:01:00"),
           "J4": passed(tmp_path, "15:31:00")}
    full = {"tries": slotfill.MAX_TRIES}
    rows = {r["row"] for r in slotfill.startable(env.plan_rows())}
    assert {"F4", "F5"} <= rows, "the case is there: both rows are open"
    msg = slotfill.idle_reasons(env, {"rows": {"F4": full, "F5": full}}, {"now": NOW, "led": led})
    assert "1 all tries used" in msg and "1 tries counted by starts" in msg


def test_g19_500_the_idle_line_never_says_starts_again_for_a_row_with_no_try_left(env, tmp_path):
    """2026-12-28 08:26: "20 rows start again" with 0 of 8 places busy; each had four or more jobs that worked on it."""
    worked = {f"J{i}": job(tmp_path, f"14:0{i}:00", rows="F5", note="ROWS: F5=blocked:the test is red") for i in range(1, 5)}
    led = {**worked, "J5": passed(tmp_path, "15:01:00"), "J6": passed(tmp_path, "15:31:00")}
    full = {"tries": slotfill.MAX_TRIES}                             # the starter already wrote the real count
    assert slotfill._tries_word(led, "F5", full) == "all tries used", "four jobs worked on F5; two more only passed it"
    assert "starts again" in slotfill._tries_word({k: led[k] for k in ("J1", "J5", "J6")}, "F5", full)


def test_g19_500_the_order_shows_no_done_answer_the_keeper_refuses():
    """2026-12-28: G19.329, G19.336 and G19.287 were merged a day before; their jobs answered a bare `=done`, the form
    the order itself showed, the keeper asked for proof, and each row used every try."""
    head = slotfill.BATCH_HEAD
    assert "{first}=done:PR_NUMBER" in head and "=done {" not in head
    taught = "ROWS: F4=done verified: commit 1a2b3c4d on main"
    assert "done verified: commit HASH on main" in head and slotfill.done_evidence(taught, "F4", ["F4"])
    assert not slotfill.done_evidence("ROWS: F4=done", "F4", ["F4"])


def test_g19_472_the_row_is_started_again_not_left_for_a_day(env, tmp_path):
    note = "ROWS: F4=done:2722 F5=blocked:not-reached"
    env.led = {f"J{i}": job(tmp_path, f"14:0{i}:00", rows="F4-F5", pr=PR, note=note) for i in (1, 2, 3)}
    state(env, "OPEN")
    st = run(env, {"F5": {"tries": slotfill.MAX_TRIES, "at": NOW}}, env.led)
    assert [b.name for b, _ in env.started] == ["row-F5.md"], (st["slot_waits"], st["rows"])
    assert st["slot_waits"]["F4"] == slotfill.WAITS_MERGE, "the row the jobs did keeps waiting for its merge"


# --- G19.487: a try that merged a part of the row is progress, not a used try ----------------------------------------

def test_g19_487_a_job_that_merged_a_part_used_no_try(tmp_path):
    """2026-12-28 02:05: 30 rows waited 16 to 24 hours as "every try used"; in 22 the tries had merged parts
    (G19.233: partly:3563, partly:3563, partly:3685, partly:3704, all merged, and the row locked for 19 hours)."""
    led = {f"J{i}": job(tmp_path, f"1{i}:01:00", rows="F5", note=f"ROWS: F5=partly:{n}")
           for i, n in enumerate((3563, 3685, 3704, 9999))}
    full = {"tries": slotfill.MAX_TRIES}
    merged = lambda n: n != 9999                                                                   # noqa: E731
    assert slotfill.real_tries(led, "F5", full, 4, merged) == 1, "three jobs merged a part: one try is used"
    assert slotfill.real_tries(led, "F5", full, 4, lambda n: False) == slotfill.MAX_TRIES, "an open part is no progress yet"
    assert slotfill.real_tries(led, "F5", full, 4) == slotfill.MAX_TRIES, "nobody to ask about pull requests: nothing is given back"
    assert slotfill.merged_a_part({"note": "ROWS: F5=blocked:3563"}, "F5", merged) is False, "a blocked job merged nothing"
    assert slotfill.merged_a_part({"note": "ROWS: F4=partly:3563"}, "F5", merged) is False, "another row's part is not this row's"


def test_g19_501_the_same_merged_part_named_again_is_a_used_try(tmp_path):
    """2026-12-28 08:03 to 08:18: four jobs on G19.483, each `partly:3909`, each free, the row started again at once."""
    led = {f"J{i}": job(tmp_path, f"1{i}:01:00", rows="F5", note="ROWS: F5=partly:3909") for i in range(4)}
    full = {"tries": slotfill.MAX_TRIES}
    assert slotfill.parts_moved(list(led.values()), "F5", lambda n: True) == 1
    assert slotfill.real_tries(led, "F5", full, 4, lambda n: True) == 3, "one step moved; three jobs added nothing"
    led["J4"] = job(tmp_path, "15:01:00", rows="F5", note="ROWS: F5=partly:3909")
    assert slotfill.real_tries(led, "F5", full, 5, lambda n: True) == slotfill.MAX_TRIES, "the fifth such job ends it"


def test_g19_458_the_plan_count_says_how_many_rows_wait_for_their_mark(tmp_path, monkeypatch):
    from fieldkit import masterplan
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    keeper.save_state({"slot_waits": {"A": slotfill.WAITS_MARK, "B": slotfill.WAITS_MARK, "C": "other"}})
    assert masterplan.merged_waiting() == 2


def test_g19_492_the_brief_names_the_github_reader_that_works_in_a_job():
    """2026-12-28: five open rows stood "blocked: gh not signed in" for up to a day. A job has no GitHub sign-in by
    design; `fk gh` reads with Fieldkit's own and worked in the job's environment all along. The brief never said so."""
    brief = slotfill.brief_text({"row": "F4", "repo": "Fieldkit", "what": "a row", "state": "OPEN"})
    assert "`fk gh pr N`" in brief and "`fk gh log RUN`" in brief, "the reader is named with what it reads"
    assert "never a reason to call a row blocked" in brief
    assert brief.index("`fk gh log RUN`") < brief.index("needs.txt"), "the reader first, the request file for the rest"


def test_a_row_that_waits_for_a_date_gets_no_job_before_it_g19_501():
    import time
    txt = "---\nstate: partly\nwaits: 2027-01-04\n---\nWait for the release.\n"
    r = slotfill.row_of_text("G19.9", txt)
    assert r["waits"] == "2027-01-04"            # the case is there
    before, after = time.mktime((2027, 1, 3, 12, 0, 0, 0, 0, -1)), time.mktime((2027, 1, 5, 12, 0, 0, 0, 0, -1))
    assert "2027-01-04" in slotfill.waits_date(r, before)
    assert slotfill.waits_date(r, after) == ""
    assert slotfill.waits_date(slotfill.row_of_text("G19.9", "---\nstate: partly\n---\nx\n"), before) == ""


def test_a_row_that_waits_for_the_release_gets_no_job_g19_501():
    r = slotfill.row_of_text("G19.9", "---\nstate: partly\nwaits: release\n---\nx\n")
    assert r["waits"] == "release"               # the case is there
    assert "public release" in slotfill.waits_date(r, 0)


def test_g19_548_a_row_whose_branch_is_parked_is_left_out_and_the_others_start(env, tmp_path, monkeypatch):
    """2026-12-29 10:13: G19.249's branch was parked; the job start refused the whole group of four, pass after pass."""
    led = {"J1": job(tmp_path, "14:09:09", status="blocked", rows="F4", branch="fix/f4-brakes-list",
                     pr="https://github.com/o/r/pull/3700", note="ROWS: F4=partly:3700")}
    named = lambda text: ["fix/f4-brakes-list"] if "fix/f4-brakes-list" in text or "#3700" in text else []   # noqa: E731
    assert "fix/f4-brakes-list is parked" in slotfill.waits_parked(led, {"row": "F4"}, named)
    def never(text):
        raise AssertionError("a row with no earlier job reads no parked list")
    assert slotfill.waits_parked(led, {"row": "F5"}, never) == ""
    assert slotfill.waits_parked(led, {"row": "F4"}, lambda text: []) == ""
    monkeypatch.setattr(slotfill, "waits_date", lambda r, now: "")
    monkeypatch.setattr(slotfill, "taken_now", lambda *a, **k: "")
    monkeypatch.setattr(slotfill, "waits_mark", lambda *a, **k: "")
    monkeypatch.setattr(slotfill, "not_in_a_request", lambda p, free, waits, again=False: free)
    monkeypatch.setattr(slotfill, "waits_parked",
                        lambda led_, r, named_=None: "its earlier job's branch x is parked" if r["row"] == "F4" else "")
    waits = {}
    free = slotfill._still_free(env, {"led": led, "now": NOW}, [{"row": "F3"}, {"row": "F4"}, {"row": "F5"}], {}, waits)
    assert [r["row"] for r in free] == ["F3", "F5"], "the other rows of the group start"
    assert "parked" in waits["F4"] and "F3" not in waits


def test_g19_548_a_row_whose_inbox_item_the_owner_approved_is_open_work(monkeypatch):
    """2026-12-29 11:12: five rows said OWNER (inbox N) for up to a day after the owner had approved N; no job started."""
    said = {719: True, 720: False}
    assert slotfill.owner_answered("OWNER: approve the change (inbox 719); step 3 open", said.get) == ["719"]
    assert slotfill.owner_answered("OWNER: inbox 719 and inbox [720]", said.get) == [], "one item not approved: it waits"
    assert slotfill.owner_answered("OWNER: one check by the owner at a clean computer", said.get) == [], "no number: it waits"
    monkeypatch.setattr(slotfill, "inbox_approved", lambda n: said.get(n, False))
    text = "---\nstate: \"OWNER: approve the guarded change (inbox {n})\"\nplan: G19\n---\n# F4 a row\n\n1. OPEN: build it\n"
    yes = slotfill.row_of_text("F4", text.format(n=719))
    assert yes["state"] == "OPEN" and yes["what"].startswith("[the owner approved inbox 719")
    assert [r["row"] for r in slotfill.startable([yes])] == ["F4"]
    no = slotfill.row_of_text("F4", text.format(n=720))
    assert no["state"] == "OWNER" and slotfill.startable([no]) == []
    parked = slotfill.row_of_text("F4", text.format(n=719).replace("OWNER:", "PARKED: owner said not now,"))
    assert parked["state"] == "PARKED", "only an OWNER row is opened by an approval"


def test_g19_548_a_refused_group_is_asked_again_row_by_row(env, monkeypatch):
    """Step 4: any refusal of the job start (lint, model, parked) that the group-wide check did not foresee is asked again per row."""
    rows = "".join(f"| R{i} | Fieldkit | TODO | {i} | Row {i} |\n" for i in range(1, 4))
    env.status.write_text(("| Row | Repository | State | Line | What |\n|---|---|---|---|---|\n") + rows, encoding="utf-8")
    env.free = 1
    real, asked = env.start, []

    def start(brief, **kw):
        if brief.name.count("-R") > 1:               # a group brief names several rows
            asked.append(brief.name)
            raise ValueError("brief refused because of R2")
        return real(brief, **kw)
    env.start = start
    cfg = {**CFG, "rules": {**CFG["rules"], "slot_fill": {"enabled": True, "rows_per_job": 3}}}
    monkeypatch.setattr(slotfill, "waits_parked", lambda *a, **k: "")
    st = {"rows": {}, "queue": [], "done": []}
    slotfill.rule_slot_fill(env, cfg["rules"]["slot_fill"], st, {"now": NOW + 60, "led": {}, "actions": [], "own": {}})
    assert asked, "the case is there: a group brief was refused"
    assert [b.name for b, _ in env.started] == ["row-R1.md"], "the refused group is split and the first row starts alone"
    assert not any(v.get("refused") for v in st["rows"].values()), "no row is marked refused for the group's sake"
