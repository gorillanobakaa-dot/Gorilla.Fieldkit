"""A new worktree copies the generated files of its commit instead of making them again (2026-12-22: 20 to 60 s each)."""
import inspect
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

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
            g.put(root / rel, f"build {len(made)}\n")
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


def test_a_stray_file_beside_the_code_does_not_cost_a_build(tmp_path, monkeypatch):
    # 2026-12-24: two unknown names in the main checkout, and each update made the files again
    root, git, made = _repo(tmp_path, monkeypatch)
    g.build_here()
    (root / "note of a person.json").write_text("{}")
    (root / "folder").mkdir()
    (root / "folder" / "x").write_text("x")
    g.build_here()
    assert len(made) == 1
    assert g._changes_the_build("?? fieldkit/new.py") and g._changes_the_build('?? "fieldkit/n w.py"')
    assert g._changes_the_build(" M docs/a.md") and g._changes_the_build("R  a -> b")


def test_an_update_leaves_the_compiling_to_the_process_after_it(tmp_path, monkeypatch):
    from fieldkit.core import sync
    src = inspect.getsource(sync.apply)
    seen = []
    monkeypatch.setattr(sync.fkproc, "run", lambda argv, **kw: seen.append(kw.get("env")) or SimpleNamespace(
        returncode=0, stdout="", stderr=""))
    sync._git(tmp_path, "status", env={"FIELDKIT_COMPILE_LATER": "1"})
    sync._git(tmp_path, "status")
    assert seen == [{"FIELDKIT_COMPILE_LATER": "1"}, None]
    moves = [x for x in src.splitlines() if '"--quiet", target' in x]
    assert len(moves) == 2 and all("env=later" in x for x in moves)
    assert 'FIELDKIT_COMPILE_LATER="1", FIELDKIT_GENERATE_LATER="1"' in src


def test_the_files_every_new_job_takes_outlive_the_ones_nobody_takes(tmp_path, monkeypatch):
    # 2026-12-24: every push makes a set; main's own was thrown away three minutes after it was made
    root, git, made = _repo(tmp_path, monkeypatch)
    g.build_here()
    shelf = g._shelf()
    os.utime(shelf, (1, 1))                                            # made long ago
    others = [shelf.parent / f"push{n}" for n in range(g.KEEP)]
    for n, x in enumerate(others):
        x.mkdir()
        os.utime(x, (100 + n, 100 + n))
    (shelf.parent / "push0.oslock").write_text("")
    g.build_here()                                                     # a new job takes them
    g._keep(others[-1])
    assert shelf.is_dir() and not others[0].exists() and not (shelf.parent / "push0.oslock").exists()
    g.build_here()
    assert len(made) == 1


def test_the_start_of_a_job_takes_kept_files_and_makes_none(tmp_path, monkeypatch):
    """2026-12-24: main had moved, nobody had kept its files yet, and the keeper stood 274 s in one job start."""
    root, git, made = _repo(tmp_path, monkeypatch)
    monkeypatch.setenv(g.LATER, "1")
    assert g.build_here() == [] and made == []
    monkeypatch.delenv(g.LATER)
    g.build_here()                                                     # the process of its own, right after
    (root / g.FILES[0]).unlink()
    monkeypatch.setenv(g.LATER, "1")
    assert g.build_here() == [g.FILES[0]] and len(made) == 1            # kept by now: copied at once


def test_a_reader_never_finds_a_generated_file_empty(tmp_path, monkeypatch):
    """Every writer of these files swaps a whole file in. 2026-12-24: `cmdtree write` emptied the command tree in place,
    another test read it in that instant and a sound pull request turned red."""
    from fieldkit import aliases
    from fieldkit.core import cmdtree, platform_gate
    seen = []
    real = g.os.replace
    monkeypatch.setattr(g.os, "replace", lambda a, b: (seen.append(Path(b).read_text(encoding="utf-8")), real(a, b)))
    files = [tmp_path / n for n in ("tree.json", "names.yaml", "index.json")]
    for f in files:
        f.write_text("whole", encoding="utf-8")
    monkeypatch.setattr(cmdtree, "TREE_FILE", files[0])
    monkeypatch.setattr(cmdtree, "generate", lambda: {"v": {}})
    monkeypatch.setattr(aliases, "GENERATED", files[1])
    monkeypatch.setattr(aliases, "generated_text", lambda: "names: {}\n")
    monkeypatch.setattr(platform_gate, "public_tools", lambda: [])
    cmdtree.write()
    assert aliases.main(["--generate"]) == 0
    platform_gate.write(files[2])
    assert seen == ["whole"] * 3, "a writer changed the file in place"
    assert all(f.read_text(encoding="utf-8") not in ("", "whole") for f in files)


def test_a_computer_without_git_still_gets_its_commands(monkeypatch, tmp_path):
    """v0.12.0 from the zip, on a computer where git was never installed: the first start ended in "generated files NOT
    built" and no command could be found (found 2026-12-24 by the proof of the double-click installer)."""
    def no_git(*a, **k):
        raise FileNotFoundError("git")
    from fieldkit import proc
    monkeypatch.setattr(proc, "run", no_git)
    monkeypatch.setattr(g, "_make_here", lambda missing_only=False: ["made"])
    assert g._git(tmp_path, "status") == (127, [])
    assert g.build_here() == ["made"]
