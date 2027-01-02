"""G15.4: a cookbook step that nothing enforces may not exist. The audit must FAIL on a step with no enforced_by, a hook
or gate that is not in the table, a vanished hook file, a keeper rule that does not exist and a test that is missing."""
import copy

import pytest

from fieldkit.cookbook import audit, schema

BOOK = {"schema": 1, "project": "x", "params": {}, "programs": {}, "procedures": [{"id": "p", "title": "t", "steps": [
    {"id": "A", "does": "Do it.", "run": "fieldkit integration check", "check": "fieldkit ship preflight",
     "systems": ["linux"], "next": None, "enforced_by": ["gate:ship-preflight"]}]}]}


def one(**over):
    b = copy.deepcopy(BOOK)
    b["procedures"][0]["steps"][0].update(over)
    return {"x": b}


def run(books, **kw):
    return audit.audit(books=books, **kw)


def test_the_push_gate_names_a_step_that_nothing_real_enforces(tmp_path):
    """2026-12-25: `ci:test_profiles.py` for tests/capture/test_profiles.py passed the push and cost a CI run."""
    assert audit.gate() is None
    book = tmp_path / "projects" / "demo" / "cookbook.yaml"
    book.parent.mkdir(parents=True)
    (tmp_path / "tests" / "capture").mkdir(parents=True)
    (tmp_path / "tests" / "capture" / "test_profiles.py").write_text("", encoding="utf-8")
    real = (audit.ROOT / "projects" / "fieldkit" / "cookbook.yaml").read_text(encoding="utf-8")
    assert real.count("ci:capture/test_profiles.py") == 1
    book.write_text(real, encoding="utf-8")
    wrong = "demo/first-screen-question/Q2: ci:test_profiles.py: tests/test_profiles.py does not exist"
    assert wrong not in audit.audit(tmp_path)["problems"]
    book.write_text(real.replace("ci:capture/test_profiles.py", "ci:test_profiles.py"), encoding="utf-8")
    assert wrong in audit.audit(tmp_path)["problems"]
    monkey = {"problems": [wrong] + [f"p{i}" for i in range(6)]}
    real_audit, audit.audit = audit.audit, lambda root: monkey
    try:
        said = audit.gate(tmp_path)
    finally:
        audit.audit = real_audit
    assert said.startswith(wrong) and said.endswith("and 2 more")
    two = real.replace('does: "Run the push check, which', 'does: "Run it. The push check', 1)
    assert two != real
    book.write_text(two, encoding="utf-8")
    assert audit.gate(tmp_path).startswith("demo/cookbook.yaml: new-test-once/N1: does must be one sentence on one line")


def test_shipped_cookbooks_are_all_enforced_by_something_real():
    r = audit.audit()
    assert r["problems"] == [] and r["steps"] > 50


def test_sound_step_passes():
    assert run(one())["problems"] == []


def test_missing_enforced_by_fails():
    b = one()
    del b["x"]["procedures"][0]["steps"][0]["enforced_by"]
    assert any("nothing enforces" in p for p in run(b)["problems"])
    assert any("enforced_by" in p for p in schema.problems(b["x"]))


@pytest.mark.parametrize("eb", [[], "gate:x", ["nonsense"], ["gate:"], ["foo:bar"], [{"none": ""}],
                                [{"none": "at a screen"}, "gate:ship-push"], [{"why": "x"}]])
def test_bad_shape_is_refused_by_the_schema(eb):
    assert any("enforced_by" in p for p in schema.problems(one(enforced_by=eb)["x"]))


def test_person_at_a_screen_is_allowed():
    b = one(enforced_by=[{"none": "a person signs at the screen"}])
    assert run(b)["problems"] == [] and schema.problems(b["x"]) == []


def test_unknown_hook_and_gate_fail():
    assert any("not in cookbook/enforcement.yaml" in p for p in run(one(enforced_by=["hook:no-such"]))["problems"])
    assert any("not in cookbook/enforcement.yaml" in p for p in run(one(enforced_by=["gate:no-such"]))["problems"])


def test_loop_must_be_an_enabled_keeper_rule():
    assert any("keeper.yaml" in p for p in run(one(enforced_by=["loop:no-such"]))["problems"])
    assert run(one(enforced_by=["loop:r"]), rules={"r": {"enabled": True}})["problems"] == []
    assert any("switched off" in p for p in run(one(enforced_by=["loop:r"]), rules={"r": {"enabled": False}})["problems"])


def test_ci_test_file_must_exist():
    assert run(one(enforced_by=["ci:test_cookbook_audit.py"]))["problems"] == []
    assert any("does not exist" in p for p in run(one(enforced_by=["ci:test_no_such_file.py"]))["problems"])


def test_gap_is_listed_not_hidden():
    r = run(one(enforced_by=["gap:G15.4"]))
    assert r["problems"] == [] and len(r["gaps"]) == 1 and "x/p/A" in r["gaps"][0]


def test_vanished_hook_file_or_needle_fails(tmp_path):
    reg = {"hooks": {"h": {"file": "nope.txt", "needle": "x"}}, "gates": {"g": {"file": "a.py", "needle": "REFUSED"}}}
    (tmp_path / "a.py").write_text("def f(): pass", encoding="utf-8")
    out = audit.registry_problems(reg, tmp_path)
    assert any("does not exist" in p for p in out) and any("no longer holds" in p for p in out)
    (tmp_path / "a.py").write_text("REFUSED", encoding="utf-8")
    assert len(audit.registry_problems(reg, tmp_path)) == 1


def test_cli_exit_codes(capsys):
    assert audit.main(root=audit.ROOT) == 0
    assert "OK:" in capsys.readouterr().out


# ---- item 4: the keeper checks its own enforcement every tick ------------------------------------------------------
import json

from fieldkit.cookbook import watch
from fieldkit.lifecycle import keeper


def j(rule, ok, what="x"):
    return json.dumps({"rule": rule, "ok": ok, "what": what})


def test_a_rule_whose_last_run_failed_is_a_finding():
    lines = [j("tidy", False, "rule failed: OSError"), j("tidy", True), j("gaps", True), j("dispatch", False, "rule failed: boom")]
    assert set(watch.failing_rules(lines)) == {"dispatch"}                  # tidy recovered: only the LAST line counts
    assert set(watch.failing_rules(lines, enabled={"tidy"})) == set()        # a switched-off rule is not blamed


def test_a_job_that_waits_for_the_daily_limit_or_a_place_is_no_failed_rule():
    for mark in ("capped", "waits"):
        line = json.dumps({"rule": "job_truth", "ok": False, "what": "rule failed: not started", mark: True})
        assert watch.failing_rules([j("job_truth", False, "boom"), line]) == {}


def test_audit_problem_and_failed_loop_become_wake_findings():
    assert watch.failing_rules([j("plan_flip", False, "row X: NOT flipped, the pull request never names it")]) == {}
    f = watch.findings([j("dispatch", False, "rule failed: boom")], {"problems": ["a/b/C: nothing enforces this step"]})
    keys = [x["key"] for x in f]
    assert keys[0].startswith("enforcement:audit:") and "enforcement:loop:dispatch" in keys
    assert watch.findings([j("dispatch", True)], {"problems": []}) == []


def test_keeper_rule_is_registered_and_reports_through_wake(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    (tmp_path / "keeper.jsonl").write_text(j("batch_join", False, "rule failed: boom") + "\n", encoding="utf-8")
    cfg = keeper.load()
    assert "enforcement" in keeper.RULES and cfg["rules"]["enforcement"]["enabled"]
    ctx = {"wake": []}
    assert keeper.rule_enforcement(None, cfg, {}, ctx) == []
    assert any(w["key"] == "enforcement:loop:batch_join" for w in ctx["wake"])


def test_keeper_rule_given_only_its_own_block_still_knows_every_rule(tmp_path, monkeypatch):
    """A round calls a rule with cfg["rules"][name]: every loop: entry was then 'not a rule' and no failed rule was said."""
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    (tmp_path / "keeper.jsonl").write_text(j("batch_join", False, "rule failed: boom") + "\n", encoding="utf-8")
    ctx = {"wake": []}
    keeper.rule_enforcement(None, keeper.load()["rules"]["enforcement"], {}, ctx)
    keys = [w["key"] for w in ctx["wake"]]
    assert "enforcement:loop:batch_join" in keys
    assert not any("is-not-a-rule" in k for k in keys), keys


def test_a_rule_that_passed_since_with_no_line_is_not_reported(tmp_path, monkeypatch):
    """A quiet pass writes no journal line: the keeper's count of failing rules says the rule recovered."""
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    (tmp_path / "keeper.jsonl").write_text(j("main_red", False, "rule failed: RuntimeError: no net") + "\n", encoding="utf-8")
    st, ctx = {}, {"wake": []}
    keeper.note_rule_run(st, ctx, "main_red", "RuntimeError: no net")
    keeper.rule_enforcement(None, keeper.load(), st, ctx)
    assert any(w["key"] == "enforcement:loop:main_red" for w in ctx["wake"])   # still failing: said
    keeper.note_rule_run(st, ctx, "main_red", "")
    ctx = {"wake": []}
    keeper.rule_enforcement(None, keeper.load(), st, ctx)
    assert not any(w["key"] == "enforcement:loop:main_red" for w in ctx["wake"])
