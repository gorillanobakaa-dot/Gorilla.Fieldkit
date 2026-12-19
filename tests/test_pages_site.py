"""G16.4: the public site is built from README.md and fails on drift, trackers, cookies, fonts."""
import shutil
from pathlib import Path

from fieldkit import pages

ROOT = Path(__file__).resolve().parents[1]


def _copy(tmp_path):
    shutil.copy(ROOT / "README.md", tmp_path / "README.md")
    return tmp_path


def test_build_then_check_passes(tmp_path):
    r = _copy(tmp_path)
    assert pages.build(r) == 0
    assert pages.problems(r) == []
    assert (r / "llms.txt").exists() and (r / "site" / "index.html").exists()


def test_repo_site_is_current():
    assert pages.problems(ROOT) == []


def test_drift_is_found(tmp_path):
    r = _copy(tmp_path)
    pages.build(r)
    t = (r / "README.md").read_text(encoding="utf-8").replace("Free forever", "Free for a year")
    (r / "README.md").write_text(t, encoding="utf-8")
    assert any("drift" in p for p in pages.problems(r))


def test_tracker_cookie_font_script_found(tmp_path):
    r = _copy(tmp_path)
    pages.build(r)
    f = r / "site" / "index.html"
    f.write_text(f.read_text(encoding="utf-8") + "<script src=x></script>@font-face document.cookie "
                 "google-analytics <img src=a.png>", encoding="utf-8")
    ps = " ".join(pages.problems(r))
    for w in ("script", "web font", "cookie", "tracker", "alt text"):
        assert w in ps


def test_pages_under_400_words(tmp_path):
    r = _copy(tmp_path)
    pages.build(r)
    assert not [p for p in pages.problems(r) if "words" in p]
