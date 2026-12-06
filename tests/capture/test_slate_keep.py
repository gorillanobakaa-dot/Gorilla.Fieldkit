import subprocess

from fieldkit.capture import slate


def git(path, *args):
    subprocess.run(["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


def repo(path, commit=True):
    path.mkdir(parents=True)
    git(path, "init", "-q")
    if commit:
        (path / "f.txt").write_text("x")
        git(path, "add", "-A")
        git(path, "commit", "-qm", "c")
    return path


def test_clone_with_remote_is_kept(tmp_path):
    r = repo(tmp_path / "proj")
    git(r, "remote", "add", "origin", "https://example.invalid/x.git")
    assert "remote" in slate.protect(r, [])


def test_linked_worktree_is_kept(tmp_path):
    r = repo(tmp_path / "main")
    git(r, "worktree", "add", "-q", str(tmp_path / "wt"))
    assert "worktree" in slate.protect(tmp_path / "wt", [])


def test_container_holding_a_worktree_is_kept(tmp_path):
    r = repo(tmp_path / "main")
    git(r, "worktree", "add", "-q", str(tmp_path / "box" / "wt"))
    assert "worktree" in slate.protect(tmp_path / "box", [])


def test_repo_with_commits_on_no_remote_is_kept(tmp_path):
    assert "nowhere else" in slate.protect(repo(tmp_path / "local"), [])


def test_open_session_folder_is_kept(tmp_path):
    d = tmp_path / "Gorilla.Opencode"
    d.mkdir()
    assert "session" in slate.protect(d, [slate._enc(d)])
    assert "session" in slate.protect(d, [slate._enc(d / "sub")])


def test_throwaway_repo_inside_scratch_is_wiped(tmp_path):
    box = tmp_path / "fk-all-abc"
    repo(box / "deep" / "tmp1")
    assert slate.protect(box, []) is None


def test_plain_scratch_is_wiped(tmp_path):
    (tmp_path / "s").mkdir()
    (tmp_path / "s" / "a.py").write_text("x")
    assert slate.protect(tmp_path / "s", []) is None


def test_dirty_checkout_is_kept_but_not_inside_fk_all(tmp_path):
    r = repo(tmp_path / "proj")
    (r / "f.txt").write_text("changed")
    assert "uncommitted" in slate.protect(r, [])
    box = tmp_path / "fk-all-xyz"
    inner = repo(box / "r")
    (inner / "f.txt").write_text("changed")
    assert slate.protect(box, []) is None
