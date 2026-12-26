"""G19.172: the merge queue's send never runs the gates that are a session's own; a refusal names the test."""
import types

from fieldkit.method import batch, newtests, ship, shippreflight


def test_queue_send_asks_at_batch(monkeypatch):
    got = {}

    def fake(repo, base, **kw):
        got.update(kw)
        return {"ok": True}
    monkeypatch.setattr(ship, "push", fake)
    seen = {}
    monkeypatch.setattr(ship, "_preflight", lambda r, b, at="push": seen.update(at=at) or {"ok": True})
    ship.queue_push("w", "main")
    got["preflight"]("w", "main")
    assert seen.get("at") == "batch"


def test_gate_at_push_is_not_a_queue_gate():
    gates = [{"id": "new-tests", "at": "push"}, {"id": "other"}]
    assert [g["id"] for g in shippreflight.for_place(gates, "batch")] == ["other"]


def test_failure_names_an_error_line():
    text = "ERROR tests/test_a.py::test_x - OSError: [WinError 50] The request is not supported\nE   OSError: boom"
    assert "tests/test_a.py::test_x" in newtests._failure(text)


def _seq(*outs):
    it = iter(outs)

    def run(*a, **k):
        code, out = next(it)
        return types.SimpleNamespace(returncode=code, stdout=out, stderr="")
    return run


IDS = ["tests/test_a.py::test_x", "tests/test_a.py::test_y"]
CONSOLE = "FAILED tests/test_a.py::test_x - OSError: [WinError 50]\nE   OSError: [WinError 50] The request is not supported"


def _gate(monkeypatch, tmp_path, *outs):
    monkeypatch.setattr(newtests, "chosen", lambda *a, **k: list(IDS))
    return newtests.gate(tmp_path, run=_seq(*outs))


def test_console_test_is_a_note_and_the_rest_runs(monkeypatch, tmp_path):
    said = _gate(monkeypatch, tmp_path, (1, CONSOLE), (0, "2 passed"))
    assert said.startswith("NOTE") and "tests/test_a.py::test_x" in said


def test_console_failure_then_real_failure_refuses(monkeypatch, tmp_path):
    real = "FAILED tests/test_a.py::test_y - assert 2 == 1\nE   assert 2 == 1"
    assert not _gate(monkeypatch, tmp_path, (1, CONSOLE), (1, real)).startswith("NOTE")


def test_other_winerror_refuses(monkeypatch, tmp_path):
    out = "FAILED tests/test_a.py::test_x - OSError: [WinError 87]\nE   OSError: [WinError 87] The parameter is incorrect"
    assert not _gate(monkeypatch, tmp_path, (1, out)).startswith("NOTE")


def test_assertion_about_a_terminal_refuses(monkeypatch, tmp_path):
    out = "FAILED tests/test_a.py::test_x - AssertionError\nE   AssertionError: this is not a terminal"
    assert not _gate(monkeypatch, tmp_path, (1, out)).startswith("NOTE")


def test_real_failure_still_refuses(monkeypatch, tmp_path):
    out = "FAILED tests/test_a.py::test_x - assert 2 == 1"
    assert not _gate(monkeypatch, tmp_path, (1, out)).startswith("NOTE")


NEW_TESTS = "new-tests: a test this change adds or edits fails on this computer: "
NO_CONSOLE = NEW_TESTS + "E       OSError: [WinError 50] The request is not supported"
BAD_HANDLE = NEW_TESTS + ("FAILED tests/test_batch.py::test_drop_member_writes_the_gate_signature_and_both_callers_ask_"
                          "again_when_it_changes; E       OSError: [WinError 6] The handle is invalid")
ROW_PLACE = "plan-rows-place: a finished row lies in the open plan: docs/plan/rows/G17.117.md"


def _queue(monkeypatch, tmp_path, works=True):
    """-> (refuse, told): the queue's own `_stopped`, with a journal in TMP_PATH and Zero as a list."""
    monkeypatch.setattr(batch.mp, "state_dir", lambda repo: tmp_path)
    told = []
    monkeypatch.setattr(batch, "_tell_zero", lambda repo, text: told.append(text) or works)

    def refuse(*reasons, state="push-refused", between=0):
        for _ in range(between):                      # what a real round writes between two refusals
            batch.journal("r", "joined", pr=1)
        batch._stopped("r", {}, state, "; ".join(reasons), "next", reasons=list(reasons))
    return refuse, told


def test_the_night_of_the_fault_is_told_once(monkeypatch, tmp_path):
    """The refusals of 2026-12-26 with the number of journal rows that really lay before each one."""
    refuse, told = _queue(monkeypatch, tmp_path)
    refuse(NO_CONSOLE, between=13)                    # 02:40
    batch.refusals_over("r")                          # 02:44: a push worked
    refuse(NO_CONSOLE, between=30)                    # 03:05
    refuse(BAD_HANDLE, between=13)                    # 03:16: another reason
    refuse(NO_CONSOLE, ROW_PLACE, between=13)         # 03:25: a second gate refused too
    refuse(NO_CONSOLE, between=19)                    # 03:42
    assert told == []
    refuse(NO_CONSOLE, between=13)                    # 03:51: the third in a row
    assert len(told) == 1 and "WinError 50" in told[0]


def test_a_long_streak_is_told_once(monkeypatch, tmp_path):
    refuse, told = _queue(monkeypatch, tmp_path)
    for _ in range(30):
        refuse(NO_CONSOLE, between=13)
    assert len(told) == 1


def test_a_new_reason_after_a_told_one_is_told(monkeypatch, tmp_path):
    refuse, told = _queue(monkeypatch, tmp_path)
    for reason in [NO_CONSOLE] * 3 + [BAD_HANDLE] * 3:
        refuse(reason)
    assert len(told) == 2 and "WinError 6]" in told[1]


def test_reasons_that_differ_only_at_the_end_are_two_reasons(monkeypatch, tmp_path):
    refuse, told = _queue(monkeypatch, tmp_path)
    for end in ("one", "two", "three"):
        refuse("x" * 900 + end)
    assert told == []


def test_a_push_that_worked_ends_the_streak_and_an_empty_round_does_not(monkeypatch, tmp_path):
    refuse, told = _queue(monkeypatch, tmp_path)
    for _ in range(4):
        refuse("no PR could be joined", state="empty")
    refuse(NO_CONSOLE)
    refuse(NO_CONSOLE)
    batch.refusals_over("r")
    refuse(NO_CONSOLE)
    refuse("no PR could be joined", state="empty")
    refuse(NO_CONSOLE)
    assert told == []
    refuse(NO_CONSOLE)
    assert len(told) == 1


def test_a_refused_merge_is_counted_across_pushes_that_worked(monkeypatch, tmp_path):
    refuse, told = _queue(monkeypatch, tmp_path)
    for _ in range(3):
        batch.refusals_over("r")
        refuse("not mergeable", state="not-merged")
    assert len(told) == 1
    batch.refusals_over("r", merged=True)
    assert batch._refusals("r") == {}


def test_a_note_that_was_not_sent_is_tried_again(monkeypatch, tmp_path):
    refuse, told = _queue(monkeypatch, tmp_path, works=False)
    for _ in range(4):
        refuse(NO_CONSOLE)
    assert len(told) == 2
    assert not [r for r in batch.read_journal("r") if r["kind"] == "told-zero"]


def test_reasons_name_each_gate_uncut():
    rep = {"failed": [{"id": "a", "said": "y" * 500 + "END"}, {"id": "b", "said": "no"}]}
    assert shippreflight.reasons(rep) == ["a: " + "y" * 500 + "END", "b: no"]
