"""G19.518 step 7: pull request states for 50 stage numbers come from ONE list read, not one `gh pr view` each."""
import json

from fieldkit.roadmap import core


def test_g19_518_fifty_numbers_cost_at_most_three_reads(monkeypatch):
    calls = []

    def fake_run(cmd, repo, timeout=20):
        calls.append(cmd)
        assert cmd[1:3] == ["pr", "list"], cmd           # a `pr view` here is the storm
        return json.dumps([{"number": n, "state": "MERGED"} for n in range(1, 51)])
    monkeypatch.setattr(core, "_run", fake_run)
    got, bad = core.pr_read("repo", list(range(1, 51)), {"pr_all": {}})
    assert len(calls) <= 3 and len(got) == 50 and bad == []
    assert all(s == "MERGED" for s in got.values())
