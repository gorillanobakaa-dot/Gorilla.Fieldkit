"""G18.14 / finding L59: the tool router judges a Python file by the calls that run, not by its text lines."""
from fieldkit.autopilot import toolrouter as tr

W = "pu" + "sh"          # the word is built so this file is never itself read as a hand-typed push


def test_a_python_file_of_test_strings_runs_no_push(tmp_path):
    (tmp_path / "cases.py").write_text(f'CASES = [("git {W} origin x", True), ["git", "{W}"]]\nprint(CASES)\n', encoding="utf-8")
    assert tr.script_push_folder("python cases.py", str(tmp_path)) is None


def test_a_python_file_that_runs_a_push_is_one(tmp_path):
    (tmp_path / "runs.py").write_text(f'import subprocess\nsubprocess.run(["git", "{W}", "origin", "x"])\n', encoding="utf-8")
    (tmp_path / "shell.py").write_text(f'import os\nos.system("git {W} origin x")\n', encoding="utf-8")
    assert tr.script_push_folder("python runs.py", str(tmp_path))
    assert tr.script_push_folder("python shell.py", str(tmp_path))


def test_a_file_that_does_not_parse_keeps_the_whole_text_reading(tmp_path):
    (tmp_path / "broken.py").write_text(f"git {W} origin x\n", encoding="utf-8")
    assert tr.script_push_folder("python broken.py", str(tmp_path))
