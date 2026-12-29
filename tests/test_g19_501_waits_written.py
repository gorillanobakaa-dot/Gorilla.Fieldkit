"""G19.501 step 2: the keeper writes `waits: WORD` into the row's file from a blocked job's reason."""
import types

from fieldkit.lifecycle import slotfill

ROW = "---\nstate: PARTLY\nplan: G19\n---\nA row that waits.\n"


def _p(path):
    return types.SimpleNamespace(repo=str(path.parent), row_file=lambda row: str(path))


def test_waits_note_writes_the_word_the_starter_reads(tmp_path):
    f = tmp_path / "G19.1.md"
    f.write_text(ROW, encoding="utf-8")
    p = _p(f)
    assert slotfill.waits_note(p, "G19.1", "release", slotfill._Pending(p))
    row = slotfill.row_of_text("G19.1", f.read_text(encoding="utf-8"))
    assert row["waits"] == "release" and row["state"] == "PARTLY"
    assert slotfill.waits_date(row, 0)                       # the starter now keeps jobs off the row


def test_waits_note_replaces_an_old_word_and_leaves_a_file_with_no_head(tmp_path):
    f = tmp_path / "G19.1.md"
    f.write_text(ROW.replace("plan: G19\n", "plan: G19\nwaits: 2027-01-01\n"), encoding="utf-8")
    p = _p(f)
    slotfill.waits_note(p, "G19.1", "2027-02-02", slotfill._Pending(p))
    text = f.read_text(encoding="utf-8")
    assert text.count("waits:") == 1 and "waits: 2027-02-02" in text
    f.write_text("no head here\n", encoding="utf-8")
    assert not slotfill.waits_note(p, "G19.1", "release", slotfill._Pending(p))
