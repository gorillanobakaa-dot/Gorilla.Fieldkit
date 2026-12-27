"""The cleaner never asks for administrator rights unless a person at a real terminal types --elevate (G19.202)."""
import sys
from unittest import mock

import pytest

from fieldkit.aiclean import cleaner as C
from fieldkit.aiclean import mapper as M


import fieldkit.core.adminask as _aa  # noqa: E402


@pytest.fixture(autouse=True)
def _not_elevated(monkeypatch):
    monkeypatch.setattr(_aa, "is_elevated", lambda: False)


def test_mapper_start_without_the_switch_never_reaches_try_elevate(monkeypatch):
    monkeypatch.setattr(M, "is_admin", lambda: False)
    asked = []
    monkeypatch.setattr(M, "try_elevate", lambda *a, **k: asked.append(a) or False)
    monkeypatch.setattr(M, "adopt_user", lambda a: None)
    monkeypatch.setattr(M, "_run", lambda a: 0)
    assert M.main(["--quick"]) == 0
    assert M.main(["--no-elevate"]) == 0   # the old switch is accepted and does nothing
    assert asked == []


def test_cleaner_start_without_the_switch_never_reaches_try_elevate(monkeypatch):
    asked = []
    monkeypatch.setattr(C.D, "OSK", "w")
    monkeypatch.setattr(C.D, "is_admin", lambda: False)
    monkeypatch.setattr(C.D, "try_elevate", lambda *a, **k: asked.append(a) or False)
    monkeypatch.setattr(C.D, "adopt_user", lambda a: None)
    monkeypatch.setattr(C, "run", lambda a: 0)
    assert C.main(["--preview"]) == 0
    assert asked == []


@pytest.mark.parametrize("mark", ["CI", "PYTEST_CURRENT_TEST", "FIELDKIT_SWEEP_MARK"])
def test_with_a_mark_set_windows_is_never_called(monkeypatch, mark):
    monkeypatch.setenv(mark, "1")
    monkeypatch.setattr(M, "OSK", "w")
    fake = mock.MagicMock()
    monkeypatch.setitem(sys.modules, "ctypes", fake)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    assert M.may_ask_admin() is False
    assert M.try_elevate(["--quick"]) is False
    assert not fake.windll.shell32.ShellExecuteW.called


def test_not_a_terminal_means_no(monkeypatch):
    for k in ("CI", "PYTEST_CURRENT_TEST", "FIELDKIT_SWEEP_MARK"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(sys, "stdin", None)
    assert M.may_ask_admin() is False
