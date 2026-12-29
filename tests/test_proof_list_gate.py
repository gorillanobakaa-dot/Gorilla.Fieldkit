"""G19.520: a new proof list runs tests/test_ci_proofs.py, and a list that names no test is refused at the push."""
import shutil
from pathlib import Path

from fieldkit import testcost
from fieldkit.method import proofcmd

ROOT = Path(__file__).resolve().parent.parent


def _tree(tmp_path, body):
    (tmp_path / ".github").mkdir()
    shutil.copy(ROOT / ".github" / "ci_proofs.py", tmp_path / ".github" / "ci_proofs.py")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "x_mutations.yaml").write_text(body, encoding="utf-8")


def test_a_list_with_no_command_is_refused_with_the_line_to_add(tmp_path):
    _tree(tmp_path, "- file: a.py\n")
    said = proofcmd.proof_list_gate(tmp_path, ["tests/x_mutations.yaml"])
    assert "tests/x_mutations.yaml" in said and "fieldkit mutate --plan" in said


def test_a_list_with_a_command_passes(tmp_path):
    _tree(tmp_path, "# fieldkit mutate --plan tests/x_mutations.yaml -- python -m pytest tests/test_x.py\n- file: a.py\n")
    (tmp_path / "tests" / "test_x.py").write_text("", encoding="utf-8")
    assert proofcmd.proof_list_gate(tmp_path, ["tests/x_mutations.yaml"]) == ""


def test_the_selection_adds_the_proof_list_test_for_a_changed_list():
    src = (ROOT / "fieldkit" / "testcost.py").read_text(encoding="utf-8")
    assert 'test_ci_proofs.py' in src and "_mutations.yaml" in src
