"""G15.4: a done job counts only when its work reached main."""
import json
import subprocess
import time

import pytest

from fieldkit.lifecycle import jobtruth, keeper, slotfill


def T(i, **kw):
    return {"id": i, "status": "done", "at": "2026-12-20 01:00:00", "reported": "2026-12-20 02:00:00", "on": "here",
            "brief": f"{i}.md", "title": i, **kw}


def PR(state, n=1, head="abc"):
    return {"url": f"https://github.com/o/R/pull/{n}", "state": state, "number": n, "head": head}


def at(s):
    return time.mktime(time.strptime(s, "%Y-%m-%d %H:%M:%S"))


def test_classify():
    assert jobtruth.classify(T("a"), [PR("MERGED")]) == ("merged", True)
    assert jobtruth.classify(T("a"), [PR("OPEN")]) == ("open", False)
    assert jobtruth.classify(T("a"), [PR("CLOSED")]) == ("closed", False)
    assert jobtruth.classify(T("a"), []) == ("no PR", False)
    assert jobtruth.classify(T("a", verdict="pass: ok"), []) == ("no PR", True)
    assert jobtruth.classify(T("a", verdict="FAIL x"), [PR("OPEN")]) == ("acceptance failed", False)


def test_truth_counts_and_exit(tmp_path, monkeypatch):
    led = {"m": T("m"), "o": T("o"), "n": T("n"), "c": T("c"), "old": T("old", reported="2026-12-01 00:00:00"),
           "run": {"id": "run", "status": "started", "at": "2026-12-20 01:00:00"}}
    by = {"m": [PR("MERGED")], "o": [PR("OPEN", 2)], "n": [], "c": [PR("CLOSED", 3)]}
    r = jobtruth.truth(led, find=lambda t: by[t["id"]])
    assert r["total"] == 4 and r["bad"] == 3
    assert r["counts"] == {"merged": 1, "open": 1, "closed": 1, "no PR": 1, "acceptance failed": 0}
    monkeypatch.setattr(jobtruth.tasks, "state_dir", lambda: tmp_path)
    monkeypatch.setattr(jobtruth.tasks, "ledger", lambda: led)
    monkeypatch.setattr(jobtruth, "lookup", lambda t: by[t["id"]])
    assert jobtruth.main([]) == 3
    assert json.loads((tmp_path / "job-truth.json").read_text())["total"] == 4
    assert "jobs: 1 of 4" in jobtruth.last_line()


def test_unreadable_github_is_not_no_pr():
    r = jobtruth.truth({"x": T("x")}, find=lambda t: None)
    assert r["total"] == 0 and r["unknown"] == ["x"]


class P:
    def __init__(self):
        self.merged, self.started = [], []

    def merge_start(self, n):
        self.merged.append(n)
        return {"ok": True, "pid": 1}


def ctx(led, now):
    return {"led": led, "now": now, "stamp": "s", "ci": lambda sha: ("green", ""), "retry": [], "own": None}


def test_rule_merges_green_once_per_head():
    p, st = P(), {"done": {}}
    c = ctx({"o": T("o")}, at("2026-12-20 08:00:00"))
    p.truth_lookup = lambda t: [PR("OPEN", 7, "h1")]
    a = keeper.rule_job_truth(p, {"after_min": 60}, st, c)
    assert p.merged == [7] and a[0]["ok"]
    keeper.rule_job_truth(p, {"after_min": 60}, st, c)
    assert p.merged == [7]                                   # same head: never again
    p.truth_lookup = lambda t: [PR("OPEN", 7, "h2")]
    keeper.rule_job_truth(p, {"after_min": 60}, st, c)
    assert p.merged == [7, 7]                                # a new head is a new try


def test_rule_waits_for_the_hour_and_skips_merged():
    p, st = P(), {"done": {}}
    p.truth_lookup = lambda t: [PR("OPEN", 7)]
    c = ctx({"o": T("o")}, at("2026-12-20 02:30:00"))
    assert keeper.rule_job_truth(p, {"after_min": 60}, st, c) == [] and p.merged == []
    c["now"] = at("2026-12-20 05:00:00")
    p.truth_lookup = lambda t: [PR("MERGED", 7)]
    assert keeper.rule_job_truth(p, {"after_min": 60}, st, c) == [] and p.merged == []
    p.truth_lookup = lambda t: 1 / 0                         # merged stays merged: GitHub is not asked again
    assert keeper.rule_job_truth(p, {"after_min": 60}, st, c) == []


def test_a_job_that_was_the_second_look_is_not_started_again(monkeypatch):
    began = []
    monkeypatch.setattr(keeper, "_start", lambda p, rule, key, brief, why, c, again="", **k: began.append(again) or {"ok": True})
    p, st = P(), {"done": {}}
    p.truth_lookup = lambda t: []
    led = {"a": T("a", brief="row.md")}
    keeper.rule_job_truth(p, {"after_min": 60}, st, ctx(led, at("2026-12-20 08:00:00")))
    assert len(began) == 1 and began[0].startswith("job_truth: a ")
    led["b"] = T("b", brief="row.md", again=began[0])            # the second look found nothing to do either
    for _ in range(3):
        keeper.rule_job_truth(p, {"after_min": 60}, st, ctx(led, at("2026-12-20 12:00:00")))
    assert len(began) == 1


def test_a_job_over_the_daily_limit_is_queued_not_dropped(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    began = []

    class Starts(P):
        def start(self, brief, **k):
            began.append(brief)
            return {"id": "T-new", "status": "started"}
    p, st = Starts(), {"done": {}}
    p.truth_lookup = lambda t: []
    led = {"a": T("a", brief="row.md")}
    now = at("2026-12-20 08:00:00")
    own = {str(i): {"rule": "wake", "at": now - 3600} for i in range(4)}
    c = dict(ctx(led, now), own=own, model_jobs_per_day=4)
    assert keeper.rule_job_truth(p, {"after_min": 60}, st, c)[0]["capped"] and began == []
    c["now"] = now + 600
    assert keeper.rule_job_truth(p, {"after_min": 60}, st, c) == []       # said once, not at every round
    c["now"] = now - 3600 + 86400
    keeper.rule_job_truth(p, {"after_min": 60}, st, c)
    assert began == ["row.md"] and st["truth_capped"] == {}


def test_a_repair_job_is_judged_by_the_pull_request_it_repaired(tmp_path, monkeypatch):
    from fieldkit.lifecycle import jobtruth, keeper
    brief = tmp_path / "conflict-pr7.md"
    brief.write_text(keeper.conflict_brief({"number": 7, "headRefName": "fix/x"}, "P9")
                     + "https://github.com/acme/App/pull/7\n", encoding="utf-8")
    asked = []
    kept = tmp_path / "kept" / "merged.json"
    monkeypatch.setattr(jobtruth, "_merged_path", lambda: kept)       # own folder: a kept MERGED answer is no leak

    def gh(argv):
        asked.append(argv)
        return {"url": "https://github.com/acme/App/pull/7", "state": "MERGED", "number": 7, "headRefOid": "h"}
    monkeypatch.setattr(jobtruth, "_gh", gh)
    prs = jobtruth.lookup({"id": "T-1", "brief": str(brief)})
    assert jobtruth.classify({"id": "T-1"}, prs) == ("merged", True) and "https://github.com/acme/App/pull/7" in asked[0]
    kept.unlink()                                                      # the MERGED answer was kept; forget it for the next step
    monkeypatch.setattr(jobtruth, "_gh", lambda argv: None)            # GitHub not readable: unknown, never "no PR"
    assert jobtruth.lookup({"id": "T-1", "brief": str(brief)}) is None
    monkeypatch.setattr(jobtruth, "_gh", gh)
    brief.write_text("# Repair PR 7 (fix/x): it conflicts\n", encoding="utf-8")      # no repository named anywhere
    assert jobtruth.lookup({"id": "T-1", "brief": str(brief)}) is None
    brief.write_text("# Another job\nRepair PR 7 (see below)\n", encoding="utf-8")
    assert jobtruth.repaired({"brief": str(brief)}) is None


def test_jobs_are_asked_about_together_and_a_restarted_one_not_at_all():
    import threading
    p, asked = P(), []
    together = threading.Barrier(3, timeout=20)              # passes only when three questions are open at the same time

    def look(t):
        asked.append(t["id"])
        together.wait()
        return [PR("MERGED", 7)]
    p.truth_lookup = look
    st = {"done": {"truth:d:nopr": "s"}}
    c = ctx({i: T(i) for i in "abcd"}, at("2026-12-20 08:00:00"))
    assert keeper.rule_job_truth(p, {"after_min": 60}, st, c) == []
    assert sorted(asked) == ["a", "b", "c"] and sorted(st["truth_settled"]) == ["a", "b", "c"]


def test_merged_answers_of_two_threads_are_both_kept(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setattr(jobtruth, "_merged_path", lambda: tmp_path / "m" / "merged.json")
    monkeypatch.setattr(jobtruth, "_gh", lambda argv: {"url": argv[2], "state": "MERGED"})
    urls = [f"https://github.com/acme/App/pull/{i}" for i in range(12)]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(jobtruth._view, urls))
    assert sorted(jobtruth._kept()) == sorted(urls)


@pytest.mark.parametrize("said, starts", [("error connecting to api.github.com\ncheck your internet connection", 1),
                                          ("GraphQL: Could not resolve to a PullRequest with the number of 7", 3)])
def test_without_internet_a_round_asks_once_and_the_next_round_asks_again(monkeypatch, said, starts):
    """2026-12-31 21:57: 83 programs in one round, each to say that there is no internet."""
    asked = []
    monkeypatch.setattr(jobtruth.proc, "run", lambda argv, **k: asked.append(argv) or subprocess.CompletedProcess(argv, 1, "", said))
    job = T("T-1", pr=" ".join(f"https://github.com/o/r/pull/{n}" for n in (7, 8, 9)))
    for n in (1, 2):
        with slotfill.one_round():
            assert jobtruth.lookup(job) is None and len(asked) == starts * n      # not known, never "no PR"
    jobtruth.lookup(job)
    assert len(asked) == starts * 2 + 3                                         # a person's own command always asks
