"""I-57 step 3: the gates mined from GitHub's failed runs fail on the old failure and pass on a clean tree (G11.30)."""
import re
from pathlib import Path

import yaml

from fieldkit.core import crossos
from fieldkit.emerge import recipe as R
from fieldkit.method import registrygates as rg

ROOT = Path(__file__).resolve().parents[1]


def _sigs():
    data = yaml.safe_load((ROOT / "fieldkit/build/signatures/ci-gates.yaml").read_text(encoding="utf-8"))
    return {s["id"]: s for s in data["signatures"]}


def test_crossos_gate_fails_on_a_command_with_no_row(monkeypatch, capsys):
    monkeypatch.setattr(crossos, "table", lambda: [{"command": "fan test", "route": "MISSING"},
                                                   {"command": "hog list", "route": "dispatch"}])
    assert rg.main(["crossos"]) == 3
    out = capsys.readouterr().out
    assert "fan test" in out and "hog list" not in out and "crossos.yaml" in out


def test_crossos_gate_passes_when_every_command_has_a_row(monkeypatch):
    monkeypatch.setattr(crossos, "table", lambda: [{"command": "hog list", "route": "dispatch"}])
    assert rg.main(["crossos"]) == 0


def _inventory(tmp_path, monkeypatch, projects, recipes):
    (tmp_path / "inventory.yaml").write_text(yaml.safe_dump({"projects": projects}), encoding="utf-8")
    monkeypatch.setattr(R, "HERE", tmp_path)
    monkeypatch.setattr(R, "available", lambda: list(recipes))


def test_emerge_inventory_gate_fails_on_a_recipe_no_project_names(tmp_path, monkeypatch, capsys):
    _inventory(tmp_path, monkeypatch, {"web": {"recipe": "web"}}, ["web", "newtool"])
    assert rg.main(["emerge-inventory"]) == 3
    assert "newtool" in capsys.readouterr().out


def test_emerge_inventory_gate_fails_on_a_stale_name_and_a_bare_project(tmp_path, monkeypatch, capsys):
    _inventory(tmp_path, monkeypatch, {"web": {"recipe": ["web", "gone"]}, "bare": {}}, ["web"])
    assert rg.main(["emerge-inventory"]) == 3
    out = capsys.readouterr().out
    assert "gone" in out and "bare" in out


def test_emerge_inventory_gate_passes_when_both_name_each_other(tmp_path, monkeypatch):
    _inventory(tmp_path, monkeypatch, {"web": {"recipe": ["web", "web-lib"]}}, ["web", "web-lib"])
    assert rg.main(["emerge-inventory"]) == 0


def test_an_unknown_gate_is_bad_usage():
    assert rg.main(["nope"]) == 2
    assert rg.main([]) == 2


def test_the_real_tree_passes_both_gates():
    assert rg.crossos_gate() is None
    assert rg.emerge_inventory_gate() is None


def test_preflight_runs_each_new_gate_from_the_branch():
    gates = {g["id"]: g for g in yaml.safe_load((ROOT / "fieldkit/method/preflight.yaml").read_text(
        encoding="utf-8"))["gates"]}
    for gid in ("crossos", "emerge-inventory"):
        assert gates[gid]["cmd"] == ["python", "-m", "fieldkit.method.registrygates", gid]
        assert gates[gid]["when"] and gates[gid]["fix"] and "I-57" in gates[gid]["source"]
    assert gates["unmapped"]["cmd"] == ["python", "-m", "fieldkit", "testcost", "unmapped"]


# One real failed-log line per mined cluster: the signature must recognize it and name the gate that now runs first.
OLD_LOGS = {
    "ci-unmapped-file": "##[group]Run Every tracked file has covering tests",
    "ci-crossos-row": "FAILED tests/test_crossos.py::test_every_single_system_command_has_a_row - AssertionError",
    "ci-emerge-inventory": "FAILED tests/test_emerge.py::test_the_inventory_and_the_recipes_name_each_other",
    "ci-parity-stale": "FAILED tests/test_osparity.py::test_doc_is_generated_from_the_inventory",
}


def test_each_mined_signature_matches_its_old_failure_and_names_a_preflight_gate():
    sigs = _sigs()
    gates = {g["id"] for g in yaml.safe_load((ROOT / "fieldkit/method/preflight.yaml").read_text(
        encoding="utf-8"))["gates"]}
    for sid, line in OLD_LOGS.items():
        assert re.search(sigs[sid]["pattern"], line), sid
        assert sigs[sid]["gate"] in gates, sid


def test_the_unmapped_signature_reads_the_testcost_finding_but_not_a_clean_run():
    pat = _sigs()["ci-unmapped-file"]["pattern"]
    assert re.search(pat, "testcost unmapped: 2 of 9 file(s) covered by no test")
    assert not re.search(pat, "testcost unmapped: 0 of 9 file(s) covered by no test")


def test_a_lost_runner_is_infrastructure_never_a_strike():
    data = yaml.safe_load((ROOT / "fieldkit/build/signatures/ci-infra.yaml").read_text(encoding="utf-8"))
    sig = {s["id"]: s for s in data["signatures"]}["ci-runner-lost"]
    assert re.search(sig["pattern"], "##[error]The hosted runner lost communication with the server. Anything")
