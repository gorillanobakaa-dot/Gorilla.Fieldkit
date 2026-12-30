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
    pid = 2_000_000_001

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


def test_every_detached_start_of_the_keeper_stands_in_the_updated_tree(tree, started, monkeypatch):
    """G17.57: the train, the merge waiter and the reaper share keeper.detached (five copies had drifted)."""
    monkeypatch.setattr("fieldkit.core.procs.record", lambda *a, **k: None)
    p = keeper.Ports.__new__(keeper.Ports)
    p.repo = tree.parent / "Fieldkit"
    p.train_start()
    p.merge_start(7)
    p.folders_clean()
    assert [kw["cwd"] for _, kw in started] == [str(tree)] * 3
    assert started[0][1]["env"]["FIELDKIT_BUDGET"] == "off" and all(kw["stdin"] is not None for _, kw in started)


def test_one_plain_copy_keeps_its_own_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(installed, "_sibling_installed", lambda env: None)
    monkeypatch.delenv("FIELDKIT_INSTALLED_DIR", raising=False)
    assert installed.updated_folder(tmp_path) == tmp_path


def test_a_named_folder_that_is_gone_is_not_used(tree, tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_INSTALLED_DIR", str(tmp_path / "gone"))
    assert installed.updated_folder(tmp_path) == tree


@pytest.mark.parametrize("on, written", [(True, ["Fieldkit net comms check", "Fieldkit hog watch", "Fieldkit scorecard audit"]),
                                         (False, [])])
def test_the_other_timers_follow_an_update_only_when_they_are_on(tree, tmp_path, monkeypatch, on, written):
    monkeypatch.setattr("fieldkit.core.settings.state_root", lambda root=None: tmp_path)
    monkeypatch.setattr(hog_install, "plan", lambda **kw: [("write", tmp_path / "hog.txt", str(kw["root"]))])
    monkeypatch.setattr(schedule, "plan", lambda **kw: [("write", tmp_path / ("card.txt" if kw.get("job") else "net.txt"),
                                                         str(kw["root"]))])
    monkeypatch.setattr(schedule, "scheduled", lambda job=None, listing=None: (on, ""))
    monkeypatch.setattr(hog_install, "scheduled", lambda: (on, ""))
    monkeypatch.setattr(schedule, "enabled", lambda job, **kw: False)     # capture and thermal: own test below
    for f in ("hog.txt", "net.txt", "card.txt"):        # the weekly scorecard too: its older task had a logon trigger
        (tmp_path / f).write_text("the older folder", encoding="utf-8")
    monkeypatch.setattr(schedule, "own_startup", lambda: ["CHECK one"])     # the startup list: never the real computer's
    assert schedule.follow_update() == written + (["CHECK one"] if on else []), "checked right after the timers were written"
    assert schedule.follow_update() == [], "written once, then level" if on else "never switched on"


@pytest.mark.parametrize("on, written", [(True, ["FieldkitCaptureScan", "Fieldkit thermal keeper"]), (False, [])])
def test_the_capture_scan_and_the_thermal_keeper_follow_an_update_but_a_disabled_one_stays_disabled(
        tree, tmp_path, monkeypatch, on, written):
    """G19.130: a capture task that `capture off` disabled is `scheduled` (installed) but not `enabled`: writing it again
    would switch it on."""
    from fieldkit.thermal import keeper
    monkeypatch.setattr("fieldkit.core.settings.state_root", lambda root=None: tmp_path)
    monkeypatch.setattr(hog_install, "plan", lambda **kw: [])
    monkeypatch.setattr(schedule, "scheduled", lambda job=None, **kw: (False, ""))
    monkeypatch.setattr(hog_install, "scheduled", lambda: (False, ""))
    monkeypatch.setattr(schedule, "own_startup", lambda: [])
    monkeypatch.setattr(schedule, "plan", lambda **kw: [("write", tmp_path / f"{kw['job']['task']}.txt", "new")] if kw.get("job") else [])
    monkeypatch.setattr(keeper, "steps", lambda py, root: [("write", tmp_path / "keeper.txt", "new")])
    monkeypatch.setattr(schedule, "enabled", lambda job, **kw: on)
    for f in ("FieldkitCaptureScan.txt", "keeper.txt"):
        (tmp_path / f).write_text("old", encoding="utf-8")
    assert schedule.follow_update() == written
    assert all((tmp_path / f).read_text() == ("new" if on else "old") for f in ("FieldkitCaptureScan.txt", "keeper.txt"))


def test_enabled_reads_a_disabled_windows_task_as_off():
    import subprocess
    def run(out, rc=0):
        return lambda *a, **k: subprocess.CompletedProcess(a, rc, out, "")
    job = {"task": "T"}
    assert schedule.enabled(job, platform="win32", run=run('"T","N/A","Ready"\n'))
    assert not schedule.enabled(job, platform="win32", run=run('"T","N/A","Disabled"\n'))
    assert not schedule.enabled(job, platform="win32", run=run("", 1))
