"""A Fieldkit that starts by itself stands in the updated tree, never in an older working folder."""
import subprocess
import sys

import pytest

from fieldkit.core import installed
from fieldkit.hog import install as hog_install
from fieldkit.lifecycle import keeper, watchguard
from fieldkit.zero import schedule


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A working folder with older code beside the tree that follows every merge."""
    monkeypatch.delenv("FIELDKIT_INSTALLED_DIR", raising=False)
    home = tmp_path / "home"
    for name, word in (("Fieldkit", "older"), ("Fieldkit-installed", "updated")):
        d = home / "Documents" / "Scripts" / name
        (d / "fieldkit").mkdir(parents=True)
        (d / ".git").write_text("gitdir: x", encoding="utf-8")
        (d / "fieldkit" / "__init__.py").write_text("", encoding="utf-8")
        (d / "fieldkit" / "__main__.py").write_text(f"print('{word}')", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return home / "Documents" / "Scripts" / "Fieldkit-installed"


class _Started:
    pid = 0

    def __init__(self, argv, **kw):
        self.seen.append((argv, kw))


@pytest.fixture
def started(monkeypatch):
    _Started.seen = []
    monkeypatch.setattr("fieldkit.proc.Popen", _Started)
    return _Started.seen


def test_the_updated_tree_is_the_code_that_runs(tree):
    older = tree.parent / "Fieldkit"
    r = subprocess.run([sys.executable, "-m", "fieldkit"], cwd=installed.updated_folder(older), capture_output=True,
                       text=True, stdin=subprocess.DEVNULL)
    assert r.stdout.strip() == "updated", r.stderr


def test_every_timer_stands_in_the_updated_tree(tree, tmp_path):
    older = tree.parent / "Fieldkit"
    for job in (schedule.NET, schedule.WATCH, keeper.JOB):
        kw = dict(python="python3", root=older, home=tmp_path, state=tmp_path, job=job)
        assert f"<WorkingDirectory>{tree}</WorkingDirectory>" in schedule.plan("win32", **kw)[0][2]
        assert f"WorkingDirectory={tree}\n" in schedule.plan("linux", **kw)[0][2]
    kw = dict(python="python3", root=older, home=tmp_path)
    assert f"<WorkingDirectory>{tree}</WorkingDirectory>" in hog_install.plan("win32", **kw)[0][2]
    assert f"WorkingDirectory={tree}\n" in hog_install.plan("linux", **kw)[0][2]


def test_the_watcher_of_a_job_stands_in_the_updated_tree(tree, started):
    watchguard.start_watcher("T-1")
    assert [kw["cwd"] for _, kw in started] == [tree]


def test_the_check_of_an_ended_job_stands_in_the_updated_tree(tree, started, tmp_path, monkeypatch):
    monkeypatch.setattr(keeper.tasks, "state_dir", lambda: tmp_path)
    p = keeper.Ports.__new__(keeper.Ports)
    p.repo = tree.parent / "Fieldkit"
    p.check_start("T-1")
    assert [kw["cwd"] for _, kw in started] == [str(tree)]


def test_one_plain_copy_keeps_its_own_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(installed, "_sibling_installed", lambda env: None)
    monkeypatch.delenv("FIELDKIT_INSTALLED_DIR", raising=False)
    assert installed.updated_folder(tmp_path) == tmp_path
