"""G19.481: a failed read of the open pull requests holds every row; it never says "nothing is held"."""
from fieldkit.lifecycle import slotfill


class _Down:
    def row_requests(self):
        raise OSError("GitHub down")


def test_a_failed_read_starts_no_row():
    rows, waits = [{"row": "R1"}, {"row": "R2"}], {}
    assert slotfill.not_in_a_request(_Down(), rows, waits, again=True) == []
    assert set(waits) == {"R1", "R2"} and all("GitHub not read" in w for w in waits.values())


def test_a_start_records_what_the_held_list_said():
    import inspect
    assert 'st["start_held"]' in inspect.getsource(slotfill)
