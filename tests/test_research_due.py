import datetime as dt

from fieldkit import research_due as rd


def _page(tmp_path, text):
    p = tmp_path / rd.PAGE
    p.parent.mkdir(parents=True)
    p.write_text(text, encoding="utf-8")
    return tmp_path


def test_fresh_page_is_not_due(tmp_path):
    root = _page(tmp_path, "- Last checked: 2026-12-19 (citations)\n")
    assert rd.status(root, dt.date(2027, 1, 30))["due"] is False
    assert rd.review_lines(root, dt.date(2027, 1, 30)) == []


def test_page_older_than_three_months_is_due(tmp_path):
    root = _page(tmp_path, "- Last checked: 2026-12-19 (citations)\n")
    s = rd.status(root, dt.date(2027, 3, 22))
    assert s["due"] is True and s["age"] == 93
    assert "93 days ago" in rd.review_lines(root, dt.date(2027, 3, 22))[0]


def test_missing_date_or_page_is_due(tmp_path):
    assert rd.status(_page(tmp_path, "no date here\n"))["due"] is True
    assert rd.status(tmp_path / "nowhere")["due"] is True


def test_real_page_carries_a_readable_date():
    assert rd.status()["last"] is not None


def test_review_shows_the_due_line(monkeypatch):
    from fieldkit import review
    monkeypatch.setattr(rd, "review_lines", lambda root=None, today=None: ["CITATIONS DUE"])
    assert "CITATIONS DUE" in review.render([])
