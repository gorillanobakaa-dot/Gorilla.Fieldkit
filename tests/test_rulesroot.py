"""G15.23: an install without the checkout still finds rules/ and the keeper's repo is the checkout."""
from fieldkit.core import rulesroot, settings


def _checkout(tmp_path):
    c = tmp_path / "checkout"
    (c / "rules").mkdir(parents=True)
    (c / "rules" / "rules.yaml").write_text("core: []\n", encoding="utf-8")
    return c


def test_code_root_with_rules_wins(tmp_path):
    c = _checkout(tmp_path)
    assert rulesroot.rules_root(c, env={}, stamp={}) == c


def test_wheel_falls_back_to_stamp_source(tmp_path):
    c = _checkout(tmp_path)
    site = tmp_path / "site-packages"
    site.mkdir()
    assert rulesroot.rules_root(site, env={}, stamp={"source": str(c)}) == c


def test_wheel_falls_back_to_env(tmp_path):
    c = _checkout(tmp_path)
    site = tmp_path / "site-packages"
    site.mkdir()
    assert rulesroot.rules_root(site, env={"FIELDKIT_CHECKOUT": str(c)}, stamp={}) == c


def test_nothing_found_returns_code_root(tmp_path):
    assert rulesroot.rules_root(tmp_path, env={}, stamp={}, sibling=lambda env: None) == tmp_path


def test_a_stamp_that_names_a_folder_that_is_gone_is_not_the_only_pointer(tmp_path):
    """2026-12-27: a test had written the real stamp (source: a pytest folder, deleted). From the wheel nothing else
    pointed at the checkout and `fieldkit rules lint|check|hooks --held` crashed on a path under site-packages."""
    c = _checkout(tmp_path)
    site = tmp_path / "site-packages"
    site.mkdir()
    gone = {"source": str(tmp_path / "pytest-1662" / "here"), "commit": None}
    assert rulesroot.rules_root(site, env={}, stamp=gone, sibling=lambda env: c) == c
    assert rulesroot.rules_root(site, env={}, stamp=gone, sibling=lambda env: None) == site
    assert rulesroot.rules_root(site, env={}, stamp={"source": str(c)}, sibling=lambda env: 1 / 0) == c, "asked last"


def test_the_sibling_asked_is_the_one_sync_uses(tmp_path):
    from fieldkit.core import installed
    home = tmp_path / "home"
    tree = home / "Documents" / "Scripts" / "Fieldkit-installed"
    (tree / "fieldkit").mkdir(parents=True)
    (tree / ".git").mkdir()
    assert rulesroot._sibling({"HOME": str(home)}) == installed._sibling_installed({"HOME": str(home)}) == tree


def test_state_root_uses_checkout_from_wheel(tmp_path, monkeypatch):
    c = _checkout(tmp_path)
    (c / ".git").mkdir()
    monkeypatch.setattr(rulesroot, "rules_root", lambda code_root=None, **k: c)
    assert settings.state_root() == c
