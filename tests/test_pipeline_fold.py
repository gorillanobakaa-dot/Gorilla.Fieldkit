"""P79 wave 7 (stage 2): pipeline-plan is the plan mode of card pipeline; the old name stays an alias."""
import shlex

import yaml

from fieldkit.core import settings

DESK = settings.ROOT / "fieldkit" / "desk"


def _load(name):
    return yaml.safe_load((DESK / name).read_text(encoding="utf-8"))


def test_pipeline_plan_is_a_mode_and_its_name_an_alias():
    cards = {c["id"]: c for c in _load("tools.yaml")["tools"]}
    assert "pipeline-plan" not in cards
    assert cards["pipeline"]["modes"]["plan"] == ["python", "-m", "fieldkit", "pipeline", "plan"]
    assert shlex.split(_load("aliases.yaml")["aliases"]["pipeline-plan"]["run"]) == ["pipeline", "plan"]
    assert not (DESK / "rationale" / "pipeline-plan.yaml").exists()
    plain = (DESK / "find_plain.txt").read_text(encoding="utf-8")
    assert "command:pipeline plan|" in plain and "tool:pipeline-plan|" not in plain


def test_no_safety_field_is_lost():
    plan = {c["id"]: c for c in _load("tools.yaml")["tools"]}["pipeline"]["folded"]["plan"]
    assert plan["safety"] == "read-only" and plan["inputs"] == ["name", "var"]
