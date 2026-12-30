"""G12.11: `fk preflight-audit` fails when a CI step has no gate, a gate sleeps on a file its CI step reads, or a
signature names no gate; a function gate judges the branch's tree, not the installed one."""
from pathlib import Path
from types import SimpleNamespace

from fieldkit.method import preflightaudit as pa, shippreflight as sp

ROOT = Path(__file__).resolve().parents[1]
WF = "jobs:\n  a:\n    steps:\n      - run: python -m fieldkit parity os --check\n      - run: python -m fieldkit brand new check\n"
SPEC = """gates:
- id: parity
  what: w
  cmd: [python, -m, fieldkit, parity, os, --check]
  when: ["fieldkit/**/tools.yaml"]
  reads: ["fieldkit/**/tools.yaml", "docs/PLATFORMS.md"]
  fix: f
ci_workflows: [.github/workflows/tests.yml]
ci_steps:
- {run: fieldkit parity os --check, gate: parity}
- {run: fieldkit brand new check, gate: parity}
"""
SIGS = "signatures:\n- id: s1\n  gate: parity\n- id: s2\n  gate: nothing\n- id: s3\n"


def repo(tmp_path, spec=SPEC, wf=WF, sigs=SIGS):
    (tmp_path / ".github/workflows").mkdir(parents=True)
    (tmp_path / ".github/workflows/tests.yml").write_text(wf, encoding="utf-8")
    (tmp_path / "fieldkit/method").mkdir(parents=True)
    (tmp_path / "fieldkit/method/preflight.yaml").write_text(spec, encoding="utf-8")
    (tmp_path / "fieldkit/build/signatures").mkdir(parents=True)
    (tmp_path / "fieldkit/build/signatures/ci-gates.yaml").write_text(sigs, encoding="utf-8")
    return tmp_path


def test_the_real_repository_has_no_gap():
    assert pa.audit(ROOT) == []


def test_a_gate_that_wakes_on_fewer_files_than_its_step_reads_is_a_gap(tmp_path):
    found = " | ".join(pa.audit(repo(tmp_path)))
    assert "gate parity does not wake on docs/PLATFORMS.md" in found      # PR 2019
    assert "does not wake on fieldkit/**/tools.yaml" not in found


def test_a_gate_with_a_when_and_no_reads_is_a_gap(tmp_path):
    spec = SPEC.replace('  reads: ["fieldkit/**/tools.yaml", "docs/PLATFORMS.md"]\n', "")
    assert "declares no `reads:`" in " | ".join(pa.audit(repo(tmp_path, spec)))


def test_a_gate_without_when_always_wakes_and_passes(tmp_path):
    spec = SPEC.replace('  when: ["fieldkit/**/tools.yaml"]\n', "").replace('  reads: ["fieldkit/**/tools.yaml", "docs/PLATFORMS.md"]\n', "")
    assert [f for f in pa.audit(repo(tmp_path, spec)) if "does not wake" in f or "reads" in f] == []


def test_a_ci_step_with_no_row_is_a_gap(tmp_path):
    spec = SPEC.replace("- {run: fieldkit brand new check, gate: parity}\n", "")
    found = " | ".join(pa.audit(repo(tmp_path, spec)))
    assert "CI step `python -m fieldkit brand new check`" in found and "has no gate" in found     # PR 2017 kind


def test_a_row_naming_a_missing_gate_or_a_vanished_step_is_a_gap(tmp_path):
    spec = SPEC.replace("gate: parity}\n- {run: fieldkit brand", "gate: ghost}\n- {run: fieldkit brand") + "- {run: fieldkit gone, exempt: why}\n"
    found = " | ".join(pa.audit(repo(tmp_path, spec)))
    assert "gate 'ghost'" in found and "matches no CI command any more" in found


def test_an_exempt_row_needs_a_reason(tmp_path):
    spec = SPEC.replace("- {run: fieldkit brand new check, gate: parity}\n", "- {run: fieldkit brand new check, exempt: ''}\n")
    assert "exactly one of gate / exempt" in " | ".join(pa.audit(repo(tmp_path, spec)))


def test_a_signature_must_name_a_real_gate_or_file(tmp_path):
    found = " | ".join(pa.audit(repo(tmp_path)))
    assert "signature s2 names gate 'nothing'" in found and "signature s3 names no gate" in found
    assert "signature s1" not in found


def test_a_function_gate_judges_the_branch_tree_not_the_installed_one(tmp_path):
    """The `registry` gate passed PR 2017 because `fk` imported another checkout: a foreign tree runs in a child."""
    calls = []

    def fake(argv, **kw):
        calls.append((argv, kw.get("cwd")))
        return SimpleNamespace(returncode=1, stdout="man pages missing", stderr="")
    ok, said, _ = sp._run_fn({"id": "x", "fn": "fieldkit.method.shippreflight:registry_gate"}, tmp_path, fake)
    assert calls and calls[0][1] == str(tmp_path) and not ok and "man pages missing" in said
    assert sp._own_tree(ROOT) and not sp._own_tree(tmp_path)


def test_the_cli_flag_fails_with_3_on_a_gap(tmp_path, capsys):
    assert pa.main(["--repo", str(repo(tmp_path))]) == 3
    assert "PREFLIGHT AUDIT FAIL" in capsys.readouterr().out


def test_the_e2e_workflows_are_audited():
    from fieldkit.core import settings
    data = settings.read_file(ROOT / "fieldkit/method/preflight.yaml")
    assert {".github/workflows/e2e.yml", ".github/workflows/e2e-l15.yml"} <= set(data["ci_workflows"])


def test_the_push_gate_does_not_judge_this_computers_compiled_files():
    """2026-12-22: a push was refused because 9 compiled files in the worktree were older than their source. No
    compiled file is committed, so the smoke said nothing about the change; CI runs it after its own build."""
    from fieldkit.core import settings
    from fieldkit.method import e2esmoke
    assert "compileonce check" not in e2esmoke.commands(ROOT)
    data = settings.read_file(ROOT / "fieldkit" / "method" / "preflight.yaml")
    row = [r for r in data["ci_steps"] if r["run"] == "fieldkit compileonce check"]
    assert len(row) == 1 and row[0].get("exempt") and "gate" not in row[0]


def test_e2e_smoke_gate_names_the_command_that_fails(tmp_path, monkeypatch):
    from fieldkit import many
    from fieldkit.method import e2esmoke
    read = []
    monkeypatch.setattr(many, "read_out", lambda rep: read.append(len(rep["failed"])))
    r = repo(tmp_path, spec=SPEC + "e2e_smoke:\n- no-such-verb-xyz\n")
    found = e2esmoke.gate(r)
    assert found and "no-such-verb-xyz" in found
    assert not read, "the output of a failure stays, to be read"
    assert e2esmoke.gate(repo(tmp_path / "ok", spec=SPEC)) is None
    assert e2esmoke.gate(repo(tmp_path / "fine", spec=SPEC + "e2e_smoke:\n- --version\n")) is None and read == [0]


def test_the_smoke_runs_as_wide_as_the_checks_around_it(tmp_path, monkeypatch):
    """2026-12-30: eight programs side by side held 225 MB; on two slow cores the checks run one at a time."""
    from fieldkit import many
    from fieldkit.method import e2esmoke, shippreflight
    asked = []
    monkeypatch.setattr(shippreflight, "worker_limit", lambda: 1)
    monkeypatch.setattr(many, "run", lambda calls, **kw: asked.append(kw.get("workers")) or {"failed": []})
    monkeypatch.setattr(many, "read_out", lambda rep: None)
    assert e2esmoke.gate(repo(tmp_path, spec=SPEC + "e2e_smoke:\n- --version\n")) is None and asked == [1]


def test_a_gate_module_only_the_branch_has_runs_from_the_branch_code(tmp_path):
    """F29: a branch that adds a gate module the installed program lacks still has that gate run, from its own code."""
    pkg = tmp_path / "fieldkit" / "method"
    pkg.mkdir(parents=True)
    (tmp_path / "fieldkit" / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "branchonlygate.py").write_text("def gate(root):\n    return 'branch gate ran'\n", encoding="utf-8")
    assert not sp._own_tree(tmp_path)
    ok, said, _ = sp._run_fn({"id": "x", "fn": "fieldkit.method.branchonlygate:gate"}, tmp_path)
    assert not ok and "branch gate ran" in said      # not "No module named fieldkit.method.branchonlygate"
