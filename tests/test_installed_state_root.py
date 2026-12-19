"""G15.22: an installed-layout run (no .git beside the package) reads state from the live checkout, not package data."""
from fieldkit import ideas
from fieldkit.core import settings


def test_installed_layout_sees_idea_in_state_folder(tmp_path, monkeypatch):
    pkg = tmp_path / "site-packages"
    pkg.mkdir()
    home = tmp_path / "live"
    (home / "state" / "ideas").mkdir(parents=True)
    (home / "state" / "ideas" / "ideas.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(settings, "ROOT", pkg)
    monkeypatch.setenv("FIELDKIT_HOME", str(home))
    assert settings.state_root(pkg) == home
    assert ideas.store_dir(pkg) == home / "state" / "ideas"


def test_checkout_keeps_its_own_root(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(settings, "ROOT", tmp_path)
    monkeypatch.setenv("FIELDKIT_HOME", str(tmp_path / "other"))
    assert settings.state_root(tmp_path) == tmp_path


def test_installed_layout_reads_plan_from_live_checkout(tmp_path, monkeypatch):
    """Stage 2: the master plan is read from the live checkout too, not from site-packages."""
    from fieldkit import review
    pkg = tmp_path / "site-packages"
    pkg.mkdir()
    home = tmp_path / "live"
    (home / "state").mkdir(parents=True)
    (home / "docs").mkdir()
    (home / "docs" / "HARNESS-PLAN.md").write_text("| G99 | Live row: from the checkout | OPEN |\n", encoding="utf-8")
    monkeypatch.setattr(settings, "ROOT", pkg)
    monkeypatch.setattr(review, "ROOT", pkg)
    monkeypatch.setenv("FIELDKIT_HOME", str(home))
    assert settings.live_root(pkg) == home
    assert settings.live_root(tmp_path / "wt") == tmp_path / "wt"
    assert "G99" in review.plan_titles(pkg)
