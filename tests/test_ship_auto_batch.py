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
