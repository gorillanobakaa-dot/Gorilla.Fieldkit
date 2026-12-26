"""G17.110: the one-at-a-time train buys no branch update for a red head, and the keeper starts no train for a PR that is
still the merge train's. Read from .git/fieldkit/train.json on 2026-12-23: 8 branch updates in one run, 5 of them on
PRs that were red before and red after, each a whole PR run and a moved head under the PR's repair job."""
import pytest

from fieldkit.lifecycle import keeper
from fieldkit.method import train
from tests.test_lifecycle_keeper import NOW
from tests.test_train_by_itself import TCFG, TFake, ready

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

HEAD, BASE_NOW, FORK = "a" * 40, "b" * 40, "c" * 40
OWN = ["FAILED tests/test_mine.py::test_x - AssertionError"]
MAINS = ["FAILED tests/test_mains.py::test_y - AssertionError"]


class GH:
    """GitHub as far as the red question reads it."""

    def __init__(self, head="red", main="green", head_log=MAINS, fork_log=MAINS):
        self.ci = {HEAD: head, BASE_NOW: main}
        self.logs = {HEAD: head_log, FORK: fork_log}
        self.updates = []

    def ci_state(self, sha): return self.ci.get(sha, "green"), f"fake {self.ci.get(sha, 'green')}"
    def merge_base(self, base, head): return FORK
    def base_head(self, base="main"): return BASE_NOW
    def failed_log(self, sha, lines=30): return list(self.logs.get(sha, []))
    def failed_checks(self, sha): return set()
    def pr(self, n): return {"number": n, "headRefOid": HEAD, "state": "OPEN"}

    def update_branch(self, n, head):
        self.updates.append(n)
        return True, "updated"


def test_a_green_or_pending_head_may_be_updated():
    assert train.red_stays(GH(head="green"), HEAD, "main") == ""
    assert train.red_stays(GH(head="pending", head_log=OWN, main="red"), HEAD, "main") == ""


def test_a_red_head_with_its_own_failure_stays():
    why = train.red_stays(GH(head_log=OWN), HEAD, "main")
    assert why.startswith(f"its CI is red at {HEAD[:10]}") and "no branch update" in why


def test_mains_old_red_is_updated_once_main_is_green():
    assert train.red_stays(GH(), HEAD, "main") == ""


def test_mains_red_stays_while_main_is_still_red():
    assert "no branch update" in train.red_stays(GH(main="red"), HEAD, "main")


def test_a_failure_main_did_not_have_at_the_fork_stays():
    assert "no branch update" in train.red_stays(GH(fork_log=[]), HEAD, "main")


def test_unread_github_leaves_the_red_pr_as_it_is():
    gh = GH()
    gh.merge_base = lambda base, head: (_ for _ in ()).throw(RuntimeError("gh: rate limit"))
    assert "no branch update" in train.red_stays(gh, HEAD, "main")
    gh = GH()
    gh.merge_base = lambda base, head: ""
    assert "no branch update" in train.red_stays(gh, HEAD, "main")


@pytest.fixture
def one(monkeypatch):
    log = []
    monkeypatch.setattr(train, "predict", lambda repo, head, base, gens: ("update-api", []))
    monkeypatch.setattr(train, "_git", lambda *a, **k: None)
    monkeypatch.setattr(train, "independent", lambda *a, **k: False)
    monkeypatch.setattr(train, "_log", lambda repo, st, n, what, **kw: log.append((n, what, kw)))

    def run(gh, may_update=lambda repo, branch: (False, "the test stops here")):
        row = {"pr": 9, "branch": "fix/x", "head": HEAD, "declared": True, "base": "main"}
        return train._one(".", gh, row, "main", {}, 60, None, None, None, may_update, None, lambda s: None)
    return run, log


def test_the_train_buys_no_update_for_a_red_pr(one):
    run, log = one
    gh = GH(head_log=OWN)
    r = run(gh, may_update=lambda repo, branch: pytest.fail("a red head was about to be updated"))
    assert gh.updates == [] and not r.get("merged") and "no branch update" in r["why"]
    assert [w for _, w, _ in log] == ["start", "red-left"]


def test_the_train_still_updates_a_pr_that_is_not_red(one):
    run, log = one
    r = run(GH(head="green"))
    assert "outside the mandate: the test stops here" in r["why"]       # it reached the update step
    assert "red-left" not in [w for _, w, _ in log]


def test_the_train_still_updates_a_pr_red_only_from_an_old_main(one):
    run, log = one
    r = run(GH())
    assert "outside the mandate: the test stops here" in r["why"] and "red-left" not in [w for _, w, _ in log]


# -- the keeper starts no train for a PR that is still the merge train's ------------------------------------------------
@pytest.fixture
def tenv(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    monkeypatch.setattr(keeper, "train_wait_s", lambda pr, ctx=None: 2700.0 if pr["number"] != 8 else 0.0)
    return TFake(tmp_path)


def test_no_train_is_started_for_a_pr_inside_the_merge_trains_window(tenv):
    tenv.pr_list = [ready(7, "h1")]
    tenv.ci = {"h1": ("green", "")}
    keeper.tick(tenv, TCFG, NOW)
    keeper.tick(tenv, TCFG, NOW + 2400)                    # 40 of 45 minutes: still the merge train's
    assert tenv.trains == 0


def test_the_train_is_started_once_the_merge_train_did_not_come(tenv):
    tenv.pr_list = [ready(7, "h1")]
    tenv.ci = {"h1": ("green", "")}
    keeper.tick(tenv, TCFG, NOW)
    r = keeper.tick(tenv, TCFG, NOW + 2700)
    assert tenv.trains == 1 and any(a["rule"] == "train_run" and "1 finished PR(s)" in a["what"] for a in r["actions"])


def test_a_pr_the_merge_train_never_takes_starts_the_train_at_once(tenv):
    tenv.pr_list = [ready(7, "h1"), ready(8, "h2")]
    tenv.ci = {"h1": ("green", ""), "h2": ("green", "")}
    r = keeper.tick(tenv, TCFG, NOW)
    assert tenv.trains == 1 and any("1 finished PR(s)" in a["what"] for a in r["actions"])


def test_a_new_head_waits_its_own_window(tenv):
    tenv.pr_list = [ready(7, "h1")]
    tenv.ci = {"h1": ("green", ""), "h2": ("green", "")}
    keeper.tick(tenv, TCFG, NOW)
    tenv.pr_list = [ready(7, "h2")]                        # pushed again at minute 40: the clock starts again
    keeper.tick(tenv, TCFG, NOW + 2400)
    keeper.tick(tenv, TCFG, NOW + 2700)
    assert tenv.trains == 0
    keeper.tick(tenv, TCFG, NOW + 2400 + 2700)
    assert tenv.trains == 1


def test_the_first_seen_list_keeps_only_prs_that_still_wait(tenv):
    st = {}

    def ctx(prs, now):
        return {"prs": prs, "ci": lambda head: ("green", ""), "now": now}
    keeper.rule_train_run(tenv, {}, st, ctx([ready(7, "h1"), ready(9, "h3")], NOW))
    assert sorted(st["train_green"]) == ["7:h1", "9:h3"]
    keeper.rule_train_run(tenv, {}, st, ctx([ready(9, "h3")], NOW + 60))        # 7 merged: its line goes
    assert list(st["train_green"]) == ["9:h3"] and tenv.trains == 0
