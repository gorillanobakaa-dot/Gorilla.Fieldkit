"""Limits that dropped or stalled work (owner 2026-12-13). Each test fails if its limit is put back."""
import subprocess
import time
from types import SimpleNamespace

from fieldkit.integration import core
from fieldkit.integration import selftest
from fieldkit.lifecycle import watch, worktrees

REAL_MAKE = worktrees.make          # conftest stubs worktrees.make for every test; taken before that


def test_worktree_add_has_no_time_limit(tmp_path, monkeypatch):
    from fieldkit.pycache import core as pycache
    monkeypatch.setattr(pycache, "warm_background", lambda *a: None)
    limits = {}

    def run(cmd, timeout=None, **kw):
        limits[cmd[3] if cmd[3] != "worktree" else "worktree add"] = timeout
        return SimpleNamespace(returncode=0, stdout=str(tmp_path / "repo" / ".git"), stderr="")
    path, why = REAL_MAKE(tmp_path / "repo", "T-1", run=run, root=tmp_path / "trees")
    assert path and limits["worktree add"] is None and limits["rev-parse"] is None


def _git(root, *a):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                   capture_output=True)


def test_changed_ignores_what_main_added_after_the_branch_point(tmp_path):
    selftest.build(tmp_path, "fieldkit")
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "base")
    _git(tmp_path, "checkout", "-qb", "work")
    tools = tmp_path / "fieldkit/desk/tools.yaml"
    tools.write_bytes(tools.read_bytes().replace(b"alpha title", b"alpha title changed"))
    _git(tmp_path, "commit", "-qam", "mine")
    _git(tmp_path, "checkout", "-q", "main")
    tools.write_bytes(tools.read_bytes().replace(b"zeta title", b"zeta title changed by main"))   # main edits another tool
    (tmp_path / "fieldkit/newpkg").mkdir()
    (tmp_path / "fieldkit/newpkg/__init__.py").write_text("", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "theirs")
    _git(tmp_path, "checkout", "-q", "work")
    assert core.run_check(tmp_path, "main")["checked"] == ["tool:alpha"]


def _stalled(tmp_path, on="here", **kw):
    old = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 3600))
    t = {"id": "T-1", "status": "started", "on": on, "at": old, "title": "x", "pid": 4242, **kw}
    return watch.findings({"T-1": t}, stalled_min=10, alive=lambda *a: True, rooms={}, running=lambda *a: False)


def test_a_live_job_is_never_called_failed(tmp_path):
    f = _stalled(tmp_path)
    assert [x["state"] for x in f] == ["STALLED"]
    assert "alive" in f[0]["next"] and "--status failed" not in f[0]["next"]
    assert "--status failed" not in _stalled(tmp_path, on="peer")[0]["next"]


def test_a_fresh_commit_is_a_sign_of_life(tmp_path, monkeypatch):
    monkeypatch.setattr(watch, "committed", lambda t, since: True)
    assert _stalled(tmp_path) == []
