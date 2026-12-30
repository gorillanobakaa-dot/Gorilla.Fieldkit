"""C3: slot budget across projects and cancel-in-progress on every workflow."""
from pathlib import Path

import yaml

from fieldkit.method import ciplan, workflowgates

ROOT = Path(__file__).resolve().parents[1]


def _cfg(**slots):
    cfg = ciplan.load_config(ROOT / ".github" / "ci.yaml")
    cfg["slots"] = {**cfg["slots"], **slots}
    return cfg


def test_the_shipped_budget_fits_the_account_and_the_runner_budget():
    cfg = ciplan.load_config(ROOT / ".github" / "ci.yaml")
    assert ciplan.slot_problems(cfg) == []
    from fieldkit.github import limits
    w = limits.working()
    assert cfg["budget"] == {"windows": w["windows"], "linux": w["linux"]}      # one shared pool, nothing typed
    raw = yaml.safe_load((ROOT / ".github" / "ci.yaml").read_text(encoding="utf-8"))
    assert "budget" not in raw and "budget" not in raw["pull_request"] and "projects" not in raw["slots"]


def test_budgets_over_the_account_limit_fail():
    problems = ciplan.slot_problems(_cfg(account_limit=20))
    assert any("account limit 20" in p for p in problems)


def test_a_runner_budget_over_the_working_limit_fails():
    cfg = ciplan.load_config(ROOT / ".github" / "ci.yaml")
    cfg["budget"] = {"windows": 99, "linux": 16}
    assert any("windows 99" in p for p in ciplan.slot_problems(cfg))


def test_check_reports_a_slot_problem():
    cfg = _cfg(account_limit=1)
    assert any(p.startswith("slots:") for p in ciplan.check([], {}, cfg))


def test_every_workflow_cancels_superseded_pull_request_runs_and_never_others():
    flows = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
    assert flows
    for f in flows:
        doc = yaml.safe_load(f.read_text(encoding="utf-8"))
        assert doc.get("concurrency"), f"{f.name} has no concurrency block"
        assert workflowgates.concurrency_problems(f.name, doc) == []


def test_a_run_that_is_not_a_pull_request_is_never_replaced_by_a_newer_one():
    """GitHub keeps ONE pending run per concurrency group and cancels the older pending one, even with
    cancel-in-progress off: on main, three quick merges cancelled the middle run (cecaf4a0, 2026-12-12), and sync and
    mainred went blind to it. Only a pull request shares a group (its own number); every other run has its own."""
    def said(group, name="x.yml"):
        doc = {"concurrency": {"group": group, "cancel-in-progress": "${{ github.event_name == 'pull_request' }}"}}
        return workflowgates.concurrency_problems(name, doc)
    own = "x-${{ github.event.pull_request.number || github.run_id }}"
    batched = "x-${{ github.event.pull_request.number || (github.event_name == 'push' && 'main') || github.run_id }}"
    assert said(own) == [] and said(batched, "tests.yml") == []      # tests.yml is batched on purpose, see the next test
    for shared in ("pages", "x-${{ github.ref }}", own + "-${{ github.sha }}"):
        assert any("must get its own group" in p for p in said(shared)), shared


def test_main_pushes_of_the_full_suite_are_batched_and_nightly_and_manual_runs_are_not():
    """One full run per merge filled every machine (6 queued at once, 2026-12-13). GitHub keeps one running and the
    newest pending run per group, so the newest main is always tested; `fk mainred` names the merges of a batch."""
    c = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))["concurrency"]
    assert "(github.event_name == 'push' && 'main') || github.run_id" in c["group"]
    assert c["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"

def test_a_pull_request_takes_fewer_fuller_shards_and_main_keeps_the_wide_plan():
    cfg = ciplan.load_config(ROOT / ".github" / "ci.yaml")
    pr, main = ciplan.for_event(cfg, "pull_request"), ciplan.for_event(cfg, "push")
    assert main["budget"] == cfg["budget"] and main["target_seconds"] == cfg["target_seconds"]
    files = [f"tests/test_{i}.py" for i in range(200)]          # 200 files of 6 s: 20 minutes of tests per OS
    block = {"weights": {o: {f: 6.0 for f in files} for o in ciplan.OSES}}
    for o in ciplan.OSES:
        assert ciplan.plan(files, block, pr)[o]["n"] <= 3 < ciplan.plan(files, block, main)[o]["n"]
    assert ciplan.slot_problems(pr) == []

