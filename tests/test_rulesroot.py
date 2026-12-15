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
    assert rulesroot.rules_root(tmp_path, env={}, stamp={}) == tmp_path


def test_state_root_uses_checkout_from_wheel(tmp_path, monkeypatch):
    c = _checkout(tmp_path)
    (c / ".git").mkdir()
    monkeypatch.setattr(rulesroot, "rules_root", lambda code_root=None, **k: c)
    assert settings.state_root() == c
