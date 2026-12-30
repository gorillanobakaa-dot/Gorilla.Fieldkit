import time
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
    assert r["pr"] and set(gh.prs_) - before == {r["pr"]} and gh.prs_[r["pr"]]["isDraft"], "B is open at once, as a draft"
    assert not gh.prs_[r["pr"]]["autoMergeRequest"], "a draft bundle has no auto-merge: it cannot merge by itself"
    assert batch.prepare_next(repo, gh, POL, push=w["push"])["state"] == "already-prepared"
    gh.merge(n, b["head"])                                  # the tested batch merged: main is its tree
    out = batch.run(repo, gh, pol=RUN, push=w["push"], builder=_no_build, waiter=lambda m: {"ok": True})
    assert out["ok"] and sorted(out["merged"]) == [3, 4], out
    assert batch.prepared_row(repo) is None


class _Held:
    """A lock another process holds for `n` looks."""

    def __init__(self, n):
        self.n, self.released = n, 0

    def take(self):
        self.n -= 1
        return self.n < 0

    def release(self):
        self.released += 1


def test_g19_495_a_run_waits_for_the_preparer_and_sends_its_batch(world, monkeypatch):
    """The tested batch merged while the next one was still being prepared: the run waits for the preparer to end and
    sends the prepared batch; it does not build a second one."""
    w, gh, repo = world, world["gh"], world["repo"]
    n, b = _tested_batch(w)
    assert batch.prepare_next(repo, gh, POL, push=w["push"])["state"] == "prepared"
    gh.merge(n, b["head"])
    lock, slept, row = _Held(2), [], batch.prepared_row
    # the preparer writes its row only when it ends, during the second wait
    monkeypatch.setattr(batch, "prepared_row", lambda repo: row(repo) if len(slept) == 2 else None)
    preparer_works = slept.append
    real = batch.preparer_ended
    monkeypatch.setattr(batch, "preparer_ended", lambda repo, sleep: real(repo, sleep, lock))
    out = batch.run(repo, gh, pol=RUN, push=w["push"], builder=_no_build, waiter=lambda m: {"ok": True},
                    sleep=preparer_works)
    assert out["ok"] and sorted(out["merged"]) == [3, 4], out
    assert len(slept) == 2 and lock.released == 1, (slept, lock.released)
    assert [r["waits"] for r in batch.read_journal(repo) if r["kind"] == "waited-for-preparer"] == [2]
    monkeypatch.setattr(batch, "prepared_row", row)
    assert batch.prepared_row(repo) is None, "the prepared batch was sent, its row is used up"


def test_g19_495_no_preparer_no_wait_and_the_lock_is_given_back(world):
    repo, slept = world["repo"], []
    assert batch.preparer_ended(repo, slept.append) == 0 and slept == []
    from fieldkit.core import oslock
    again = oslock.FileLock(batch.mp.state_dir(repo) / batch.PREPARE_LOCK)
    assert again.take(), "the run kept the preparer's lock"
    again.release()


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


def test_the_preparer_builds_in_a_clone_of_its_own(world):
    w, gh, repo = world, world["gh"], world["repo"]
    _tested_batch(w)
    batch.prepare_next(repo, gh, POL, push=w["push"])
    work = batch.prepared_row(repo)["work"]
    assert work.endswith(batch.PREPARE_CLONE) and "batch-clone" != work.replace("\\", "/").split("/")[-1]


def test_a_member_dropped_at_its_head_is_not_prepared(world):
    w, gh, repo = world, world["gh"], world["repo"]
    _tested_batch(w)
    batch.journal(repo, "dropped", pr=3, head=gh.head("feat/c"))
    assert gh.head("feat/c") and sorted(batch.prepare_next(repo, gh, POL, push=w["push"])["members"]) == [4]


def test_a_prepared_branch_that_cannot_be_checked_out_is_dropped_and_the_batch_built_again(world):
    w, gh, repo = world, world["gh"], world["repo"]
    n, b = _tested_batch(w)
    x = batch.prepare_next(repo, gh, POL, push=w["push"])
    git(w["bare"], "update-ref", "-d", f"refs/heads/{x['branch']}")           # the branch is gone from GitHub
    git(batch.prepared_row(repo)["work"], "update-ref", "-d", f"refs/remotes/origin/{x['branch']}")
    gh.merge(n, b["head"])
    built = []
    out = batch.run(repo, gh, pol=RUN, push=w["push"], builder=_spy(built), waiter=lambda m: {"ok": True})
    assert built and out["ok"], out
    assert any(r["kind"] == "prepared-dropped" for r in batch.read_journal(repo))


def test_a_red_batch_found_inside_run_drops_the_prepared_one(world):
    w, gh, repo = world, world["gh"], world["repo"]
    n, b = _tested_batch(w)
    batch.prepare_next(repo, gh, POL, push=w["push"])
    gh.prs_[n]["state"] = "CLOSED"
    gh.merge(n, b["head"])
    rows = []
    real = batch.drop_prepared
    batch.drop_prepared = lambda r, why, gh=None: rows.append(why) or real(r, why, gh)
    try:
        batch.run(repo, gh, pol=RUN, push=w["push"], waiter=lambda m: {"ok": False, "state": "red", "log": []},
                  finder=lambda *a: {"state": "infra", "why": "runner"})
    finally:
        batch.drop_prepared = real
    assert "the tested batch was red by the runner" in rows, rows     # not `"red" in r`: "prepared" has it too


def test_g19_569_a_batch_in_tests_is_kept_when_a_change_of_another_turns_green(world):
    """2026-12-30: 6 of 10 second batches were closed in their tests for one more green change and began again."""
    w, gh, repo = world, world["gh"], world["repo"]
    n, b = _tested_batch(w)
    first = batch.prepare_next(repo, gh, POL, push=w["push"])
    w["pr"](5, "feat/e", card="e.txt")                      # green while both batches are in tests
    assert batch.prepare_next(repo, gh, POL, push=w["push"]) == {"state": "already-prepared", "branch": first["branch"]}
    assert gh.prs_[first["pr"]]["state"] == "OPEN", "its tests go on"
    gh.merge(n, b["head"])
    out = batch.run(repo, gh, pol=RUN, push=w["push"], waiter=lambda m: {"ok": True})
    assert out["rounds"][0]["pr"] == first["pr"] and {3, 4} <= set(out["merged"]), out


def test_g19_569_a_new_head_of_a_member_ends_the_batch_in_tests():
    have = {"a_head": "A", "pr": 7, "members": [{"pr": 3, "head": "a"}], "tried": [[3, "a"]]}
    a = {"headRefOid": "A"}
    assert batch._prepared_holds(have, a, [{"pr": 3, "head": "a"}, {"pr": 9, "head": "c"}]), "9 goes into the next batch"
    assert not batch._prepared_holds(have, a, [{"pr": 3, "head": "b"}]), "it tests an old version of 3"
    assert not batch._prepared_holds(have, {"headRefOid": "B"}, []), "it stands on another batch"
    assert not batch._prepared_holds(dict(have, pr=None), a, [{"pr": 9, "head": "c"}]), "not in tests yet: built again"


def test_g19_569_with_every_test_place_taken_the_ready_batch_waits_and_takes_late_changes(world, monkeypatch):
    """2026-12-30 09:37 to 09:51: the third batch was built four times and thrown away three times; it could not open."""
    w, gh, repo = world, world["gh"], world["repo"]
    monkeypatch.setattr(batch, "_in_tests", lambda gh: batch.BUNDLES_IN_TESTS)
    n, b = _tested_batch(w)
    first = batch.prepare_next(repo, gh, POL, push=w["push"])
    assert first["state"] == "prepared" and not first["pr"], first
    w["pr"](5, "feat/e", card="e.txt")
    assert batch.prepare_next(repo, gh, POL, push=w["push"]) == {"state": "already-prepared", "branch": first["branch"]}
    gh.merge(n, b["head"])
    out = batch.run(repo, gh, pol=RUN, push=w["push"], builder=_no_build, waiter=lambda m: {"ok": True})
    assert out["ok"] and sorted(out["merged"]) == [3, 4, 5], out


def test_g19_569_a_full_door_still_ends_the_batch_for_a_new_head_of_its_member():
    have = {"a_head": "A", "members": [{"pr": 3, "head": "a"}], "tried": [[3, "a"]]}
    a, full = {"headRefOid": "A"}, lambda: True
    assert batch._prepared_holds(have, a, [{"pr": 3, "head": "a"}, {"pr": 9, "head": "c"}], full)
    assert not batch._prepared_holds(have, a, [{"pr": 3, "head": "b"}], full), "it holds an old version of 3"
    assert batch._prepared_holds(have, a, [{"pr": 3, "head": "a"}], lambda: 1 / 0), "nothing new: GitHub is not asked"


def test_g19_498_the_prepared_batch_is_built_again_when_more_turned_green(world, monkeypatch):
    """Built once, the next batch left out every change that turned green after it: those waited two rounds. This is the
    batch that is not in tests yet (no draft pull request); one in tests is kept (the test above)."""
    w, gh, repo = world, world["gh"], world["repo"]
    monkeypatch.setattr(batch, "_open_prepared", lambda *a: 0)
    n, b = _tested_batch(w)
    assert sorted(batch.prepare_next(repo, gh, POL, push=w["push"])["members"]) == [3, 4]
    w["pr"](5, "feat/e", card="e.txt")                      # green while batch A is still tested
    r = batch.prepare_next(repo, gh, POL, push=w["push"])
    assert r["state"] == "prepared" and sorted(r["members"]) == [3, 4, 5], r
    assert r["branch"].endswith("-next2"), r                # a name of its own: built within the same minute
    assert batch.prepare_next(repo, gh, POL, push=w["push"])["state"] == "already-prepared"
    gh.merge(n, b["head"])
    out = batch.run(repo, gh, pol=RUN, push=w["push"], builder=_no_build, waiter=lambda m: {"ok": True})
    assert out["ok"] and sorted(out["merged"]) == [3, 4, 5], out


def test_g19_498_a_member_that_was_tried_never_builds_the_batch_again():
    have = {"members": [{"pr": 3, "head": "a"}], "tried": [[3, "a"], [9, "c"]]}      # 9 was left out: a conflict
    green = [{"pr": 3, "head": "a"}, {"pr": 9, "head": "c"}]
    assert batch.turned_green_since(have, green) == []
    assert batch.turned_green_since(have, green + [{"pr": 9, "head": "d"}]) == [(9, "d")]      # a new head is a new try
    assert batch.turned_green_since({"members": [{"pr": 3, "head": "a"}]}, green) == [(9, "c")]  # a row of before the repair


def test_g19_507_a_red_tested_batch_still_gets_its_next_batch_prepared_on_main(world):
    w, gh, repo = world, world["gh"], world["repo"]
    n, b = _tested_batch(w)
    gh.ci[n] = "red"
    r = batch.prepare_next(repo, gh, POL, push=w["push"])
    assert r["state"] == "prepared" and sorted(r["members"]) == [3, 4], r
    assert batch.prepared_row(repo)["a_head"] == batch.mp.rev(repo, "refs/remotes/origin/main")
    assert batch._open_batch(repo, gh, POL) == ""
    assert batch.prepared_row(repo), "a batch prepared on main outlives the red one"


def test_g19_569_left_out_files_are_counted_per_day_and_told_once():
    day = time.strftime("%Y-%m-%d")
    rows = [{"kind": "left-out", "at": day + " 10:00:00", "files": ["a.yaml"]}] * 5 + [
        {"kind": "left-out", "at": "2020-01-01 10:00:00", "files": ["a.yaml"]}, {"kind": "left-out", "at": day + " 1:00:00", "files": ["b"]}]
    assert batch.left_out_by_file(rows) == {"a.yaml": 5, "b": 1}
    said = []
    assert batch.tell_shared_files(".", rows, tell=lambda t: said.append(t) or False) == ["a.yaml"] and len(said) == 1


def test_g19_569_next_bundle_is_opened_while_the_first_is_on_ci_and_only_two_are_in_tests(world):
    """Step 1 and 3: B (built on A's branch) has its pull request open beside A's; a third is never opened."""
    w, gh, repo = world, world["gh"], world["repo"]
    n, b = _tested_batch(w)
    r = batch.prepare_next(repo, gh, POL, push=w["push"])
    assert r["pr"] and gh.prs_[r["pr"]]["headRefName"] == r["branch"] and gh.prs_[n]["state"] == "OPEN"
    assert batch.prepared_row(repo)["pr"] == r["pr"]
    assert batch._open_prepared(repo, gh, POL, "main", in_tests=batch.BUNDLES_IN_TESTS) == 0
    assert batch._open_batch(repo, gh, POL) != "", "A is still the open batch; the draft is not"


def test_g19_569_a_red_first_bundle_closes_the_next_one_and_it_is_rebuilt_unmerged(world):
    """Step 2: A turns red -> B (draft, tested on A) is closed, never merged; its members are built again."""
    w, gh, repo = world, world["gh"], world["repo"]
    n, b = _tested_batch(w)
    pr_b = batch.prepare_next(repo, gh, POL, push=w["push"])["pr"]
    gh.ci[n] = "red"
    assert batch._open_batch(repo, gh, POL) == ""
    assert gh.prs_[pr_b]["state"] == "CLOSED" and pr_b not in gh.merged
    assert batch.prepared_row(repo) is None
    assert any(x["kind"] == "prepared-dropped" and x.get("pr") == pr_b for x in batch.read_journal(repo))


def test_g19_569_after_a_merged_the_draft_is_made_ready_and_merged_without_a_second_build(world):
    w, gh, repo = world, world["gh"], world["repo"]
    n, b = _tested_batch(w)
    pr_b = batch.prepare_next(repo, gh, POL, push=w["push"])["pr"]
    gh.merge(n, b["head"])
    out = batch.run(repo, gh, pol=RUN, push=w["push"], builder=_no_build, waiter=lambda m: {"ok": True})
    assert out["ok"] and sorted(out["merged"]) == [3, 4] and out["rounds"][0]["pr"] == pr_b, out
    assert not gh.prs_[pr_b]["isDraft"]


def test_a_prepared_branch_at_another_head_is_dropped_not_raised(world):
    """The pull request is open and the branch is there, but not at the prepared head: dropped, the run goes on."""
    w, gh, repo = world, world["gh"], world["repo"]
    _tested_batch(w)
    batch.prepare_next(repo, gh, POL, push=w["push"])
    x = dict(batch.prepared_row(repo), head="0" * 40)
    assert batch._checked_out(repo, x, gh) is False
    assert batch.prepared_row(repo) is None
    assert any("cannot be used" in (r.get("why") or "") for r in batch.read_journal(repo) if r["kind"] == "prepared-dropped")


def test_g19_569_a_draft_next_bundle_alone_never_makes_the_run_wait(world):
    """A merged; only the draft B is open, named like a batch: it is not the tested batch, so nothing waits on it."""
    w, gh, repo = world, world["gh"], world["repo"]
    n, b = _tested_batch(w)
    r = batch.prepare_next(repo, gh, POL, push=w["push"])
    gh.prs_[r["pr"]]["title"] = f"batch {r['branch'].split('/')[-1]}: 2 PRs"   # the fake leaves it out
    gh.merge(n, b["head"])
    assert batch.is_batch_pr(gh.prs_[r["pr"]]) and gh.prs_[r["pr"]]["isDraft"]
    assert batch._open_batch(repo, gh, POL) == ""
