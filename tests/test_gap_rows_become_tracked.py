"""G15.5 gap 7: a gap the keeper found (state/gaps/rows, untracked) becomes a tracked plan row through the job that
takes it: the brief says so, and the row file it copies carries no home folder (the privacy scan would stop the push)."""
from fieldkit import gaps
from fieldkit.lifecycle import slotfill


def _row(rid):
    return {"row": rid, "repo": "Fieldkit", "what": "this computer has a skill a fresh install would not", "state": "OPEN"}


def test_a_gap_row_brief_asks_for_the_tracked_row_file():
    text = slotfill.brief_text(_row("G11.45-skill-zzz-1a2b3c"))
    assert "docs/plan/rows/G11.45-skill-zzz-1a2b3c.md" in text and "fieldkit gaps rows --write" in text


def test_a_plain_row_brief_has_no_such_line():
    assert "gaps rows --write" not in slotfill.brief_text(_row("G15.26"))


def test_the_daily_row_file_shows_the_home_folder_as_tilde(tmp_path, monkeypatch):
    home = tmp_path / "home" / "someone"
    monkeypatch.setattr(gaps, "ROWS", tmp_path / "none")
    g = gaps._gap("skill", "zzz", f"a skill in {home}", "ship it")
    monkeypatch.setattr(gaps, "scan", lambda home=None, bd=None: [g])
    assert gaps.daily(tmp_path / "s", now=1000.0, home=home) == [g["id"]]
    text = (tmp_path / "s" / "rows" / f"{g['id']}.md").read_text(encoding="utf-8")
    assert str(home) not in text and "~" in text
