"""`ship push --auto` starts the batch by itself when 2+ PRs wait (same decision as the keeper rule)."""
import json

from fieldkit.method import batchwatch, ship


def _rows(*extra):
    base = [{"number": 1, "isDraft": False, "autoMergeRequest": {"x": 1}, "headRefName": "fix/a", "mergeStateStatus": "BEHIND"},
            {"number": 2, "isDraft": False, "autoMergeRequest": {"x": 1}, "headRefName": "fix/b", "mergeStateStatus": "CLEAN"}]
    return base + list(extra)


def test_rows_reader_and_decision(monkeypatch, tmp_path):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    run = lambda argv, **kw: type("R", (), {"returncode": 0, "stdout": json.dumps(_rows()), "stderr": ""})()  # noqa: E731
    rows = ship._waiting_rows(run, ".")
    assert len(rows) == 2
    assert batchwatch.decide(rows, eager=True, alive=lambda p: False)["action"] == "run"


GREEN = [{"status": "COMPLETED", "conclusion": "SUCCESS"}]
PENDING = [{"status": "COMPLETED", "conclusion": "SUCCESS"}, {"status": "IN_PROGRESS", "conclusion": ""}]


def test_a_pr_with_ci_pending_never_counts_toward_a_batch(monkeypatch, tmp_path):
    """G11.27: the PR just pushed (CI pending) made 2, the batch started, and collect said "fewer than 2 ready"."""
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    rows = [dict(r, headRefOid=f"h{r['number']}") for r in _rows()]
    rows[0]["statusCheckRollup"], rows[1]["statusCheckRollup"] = GREEN, PENDING
    d = batchwatch.decide(rows, eager=True, alive=lambda p: False, green=ship.green_heads(rows))
    assert d["action"] == "none" and d["waiting"] == [1]
    rows[1]["statusCheckRollup"] = GREEN
    d = batchwatch.decide(rows, eager=True, alive=lambda p: False, green=ship.green_heads(rows))
    assert d["action"] == "run" and d["waiting"] == [1, 2]


def test_no_checks_yet_is_not_green():
    rows = [{"headRefOid": "a", "statusCheckRollup": []}, {"headRefOid": "b"}]
    green = ship.green_heads(rows)
    assert not green("a") and not green("b") and not green(None)


def test_the_rows_reader_asks_for_head_and_checks():
    seen = []

    def run(argv, **kw):
        seen.append(argv)
        return type("R", (), {"returncode": 0, "stdout": "[]", "stderr": ""})()
    ship._waiting_rows(run, ".")
    fields = seen[0][seen[0].index("--json") + 1]
    assert "headRefOid" in fields and "statusCheckRollup" in fields
