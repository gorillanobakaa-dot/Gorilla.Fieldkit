"""Small checks that said fine without looking (the audit of 2026-12-22): the installers' quiet steps, the secret
scanner's exception, one route change, one count of references."""
import re
import tomllib
from pathlib import Path

import yaml

from fieldkit import rules_lint
from fieldkit.academic import external_reference_validator as refs
from fieldkit.build import firefox_linux
from fieldkit.network import triage

ROOT = Path(__file__).resolve().parents[1]
STEPS = ("pycache warm --install-pth", "voice wire --add", "github welcome --if-new")


def test_a_quiet_step_that_failed_is_said_by_both_installers():
    sh = (ROOT / "install.sh").read_text(encoding="utf-8")
    ps = (ROOT / "install.ps1").read_text(encoding="utf-8")
    for step in STEPS:
        assert re.search(r"-m fieldkit " + re.escape(step) + r"[^\n]*\|\|\s*(say|note) ", sh), step
        assert re.search(r"\$vpy -m fieldkit " + re.escape(step) + r"[^\n]*\n?[^\n]*\$LASTEXITCODE -ne 0", ps), step


def test_the_secret_scanner_excuses_a_hash_only_in_its_own_file():
    allow = tomllib.loads((ROOT / ".gitleaks.toml").read_text(encoding="utf-8"))["allowlist"]
    assert allow["paths"] and allow["regexes"] and allow["condition"] == "AND"


def test_a_rule_that_says_own_in_another_sentence_still_counts_other_failures():
    said = [f["evidence"] for f in rules_lint.bottlenecks("X", "Use your own branch. A job that fails CI twice is parked.", {})]
    assert any(x.startswith("(5)") for x in said)
    assert not rules_lint.bottlenecks("X", "It counts your own red CI runs and parks the branch.", {})


def test_a_ported_tree_is_not_called_compared(monkeypatch):
    for mode, said in (("ported", "not re-applied"), ("check", "patch set is in the tree")):
        monkeypatch.setattr(firefox_linux, "_apply", lambda *a, **k: {"ok": True, "mode": mode, "detail": "the set is not re-applied"})
        assert said in firefox_linux.verify_patches({})["detail"]


def test_a_number_nobody_can_look_up_is_not_counted_as_verified(capsys):
    refs._print_summary([("a", "DOI 1", "t", "A"), ("b", "ECLI 2", "t", "C")], [], [], [], [], 2, "", True)
    out = capsys.readouterr().out
    assert re.search(r"Verified:\s+1\b", out) and re.search(r"Format only:\s+1\b", out)


def test_a_changed_route_is_read_again(monkeypatch):
    card = triage.Iface.__new__(triage.Iface)
    card.index, card.metric, card.automatic_metric = 7, 25, True
    monkeypatch.setattr(triage, "gather_interfaces", lambda **k: [card])
    assert triage._steered(7, "prefer", 25, "d", "windows")["ok"] and triage._steered(7, "restore", 150, "d", "windows")["ok"]
    assert triage._steered(7, "demote", 150, "d", "windows")["exit"] == 3 and triage._steered(8, "prefer", 25, "d", "windows")["exit"] == 3


def test_no_safety_test_at_all_is_a_failure():
    recipe = yaml.safe_load((ROOT / "fieldkit/emerge/recipes/windows-11-tweaks.yaml").read_text(encoding="utf-8"))
    cmd = next(s for s in recipe["stages"] if s["id"] == "safety")["run"]["cmd"][-1]
    assert "if (-not $t)" in cmd and cmd.index("exit 1") < cmd.index("ForEach-Object")
