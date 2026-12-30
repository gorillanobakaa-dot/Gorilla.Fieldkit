"""tests/_patchleak.py: a fake state_root never outlives the test that set it."""
import shutil
import sys
import types
from pathlib import Path
from unittest import mock

import _patchleak

from fieldkit import proc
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


def test_a_default_bound_to_a_fake_program_start_gets_the_real_one_back(monkeypatch):
    fake, real = mock.MagicMock(), proc.run
    before = set(sys.modules)
    mod = _module(monkeypatch, "fieldkit._leak_run", settings.state_root)

    def ask(repo, run=fake, times=3):
        return run

    class Reader:
        def __init__(self, run=fake):
            self.run = run
    Reader.__module__ = "fieldkit._leak_run"
    mod.ask, mod.Reader = ask, Reader
    assert _patchleak.rebind_run(before, {"run": real}) == ["fieldkit._leak_run.ask", "fieldkit._leak_run.__init__"]
    assert ask("r") is real and Reader().run is real and ask.__defaults__[1] == 3
    assert _patchleak.rebind_run(before, {"run": real}) == []


def test_each_slot_gets_its_own_function_back_and_an_unknown_one_is_left(monkeypatch):
    """2026-12-30: `which=shutil.which` got proc.run back, so looking for claude tried to start it and main went red."""
    fake = mock.MagicMock()
    before = set(sys.modules)
    mod = _module(monkeypatch, "fieldkit._leak_slots", settings.state_root)

    def find(name, which=fake, runner=fake, popen=fake, clock=fake):
        return which, runner, popen, clock
    mod.find = find
    reals = {"run": proc.run, "which": shutil.which, "popen": proc.Popen}
    assert _patchleak.rebind_run(before, reals) == ["fieldkit._leak_slots.find"]
    assert find("claude") == (shutil.which, proc.run, proc.Popen, fake)
    assert _patchleak.rebind_run(before, reals) == []


def test_the_helper_is_loaded_before_any_test_can_pretend_another_system():
    """2026-12-30: conftest loaded it in a teardown while sys.platform was still "win32"; on Linux asyncio then asked for
    a Windows-only module and main went red."""
    text = (Path(__file__).parent / "conftest.py").read_text(encoding="utf-8")
    lines = [ln for ln in text.splitlines() if "import _patchleak" in ln]
    assert len(lines) == 1 and lines[0].startswith("import _patchleak")
