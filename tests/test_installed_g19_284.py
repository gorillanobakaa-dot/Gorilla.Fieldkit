"""G19.284: a failed read says "cannot tell"; a lost undo journal is said."""
import sys
from types import SimpleNamespace

from fieldkit.core import installed, sync


def test_g19_284_a_failed_read_says_cannot_tell_and_a_missing_copy_stays_quiet(monkeypatch, tmp_path):
    monkeypatch.setattr(installed, "read_heads", lambda root: ("a", "b", 0))
    monkeypatch.setattr(installed, "_git", lambda *a: (128, "", "fatal: broken"))
    assert installed.running_behind(tmp_path).startswith("cannot tell")
    monkeypatch.setattr(installed, "locate_cached", lambda *a, **k: None)
    monkeypatch.setattr(installed, "inspect_cached", lambda tree: {"verdict": "NOT-FOUND"})
    line = installed.hook_line({}, "SessionStart")
    assert line == ""   # no separate installed tree is normal on a checkout machine: quiet (test_installed.py)


def _run(code, err):
    return lambda *a, **k: SimpleNamespace(returncode=code, stdout="", stderr=err)


def test_g19_284_a_failed_upstream_read_is_unknown_not_nothing_to_sync(monkeypatch):
    row = {"branch": "x"}
    monkeypatch.setattr(sync.fkproc, "run", _run(128, "fatal: not a git repository"))
    assert sync._upstream(".", row) == "" and row["verdict"] == "UNKNOWN"
    assert row["why"].startswith("could not read the upstream: fatal: not a git")
    row = {"branch": "x"}
    monkeypatch.setattr(sync.fkproc, "run", _run(128, "fatal: no upstream configured for branch 'x'"))
    assert sync._upstream(".", row) == "" and row["verdict"] == "NO-UPSTREAM"


def test_g19_284_a_lost_undo_journal_is_said(monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    from fieldkit.method import undo

    def boom(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(undo, "record_command", boom)
    assert sync._journal_take("r", "a", "b").startswith("; this sync cannot be undone")
    assert sync._journal_take("r", "a", "a") == ""
