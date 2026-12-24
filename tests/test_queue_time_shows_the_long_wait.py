"""G18.120: a speed number made of the pull requests that merged hides the ones that waited.

2026-12-23: `fk kpi` said "median 1 min" from green to merged while one pull request in ten had waited over 115 minutes
and one green pull request had been open for three hours. These tests fail when the slow tail or the pull request that
is still waiting goes unsaid, when it raises no alarm, or when a draft (parked on purpose) is named. No network."""

from fieldkit.github import ghnow, kpi
from fieldkit.method import shipdoctor as sd

NOW = 1_800_000_000.0
CFG = kpi.config()
MAX = CFG["kpis"]["queue_time"]["max_min"]
SLUG = "o/r"


def facts(median_s=60, slow_s=None, known=5, oldest=None, speed=None, live=None):
    repo = {"repo": SLUG, "per_day": {"d1": 5, "d9": 3}, "green_known": known, "green_to_merge_median_s": median_s,
            "events": {}}
    if slow_s is not None:
        repo["green_to_merge_p90_s"] = slow_s
    return {"speed": speed if speed is not None else {"today": "d9", "merged_today": 3, "repos": [repo]},
            "live": live if live is not None else {"busy": 1, "waiting": 0, "prs_waiting": 0, "red_main": [], "owner": "o",
                                                   "oldest_green": oldest},
            "batches": 0, "main_red": 0, "blocked": [], "free_slots": 0, "idle": 0, "model_budget": 0.9, "findings": []}


def queue(f):
    return kpi.values(f, CFG, {}, NOW)["queue_time"]


# ---- the KPI line ---------------------------------------------------------------------------------------------------
def test_a_fast_median_with_a_slow_tail_says_the_tail_and_is_an_alarm():
    value, text, bad = queue(facts(median_s=60, slow_s=115 * 60))
    assert (value, text, bad) == (1, f"median 1 min ({SLUG}), the slowest 1 in 10 over 115 min", True)


def test_a_tail_inside_the_limit_is_said_and_is_no_alarm():
    assert queue(facts(median_s=60, slow_s=MAX * 60)) == (1, f"median 1 min ({SLUG}), the slowest 1 in 10 over {MAX} min", False)


def test_with_no_tail_number_the_line_is_the_median_alone():
    assert queue(facts(median_s=60)) == (1, f"median 1 min ({SLUG})", False)
    assert queue(facts(median_s=120, slow_s=120)) == (2, f"median 2 min ({SLUG})", False)


def test_a_repository_with_too_few_merges_lends_no_tail():
    f = facts(median_s=60, slow_s=300)
    f["speed"]["repos"].append({"repo": "o/few", "per_day": {}, "green_known": 2, "green_to_merge_median_s": 30,
                                "green_to_merge_p90_s": 9000, "events": {}})
    assert queue(f) == (1, f"median 1 min ({SLUG}), the slowest 1 in 10 over 5 min", False)


def test_the_green_pull_request_still_open_is_named_and_alarms_past_the_limit():
    value, text, bad = queue(facts(oldest={"pr": "o/r#7", "min": 185}))
    assert text == f"median 1 min ({SLUG}); oldest green PR still open: o/r#7, 185 min since its last commit"
    assert (value, bad) == (1, True)
    assert queue(facts(oldest={"pr": "o/r#7", "min": MAX}))[2] is False            # at the limit: not yet late
    assert queue(facts(slow_s=115 * 60, oldest={"pr": "o/r#7", "min": 3}))[2] is True     # the tail's alarm stays


def test_with_no_speed_data_a_late_green_pull_request_is_still_an_alarm():
    value, text, bad = queue(facts(speed={"error": "rate limit"}, oldest={"pr": "o/r#7", "min": 185}))
    assert value is None and bad is True and text.endswith("o/r#7, 185 min since its last commit")
    assert queue(facts(speed={"error": "rate limit"}, oldest={"pr": "o/r#7", "min": 5}))[2] is None    # unknown stays unknown


def test_a_failed_live_read_names_no_pull_request():
    live = {"error": "signed out", "oldest_green": {"pr": "o/r#7", "min": 185}}
    assert queue(facts(live=live)) == (1, f"median 1 min ({SLUG})", False)


# ---- which pull request is the oldest green one ---------------------------------------------------------------------
def item(n, state="green", ago_min=10, draft=False):
    return {"repo": SLUG, "number": n, "title": "t", "state": state, "draft": draft,
            "pushed": None if ago_min is None else NOW - ago_min * 60}


def test_the_oldest_green_pull_request_is_the_one_pushed_longest_ago():
    items = [item(1, ago_min=30), item(2, ago_min=185), item(3, ago_min=90)]
    assert kpi.oldest_green(items, NOW) == {"pr": "o/r#2", "min": 185}


def test_a_draft_a_red_one_and_one_with_no_commit_time_are_never_named():
    items = [item(1, ago_min=30), item(2, ago_min=900, draft=True), item(3, "red", ago_min=800),
             item(4, "conflicting", ago_min=700), item(5, ago_min=None)]
    assert kpi.oldest_green(items, NOW) == {"pr": "o/r#1", "min": 30}
    assert kpi.oldest_green([item(2, ago_min=900, draft=True)], NOW) is None


def test_the_live_read_carries_the_oldest_green_pull_request(monkeypatch):
    snap = {"runners": {}, "owner": "o", "recent": {"red_main": []},
            "prs": {"waiting": 0, "items": [item(1, ago_min=30), item(2, ago_min=185)]}}
    monkeypatch.setattr(ghnow, "snapshot", lambda **kw: snap)
    monkeypatch.setattr(kpi, "read_pending", lambda gh, repos: 0)
    assert kpi.read_live(object(), NOW)["oldest_green"] == {"pr": "o/r#2", "min": 185}


# ---- the live reader hands the commit time and the draft mark on -------------------------------------------------------
class OneAnswer:
    def __init__(self, nodes):
        self.nodes, self.asked = nodes, []

    def json(self, *args):
        self.asked.append(args)
        return {"data": {"open": {"pageInfo": {"hasNextPage": False}, "nodes": self.nodes},
                         "merged": {"issueCount": 0}}}, ""


def node(n, draft=False, date="2026-12-23T10:00:00Z"):
    return {"number": n, "title": "t", "isDraft": draft, "mergeable": "MERGEABLE", "headRefName": f"fix/{n}",
            "repository": {"nameWithOwner": SLUG},
            "commits": {"nodes": [{"commit": {"committedDate": date, "statusCheckRollup": {"state": "SUCCESS"}}}]}}


def test_the_open_pull_request_read_asks_for_and_keeps_the_commit_time():
    gh = OneAnswer([node(1), node(2, draft=True, date=None)])
    rows, _merged = ghnow.read_prs(gh, "user:o", 0)
    assert "committedDate" in " ".join(gh.asked[0])
    assert [(r["number"], r["draft"], r["pushed"]) for r in rows] == [
        (1, False, ghnow.ts("2026-12-23T10:00:00Z")), (2, True, None)]


def test_the_snapshot_items_carry_draft_and_commit_time():
    prs = [{"repo": SLUG, "number": 1, "title": "t", "branch": "fix/1", "mergeable": "MERGEABLE", "draft": True,
            "rollup": "SUCCESS", "pushed": 123.0},
           {"repo": SLUG, "number": 2, "title": "u", "branch": "fix/2", "mergeable": "MERGEABLE", "draft": False,
            "rollup": "FAILURE", "pushed": 456.0}]
    res = ghnow.build([], prs, 0, {"linux": 20, "windows": 20, "macos": 5, "total": 40}, NOW, {}, 0, "o")
    assert res["prs"]["items"] == [
        {"repo": SLUG, "number": 1, "title": "t", "state": "green", "draft": True, "pushed": 123.0},
        {"repo": SLUG, "number": 2, "title": "u", "state": "red", "draft": False, "pushed": 456.0}]
