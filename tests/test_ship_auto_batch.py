"""A batch counts only PRs whose checks are green at their head (G11.27; the keeper passes the green reader)."""
from fieldkit.method import batchwatch


def _rows():
    return [{"number": 1, "isDraft": False, "autoMergeRequest": {"x": 1}, "headRefName": "fix/a",
             "mergeStateStatus": "BEHIND", "headRefOid": "h1"},
            {"number": 2, "isDraft": False, "autoMergeRequest": {"x": 1}, "headRefName": "fix/b",
             "mergeStateStatus": "CLEAN", "headRefOid": "h2"}]


def test_a_pr_with_ci_pending_never_counts_toward_a_batch(monkeypatch, tmp_path):
    """G11.27: the PR just pushed (CI pending) made 2, the batch started, and collect said "fewer than 2 ready"."""
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    green = {"h1"}
    d = batchwatch.decide(_rows(), eager=True, alive=lambda p: False, green=lambda sha: sha in green)
    assert d["action"] == "none" and d["waiting"] == [1]
    green.add("h2")
    d = batchwatch.decide(_rows(), eager=True, alive=lambda p: False, green=lambda sha: sha in green)
    assert d["action"] == "run" and d["waiting"] == [1, 2]
