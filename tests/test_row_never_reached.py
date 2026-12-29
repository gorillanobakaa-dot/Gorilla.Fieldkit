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


# G17.109: a job writes a sentence after `blocked:`; the whole of it is read, not its first word. The reports of
# jobs T-20261222-223643-ace805 and T-20261222-222217-3089f7, as they were written:
REPORT = ("15 PRs sent. ROWS: G17.62=partly:2164 G18.7=blocked:sub-verbs of 53 hand-parsed verbs are declared nowhere, "
          "needs a generated table, not started G18.10=done G18.16=blocked:owner-ladder-decision, rules lint finds 0 "
          "contradictions G18.20=blocked:not started, needs a measured cost per hook on the 2-core machine G18.22=done\n"
          "ROWS: G17.51=blocked:heldfile.py exists, CI writer check and real-program proof not done "
          "G17.56=blocked:most entries repaired earlier, B011-23 needs .github edit, B022-14 owner-text G17.66=done")


def test_the_whole_reason_is_kept_up_to_the_next_rows_word():
    said = batchrows.whole(REPORT)
    assert said["G18.7"] == ("blocked", "sub-verbs of 53 hand-parsed verbs are declared nowhere, needs a generated "
                                        "table, not started")
    assert said["G17.56"] == ("blocked", "most entries repaired earlier, B011-23 needs .github edit, B022-14 owner-text")
    assert said["G17.62"] == ("partly", "2164") and said["G18.10"] == ("done", "") and said["G17.66"] == ("done", "")
    assert batchrows.outcomes(REPORT)["G18.7"] == ("blocked", "sub-verbs")       # the first word, for a PR number
    assert batchrows.outcomes(REPORT)["G17.62"] == ("partly", "2164")


def test_a_long_reason_is_kept_whole_so_its_last_part_still_decides():
    # G19.288 W95: a cut at WHY_MAX lost the end of a reason, where "not started" is read
    long = "word " * 100 + ", not started"
    said = batchrows.whole("ROWS: F4=blocked:" + long)
    assert said["F4"][1] == long.strip()
    assert batchrows.reached(*said["F4"]) is False


@pytest.mark.parametrize("row", ["G18.7", "G18.20"])
def test_a_sentence_that_ends_or_begins_with_not_started_does_not_hold_the_row(row):
    """Held on 2026-12-23 at 13:16 as `sub-verbs`: the first word of a sentence whose last words were "not started"."""
    assert slotfill.said_blocked(("J", {"note": REPORT}), row) == ""


def test_a_sentence_that_names_a_block_holds_the_row_and_is_shown_whole():
    assert slotfill.said_blocked(("J", {"note": REPORT}), "G18.16") == "owner-ladder-decision, rules lint finds 0 contradictions"
    assert slotfill.said_blocked(("J", {"note": REPORT}), "G17.56").endswith("B022-14 owner-text")
    assert slotfill.said_blocked(("J", {"note": REPORT}), "G17.51").startswith("heldfile.py exists")
    # the words inside a part name what blocks; they do not say the job never began
    assert slotfill.said_blocked(("J", {"note": "ROWS: F4=blocked:owner-test not started"}), "F4") == "owner-test not started"
    assert slotfill.said_blocked(("J", {"note": "ROWS: F4=blocked:the VM was never started by the owner, asked"}), "F4")


def test_a_row_whose_sentence_says_not_started_loses_no_try_and_is_not_closed_as_on_main():
    led = {"J1": {"status": "done", "at": "2026-12-23 08:14:19", "brief": "row-G18.7-G18.10.md", "note": REPORT}}
    live, tries, done_no_pr, ended = slotfill.ledger_look(led, "G18.7")
    assert (tries, done_no_pr) == (0, False)
    assert slotfill.ledger_look(led, "G18.10")[1] == 1


# ---------------------------------------------------------------- G19.494: a job that said nothing about a row gave no answer

SAID_NOTHING = "Nothing was finished in this session. The worktree is clean and I did not change any code or push."


def test_g19_494_a_job_of_several_rows_that_names_none_answered_none():
    """2026-12-28 04:10: rows G19.132, G19.229 and G19.246 shared one job that ended with these words and no pull
    request; each was read as "nothing left to do" and waited for a change in its own text."""
    led = {"J1": {"status": "done", "at": "2026-12-27 21:53:56", "brief": "row-F4-F5-F6.md", "note": SAID_NOTHING}}
    live, tries, done_no_pr, ended = slotfill.ledger_look(led, "F4")
    assert (tries, done_no_pr) == (1, False), "it used a try; it is no answer that main has the work"


def test_g19_494_a_job_of_one_row_that_ends_done_with_no_request_answered_it():
    led = {"J1": {"status": "done", "at": "2026-12-27 21:53:56", "brief": "row-F4.md",
                  "note": "F4 is already on main, so this job needed no code and no pull request."}}
    assert slotfill.ledger_look(led, "F4")[2] is True


def test_g19_494_a_row_named_done_in_the_rows_line_is_answered():
    led = {"J1": {"status": "done", "at": "2026-12-27 21:53:56", "brief": "row-F4-F5.md", "note": "ROWS: F4=done F5=partly:9"}}
    assert slotfill.ledger_look(led, "F4")[2] is True


def test_g19_494_an_answer_about_other_rows_never_labels_this_one():
    class P:                                         # no plan text, no pull requests: only the ledger speaks
        pass
    led = {"J1": {"status": "done", "at": "2026-12-28 04:00:00", "brief": "row-F4-F5.md",
                  "note": "Nothing was finished in this session."}}
    row = {"row": "F4", "what": "w", "state": "open"}
    rows = {"F4": {"verify": True}}
    ended = slotfill.ledger_look(led, "F4")[3]
    assert ended and ended[0] == "J1", "the case is there: a job of two rows ended done and said nothing of F4"
    assert slotfill._last_job_says(P(), led, row, rows, False, False, ended, 100) == ("", False)
    assert "answered_job" not in rows["F4"], "no answer was recorded for a row the job never named"


def test_g19_494_a_row_waiting_for_the_release_is_counted_apart():
    class P:
        def plan_rows(self):
            return [{"row": "A1", "state": "PARTLY", "what": "x. Left: waits for the release."},
                    {"row": "A2", "state": "PARTLY", "what": "plain work"}]
    assert slotfill.idle_reasons(P(), {}, {"led": {}, "now": 0}) == "1 other, 1 waits for the release" or \
        slotfill.idle_reasons(P(), {}, {"led": {}, "now": 0}) == "1 waits for the release, 1 other"


def test_g19_515_idle_line_counts_rows_marking_steps_open():
    class P:
        def plan_rows(self):
            return [{"row": "F1", "state": "OPEN", "open": ["4. OPEN: x"]}, {"row": "F2", "state": "OPEN"}]
    out = slotfill.idle_reasons(P(), {}, {"led": {}, "now": 0})
    assert out.endswith("; 1 of the waiting rows mark steps open in their file")
