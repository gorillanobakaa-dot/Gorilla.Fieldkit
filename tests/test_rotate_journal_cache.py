"""G19.23: the handover journal is parsed once per change."""
import pytest

from fieldkit.tokens import rotate


@pytest.fixture(autouse=True)
def iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_ROTATE_DIR", str(tmp_path / "rot"))


def test_the_handover_journal_is_parsed_once_per_change():
    """G19.23: every check parsed the whole, ever-growing handovers.jsonl several times; now once per change."""
    rotate._journal_handoff({"job_id": "j1", "session": "s1", "done": "one", "learned": "a"})
    rotate._JOURNAL.clear()
    first = rotate._journal_rows()
    assert rotate._journal_rows() is first and rotate._latest_work("j1")["done"] == "one"
    rotate._journal_handoff({"job_id": "j1", "session": "s2", "done": "two", "learned": "b"})
    assert rotate._journal_rows() is not first and rotate._latest_work("j1")["done"] == "two"
    assert [s for s, _ in rotate._earlier_learned("j1")] == ["s1", "s2"]

