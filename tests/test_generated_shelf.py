"""A new worktree copies the generated files of its commit instead of making them again (2026-12-22: 20 to 60 s each)."""
import os
import subprocess

from fieldkit.core import generated as g


def _repo(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()

    def git(*a):
        subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                       check=True, capture_output=True)
    git("init", "-q")
    (root / ".gitignore").write_text("fieldkit/\n")
    (root / "a.txt").write_text("1")
    git("add", ".")
    git("commit", "-qm", "one")
    made = []

    def make(missing_only=False):
        made.append(1)
        for rel in g.FILES:
            g._put(root / rel, f"build {len(made)}\n")
        return list(g.FILES)
    monkeypatch.setattr(g, "ROOT", root)
    monkeypatch.setattr(g, "_make_here", make)
    return root, git, made


def test_the_second_checkout_of_a_commit_copies(tmp_path, monkeypatch):
    root, git, made = _repo(tmp_path, monkeypatch)
    assert g.build_here() == list(g.FILES) and len(made) == 1
    wt = tmp_path / "wt"
    git("worktree", "add", "-q", "--detach", str(wt))
    monkeypatch.setattr(g, "ROOT", wt)
    assert g.build_here() == list(g.FILES) and len(made) == 1          # copied, not made
    assert (wt / g.FILES[0]).read_text() == "build 1\n"
    assert g.build_here() == []                                        # already right: nothing written


def test_a_changed_checkout_or_a_new_commit_is_really_built(tmp_path, monkeypatch):
    root, git, made = _repo(tmp_path, monkeypatch)
    g.build_here()
    (root / "a.txt").write_text("2")
    g.build_here()
    assert len(made) == 2
    git("commit", "-qam", "two")
    g.build_here()
    assert len(made) == 3
    g.build_here(fresh=True)
    assert len(made) == 4


def test_a_half_kept_commit_is_built_and_old_ones_go(tmp_path, monkeypatch):
    root, git, made = _repo(tmp_path, monkeypatch)
    g.build_here()
    shelf = g._shelf()
    (shelf / "cmdtree.json").unlink()
    g.build_here()
    assert len(made) == 2
    for n in range(g.KEEP + 3):
        old = shelf.parent / f"old{n}"
        old.mkdir()
        os.utime(old, (1, 1))
    g._keep(shelf)
    assert shelf.is_dir() and len([x for x in shelf.parent.iterdir() if x.is_dir()]) == g.KEEP


def test_a_second_builder_of_one_commit_waits_for_the_first(tmp_path, monkeypatch):
    """cmdtree and registry gates ask together: the build runs under the shelf's lock, so the second takes the copy."""
    from fieldkit.core import oslock
    root, git, made = _repo(tmp_path, monkeypatch)
    inner = g._make_here
    seen = []

    def make(missing_only=False):
        probe = oslock.FileLock(str(g._shelf()) + ".oslock")
        seen.append(probe.take())
        if seen[-1]:
            probe.release()
        return inner(missing_only)
    monkeypatch.setattr(g, "_make_here", make)
    g.build_here()
    assert seen == [False]
