"""G0.3 / G0.4: one version source (VERSION), no release build from a dirty tree, tidy flags agent worktrees."""
import subprocess
from types import SimpleNamespace

from fieldkit.build import goapp
from fieldkit.tidy import inventory


def _git(p, *a):
    subprocess.run(["git", "-C", str(p), *a], check=True, capture_output=True)


def _repo(tmp_path, version="0.1.172\n"):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "a@b.c")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / "VERSION").write_text(version)
    _git(tmp_path, "add", "VERSION")
    _git(tmp_path, "commit", "-qm", "v")
    return tmp_path


def test_version_comes_from_the_version_file(tmp_path):
    r = _repo(tmp_path)
    assert goapp.version_file(r) == "v0.1.172"
    assert goapp.resolve_version(r) == "v0.1.172"
    assert goapp.resolve_version(r, "v9.9.9") == "v9.9.9"


def test_bad_or_missing_version_file_falls_back(tmp_path):
    r = _repo(tmp_path, "not a version")
    assert goapp.version_file(r) == ""
    assert goapp.version_file(tmp_path / "nope") == ""


def test_dirty_tree_is_seen(tmp_path):
    r = _repo(tmp_path)
    assert goapp.tree_dirty(r) == []
    (r / "x.go").write_text("package x")
    assert goapp.tree_dirty(r)


def test_build_refuses_a_dirty_tree(tmp_path, monkeypatch):
    r = _repo(tmp_path)
    (r / "x.go").write_text("package x")
    ctx = SimpleNamespace(vars={"clean_tree": "1", "version_var": "x"}, runner=None)
    monkeypatch.setattr(goapp, "_src", lambda c, embeds=True: r)
    monkeypatch.setattr(goapp, "_go", lambda c, s: "go")
    res = goapp.stage_build(ctx)
    assert res["ok"] is False and "dirty tree" in res["detail"]


def test_tidy_flags_agent_worktrees():
    assert inventory.is_agent_worktree(r"C:\r\Repo\.claude\worktrees\a", r"C:\r\repo")
    assert not inventory.is_agent_worktree(r"C:\r\repo-other", r"C:\r\repo")
    assert not inventory.is_agent_worktree(r"C:\r\repo", r"C:\r\repo")
