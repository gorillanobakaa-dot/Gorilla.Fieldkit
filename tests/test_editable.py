"""doctor notices when the installed `fk` runs other code than the main checkout (core/editable.py)."""
import subprocess

from fieldkit import cli
from fieldkit.core import editable


def _repo(path, text):
    path.mkdir()
    (path / "f.txt").write_text(text, encoding="utf-8")
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t", "commit", "-qm", text]):
        subprocess.run(["git", "-C", str(path), *args], check=True)
    return path


def test_another_folder_with_other_code_is_stale_and_names_the_repair(tmp_path):
    main, old = _repo(tmp_path / "main", "new"), _repo(tmp_path / "old", "old")
    row = editable.stale(root=main, found=old)
    assert row["ok"] is False and row["install"].endswith(f'-m pip install --no-deps -e "{main}"')
    r = cli._with_command_check({"rows": [], "ok": True, "next": "n"}, check=lambda: row)
    assert r["ok"] is False and r["next"] == row["install"]


def test_the_main_checkout_itself_and_a_level_copy_are_fine(tmp_path):
    main = _repo(tmp_path / "main", "new")
    copy = tmp_path / "copy"
    subprocess.run(["git", "clone", "-q", str(main), str(copy)], check=True)
    assert editable.stale(root=main, found=main) is None
    assert editable.stale(root=main, found=copy) is None
    assert editable.stale(root=tmp_path, found=copy) is None                    # no git: nothing to compare with


def test_a_linked_worktree_is_judged_by_its_main_checkout(tmp_path):
    main = _repo(tmp_path / "main", "new")
    tree = tmp_path / "tree"
    subprocess.run(["git", "-C", str(main), "worktree", "add", "-q", "--detach", str(tree)], check=True)
    assert editable.main_checkout(tree).samefile(main)


def test_repair_reinstalls_the_main_checkout_or_gives_the_command(tmp_path, capsys):
    seen = []

    def done(code):
        return lambda argv, **kw: seen.append(argv) or subprocess.CompletedProcess(argv, code, "", "")

    assert editable.repair({"install": "CMD"}, main=tmp_path, run=done(0)) == 0
    assert seen[0][1:] == ["-m", "pip", "install", "--no-deps", "-q", "-e", str(tmp_path)]
    assert editable.repair({"install": "CMD"}, main=tmp_path, run=done(1)) == 1
    assert "CMD" in capsys.readouterr().out
