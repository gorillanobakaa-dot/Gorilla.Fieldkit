"""A worktree safe on origin is deleted and its space freed; anything else is left for the Recycle Bin (plan W3)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit.autopilot import hardlines
from fieldkit.desk import saferemove
from fieldkit.win11 import dump


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t", *a],
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture(autouse=True)
def own_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(saferemove, "lock_path", lambda: tmp_path / "recycle.lock")


@pytest.fixture
def repo(tmp_path):
    """-> (main checkout, a clean worktree on branch `job` that is pushed to a local bare origin)."""
    bare, main, wt = tmp_path / "origin.git", tmp_path / "main", tmp_path / "wt"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(bare), str(main)], check=True, capture_output=True)
    git(main, "checkout", "-b", "main")
    (main / ".gitignore").write_text("build/\n", encoding="utf-8")
    git(main, "add", "-A")
    git(main, "commit", "-m", "base")
    git(main, "push", "origin", "main")
    git(main, "worktree", "add", "-b", "job", str(wt))
    (wt / "work.txt").write_text("done", encoding="utf-8")
    git(wt, "add", "-A")
    git(wt, "commit", "-m", "work")
    git(wt, "push", "origin", "job")
    (wt / "build").mkdir()
    (wt / "build" / "out.bin").write_bytes(b"x" * 100_000)
    return main, wt


def remove(path, *flags):
    said = []
    rest, code = saferemove.recycle(["recycle", "--whole-folder", *flags, str(path)], out=said.append)
    return rest, code, "\n".join(said)


def test_a_clean_pushed_worktree_is_deleted_its_space_freed_and_the_user_told(repo):
    main, wt = repo
    rest, code, said = remove(wt)
    assert (rest, code) == (None, 0) and not wt.exists()
    assert "KB freed" in said and "origin/job" in said and "worktree add" in said
    assert str(wt.name) not in git(main, "worktree", "list")


def _dirty(main, wt):
    (wt / "work.txt").write_text("changed", encoding="utf-8")


def _untracked(main, wt):
    git(main, "config", "status.showUntrackedFiles", "no")           # a setting must not hide the only copy
    (wt / "new.txt").write_text("only copy", encoding="utf-8")


def _unpushed(main, wt):
    (wt / "work.txt").write_text("more", encoding="utf-8")
    git(wt, "commit", "-am", "not pushed")


def _gone_from_origin(main, wt):
    git(main.parent / "origin.git", "branch", "-D", "job")             # the local tracking ref is now stale


def _stash(main, wt):
    (wt / "work.txt").write_text("set aside", encoding="utf-8")
    git(wt, "stash")


def _hidden(main, wt):
    git(wt, "update-index", "--assume-unchanged", "work.txt")
    (wt / "work.txt").write_text("hidden change", encoding="utf-8")


def _locked(main, wt):
    git(main, "worktree", "lock", str(wt))


def _nested(main, wt):
    subprocess.run(["git", "init", str(wt / "build" / "other")], check=True, capture_output=True)


def _no_origin(main, wt):
    git(main, "remote", "set-url", "origin", str(main.parent / "nowhere.git"))


@pytest.mark.parametrize("spoil,why", [
    (_dirty, "uncommitted"), (_untracked, "uncommitted"), (_unpushed, "not on origin"),
    (_gone_from_origin, "not on origin"), (_stash, "stash"), (_hidden, "hidden"), (_locked, "locked"),
    (_nested, "another git repository"), (_no_origin, "could not be asked")])
def test_a_worktree_that_may_hold_the_only_copy_goes_to_the_bin_instead(repo, spoil, why):
    main, wt = repo
    spoil(main, wt)
    rest, code, said = remove(wt)
    assert wt.exists() and rest == ["recycle", "--whole-folder", str(wt)]     # handed on to the Recycle Bin
    assert why in said and "Recycle Bin" in said


def test_the_main_checkout_and_other_folders_are_never_deleted_directly(repo, tmp_path):
    main, wt = repo
    rest, _, said = remove(main)
    assert main.exists() and rest[-1] == str(main) and "main checkout" in said
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "f").write_text("x", encoding="utf-8")
    rest, _, said = remove(plain)
    assert (plain / "f").exists() and rest[-1] == str(plain) and said == ""
    rest, _, _ = remove(wt / "build")                                        # a folder inside a safe worktree
    assert (wt / "build").exists() and rest[-1] == str(wt / "build")


def test_without_whole_folder_or_with_plan_nothing_is_deleted(repo):
    _, wt = repo
    for argv in (["recycle", str(wt)], ["recycle", "--whole-folder", "--plan", str(wt)]):
        assert saferemove.recycle(argv) == (argv, 0) and wt.exists()


def test_json_answers_with_one_document_and_tells_on_stderr(repo, capsys):
    _, wt = repo
    rest, code, said = remove(wt, "--json")
    assert rest is None and code == 0 and '"deleted_worktrees"' in said and "freed" in capsys.readouterr().err


def test_a_link_inside_is_removed_without_touching_what_it_points_to(repo, tmp_path):
    _, wt = repo
    outside = tmp_path / "precious"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep", encoding="utf-8")
    link = wt / "build" / "link"
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(outside)], check=True, capture_output=True)
    else:
        os.symlink(outside, link, target_is_directory=True)
    assert remove(wt)[:2] == (None, 0) and not wt.exists()
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_one_removal_at_a_time_and_an_explorer_restart_is_said():
    said = []
    with saferemove.one_at_a_time("X", say=said.append):
        with pytest.raises(TimeoutError):
            with saferemove.one_at_a_time("Y", say=said.append, wait=0):
                pass
    pids = iter([11, 22])
    with saferemove.one_at_a_time("X", say=said.append, shell=lambda: next(pids)):
        pass
    assert said[-1] == "Windows Explorer restarted while Fieldkit was removing X; nothing was lost."


def test_a_bin_with_no_room_gets_the_exact_next_command():
    tip = saferemove.no_room_advice("9 bytes is more than the Recycle Bin of D:\\ holds (1 MB)")
    assert "Clear-RecycleBin -DriveLetter D" in tip and "Nothing was deleted" in tip
    assert saferemove.no_room_advice("a folder in use") is None


def test_the_delete_guard_still_refuses_hand_deletes_of_any_worktree_and_folder():
    def verdict(cmd):
        return hardlines.decide("Bash", {"command": cmd})[0]
    assert verdict("fieldkit size recycle D:/work/wt --whole-folder") == "allow"
    for cmd in ("rm -rf D:/work/wt", "Remove-Item -Recurse -Force D:/work/wt", "rm -rf D:/work/plain"):
        assert verdict(cmd) == "deny", cmd


def test_explorer_dump_never_starts_before_the_owner_accepted_the_license(tmp_path):
    (tmp_path / "procdump64.exe").write_bytes(b"")
    ran, said = [], []
    kw = {"out": said.append, "platform": "win32", "tools": tmp_path, "folder": tmp_path / "dumps",
          "runner": lambda argv: ran.append(argv) or subprocess.CompletedProcess(argv, 0)}
    assert dump.run(accepted=lambda: False, **kw) == 3 and ran == []
    assert dump.run(accepted=lambda: True, **kw) == 0
    assert ran[0][1:5] == ["-e", "-ma", "-w", "explorer.exe"]


def test_a_preview_of_undo_runs_nothing(monkeypatch, capsys):
    from fieldkit.win11 import cli, run
    monkeypatch.setattr(run, "run", lambda *a, **k: pytest.fail("the undo ran under --preview"))
    assert cli.main(["run", "explorer-separate", "undo", "--preview"]) == 2
    assert "Nothing was run" in capsys.readouterr().out


@pytest.mark.skipif(sys.platform != "win32", reason="the registry setting exists only on Windows")
def test_the_explorer_setting_applies_and_undoes_on_a_scratch_key(tmp_path):
    here = Path(saferemove.__file__).resolve().parents[1] / "win11" / "explorer-separate"
    key, backup = rf"HKCU:\Software\FieldkitTest-{os.getpid()}", tmp_path / "b.json"

    def ps(script, *args):
        return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                               str(here / script), "-KeyPath", key, *args], capture_output=True, text=True)
    try:
        assert ps("Set-ExplorerSeparate.ps1", "-Backup", str(backup), "-WhatIf").returncode == 0
        assert not backup.exists() and "OFF" in ps("Test-ExplorerSeparate.ps1").stdout
        assert ps("Set-ExplorerSeparate.ps1", "-Backup", str(backup)).returncode == 0
        assert "ON" in ps("Test-ExplorerSeparate.ps1").stdout
        assert ps("Set-ExplorerSeparate.ps1", "-Backup", str(backup)).returncode == 4
        assert ps("Restore-ExplorerSeparate.ps1", "-Backup", str(backup)).returncode == 0
        assert "OFF" in ps("Test-ExplorerSeparate.ps1").stdout and not backup.exists()
    finally:
        import winreg
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key.split("\\", 1)[1])
        except OSError:
            pass

def test_a_worktree_holding_a_report_the_main_checkout_lacks_is_not_recycled(repo):
    main, wt = repo
    (main / ".git" / "info" / "exclude").write_text("state/\n", encoding="utf-8")
    (wt / "state" / "reports").mkdir(parents=True)
    (wt / "state" / "reports" / "audit.md").write_text("findings", encoding="utf-8")
    rest, code, said = remove(wt)
    assert (rest, code) == (None, 3) and wt.exists()
    (main / "state" / "reports").mkdir(parents=True)
    (main / "state" / "reports" / "audit.md").write_text("findings", encoding="utf-8")
    rest, code, said = remove(wt)
    assert (rest, code) == (None, 0) and not wt.exists()


def test_a_commit_on_no_branch_gets_a_named_branch_before_its_folder_goes(repo):
    """G19.155: the 2026-12-25 loss: a failed job's commit sat on no branch and not on GitHub."""
    main, wt = repo
    git(wt, "checkout", "--detach")
    (wt / "lost.txt").write_text("only here", encoding="utf-8")
    git(wt, "add", "-A")
    git(wt, "commit", "-m", "orphan")
    sha = git(wt, "rev-parse", "HEAD")
    facts = {"path": str(wt), "main": str(main), "bytes": 1, "where": "origin", "ref": "x", "links": []}
    git(main, "branch", "-D", "job")
    git(main, "push", "origin", "--delete", "job")
    ok, line = saferemove.delete(facts, force=True)
    assert ok and "kept/" in line
    assert not wt.exists()
    assert git(main, "rev-parse", "kept/wt") == sha


def test_a_second_orphan_never_moves_the_earlier_kept_branch(repo):
    main, wt = repo
    git(wt, "checkout", "--detach")
    (wt / "a.txt").write_text("a", encoding="utf-8")
    git(wt, "add", "-A")
    git(wt, "commit", "-m", "first")
    first = git(wt, "rev-parse", "HEAD")
    git(main, "branch", "kept/wt", first)
    (wt / "b.txt").write_text("b", encoding="utf-8")
    git(wt, "add", "-A")
    git(wt, "commit", "-m", "second")
    second = git(wt, "rev-parse", "HEAD")
    git(main, "branch", "-D", "job")
    name, err = saferemove.save_orphan({"path": str(wt), "main": str(main)})
    assert not err and name == "kept/wt-" + second[:8]
    assert git(main, "rev-parse", "kept/wt") == first and git(main, "rev-parse", name) == second
