"""G18.23 (L35): an uncommitted file blocks the installed copy's update only when the update changes that file."""
import subprocess

from fieldkit.core import installed


def _g(cwd, *a):
    subprocess.run(["git", "-C", str(cwd), "-c", "user.email=a@b.c", "-c", "user.name=t", *a], check=True,
                   capture_output=True)


def _repo(tmp_path):
    o = tmp_path / "o"
    o.mkdir()
    _g(o, "init", "-q", "-b", "main")
    (o / "a.txt").write_text("1")
    (o / "b.txt").write_text("1")
    _g(o, "add", "."); _g(o, "commit", "-qm", "one")
    c = tmp_path / "c"
    subprocess.run(["git", "clone", "-q", str(o), str(c)], check=True, capture_output=True)
    (o / "a.txt").write_text("2")
    _g(o, "commit", "-qam", "two")
    _g(c, "fetch", "-q")
    return c


def test_an_unrelated_dirty_file_does_not_block(tmp_path):
    c = _repo(tmp_path)
    (c / "b.txt").write_text("mine")
    assert installed._dirty_in_the_way(c, {}) == []


def test_the_dirty_file_the_update_changes_blocks(tmp_path):
    c = _repo(tmp_path)
    (c / "a.txt").write_text("mine")
    assert installed._dirty_in_the_way(c, {}) == ["a.txt"]
