"""A test file loaded outside the test runner cannot reach the real state folder (2026-12-22: two sessions ran test
files with a runner of their own and the tests wrote into the real job ledger)."""
import os
import types

import pytest

from fieldkit.core import settings

ROOT = settings.ROOT


def _mod(path):
    return types.SimpleNamespace(__file__=str(path))


def test_the_runner_sets_its_mark_before_any_test_file_is_imported():
    assert os.environ.get(settings.RUNNER_MARK) == "1"
    assert settings.ran_outside_runner() is False


def test_without_the_runner_a_loaded_test_file_cannot_reach_the_state_folder(monkeypatch):
    monkeypatch.delenv(settings.RUNNER_MARK)
    monkeypatch.setattr(settings, "_loaded", [0, False])
    assert settings.ran_outside_runner() is True            # this file is a loaded test file
    with pytest.raises(settings.OutsideTestRunner, match="python -m pytest"):
        settings.state_root()
    with pytest.raises(settings.OutsideTestRunner):
        from fieldkit.lifecycle import friction
        monkeypatch.delenv("FIELDKIT_LIFECYCLE_DIR", raising=False)
        friction.state_dir()                                  # the job ledger's folder: the one that was written


def test_only_a_test_file_of_this_checkout_counts(tmp_path):
    seen = settings._a_test_file_is_loaded
    assert seen({"a": _mod(ROOT / "tests" / "test_x.py")}) is True
    assert seen({"a": _mod(ROOT / "tests" / "capture" / "test_y.py")}) is True
    assert seen({"a": _mod(ROOT / "tests" / "inbox_labels.py")}) is False       # a helper, not a test file
    assert seen({"a": _mod(ROOT / "fieldkit" / "core" / "test_like.py")}) is False
    assert seen({"a": _mod(tmp_path / "tests" / "test_x.py")}) is False         # another project's tests use Fieldkit
    assert seen({"a": types.SimpleNamespace()}) is False                         # a module with no file


def test_the_program_itself_is_never_stopped(monkeypatch):
    # no test file loaded (every real run of the program): the mark is not needed
    monkeypatch.delenv(settings.RUNNER_MARK)
    monkeypatch.setattr(settings, "_a_test_file_is_loaded", lambda *a, **k: False)
    monkeypatch.setattr(settings, "_loaded", [0, False])
    assert settings.ran_outside_runner() is False
    assert settings.state_root(ROOT)
