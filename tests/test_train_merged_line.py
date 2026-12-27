"""The merge train's journal: every batch it opened gets its end, whoever ended it.
2026-12-27: batch pull request 3527 merged on GitHub and the journal held no "merged" line; a wait on that line ran 90
minutes. The train wrote the line only when its own wait saw green. A fake GitHub and a temporary journal folder: no
network, no git, no program is started."""
import pytest

from fieldkit.method import batch

from tests.test_batch import POL, world  # noqa: F401 - the fixture: a real small repository and a fake GitHub


class GH:
    """GitHub's word on each pull request; `asked` counts the questions."""

    def __init__(self, states):
        self.states, self.asked = states, []

    def pr(self, n):
        self.asked.append(n)
        state = self.states.get(n)
        return {"state": state, "mergedAt": "2026-12-27T09:00:00Z" if state == "MERGED" else None} if state else {}


@pytest.fixture
def rows(tmp_path, monkeypatch):
    monkeypatch.setattr(batch.mp, "state_dir", lambda repo: tmp_path)
    return lambda: batch.read_journal(".")


def test_a_batch_github_merged_later_gets_its_merged_line_once(rows):
    batch.journal(".", "opened", pr=3527, branch="night/batch-1", members=[11, 12])
    gh = GH({3527: "MERGED"})
    wrote = batch.settle_merged(".", gh)
    assert [(x["kind"], x["pr"], x["members"], x["late"]) for x in wrote] == [("merged", 3527, [11, 12], True)]
    assert rows()[-1]["kind"] == "merged" and rows()[-1]["merged_at"] == "2026-12-27T09:00:00Z"
    assert batch.settle_merged(".", gh) == [] and gh.asked == [3527], "a batch with its end is not asked about again"


def test_an_open_batch_gets_no_line_and_is_asked_again(rows):
    batch.journal(".", "opened", pr=7, branch="night/batch-2", members=[1])
    gh = GH({7: "OPEN"})
    assert batch.settle_merged(".", gh) == [] and batch.settle_merged(".", gh) == []
    assert gh.asked == [7, 7] and [x["kind"] for x in rows()] == ["opened"]


def test_a_batch_closed_on_github_gets_its_end_too(rows):
    batch.journal(".", "opened", pr=8, branch="night/batch-3", members=[1])
    gh = GH({8: "CLOSED"})
    wrote = batch.settle_merged(".", gh)
    assert [(x["kind"], x["pr"], x["why"]) for x in wrote] == [("closed-batch", 8, "closed on GitHub")]
    assert batch.settle_merged(".", gh) == [] and gh.asked == [8]


def test_a_batch_the_train_merged_itself_is_not_asked_about(rows):
    batch.journal(".", "opened", pr=9, branch="night/batch-4", members=[1])
    batch.journal(".", "merged", pr=9, members=[1], dropped=[])
    gh = GH({9: "MERGED"})
    assert batch.settle_merged(".", gh) == [] and gh.asked == []


def test_no_answer_from_github_writes_nothing(rows):
    batch.journal(".", "opened", pr=5, branch="night/batch-5", members=[1])
    assert batch.settle_merged(".", GH({})) == [] and [x["kind"] for x in rows()] == ["opened"]


def test_the_train_notes_the_batch_it_opened_and_its_next_run_writes_the_merge(world):  # noqa: F811
    """Through batch.run: the wait gives up, GitHub merges the batch afterwards, the next run writes the line."""
    w, gh = world, world["gh"]
    w["pr"](1, "feat/a", card="a.txt")
    w["pr"](2, "feat/b", card="b.txt")
    r = batch.run(w["repo"], gh, pol=POL, push=w["push"], waiter=lambda n: {"ok": False, "state": "timeout"})
    assert r["state"] == "timeout", r
    opened = [x for x in batch.read_journal(w["repo"]) if x["kind"] == "opened"]
    assert len(opened) == 1 and sorted(opened[0]["members"]) == [1, 2] and opened[0]["pr"] in gh.auto
    assert not [x for x in batch.read_journal(w["repo"]) if x["kind"] == "merged"]
    for n in (1, 2, opened[0]["pr"]):
        gh.prs_[n]["state"] = "MERGED"                   # GitHub's auto-merge did it while nobody waited
    batch.run(w["repo"], gh, pol=POL, push=w["push"], waiter=lambda n: {"ok": True})
    merged = [x for x in batch.read_journal(w["repo"]) if x["kind"] == "merged"]
    assert [(x["pr"], sorted(x["members"]), x.get("late")) for x in merged] == [(opened[0]["pr"], [1, 2], True)]
