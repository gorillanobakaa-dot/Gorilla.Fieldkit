"""G18.124: one run as administrator locked pytest's shared link and every later proof on that computer was refused."""
import os

from conftest import own_temproot


def _stat_says(monkeypatch, error):
    real = os.stat

    def stat(path, *a, **k):
        if str(path).endswith("pytest-current"):
            raise error
        return real(path, *a, **k)
    monkeypatch.setattr(os, "stat", stat)


def test_a_locked_link_gives_the_run_a_folder_of_its_own(tmp_path, monkeypatch):
    _stat_says(monkeypatch, PermissionError(5, "Access is denied"))
    own = own_temproot(str(tmp_path), "me")
    monkeypatch.undo()
    assert own and os.path.isdir(own) and os.path.dirname(own) == str(tmp_path)


def test_a_missing_link_changes_nothing(tmp_path):
    assert own_temproot(str(tmp_path), "me") == ""
