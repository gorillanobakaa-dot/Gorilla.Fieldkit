"""A pull request that is red only because main is red waits for main: no model, no comment, no alarm (2026-12-22)."""
import pytest

from fieldkit.lifecycle import keeper
from fieldkit.mandate import mandate
from fieldkit.method import mainred

NOW, ONE = 1_800_000_000.0, "tests/test_a.py::test_one"
RULES = {"every_min": 5, "hours": 24, "rules": {"red_fix": {"enabled": True, "plan": "G15.4"}, "batch_join": {"enabled": True, "run": False}}}


class Port:
    def __init__(self, log):
        self.log, self.updated, self.comments, self.counted, self.ok, self.reads = log, [], [], [], True, 0

    def parked(self, branch): return False
    def own_red_heads(self, branch): return []
    def count_red(self, branch): self.counted.append(branch)
    def comment(self, n, body): self.comments.append(n); return True, ""
    def failed_log(self, sha): self.reads += 1; return self.log

    def update_branch(self, n, head):
        self.updated.append((n, head))
        return self.ok, "" if self.ok else "merge conflict"


@pytest.fixture
def quiet(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    from fieldkit.method import batchwatch
    monkeypatch.setattr(batchwatch, "decide", lambda prs, **kw: {"behind": [], "waiting": [], "action": "none", "why": ""})
    monkeypatch.setattr(batchwatch, "observe", lambda *a, **kw: None)


def _round(p, st, main, head="a1", now=NOW):
    """One round of the two rules that look at a red pull request. -> (what they did, what they would wake a model for)."""
    st["main"] = {"state": main}
    pr = {"number": 7, "headRefOid": head, "headRefName": "fix/x", "isDraft": False, "mergeStateStatus": "BLOCKED",
          "autoMergeRequest": {"by": "x"}}
    ctx = {"prs": [pr], "ci": lambda sha: ("red", ""), "now": now, "stamp": "s", "led": {}, "wake": []}
    acts = keeper.rule_batch_join(p, RULES["rules"]["batch_join"], st, ctx) + keeper.rule_red_fix(p, RULES["rules"]["red_fix"], st, ctx)
    return [a["what"] for a in acts], [w["key"] for w in ctx["wake"]]


def _state():
    return {"done": {}, "main_failed": {"m1": [ONE]}, "wake": {}, "woken": {}}


def test_red_only_by_main_waits_and_needs_no_model(quiet):
    p, st = Port([f"FAILED {ONE} - x"]), _state()
    said, woken = _round(p, st, "red")
    assert len(said) == 1 and "waits for main" in said[0]
    assert woken == [] and p.comments == [] and p.counted == [] and p.updated == []
    assert _round(p, st, "red", now=NOW + 300) == ([], []), "said once, not every round"
    assert p.reads == 1, "the log of one head is read once"


def test_a_green_main_updates_it_once_and_a_second_red_is_its_own(quiet):
    p, st = Port([f"FAILED {ONE} - x"]), _state()
    _round(p, st, "red")
    said, woken = _round(p, st, "green")
    assert p.updated == [(7, "a1")] and "updated to the green main" in said[0] and woken == []
    _said, woken = _round(p, st, "green", head="a2")
    assert p.updated == [(7, "a1")], "one update only"
    assert not any(k.startswith("red-unproven") for k in woken), "an unproven red is a job, never a note to Zero"


def test_a_failure_main_does_not_have_is_never_held(quiet):
    p, st = Port([f"FAILED {ONE} - x", "FAILED tests/test_b.py::test_own - x"]), _state()
    _said, woken = _round(p, st, "red")
    assert p.counted == ["fix/x"] and not any(k.startswith("red-unproven") for k in woken) and p.updated == []


def test_an_update_that_fails_goes_the_usual_way(quiet):
    p, st = Port([f"FAILED {ONE} - x"]), _state()
    p.ok = False
    said, woken = _round(p, st, "green")
    assert any("FAILED (merge conflict)" in s for s in said) and not any(k.startswith("red-unproven") for k in woken)


def test_a_log_that_names_nothing_yet_is_read_again():
    st, r = {}, {"state": "red", "newest_red": "m1"}
    p = Port(["the run is still going"])
    mainred._remember_failures(p, r, st)
    assert st["main_failed"] == {}, "an empty answer is not remembered for good"
    p.log = [f"FAILED {ONE} - x"]
    mainred._remember_failures(p, r, st)
    assert st["main_failed"] == {"m1": [ONE]}


def test_a_refused_branch_name_comes_with_its_rename():
    ok, why = mandate.branch_ok({"push": ["feat/*", "fix/*"]}, "repair/pr2347")
    assert not ok and "git branch -m repair/pr2347 fix/repair-pr2347" in why
    assert mandate.branch_ok({"push": ["feat/*", "fix/*"]}, "fix/repair-pr2347")[0]
