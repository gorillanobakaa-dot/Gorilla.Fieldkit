"""Push gate proof-list-test: a proof list for which .github/ci_proofs.py finds no test is refused (G19.520)."""
import importlib.util
from pathlib import Path


def _ci_proofs(root):
    spec = importlib.util.spec_from_file_location("_ci_proofs_gate", Path(root) / ".github" / "ci_proofs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def proof_list_gate(root, files=None):
    """-> "" or one line per changed proof list that names no test that exists, with the line to add."""
    root = Path(root)
    if files is None:
        from . import shippreflight
        files = shippreflight.changed_files(root)
    lists = [f for f in files if "mutations" in Path(f).name and str(f).endswith(".yaml") and (root / f).is_file()]
    if not lists or not (root / ".github" / "ci_proofs.py").is_file():
        return ""
    cp = _ci_proofs(root)
    out = []
    for rel in lists:
        plan = root / rel
        tests = cp.with_own_tests(cp.tests_of(plan, root), plan.read_text(encoding="utf-8"), root)
        if not tests:
            out.append(f"{rel}: no test is named; add as the first comment line: "
                       f"# fieldkit mutate --plan {rel} -- python -m pytest tests/test_NAME.py")
    return "; ".join(out)
