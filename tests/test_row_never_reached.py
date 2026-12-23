"""G17.100: a row its job never reached is not blocked. 2026-12-23: 24 open rows stood behind
`blocked:not-started-this-try` (the word a job with many rows used to end), two of four job places empty."""
import pytest

from fieldkit.lifecycle import batchrows, slotfill

SAID_ON_THE_DAY = ["not-started-this-try", "not-started", "not-started-this-session.", "too-large-not-started",
                   "worker-next", "not-reached", "out-of-context", "no-time-left"]


@pytest.mark.parametrize("why", SAID_ON_THE_DAY)
def test_a_row_the_job_never_reached_is_not_held(why):
    assert slotfill.said_blocked(("J", {"note": f"ROWS: F5=partly:9 F4=blocked:{why}"}), "F4") == ""


def test_not_started_written_as_two_words_is_read_the_same():
    assert slotfill.said_blocked(("J", {"note": "ROWS: F4=blocked:not started, no time"}), "F4") == ""


@pytest.mark.parametrize("why", ["owner-test", "needs-4GB-device", "owner-inbox-652", "notary-key-missing", "week-of-logs"])
def test_a_real_block_still_holds_the_row(why):
    assert slotfill.said_blocked(("J", {"note": f"ROWS: F4=blocked:{why}"}), "F4") == why


def test_a_row_passed_over_by_a_job_that_worked_on_another_loses_no_try():
    led = {"J1": {"status": "done", "at": "2026-12-23 08:14:19", "brief": "row-F4-F5.md",
                  "note": "ROWS: F5=partly:9 F4=blocked:not-started-this-try"}}
    live, tries, done_no_pr, ended = slotfill.ledger_look(led, "F4")
    assert (live, tries, done_no_pr, ended[0]) == (False, 0, False, "J1")
    assert slotfill.ledger_look(led, "F5")[1] == 1, "the row it worked on spent its try"


def test_a_job_that_reached_none_of_its_rows_spent_a_try_of_each():
    led = {"J1": {"status": "done", "at": "2026-12-23 08:14:19", "brief": "row-F4-F5.md",
                  "note": "ROWS: F5=blocked:worker-next F4=blocked:not-started"}}
    assert [slotfill.ledger_look(led, r)[1] for r in ("F4", "F5")] == [1, 1]
    assert slotfill.ledger_look(led, "F4")[2] is False, "done with no pull request, but the row was never worked on: not on main"


def test_a_done_job_with_no_pull_request_that_did_work_on_the_row_is_still_checked_against_main():
    led = {"J1": {"status": "done", "at": "2026-12-23 08:14:19", "brief": "row-F4.md", "note": "ROWS: F4=done"}}
    assert slotfill.ledger_look(led, "F4")[2] is True


def test_the_worker_is_told_the_word_for_a_row_it_did_not_get_to():
    assert "blocked:not-reached" in batchrows.prompt(["F4", "F5"], "T-20261223-081419-8dd177-work")
    assert "blocked:not-reached" in slotfill.BATCH_HEAD
