"""The compiled hook program follows its source (2026-12-20: a merged repair was installed and still not running)."""
import hashlib
import os
import subprocess
from pathlib import Path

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


def recipe(tree, code=0, content=b"program", said=""):
    calls = []

    def run(cmd, **kw):
        if "forget" in cmd:
            calls.append("forget")
            return subprocess.CompletedProcess(cmd, 0)
        assert calls.pop() == "forget", "a cached build leaves no program in the build's own worktree"
        assert "--no-fix" in cmd, "a failed build must not start a repair model inside the installed copy"
        apart = Path(kw["cwd"])
        assert apart != tree, "a build inside the installed copy keeps every update out while it waits for CI"
        assert (apart / "rust" / "gorilla-hook" / "src" / "main.rs").is_file()
        program = hp.binary_path(apart)
        program.parent.mkdir(parents=True)
        program.write_bytes(content)
        program.with_name("SHA256SUMS").write_text(hashlib.sha256(content).hexdigest() + "  gorilla-hook\n")
        return subprocess.CompletedProcess(cmd, code, said, "")
    return run


def follow(tree, started, **kw):
    kw = {"cargo": lambda: True, "alive": lambda pid, born=None: False, "tell": lambda *a: False, **kw}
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
    assert hp.binary_path(tree).read_bytes() == b"program two"
    assert len(git(tree, "worktree", "list").splitlines()) == 1, "the build's own worktree is gone"


def test_a_failed_build_leaves_the_working_program(tree):
    assert hp.build(tree, run=recipe(tree, code=1, content=b"broken")) == 1
    assert hp.binary_path(tree).read_bytes() == b"program one"


def test_a_failed_rebuild_keeps_the_proof_of_the_program_in_place(tree):
    assert hp.build(tree, run=recipe(tree)) == 0
    proof = hp.read(tree)
    assert hp.build(tree, run=recipe(tree, code=1)) == 1
    assert hp.read(tree) == proof and follow(tree, []) == ""


def test_a_running_program_is_renamed_out_of_the_way(tree, tmp_path, monkeypatch):
    new, program, real = tmp_path / "new", hp.binary_path(tree), os.replace
    new.write_bytes(b"program two")
    refused = []

    def replace(a, b):
        if Path(b) == program and program.exists() and not refused:
            refused.append(a)
            raise PermissionError("in use")
        real(a, b)
    monkeypatch.setattr(hp.os, "replace", replace)
    hp.install(new, program)
    assert refused and program.read_bytes() == b"program two"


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


def test_a_failing_source_files_one_item_not_a_typed_command(tree):
    started, filed = [], []
    for _ in range(hp.TRIES):
        follow(tree, started)
        hp.build(tree, run=recipe(tree, code=1))
    said = follow(tree, started, tell=lambda *a: filed.append(a) or True)
    assert len(filed) == 1 and "filed once" in said and hp.COMMAND not in said and len(started) == hp.TRIES


def test_a_failed_build_is_filed_for_the_agents_never_for_the_owner(monkeypatch):
    from fieldkit.autopilot import inbox
    seen = []
    monkeypatch.setattr(inbox, "add", lambda *a, **k: seen.append(k["kind"]) or {"n": 1})
    assert hp.file_failure("t", "w", "c") is True and seen == ["failed"]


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
    monkeypatch.setattr(hp, "follow", lambda t, recipe=hp.RECIPE: "; hook program OUTDATED" if recipe == hp.RECIPE else "")
    row = inst.sync(tree, run=lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "fieldkit 0.0.0\n", ""))
    assert row["ok"] and "hook program OUTDATED" in row["why"]


def test_a_failed_build_says_why_in_its_own_words(tree, capsys):
    # 2026-12-20: three rebuilds failed and the log said only "the recipe failed"
    said = "stage build ok\nstage test: FAIL waiting for CI of 6cec3e38c3: red\n"
    assert hp.build(tree, run=recipe(tree, code=3, content=b"broken", said=said)) == 1
    out = capsys.readouterr().out
    assert "FAIL waiting for CI of 6cec3e38c3: red" in out and "the recipe failed" in out


def test_the_audit_program_follows_its_source_and_installs_the_copy_a_person_runs(tmp_path, monkeypatch):
    # owner, 2026-12-20: the merged relapse tool was not in the gorilla-audit a person runs from the terminal
    t = tmp_path / "inst"
    (t / "rust" / "gorilla-audit" / "src").mkdir(parents=True)
    git(tmp_path, "init", "-q", "-b", "main", str(t))
    (t / ".gitignore").write_text("target/\n")
    (t / "rust" / "gorilla-audit" / "src" / "main.rs").write_text("one")
    git(t, "add", "."); git(t, "commit", "-qm", "one")
    on_path = tmp_path / "bin" / "gorilla-audit"
    on_path.parent.mkdir()
    on_path.write_bytes(b"older")
    monkeypatch.setattr(hp, "installed_copy", lambda recipe: on_path)
    started = []
    said = hp.follow(t, start=lambda tree, recipe=hp.RECIPE: started.append(recipe) or 4242, cargo=lambda: True,
                     alive=lambda pid, born=None: False, recipe="gorilla-audit")
    assert "audit program" in said and started == ["gorilla-audit"], "a program never built in the tree still follows"
    calls = []

    def run(cmd, **kw):
        calls.append(cmd[-3:] if "emerge" in cmd else cmd[1:])
        if "emerge" in cmd and "run" in cmd:
            program = hp.binary_path(Path(kw["cwd"]), "gorilla-audit")
            program.parent.mkdir(parents=True)
            program.write_bytes(b"audit two")
            program.with_name("SHA256SUMS").write_text(hashlib.sha256(b"audit two").hexdigest() + "  gorilla-audit\n")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    assert hp.build(t, run=run, recipe="gorilla-audit") == 0
    assert ["install"] in calls, "the copy on PATH is what a person runs: the program's own install step ran"
    assert hp.binary_path(t, "gorilla-audit").read_bytes() == b"audit two"
    assert hp.read(t, "gorilla-audit")["state"] == "ok"


def test_a_wheel_repair_builds_from_the_tree_level_with_origin_main_not_an_old_checkout(tmp_path, monkeypatch):
    # 2026-12-20: the repair rebuilt the wheel from a main checkout 67 commits behind; `fk relapse` ran old code
    from fieldkit.core import editable
    main, level = tmp_path / "main", tmp_path / "level"
    for d in (main, level):
        (d / ".git").mkdir(parents=True)
    heads = {(str(main), "HEAD"): "old", (str(main), "refs/remotes/origin/main"): "new", (str(level), "HEAD"): "new"}

    def git(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 0, heads.get((cmd[2], cmd[-1]), "") + "\n", "")
    built = []
    monkeypatch.setattr(inst, "_sibling_installed", lambda env: level)
    monkeypatch.setattr(editable, "wheel", lambda src=None, run=None, **k: built.append(src) or 0)
    assert editable.repair({"install": "CMD", "mode": "wheel"}, main=main, run=git) == 0
    assert built == [level]
