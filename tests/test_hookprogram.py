"""The compiled hook program follows its source (2026-12-20: a merged repair was installed and still not running)."""
import hashlib
import subprocess

import pytest

from fieldkit.core import installed as inst
from fieldkit.hookd import hookprogram as hp


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                          capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def tree(tmp_path):
    t = tmp_path / "inst"
    src = t / "rust" / "gorilla-hook" / "src"
    src.mkdir(parents=True)
    git(tmp_path, "init", "-q", "-b", "main", str(t))
    (t / ".gitignore").write_text("target/\n")
    (src / "main.rs").write_text("one")
    git(t, "add", "."); git(t, "commit", "-qm", "one")
    program = hp.binary_path(t)
    program.parent.mkdir(parents=True)
    program.write_bytes(b"program one")
    return t


def edit(tree, text="two"):
    (tree / "rust" / "gorilla-hook" / "src" / "main.rs").write_text(text)
    git(tree, "commit", "-qam", text)


def recipe(tree, code=0, content=b"program"):
    def run(cmd, **kw):
        assert "--no-fix" in cmd, "a failed build must not start a repair model inside the installed copy"
        program = hp.binary_path(tree)
        program.write_bytes(content)
        program.with_name("SHA256SUMS").write_text(hashlib.sha256(content).hexdigest() + "  gorilla-hook\n")
        return subprocess.CompletedProcess(cmd, code)
    return run


def follow(tree, started, **kw):
    kw = {"cargo": lambda: True, "alive": lambda pid, born=None: False, **kw}
    return hp.follow(tree, start=lambda t: started.append(t) or 4242, **kw)


def test_a_changed_source_rebuilds_once_and_an_unrelated_commit_does_not(tree):
    started = []
    assert hp.build(tree, run=recipe(tree)) == 0
    (tree / "other.txt").write_text("x")
    git(tree, "add", "."); git(tree, "commit", "-qm", "other")
    assert follow(tree, started) == "" and not started
    edit(tree)
    assert "rebuild started" in follow(tree, started) and started == [tree]
    assert "still running" in follow(tree, started, alive=lambda pid, born=None: pid == 4242) and len(started) == 1
    assert hp.build(tree, run=recipe(tree, content=b"program two")) == 0
    assert follow(tree, started) == "" and len(started) == 1


def test_an_old_program_put_back_is_noticed(tree):
    started = []
    hp.build(tree, run=recipe(tree))
    hp.binary_path(tree).write_bytes(b"older")
    assert "rebuild started" in follow(tree, started) and started


def test_a_build_that_keeps_failing_stops_and_says_so(tree):
    started = []
    for _ in range(hp.TRIES):
        assert "rebuild started" in follow(tree, started)
        assert hp.build(tree, run=recipe(tree, code=1)) == 1
    said = follow(tree, started)
    assert "OUTDATED" in said and hp.COMMAND in said and len(started) == hp.TRIES
    edit(tree)                                             # a new source gets its own tries
    assert "rebuild started" in follow(tree, started)


def test_no_compiler_is_said_and_no_program_is_silent(tree):
    started = []
    assert "no Rust compiler" in follow(tree, started, cargo=lambda: False) and not started
    hp.binary_path(tree).unlink()
    assert follow(tree, started) == "" and not started


def test_installed_sync_reports_an_outdated_program(tree, tmp_path, monkeypatch):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(tree), str(origin)], check=True)
    git(tree, "remote", "add", "origin", str(origin))
    git(tree, "fetch", "-q", "origin")
    git(tree, "checkout", "-q", "--detach", "origin/main")
    monkeypatch.setattr(inst, "runtime_check", lambda tree, run=None: [])
    monkeypatch.setattr(hp, "follow", lambda t: "; hook program OUTDATED")
    row = inst.sync(tree, run=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "fieldkit 0.0.0\n", ""))
    assert row["ok"] and "hook program OUTDATED" in row["why"]
