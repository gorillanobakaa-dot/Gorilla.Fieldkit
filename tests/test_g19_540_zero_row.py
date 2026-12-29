"""G19.540: a row Zero works in its own folder, or an open request holds, starts no job."""
from fieldkit.lifecycle import slotfill


class _P:
    def __init__(self, held):
        self.held = held

    def row_requests(self):
        return self.held


def test_a_request_holds_the_row_and_a_free_row_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(slotfill, "zero_marks", lambda path=None: {})
    waits = {}
    free = slotfill.not_in_a_request(_P({"R1": 7}), [{"row": "R1"}, {"row": "R2"}], waits, again=True)
    assert [r["row"] for r in free] == ["R2"] and "pull request 7" in waits["R1"]


def test_a_zero_mark_holds_the_row_until_its_folder_is_gone(tmp_path):
    f, m = tmp_path / "wt", tmp_path / "marks.json"
    f.mkdir()
    slotfill.mark_row("R1", f, m)
    assert slotfill.zero_marks(m) == {"R1": str(f)}
    f.rmdir()
    assert slotfill.zero_marks(m) == {}
