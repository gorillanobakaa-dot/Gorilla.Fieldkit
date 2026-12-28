"""The merge train (owner, 2026-12-14): in a train repository `ship push --auto` labels the PR, the keeper starts
`batch run`, one ready PR goes alone, several go together, a red batch is split on CI until the bad PR is alone."""
import pytest

from fieldkit.method import batch, batchwatch, ship, train

from test_batch import POL, FakeGH, make_red_world, no_parked, red_waiter, world  # noqa: F401
from test_ship_auto import SHA, Gh, pusher

LABEL = [{"name": "train"}]
TRAIN = dict(POL, train={"label": "train", "repos": ["o/r"]})


def test_train_on_only_for_listed_repositories_and_the_off_switch(monkeypatch):
    monkeypatch.delenv("FIELDKIT_TRAIN", raising=False)
    assert batch.train_on("O/R", TRAIN) and not batch.train_on("o/other", TRAIN)
    assert batch.train_on("any/repo", dict(POL, train={"repos": ["*"]}))
    assert not batch.train_on("o/r", POL)
    monkeypatch.setenv("FIELDKIT_TRAIN", "off")
    assert not batch.train_on("o/r", TRAIN)


def test_the_shipped_policy_runs_the_train_on_fieldkit_with_no_small_cap():
    pol = batch.policy()
    assert "gorillanobakaa-dot/Gorilla.Fieldkit" in pol["train"]["repos"] and pol["max"] >= 1000


@pytest.mark.parametrize("on", [True, False])
def test_ship_push_auto_labels_in_a_train_repository_instead_of_auto_merge(monkeypatch, on):
    monkeypatch.setattr(batch, "train_on", lambda slug, pol=None: on)
    monkeypatch.setattr(batch, "keeper_runs_train", lambda slug, root=None: True)
    declared = []                                   # P54: push --auto declares final; no real checkout or GitHub here
    monkeypatch.setattr(train, "record_pushed", lambda repo, branch, sha: None)
    monkeypatch.setattr(train, "declare", lambda repo, n, gh, sha, rep, on_train=False:
                        declared.append((n, sha, on_train)) or {"ok": True})
    calls = []

    class G(Gh):
        def __call__(self, cmd, **kw):
            if cmd[1:3] in (["label", "create"], ["pr", "edit"]):
                calls.append(cmd[1:])
                return __import__("subprocess").CompletedProcess(cmd, 0, "", "")
            return super().__call__(cmd, **kw)

    gh = G(prs=[{"number": 7, "url": "https://github.com/o/r/pull/7"}])
    r = ship.auto(".", "main", run=gh, pusher=pusher, inbox=lambda *a: None)
    merges = [c[3:] for c in gh.did("pr merge")]
    assert r["ok"] and r["train"] is on
    if on:
        assert ["pr", "edit", "7", "--add-label", "train"] in calls and merges == [["7", "--disable-auto"]]
        assert declared == [(7, SHA, True)]         # it labelled the PR itself: the declaration reads nothing back
    else:
        assert not calls and merges == [["7", "--auto", "--merge", "--match-head-commit", SHA]]
        assert not declared


def test_no_label_while_the_keepers_copy_has_no_train(monkeypatch, tmp_path):
    monkeypatch.delenv("FIELDKIT_TRAIN", raising=False)
    assert not batch.keeper_runs_train("o/r", tmp_path)          # an older copy: no file, or no train in it
    (tmp_path / "fieldkit" / "method").mkdir(parents=True)
    f = tmp_path / "fieldkit" / "method" / "batch.yaml"
    f.write_text("batch: {max: 50}\n", encoding="utf-8")
    assert not batch.keeper_runs_train("o/r", tmp_path)
    f.write_text("batch: {train: {repos: [o/r]}}\n", encoding="utf-8")
    assert batch.keeper_runs_train("o/r", tmp_path)


def test_a_labelled_green_pr_is_collected_without_auto_merge(world):
    w, gh = world, world["gh"]
    w["pr"](1, "feat/a", card="a.txt", auto=False)
    w["pr"](2, "feat/b", card="b.txt", auto=False)
    gh.prs_[1]["labels"] = LABEL
    got = batch.collect(gh, TRAIN, parked=no_parked)
    assert [m["pr"] for m in got["take"]] == [1] and got["left"][0]["pr"] == 2


def test_one_labelled_pr_alone_goes_at_once_and_opens_no_batch(world):
    w, gh = world, world["gh"]
    w["pr"](1, "feat/a", card="a.txt", auto=False)
    gh.prs_[1]["labels"] = LABEL
    r = batch.run(w["repo"], gh, pol=TRAIN, push=w["push"])
    assert r["ok"] and r["state"] == "solo" and gh.auto == [1] and list(gh.prs_) == [1]


def _labelled_red_world(w, n, bad):
    make_red_world(w, n, bad)
    for p in w["gh"].prs_.values():
        p["labels"] = LABEL


def _nobody(log, files, repo, is_green=None):
    return batch.find_culprit(log, files, repo, pol=POL, tests_of_=lambda pr: set())


def test_a_red_no_member_owns_is_split_until_the_bad_pr_is_alone_and_the_rest_merge(world):
    w, gh = world, world["gh"]
    _labelled_red_world(w, 4, 3)
    r = batch.run(w["repo"], gh, pol=TRAIN, push=w["push"], waiter=red_waiter(w), finder=_nobody)
    assert sorted(r["merged"]) == [1, 2, 4], r
    assert [x["pr"] for x in r["unattributed"]] == [3] and not r["dropped"] and not gh.comments


def test_a_dropped_head_is_not_batched_again_until_it_changes(world):
    w, gh = world, world["gh"]
    _labelled_red_world(w, 3, 2)
    batch.journal(w["repo"], "dropped", pr=2, head=gh.head("feat/m2"))
    r = batch.run(w["repo"], gh, pol=TRAIN, push=w["push"], waiter=lambda n: {"ok": True})
    assert r["merged"] == [1, 3] and any(x["pr"] == 2 and "new commit" in x["why"] for x in r["left"])


def test_a_batch_still_running_is_left_open_and_never_blamed(world):
    w, gh = world, world["gh"]
    _labelled_red_world(w, 3, 2)
    r = batch.run(w["repo"], gh, pol=TRAIN, push=w["push"], waiter=lambda n: {"ok": False, "state": "timeout"})
    assert r["state"] == "timeout" and not gh.closed and not r["dropped"]


@pytest.mark.parametrize("ci,state,closed", [("pending", "waiting", False), ("red", "merged", True)])
def test_an_open_batch_pr_waits_while_queued_and_is_closed_only_when_it_failed(world, ci, state, closed):
    w, gh = world, world["gh"]
    _labelled_red_world(w, 2, 9)
    w["pr"](50, "night/batch-old", card="old.txt", auto=False)
    gh.prs_[50]["title"] = "batch old: 2 PRs"
    gh.ci[50] = ci
    r = batch.run(w["repo"], gh, pol=TRAIN, push=w["push"], waiter=lambda n: {"ok": True})
    assert r["state"] == state and (50 in [c[0] for c in gh.closed]) is closed, r


@pytest.mark.parametrize("states,closed", [(("MERGED", "MERGED"), True), (("MERGED", "OPEN"), False)])
def test_a_batch_whose_members_are_all_in_main_is_closed_and_holds_nobody(world, states, closed):
    """2026-12-24: PR 3140 was merged alone while batch 3148, made of only 3140, still ran: the train waited for it."""
    w, gh = world, world["gh"]
    _labelled_red_world(w, 2, 9)
    w["pr"](50, "night/batch-old", card="old.txt", auto=False)
    gh.prs_[50]["title"] = "batch old: 2 PRs"
    batch.journal(w["repo"], "built", branch="night/batch-old", head="0" * 40, members=[61, 62], left=[])
    gh.ci[50] = "pending"
    for n, state in zip((61, 62), states):
        w["pr"](n, f"feat/x{n}", card=f"x{n}.txt", auto=False)
        gh.prs_[n]["state"] = state
    held = batch._open_batch(w["repo"], gh, TRAIN)
    assert (held == "") is closed and (50 in [c[0] for c in gh.closed]) is closed


@pytest.mark.parametrize("ci", ["pending", "red"])
def test_only_naming_no_open_pr_never_reads_or_closes_the_open_batch(world, ci):
    """G15.15 (2026-12-14, main red e8bfe162): the e2e `ship batch run --only 0` met a real open batch PR, said
    "waiting" (exit 0, main red on both systems), and on a red batch it would have closed it."""
    w, gh = world, world["gh"]
    _labelled_red_world(w, 2, 9)
    w["pr"](50, "night/batch-old", card="old.txt", auto=False)
    gh.prs_[50]["title"] = "batch old: 2 PRs"
    gh.ci[50] = ci
    r = batch.run(w["repo"], gh, pol=TRAIN, push=w["push"], only=[0], waiter=lambda n: {"ok": True})
    assert r["state"] == "nothing-to-batch" and not r["ok"] and not gh.closed and r["collected"] == [], r


def _row(n, auto=False, label=True, state="CLEAN", **kw):
    return dict({"number": n, "headRefName": f"feat/{n}", "headRefOid": f"h{n}", "isDraft": False,
                 "mergeStateStatus": state, "autoMergeRequest": {"x": 1} if auto else None,
                 "labels": LABEL if label else []}, **kw)


def test_one_green_labelled_pr_starts_the_train_without_being_behind(monkeypatch, tmp_path):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    green = lambda sha: True  # noqa: E731
    d = batchwatch.decide([_row(1)], green=green, alive=lambda p: False)
    assert d["action"] == "run" and "alone" in d["why"]
    assert batchwatch.decide([_row(1, auto=True, label=False)], green=green)["action"] == "none"


def test_a_failed_train_batch_never_blocks_the_next_one(monkeypatch, tmp_path):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path))
    old = _row(9, label=False, headRefName="night/batch-1", title="batch 1: 2 PRs")
    kw = {"green": lambda sha: True, "alive": lambda p: False}
    out = batchwatch.decide([_row(1), old], red=lambda sha: False, **kw)   # G19.476: a tested batch is out: the next one is joined now
    assert (out["action"], out["a_head"]) == ("run", "h9")
    out = batchwatch.decide([_row(1), old], red=lambda sha: sha == "h9", **kw)   # a failed batch blocks nothing
    assert out["action"] == "run" and "a_head" not in out
    job = dict(old, title="my own job PR")                       # a batch branch of any title reads as a tested batch, red or not
    out = batchwatch.decide([_row(1), job], red=lambda sha: True, **kw)
    assert (out["action"], out["a_head"]) == ("run", "h9")


def test_a_push_creates_the_label_only_when_adding_it_failed(monkeypatch):
    monkeypatch.setattr(batch, "train_on", lambda slug, pol=None: True)
    monkeypatch.setattr(batch, "keeper_runs_train", lambda slug, root=None: True)
    monkeypatch.setattr(train, "record_pushed", lambda repo, branch, sha: None)
    monkeypatch.setattr(train, "declare", lambda repo, n, gh, sha, rep, on_train=False: {"ok": True})
    seen = {"label": []}
    sp = __import__("subprocess")

    class G(Gh):
        def __call__(self, cmd, **kw):
            if cmd[1:3] == ["label", "create"]:
                seen["label"].append("create")
                return sp.CompletedProcess(cmd, 0, "", "")
            if cmd[1:3] == ["pr", "edit"]:
                seen["label"].append("edit")
                return sp.CompletedProcess(cmd, 0 if seen["exists"] or "create" in seen["label"] else 1, "", "no label")
            return super().__call__(cmd, **kw)

    for exists, want in ((True, ["edit"]), (False, ["edit", "create", "edit"])):
        seen.update(label=[], exists=exists)
        gh = G(prs=[{"number": 7, "url": "https://github.com/o/r/pull/7"}])
        assert ship.auto(".", "main", run=gh, pusher=pusher, inbox=lambda *a: None)["ok"]
        assert seen["label"] == want
