"""G16.9: the 'Checked in MONTH YEAR' date of the first-of-its-kind claim is read and judged."""
import calendar

from fieldkit.github import claimdate

def at(y, m):
    return calendar.timegm((y, m, 15, 0, 0, 0))

TEXT = "*Checked in December 2026 across agent harnesses.*"

def test_the_front_page_has_the_date():
    assert claimdate.checked_on(claimdate.README.read_text(encoding="utf-8")) is not None

def test_date_read_across_a_line_break():
    assert claimdate.checked_on("*Checked in\nDecember 2026 across*") == (2026, 12)

def test_fresh_within_three_months():
    assert claimdate.status(TEXT, at(2027, 3))[0]

def test_due_after_three_months():
    ok, why = claimdate.status(TEXT, at(2027, 4))
    assert not ok and "web" in why

def test_missing_date_fails():
    assert not claimdate.status("no date here", at(2027, 1))[0]

def test_due_prints_but_exits_zero_and_missing_date_exits_three(tmp_path, monkeypatch, capsys):
    f = tmp_path / "README.md"
    monkeypatch.setattr(claimdate, "README", f)
    f.write_text("*Checked in January 2020*", encoding="utf-8")
    assert claimdate.main() == 0 and "DUE" in capsys.readouterr().out
    f.write_text("no date", encoding="utf-8")
    assert claimdate.main() == 3
