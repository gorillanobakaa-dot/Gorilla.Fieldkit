"""G12.2: with a merge queue on the base, the train puts every ready, green PR into the queue at once (no serial update-and-wait)."""
import json
from pathlib import Path

import pytest

from fieldkit.method import train


class QGH:
    def __init__(self, green=("h1", "h2", "h3"), queue=True):
        self.green, self.queue, self.enqueued, self.merge_calls = set(green), queue, [], 0

    def queue_on(self, base="main"): return self.queue
    def pr(self, n): return {"headRefOid": f"h{n}"}
    def markers(self, n): return []
    def ci_state(self, sha): return ("green", "") if sha in self.green else ("red", "boom")
    def enqueue(self, n, head): self.enqueued.append((n, head)); return True, "queued"
    def merge(self, n, head): self.merge_calls += 1; return True, ""


def row(n, ready=True, after=()):
    return {"pr": n, "branch": f"b{n}", "head": f"h{n}", "ready": ready, "why": "" if ready else "not declared",
            "after": list(after), "declared": f"h{n}"}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(train, "readiness", lambda pr, marks, made=(): (True, pr["headRefOid"], ""))
    monkeypatch.setattr(train, "predict", lambda repo, head, base="main", gens=None: ("update-api", []))
    monkeypatch.setattr(train, "save_state", lambda repo, st: None)
    monkeypatch.setattr(train, "_log", lambda *a, **k: None)
    return lambda *a, **k: ("allow", "ok", None)


def run(gh, rows, mandate):
    return train._train_run(".", gh, "main", rows, {}, 60, None, None, mandate, None, None, lambda s: None)


def test_every_ready_green_pr_is_queued_at_once_and_nothing_is_merged_serially(env):
    gh = QGH()
    r = run(gh, [row(1), row(2), row(3, after=[1])], env)
    assert [n for n, _ in gh.enqueued] == [1, 2, 3] and gh.merge_calls == 0
    assert r["state"] == "queued" and [q["pr"] for q in r["queued"]] == [1, 2, 3]


def test_red_not_ready_conflicting_and_refused_prs_are_never_queued(env, monkeypatch):
    gh = QGH(green=("h1", "h4"))
    monkeypatch.setattr(train, "predict", lambda repo, head, base="main", gens=None: (
        ("conflict", ["a.py"]) if head == "h4" else ("update-api", [])))
    r = run(gh, [row(1), row(2), row(3, ready=False), row(4)], env)
    assert [n for n, _ in gh.enqueued] == [1]
    assert {x["pr"] for x in r["left"]} == {2, 3, 4} and r["state"] == "left"
    gh2 = QGH()
    r2 = run(gh2, [row(1)], lambda *a, **k: ("refuse", "no mandate", None))
    assert gh2.enqueued == [] and "mandate" in r2["left"][0]["why"]


def test_a_dependency_waits_until_its_parent_is_queued_or_merged(env):
    gh = QGH()
    r = run(gh, [row(2, after=[9])], env)
    assert gh.enqueued == [] and "waits for #9" in r["left"][0]["why"]


def test_no_queue_on_the_base_keeps_the_serial_path(env, monkeypatch):
    gh = QGH(queue=False)
    called = []
    monkeypatch.setattr(train, "_one", lambda *a, **k: called.append(a[2]["pr"]) or {"pr": a[2]["pr"], "why": "x"})   # _one(repo, gh, row, ...)
    run(gh, [row(5)], env)
    assert called == [5] and gh.enqueued == []


def test_run_lines_name_the_queued_prs(env):
    r = run(QGH(), [row(1)], env)
    assert any("QUEUED #1" in x for x in train._run_lines(r))
    json.dumps(r)


def test_queue_groups_follow_the_runner_limit_not_a_fixed_number():
    from fieldkit.github import engine
    assert engine.queue_params({"windows": 30, "linux": 33})["max_entries_to_build"] == 3
    assert engine.queue_params({"windows": 80, "linux": 33})["max_entries_to_build"] == 4
    assert engine.queue_params({"windows": 2, "linux": 2})["max_entries_to_build"] == 1


def test_queue_rule_is_added_with_the_same_required_checks_untouched():
    from fieldkit.github import engine
    body = {"rules": [{"type": "required_status_checks",
                       "parameters": {"required_status_checks": [{"context": "test (windows-latest)"}]}}]}
    engine._edit_ruleset("merge_queue", True, body)
    assert [r["type"] for r in body["rules"]] == ["required_status_checks", "merge_queue"]
    assert body["rules"][0]["parameters"]["required_status_checks"] == [{"context": "test (windows-latest)"}]
    engine._edit_ruleset("merge_queue", False, body)
    assert [r["type"] for r in body["rules"]] == ["required_status_checks"]


def test_the_queue_is_refused_while_no_workflow_runs_on_merge_group():
    from fieldkit.method import shipdoctor
    st = {"info": {}, "default": "main", "rulesets": [], "classic_checks": []}
    out = shipdoctor.plan(st, {"merge_queue": True}, set(), queue_ready=False)
    assert out and out[0]["kind"] == "blocked"


def test_the_required_workflow_has_the_merge_group_trigger():
    text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    assert "merge_group:" in text and "github.event.merge_group.base_sha" in text
