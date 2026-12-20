"""tests/_patchleak.py: a fake state_root never outlives the test that set it."""
import sys
import types

import _patchleak

from fieldkit.core import settings


def _module(monkeypatch, name, fn):
    mod = types.ModuleType(name)
    mod._state_root = fn
    monkeypatch.setitem(sys.modules, name, mod)
    return mod


def test_a_module_first_imported_under_a_patch_gets_the_real_function_back(monkeypatch):
    before = set(sys.modules)
    mod = _module(monkeypatch, "fieldkit._leak_probe", lambda: "fake")
    assert _patchleak.rebind(before, settings.state_root) == ["fieldkit._leak_probe"]
    assert mod._state_root is settings.state_root


def test_a_real_function_and_an_older_module_are_left_alone(monkeypatch):
    fake = lambda: "fake"  # noqa: E731
    old = _module(monkeypatch, "fieldkit._leak_old", fake)
    before = set(sys.modules)
    new = _module(monkeypatch, "fieldkit._leak_new", settings.state_root)
    assert _patchleak.rebind(before, settings.state_root) == []
    assert old._state_root is fake and new._state_root is settings.state_root
