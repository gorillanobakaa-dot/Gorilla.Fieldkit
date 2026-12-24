"""fieldkit dispatch (plan G11.31): every rule of the merge dispatcher, each able to fail (tests/dispatch_mutations.yaml)."""
import json

import pytest

from fieldkit.method import dispatch as d
from fieldkit.method import duration as dur

POL = d.policy()
H = dur.history(dur.policy(), data={})          # the yaml defaults only: no machine history in a test


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_DISPATCH_DIR", str(tmp_path / "dispatch"))


def row(n, pred, files=(), at=0, slots=None):
    return {"pr": n, "branch": f"b{n}", "head": f"h{n}", "files": list(files), "pred_s": pred, "at": at,
            "pred": {"wall_s": pred, "slots": slots or {"windows": 5, "linux": 5}}}


# -- 2. duration ----------------------------------------------------------------------------------------------------
def test_more_tests_predict_longer_and_same_input_same_answer():
    every = [f"tests/test_{i}.py" for i in range(400)]
    small = dur.predict(every[:2], every, H)
    big = dur.predict(every[:300], every, H)
    assert big["wall_s"] > small["wall_s"]
    assert big["shards"]["windows"] > small["shards"]["windows"]
    assert dur.predict(every[:300], every, H) == big


def test_the_history_is_read_once_and_only_for_a_pr_with_no_stored_prediction(monkeypatch):
    """G18.61: every tick parsed the whole GitHub cache (30,249 files, 109 s) though each PR was already predicted."""
    from types import SimpleNamespace
    reads = []
    monkeypatch.setattr(dur, "history", lambda: reads.append(1) or H)
    monkeypatch.setattr(dur, "for_files", lambda repo, files, h: {"wall_s": 60 if h is H else 0})
    gh = SimpleNamespace(files=lambda n: ["a.py"])
    st, rows = {"files": {}}, [{"pr": 1, "head": "h1"}, {"pr": 2, "head": "h2"}]
    assert [r["pred_s"] for r in d._predict_rows(".", gh, st, rows, None)] == [60, 60] and len(reads) == 1
    d._predict_rows(".", gh, st, rows, None)               # the next tick: both are stored
    assert len(reads) == 1


def test_shards_follow_the_work_and_stop_at_the_cap():
    every = [f"tests/test_{i}.py" for i in range(400)]
    assert dur.predict(every, every, dict(H, target_shard_s=10))["shards"]["windows"] == H["shard_cap"]
    assert dur.predict(every[:1], every, H)["shards"]["windows"] == 1
    assert dur.predict([], every, H)["shards"]["windows"] == 0


def test_history_medians_replace_the_defaults_only_with_enough_samples(tmp_path):
    jobs = {"jobs": [{"name": "shard (windows-latest, 1)", "started_at": "2026-12-10T10:00:00Z",
                      "completed_at": f"2026-12-10T10:0{i}:00Z"} for i in (3, 4, 5)]}
    (tmp_path / "a.json").write_text(json.dumps({"url": "https://api.github.com/x/actions/runs/1/jobs",
                                                 "body": json.dumps(jobs)}), encoding="utf-8")
    data = dur.samples(cache=tmp_path, ledger=tmp_path / "none.jsonl")
    assert sorted(data["shard (windows-latest, 1)"]) == [180.0, 240.0, 300.0]
    assert dur.history(dur.policy(), data)["shard_full_s"]["windows"] == 240.0
    two = {"shard (windows-latest, 1)": [10.0, 20.0]}
    assert dur.history(dur.policy(), two)["shard_full_s"]["windows"] == dur.policy()["shard_full_s"]["windows"]


# -- 3. batches by duration; 5. shared files stay together -----------------------------------------------------------
def test_similar_durations_share_a_batch_long_ones_do_not():
    rows = [row(1, 100), row(2, 120), row(3, 140), row(4, 900), row(5, 1000)]
    groups = d.group_by_duration(d.overlap_units(rows), POL)
    assert [[r["pr"] for r in g] for g in groups] == [[1, 2, 3], [4, 5]]


def test_a_short_gap_shares_a_batch_even_past_the_ratio():
    """1.7 min vs 3.3 min (PR 1034 and 1027): ratio 1.9, but 96 s apart; one batch finishes as soon as two."""
    rows = [row(1, 102), row(2, 198), row(3, 900)]
    groups = d.group_by_duration(d.overlap_units(rows), dict(POL, similar_abs_s=120))
    assert [[r["pr"] for r in g] for g in groups] == [[1, 2], [3]]
    assert [[r["pr"] for r in g] for g in d.group_by_duration(d.overlap_units(rows), dict(POL, similar_abs_s=0))]         == [[1], [2], [3]]


def test_prs_sharing_a_file_are_one_unit_never_split():
    rows = [row(1, 100, ["a.py"]), row(2, 900, ["a.py"]), row(3, 110, ["b.py"])]
    units = d.overlap_units(rows)
    assert sorted(sorted(r["pr"] for r in u) for u in units) == [[1, 2], [3]]
    groups = d.group_by_duration(units, POL)
    assert any({1, 2} <= {r["pr"] for r in g} for g in groups)


def test_a_batch_never_passes_max_members():
    rows = [row(i, 100) for i in range(1, 30)]
    groups = d.group_by_duration(d.overlap_units(rows), POL)
    assert max(len(g) for g in groups) <= POL["max_members"]


# -- 8. runner slots --------------------------------------------------------------------------------------------------
def test_slots_never_exceeded():
    pol = dict(POL, slots={"windows": 20, "linux": 20})   # fixed here: the live number is fieldkit/github/limits.yaml
    assert d.fits({"windows": 10, "linux": 10}, {"windows": 10, "linux": 0}, pol)
    assert not d.fits({"windows": 11, "linux": 1}, {"windows": 10, "linux": 0}, pol)
    g, why = d.next_batch([row(1, 100, slots={"windows": 15, "linux": 2}), row(2, 100)], {"windows": 10, "linux": 0},
                          pol, now=10**6)
    assert g is None and "slots" in why


def test_a_lone_pr_waits_then_goes():
    young = [row(1, 100, at=10**6 - 60)]
    assert d.next_batch(young, {}, POL, now=10**6)[0] is None
    old = [row(1, 100, at=10**6 - 3600)]
    assert [r["pr"] for r in d.next_batch(old, {}, POL, now=10**6)[0]] == [1]


# -- 4. the stack: only the highest green batch merges --------------------------------------------------------------
def B(ci, **kw):
    return dict({"pr": 0, "ci": ci, "members": [], "started": 0, "pred_s": 600}, **kw)


def test_highest_green_merges_and_red_blocks_everything_above():
    assert d.merge_choice([B("green"), B("green")], 0, POL) == 1
    assert d.merge_choice([B("green"), B("red"), B("green")], 0, POL) == 0
    assert d.merge_choice([B("pending"), B("green")], 0, POL) == 1
    assert d.merge_choice([B("red")], 0, POL) is None


def test_green_waits_for_the_batch_above_when_it_is_close():
    near = [B("green", green_at=1000), B("pending", started=900, pred_s=300)]
    assert d.merge_choice(near, 1100, POL) is None
    far = [B("green", green_at=1000), B("pending", started=900, pred_s=5000)]
    assert d.merge_choice(far, 1100, POL) == 0
    waited = [B("green", green_at=1000), B("pending", started=900, pred_s=300)]
    assert d.merge_choice(waited, 1000 + POL["wait_above_min"] * 60 + 1, POL) == 0


# -- 6. the bisect -----------------------------------------------------------------------------------------------------
def test_bisect_finds_the_culprit_in_log2_runs():
    for bad in range(1, 9):
        st = {"suspects": list(range(1, 9)), "good": [], "rounds": 0}
        for _ in range(12):                                # bounded: a mutant never loops forever
            if "culprit" in st:
                break
            probe = d.bisect_probe(st)
            st = d.bisect_step(st, bad not in probe)
        assert st["culprit"] == bad and st["rounds"] <= d.bisect_budget(8, POL)


def test_a_green_probe_makes_its_half_known_good():
    st = d.bisect_step({"suspects": [1, 2, 3, 4], "good": [], "rounds": 0}, True)
    assert st["good"] == [1, 2] and st["suspects"] == [3, 4]
    assert d.bisect_probe(st) == [1, 2, 3]


def test_a_last_suspect_is_proven_by_its_own_probe_never_by_elimination():
    """Batch 1035 (1027 + 1034) went red on a flaky timeout; 1027 alone was green; 1034 was held unproven."""
    st = d.bisect_step({"suspects": [1027, 1034], "good": [], "rounds": 0}, True)
    assert "culprit" not in st and d.bisect_probe(st) == [1027, 1034]
    assert d.bisect_step(st, False)["culprit"] == 1034             # its own probe red: proven
    clean = d.bisect_step(st, True)
    assert clean.get("clean") and "culprit" not in clean            # green: the red did not reproduce


def test_a_clean_bisect_holds_nobody_and_the_merged_pr_is_not_rebuilt():
    gh = FakeGH([1, 2])
    d.enqueue("o/r", [1, 2], None, now=1)
    b = run(gh)["built"]
    gh.checks[b["head"]] = "failure"
    r = d.tick(".", gh=gh, now=10**6 + 600, builder=builder, predictor=pred, conflicts=lambda ms: {},
               notify=lambda m: None, culprit_finder=lambda *a: {"state": "unexplained"})
    gh.checks[r["built"]["head"]] = "success"                      # probe [1] green: merged, 2 gets its own probe
    built = []
    r2 = d.tick(".", gh=gh, now=10**6 + 1200, predictor=pred, conflicts=lambda ms: {}, notify=lambda m: None,
                builder=lambda repo, members, **k: built.append([m["pr"] for m in members]) or
                builder(repo, members, **k))
    assert r2["merged"] == [1] and built == [[2]] and not r2.get("held")
    gh.checks[r2["built"]["head"]] = "success"
    r3 = run(gh, now=10**6 + 1800)
    assert r3["merged"] == [2] and any("did not reproduce" in n for n in r3["notes"])


def test_verdict_reads_required_checks_of_the_exact_head():
    req = ("test (windows-latest)", "test (ubuntu-latest)")
    ok = [{"name": n, "status": "completed", "conclusion": "success"} for n in req]
    assert d.verdict(ok, req) == "green"
    assert d.verdict(ok[:1], req) == "pending"
    assert d.verdict(ok[:1] + [{"name": req[1], "status": "completed", "conclusion": "failure"}], req) == "red"
    assert d.verdict(ok + [{"name": "shard (windows-latest, 3)", "status": "completed", "conclusion": "failure"}], req) == "red"


# -- 7. the budget -----------------------------------------------------------------------------------------------------
def test_budget_backs_off_before_the_reserve():
    b = d.Budget("o/r", POL, clock=lambda: 7200.0, limits=lambda: {"core": {"remaining": POL["budget"]["rest_reserve"] + 1,
                                                                            "reset": 9999}})
    assert b.allow_rest(1)[0]
    assert not b.allow_rest(2)[0]
    b2 = d.Budget("o/r2", POL, clock=lambda: 7200.0)
    b2.st["rest"] = POL["budget"]["rest_per_hour"] - POL["budget"]["rest_reserve"]
    assert not b2.allow_rest(1)[0]


def test_ci_token_budget_limits_new_runs():
    b = d.Budget("o/r", POL, clock=lambda: 3600.0)
    cap = POL["budget"]["ci_token_per_hour"] - POL["budget"]["ci_token_reserve"]
    runs = 0
    for _ in range(1000):                       # bounded: a broken budget must fail, never hang
        if not b.allow_ci_run()[0]:
            break
        b.spend_ci_run()
        runs += 1
    assert runs == cap // POL["budget"]["ci_calls_per_run"]


def test_budget_resets_each_hour():
    b = d.Budget("o/r", POL, clock=lambda: 3600.0)
    b.spend_rest(100)
    assert d.Budget("o/r", POL, clock=lambda: 3700.0).st["rest"] == 100
    assert d.Budget("o/r", POL, clock=lambda: 7300.0).st["rest"] == 0


# -- the tick, with a fake GitHub ---------------------------------------------------------------------------------------
REQ = ("test (windows-latest)", "test (ubuntu-latest)")


class FakeGH:
    slug = "o/r"

    def __init__(self, prs, checks=None):
        self.prs, self.checks, self.calls = prs, checks or {}, []

    def open_prs(self):
        return [{"number": n, "head": {"ref": f"b{n}", "sha": f"h{n}"}, "labels": []}    # the queue file decides
                for n in self.prs]

    def required(self):
        return REQ

    def check_runs(self, sha):
        c = self.checks.get(sha)
        return [{"name": n, "status": "completed", "conclusion": c} for n in REQ] if c else []

    def files(self, n):
        return [f"f{n}.py"]

    def merge(self, n, head):
        self.calls.append(("merge", n))
        return True, ""

    def close(self, n, why):
        self.calls.append(("close", n))

    def comment(self, n, body):
        self.calls.append(("comment", n))

    def queue_label(self, n, add, name=None):
        self.calls.append(("label", n, add, name))

    def create_pr(self, branch, title, body):
        self.calls.append(("pr", branch))
        return 900 + len([c for c in self.calls if c[0] == "pr"]), ""


def builder(repo, members, base, name, push):
    return {"ok": True, "branch": name, "head": "bh-" + name, "members": members, "left": []}


def pred(files):
    return {"wall_s": 200, "slots": {"windows": 5, "linux": 5}}


def run(gh, now=10**6, **kw):
    return d.tick(".", gh=gh, now=now, builder=builder, predictor=pred, conflicts=lambda ms: {}, notify=lambda m: None, **kw)


def test_tick_builds_a_batch_from_the_queue_then_merges_it_green():
    gh = FakeGH([1, 2])
    d.enqueue("o/r", [1, 2], None, now=1)
    r = run(gh)
    assert r["state"] == "built" and r["built"]["members"] == [1, 2] and r["built"]["base"] == "main"
    gh.checks[r["built"]["head"]] = "success"
    r2 = run(gh, now=10**6 + 600)
    assert r2["merged"] == [1, 2] and ("merge", r["built"]["pr"]) in gh.calls
    assert d.load_queue("o/r")["prs"] == {}


def test_a_failed_pr_create_retries_the_same_pushed_branch_never_a_second_build():
    """A GitHub error on PR create (a real run, 2026-12-10) left a pushed branch and no PR: the next tick opens it."""
    gh = FakeGH([1, 2])
    ok = gh.create_pr
    gh.create_pr = lambda *a: (gh.calls.append(("pr-err",)) or (None, "GraphQL: Something went wrong"))
    d.enqueue("o/r", [1, 2], None, now=1)
    r = run(gh)
    st = json.loads((d.home("o/r") / "state.json").read_text(encoding="utf-8"))
    assert r["state"] == "pr-failed" and st["stack"] == [] and st["unopened"]["members"] == [1, 2]
    builds = []
    gh.create_pr = ok
    r2 = d.tick(".", gh=gh, now=10**6 + 60, predictor=pred, conflicts=lambda ms: {}, notify=lambda m: None,
                builder=lambda *a, **k: builds.append(1) or builder(*a, **k))
    assert builds == [] and r2["state"] == "built"
    assert r2["built"]["members"] == [1, 2] and r2["built"]["branch"] == st["unopened"]["branch"]
    assert [c for c in gh.calls if c[0] == "pr"] == [("pr", r2["built"]["branch"])]


def test_next_batch_is_stacked_on_the_one_in_flight():
    gh = FakeGH([1, 2, 3, 4])
    d.enqueue("o/r", [1, 2], None, now=1)
    first = run(gh)["built"]
    d.enqueue("o/r", [3, 4], None, now=2)
    second = run(gh, now=10**6 + 60)["built"]
    assert second["base"] == first["branch"] and second["members"] == [3, 4]


def test_red_batch_holds_only_the_culprit_and_the_rest_comes_back():
    gh = FakeGH([1, 2, 3])
    d.enqueue("o/r", [1, 2, 3], None, now=1)
    b = run(gh)["built"]
    gh.checks[b["head"]] = "failure"
    r = d.tick(".", gh=gh, now=10**6 + 600, builder=builder, predictor=pred, conflicts=lambda ms: {},
               notify=lambda m: None, culprit_finder=lambda repo, gh_, b_: {"state": "culprit", "pr": 2, "how": "t"})
    assert r["held"] == [2]
    assert ("comment", 2) in gh.calls and ("label", 2, True, d.CULPRIT_LABEL) in gh.calls
    assert ("comment", 1) not in gh.calls
    assert r["built"]["members"] == [1, 3]                      # the rest proceed at once


def test_held_culprit_comes_back_when_its_head_changes():
    gh = FakeGH([1, 2, 3])
    d.enqueue("o/r", [1, 2, 3], None, now=1)
    b = run(gh)["built"]
    gh.checks[b["head"]] = "failure"
    d.tick(".", gh=gh, now=10**6 + 600, builder=builder, predictor=pred, conflicts=lambda ms: {},
           notify=lambda m: None, culprit_finder=lambda *a: {"state": "culprit", "pr": 2})
    gh.open_prs_orig = gh.open_prs
    gh.open_prs = lambda: [dict(p, head={"ref": p["head"]["ref"], "sha": p["head"]["sha"] + ("x" if p["number"] == 2 else "")})
                           for p in gh.open_prs_orig()]
    r = run(gh, now=10**6 + 1200)
    assert any("#2 released" in n for n in r["notes"])


def test_unexplained_red_starts_a_ci_bisect_and_a_green_probe_merges():
    gh = FakeGH([1, 2, 3, 4])
    d.enqueue("o/r", [1, 2, 3, 4], None, now=1)
    b = run(gh)["built"]
    gh.checks[b["head"]] = "failure"
    r = d.tick(".", gh=gh, now=10**6 + 600, builder=builder, predictor=pred, conflicts=lambda ms: {},
               notify=lambda m: None, culprit_finder=lambda *a: {"state": "unexplained"})
    assert r["built"]["members"] == [1, 2]                      # the probe: first half of the suspects
    assert r["built"]["slots"] == {"windows": 5, "linux": 5} and r["built"]["pred_s"] == 200   # a probe counts too
    gh.checks[r["built"]["head"]] = "success"
    r2 = run(gh, now=10**6 + 1200)
    assert r2["merged"] == [1, 2]


def test_conflicting_pr_is_serialized_not_batched():
    gh = FakeGH([1, 2, 3])
    d.enqueue("o/r", [1, 2, 3], None, now=1)
    r = d.tick(".", gh=gh, now=10**6, builder=builder, predictor=pred, notify=lambda m: None,
               conflicts=lambda ms: {(1, 3): ["x.py"]})
    assert r["built"]["members"] == [1, 2] and any("#3 conflicts with #1" in n for n in r["notes"])


def test_another_dispatchers_batch_means_watch_only():
    gh = FakeGH([1, 2])
    orig = gh.open_prs
    gh.open_prs = lambda: orig() + [{"number": 50, "head": {"ref": "night/dispatch-x-1", "sha": "z"}, "labels": []}]
    d.enqueue("o/r", [1, 2], None, now=1)
    r = run(gh)
    assert r["built"] is None and any("only watches" in n for n in r["notes"])


def test_budget_hold_stops_the_tick_before_any_call():
    class Broke(FakeGH):
        def open_prs(self):
            raise d.Held("no budget")
    r = run(Broke([1]))
    assert r["state"] == "budget-hold" and not r["ok"]


def test_board_is_what_sessions_read():
    gh = FakeGH([1, 2])
    d.enqueue("o/r", [1, 2], None, now=1)
    b = run(gh)["built"]
    s = d.status("o/r", 1)
    assert s["where"] == f"in batch #{b['pr']} (pending)"
    assert d.status("o/r", 77)["where"] == "not queued"


def test_a_red_batch_reads_the_file_lists_stored_by_the_prediction():
    """G19.69: _predict_rows stored each PR's files; the culprit search asks GitHub only for a PR with none stored."""
    asked = []

    class GH:
        def files(self, pr):
            asked.append(pr)
            return [f"f{pr}.py"]

    st = {"files": {"7@abc": {"files": ["a.py"], "pred": {}}}}
    assert d._member_files(GH(), st, 7) == ["a.py"] and asked == []
    assert d._member_files(GH(), st, 8) == ["f8.py"] and asked == [8]
    assert d._member_files(GH(), None, 9) == ["f9.py"]
