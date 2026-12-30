"""G19.556: a merge asks the keeper for the row pass and the refill at once."""
import pytest

from fieldkit.hog import registry
from fieldkit.lifecycle import keeper
from fieldkit.method import batch
from fieldkit.method import mergeproof as mp

ON = {"FIELDKIT_KEEPER_HOOK": "on"}


@pytest.fixture
def kdir(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "k"))
    return tmp_path


def test_a_merge_asks_the_scheduler_also_while_the_round_rests(kdir):
    asked = []
    assert keeper.merge_done(ask=lambda job, resting_ok=False: asked.append((job, resting_ok)) or True, env=ON)
    assert asked == [(keeper.JOB, True)]
    assert (keeper.state_dir() / keeper.MERGE_MARK).is_file()


def test_a_test_computer_starts_no_pass(kdir):
    asked = []
    assert not keeper.merge_done(ask=lambda *a, **k: asked.append(a) or True, env={"PYTEST_CURRENT_TEST": "x"})
    assert asked == [] and not (keeper.state_dir() / keeper.MERGE_MARK).exists()


def test_the_mark_is_taken_once(kdir):
    keeper.merge_done(ask=lambda *a, **k: True, env=ON)
    assert keeper.merge_asked() and not keeper.merge_asked()


def test_the_row_pass_runs_after_a_merge_though_it_rests(kdir, monkeypatch):
    ran = []
    monkeypatch.setattr(registry, "rest_left", lambda name, *a, **k: 900)
    monkeypatch.setattr(registry, "count_children", lambda *a, **k: None)
    monkeypatch.setattr(registry, "note_loop", lambda *a, **k: None)
    monkeypatch.setattr(keeper, "Ports", lambda: None)
    for look in ("main_look", "train_look", "red_look", "slot_look"):
        monkeypatch.setattr(keeper, look, lambda *a, **k: [])
    monkeypatch.setattr(keeper, "flip_look", lambda *a, **k: ran.append("flip") or [])
    keeper._resting_look()
    assert ran == []                                   # no merge: the row pass keeps its rest
    keeper.merge_done(ask=lambda *a, **k: True, env=ON)
    keeper._resting_look()
    assert ran == ["flip"]
    keeper._resting_look()
    assert ran == ["flip"]                             # asked once per merge


def test_the_merge_train_asks_at_every_merged_row_and_at_no_other(kdir, monkeypatch):
    calls = []
    monkeypatch.setattr(mp, "state_dir", lambda repo: kdir)
    monkeypatch.setattr(keeper, "merge_done", lambda *a, **k: calls.append(1))
    batch.journal("repo", "built", branch="night/batch-x")
    assert calls == []
    batch.journal("repo", "merged", pr=7, members=[1, 2], dropped=[])
    assert calls == [1]


def test_a_lone_merge_by_ci_wait_asks_and_a_refused_merge_does_not(monkeypatch):
    from fieldkit.method import train
    from tests.test_ci_wait import GH
    calls = []
    monkeypatch.setattr(keeper, "merge_done", lambda *a, **k: calls.append(1))
    r = train.ci_wait(GH(["green"], merged_reads="OPEN"), 166, merge=True, sleep=lambda s: None)
    assert r["state"] == "not-merged" and calls == []
    r = train.ci_wait(GH(["green"]), 166, merge=True, sleep=lambda s: None)
    assert r["state"] == "merged" and calls == [1]
