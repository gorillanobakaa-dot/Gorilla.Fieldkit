"""P59: a restore of Fieldkit's OWN ruleset change is an undo, proven from its own record, never a removal.
Mutation plan: tests/github_undoproof_mutations.yaml. Windows and Linux alike (no system call)."""
import copy

import pytest

from fieldkit.github import undoproof as U


def body(checks, extra=None, enforcement="active"):
    rules = [{"type": "deletion"}, {"type": "non_fast_forward"}, {"type": "required_status_checks", "parameters": {
        "strict_required_status_checks_policy": False, "required_status_checks": [{"context": c} for c in checks]}}]
    return {"name": "main", "target": "branch", "enforcement": enforcement, "rules": rules + (extra or []), "bypass_actors": []}


def row(before, after, at="2026-12-13 01:06:00", counts=None, sampled=20, rid=7, snap="a-7-1.json"):
    return {"kind": "ruleset-change", "repo": "o/r", "ruleset_id": rid, "snapshot": snap, "at": at, "before": before,
            "after": after, "pr_sampled": sampled, "pr_ran_counts": counts if counts is not None else {"ci": 20}}


GOOD = row(body(["ci"]), body(["ci", "shard-1", "shard-2"]))


def test_undo_of_own_checks_change_is_proven():
    ok, ev, _ = U.prove("undo-own-change", "o/r", "a-7-1.json", [GOOD])
    assert ok and "restoring snapshot" in ev


@pytest.mark.parametrize("rows,why", [
    ([], "no record"),
    ([dict(GOOD, repo="o/other")], "no record"),
    ([dict(GOOD, snapshot="x.json")], "no record"),
    ([GOOD, row(GOOD["after"], body(["ci"]), at="2026-12-13 02:00:00", snap="b.json")], "later"),
    ([row(body(["ci"]), body(["ci", "s"], enforcement="disabled"))], "more than the required-checks"),
    ([row(body(["ci"]), body(["ci", "s"], extra=[{"type": "pull_request", "parameters": {}}]))], "more than the required-checks"),
    ([row(body(["ci"]), body(["ci"]))], "did not alter"),
    ([dict(GOOD, before=None)], "no full"),
])
def test_everything_else_is_kept(rows, why):
    ok, ev, _ = U.prove("undo-own-change", "o/r", "a-7-1.json", rows)
    assert not ok and why in ev


def test_blocking_check_needs_zero_pr_reports_over_enough_prs():
    assert U.prove("github-blocking-check", "o/r", "a-7-1.json", [GOOD])[0]
    seen = row(body(["ci"]), body(["ci", "shard-1"]), counts={"ci": 20, "shard-1": 3})
    assert "WAS reported" in U.prove("github-blocking-check", "o/r", "a-7-1.json", [seen])[1]
    few = row(body(["ci"]), body(["ci", "shard-1"]), sampled=2)
    assert "too few" in U.prove("github-blocking-check", "o/r", "a-7-1.json", [few])[1]
    swapped = row(body(["ci", "old"]), body(["ci", "shard-1"]))      # the change also removed `old`
    assert "also REMOVED" in U.prove("github-blocking-check", "o/r", "a-7-1.json", [swapped])[1]
    assert U.prove("undo-own-change", "o/r", "a-7-1.json", [swapped])[0]      # a plain undo may re-add it


def test_unknown_class_and_missing_facts():
    assert not U.prove("anything", "o/r", "a-7-1.json", [GOOD])[0]
    assert not U.prove("undo-own-change", "", "a-7-1.json", [GOOD])[0]


def test_restore_puts_the_before_body_back_only_when_proven():
    calls, said = [], []
    put = lambda st, cur, b, why: calls.append((st["repo"], cur["id"], copy.deepcopy(b), why))
    assert U.restore("o/r", "a-7-1.json", rows=[GOOD], put=put, out=said.append) == 0
    assert calls == [("o/r", 7, GOOD["before"], "restore a-7-1.json")]
    calls.clear()
    assert U.restore("o/r", "nope.json", rows=[GOOD], put=put, out=said.append) == 3 and calls == []
    assert said[-1].startswith("REFUSED")


def test_put_ruleset_keeps_the_full_before_body_and_logs(tmp_path, monkeypatch):
    """engine._put_ruleset: snapshot file + log row (before, after, what PRs reported) before the PUT."""
    from fieldkit.github import engine, standing
    monkeypatch.setattr(standing, "folder", lambda: tmp_path)
    sent = []
    monkeypatch.setattr(engine, "api", lambda m, p, b=None: sent.append((m, p, b)) or {})
    rs = dict(body(["ci"]), id=7)
    st = {"repo": "o/r", "pr_sampled": 20, "pr_ran_counts": {"ci": 20}}
    engine._put_ruleset(st, rs, body(["ci", "s"]))
    assert sent and sent[0][0] == "PUT" and sent[0][1] == "repos/o/r/rulesets/7"
    rows = U.read_log(tmp_path / "standing-log.jsonl")
    assert rows[0]["kind"] == "ruleset-change" and rows[0]["before"] == engine._body(rs) and rows[0]["pr_sampled"] == 20
    assert (tmp_path / "rulesets" / rows[0]["snapshot"]).exists()
    ok, _ev, _ = U.prove("github-blocking-check", "o/r", rows[0]["snapshot"], rows)
    assert ok
