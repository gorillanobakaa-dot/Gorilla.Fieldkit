"""G19.476: the next batch is built while the last one is tested; nothing merges that was not tested on what main is."""
from fieldkit.method import batch

from tests.test_batch import POL, git, world  # noqa: F401  (the fake GitHub and its fixture)


def _tested_batch(w):
    """Batch A of PRs 1 and 2 is open and being tested; PRs 3 and 4 turn green meanwhile."""
    gh, repo = w["gh"], w["repo"]
    w["pr"](1, "feat/a", card="a.txt")
    w["pr"](2, "feat/b", card="b.txt")
    c = batch.collect(gh, POL)
    b = batch.build(repo, c["take"], pol=POL, push=w["push"])
    title = f"batch {b['branch'].split('/')[-1]}: 2 PRs"
    n, _ = gh.create_pr(b["branch"], "main", title, "")
    gh.prs_[n]["title"] = title                             # the fake leaves it out; is_batch_pr reads it
    batch.note_opened(repo, n, b["branch"], b["members"])
    for i, c_ in ((3, "c"), (4, "d")):
        w["pr"](i, f"feat/{c_}", card=f"{c_}.txt")
    return n, b

RUN = dict(POL, branch="night/batch-run-{stamp}")        # the run's branch never shares a second's name with A


def _no_build(*a, **k):
    raise AssertionError("the batch was built again")


def _spy(built):
    def spy(*a, **k):
        built.append(1)
        return batch.build(*a, **k)
    return spy


def test_next_batch_is_built_during_the_test_and_sent_at_once_when_main_is_the_tested_tree(world):
    w, gh, repo = world, world["gh"], world["repo"]
    n, b = _tested_batch(w)
    before = set(gh.prs_)
    r = batch.prepare_next(repo, gh, POL, push=w["push"])
    assert r["state"] == "prepared" and sorted(r["members"]) == [3, 4], r
    assert set(gh.prs_) == before, "preparing opens no pull request"
    assert batch.prepare_next(repo, gh, POL, push=w["push"])["state"] == "already-prepared"
    gh.merge(n, b["head"])                                  # the tested batch merged: main is its tree
    out = batch.run(repo, gh, pol=RUN, push=w["push"], builder=_no_build, waiter=lambda m: {"ok": True})
    assert out["ok"] and sorted(out["merged"]) == [3, 4], out
    assert batch.prepared_row(repo) is None


def test_a_red_tested_batch_throws_the_prepared_one_away_and_it_is_built_again(world):
    w, gh, repo = world, world["gh"], world["repo"]
    n, b = _tested_batch(w)
    batch.prepare_next(repo, gh, POL, push=w["push"])
    assert batch.prepared_row(repo)
    gh.ci[n] = "red"
    assert batch._open_batch(repo, gh, POL) == ""
    assert batch.prepared_row(repo) is None, "a red first batch discards the prepared one"
    built = []
    out = batch.run(repo, gh, pol=RUN, push=w["push"], builder=_spy(built), waiter=lambda m: {"ok": True})
    assert built and out["ok"], out


def test_main_that_is_not_the_tested_tree_discards_the_prepared_batch(world):
    w, gh, repo = world, world["gh"], world["repo"]
    n, b = _tested_batch(w)
    batch.prepare_next(repo, gh, POL, push=w["push"])
    git(w["bare"], "update-ref", "refs/heads/main", gh.head("feat/c"))    # main moved to what A's test never saw
    gh.prs_[n]["state"] = "CLOSED"
    built = []
    batch.run(repo, gh, pol=RUN, push=w["push"], builder=_spy(built), waiter=lambda m: {"ok": True})
    assert built, "prepared on a tree main does not have: built again"
    assert any(x["kind"] == "prepared-dropped" for x in batch.read_journal(repo))
