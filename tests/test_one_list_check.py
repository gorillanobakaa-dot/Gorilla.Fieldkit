"""P77: the stdlib gate for projects without Fieldkit gives the same answer as `fieldkit plan master check`."""
import subprocess

from fieldkit import masterplan, one_list_check


def _repo(tmp_path, files):
    subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True)
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return tmp_path


def test_same_answer_as_the_fieldkit_gate(tmp_path):
    rows = "| Row | What | State |\n|---|---|---|\n" + "".join(f"| Z{n} | a | OPEN |\n" for n in range(3))
    d = _repo(tmp_path, {"README.md": "hello\n", "notes/a.md": rows, "docs/ideas.md": "\n".join(["- [ ] x"] * 6),
                         "todo.txt": "x\n", "docs/fine.md": "- [ ] one\n- [ ] two\n"})
    mine = sorted(one_list_check.second_lists(d))
    theirs = sorted(rel for rel, _ in masterplan.second_lists(d))
    assert mine == theirs == ["docs/ideas.md", "notes/a.md", "todo.txt"]


def test_allow_file_and_merged_mark(tmp_path):
    d = _repo(tmp_path, {"TODO.md": "x\n", "BACKLOG.md": "x\n<!-- master-plan: merged -->\n",
                         "tools/one_list_allow.txt": "TODO.md\n"})
    assert one_list_check.second_lists(d) == []


def test_main_exit_codes(tmp_path, capsys):
    d = _repo(tmp_path, {"plan.md": "x\n"})
    assert one_list_check.main([str(d)]) == 3 and "plan.md" in capsys.readouterr().out
    (d / "plan.md").write_text("x\n<!-- master-plan: merged -->\n", encoding="utf-8")
    assert one_list_check.main([str(d)]) == 0
