"""G14.28: peers link sync-repo runs fixed steps only and refuses a dirty or diverged checkout."""
import subprocess

from fieldkit.peers import link, link_sync


def _git(cwd, *a):
    subprocess.run(["git", "-C", str(cwd), *a], check=True, capture_output=True)


def _repo(tmp_path):
    origin = tmp_path / "origin"
    origin.mkdir()
    _git(origin, "init", "-b", "main")
    _git(origin, "config", "user.email", "a@b.c")
    _git(origin, "config", "user.name", "t")
    (origin / "a.txt").write_text("1")
    _git(origin, "add", ".")
    _git(origin, "commit", "-m", "one")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", str(origin), str(clone)], check=True, capture_output=True)
    _git(clone, "config", "user.email", "a@b.c")
    _git(clone, "config", "user.name", "t")
    return origin, clone


def _ok_build(root):
    return {"ok": True, "compiled_now": 3}


def test_fast_forwards_and_compiles(tmp_path):
    origin, clone = _repo(tmp_path)
    (origin / "a.txt").write_text("2")
    _git(origin, "commit", "-am", "two")
    r = link_sync.sync_verb({}, root=clone, build=_ok_build)
    assert r["ok"] and r["before"] != r["after"]
    assert [s["step"] for s in r["steps"]] == ["fetch", "merge", "compileonce"]
    assert (clone / "a.txt").read_text() == "2"


def test_dirty_tree_refused(tmp_path):
    origin, clone = _repo(tmp_path)
    (clone / "a.txt").write_text("local")
    r = link_sync.sync_verb({}, root=clone, build=_ok_build)
    assert not r["ok"] and "local changes" in r["error"]


def test_diverged_refused(tmp_path):
    origin, clone = _repo(tmp_path)
    (clone / "b.txt").write_text("x")
    _git(clone, "add", ".")
    _git(clone, "commit", "-m", "local")
    (origin / "a.txt").write_text("2")
    _git(origin, "commit", "-am", "two")
    r = link_sync.sync_verb({}, root=clone, build=_ok_build)
    assert not r["ok"] and "fast-forward" in r["error"]


def test_verb_is_cable_only():
    assert "sync-repo" in link.JOB_VERBS
