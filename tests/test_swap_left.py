"""G19.489: a swap a stopped proof run left in a changed file is named before the push."""
import subprocess

from fieldkit.method import swapleft


def test_a_swap_left_in_a_changed_file_is_named(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)
    git("init", "-q")
    (tmp_path / "tests").mkdir()
    (tmp_path / "rule.py").write_text("ok = True\n", encoding="utf-8")
    (tmp_path / "tests" / "x_mutations.yaml").write_text(
        "- file: rule.py\n  swap: ['ok = True', 'ok = False']\n", encoding="utf-8")
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
    assert swapleft.swap_left(tmp_path) == [] and swapleft.swap_left_gate(tmp_path) is None
    (tmp_path / "rule.py").write_text("ok = False\n", encoding="utf-8")      # the state a stopped run leaves
    assert swapleft.swap_left(tmp_path) == [("tests/x_mutations.yaml", 1, "rule.py")]
    assert "rule.py" in swapleft.swap_left_gate(tmp_path)
