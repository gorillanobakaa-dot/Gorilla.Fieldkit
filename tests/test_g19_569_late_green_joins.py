"""G19.569 step 4 and 5: a prepared bundle takes the changes that turned green after it was prepared, when it opens."""
from fieldkit.method import batch

from tests.test_batch import POL, git, world  # noqa: F401
from tests.test_batch_prepared import RUN, _no_build, _tested_batch


def test_a_change_green_after_prepared_is_in_the_opened_bundle(world, monkeypatch):
    w, gh, repo = world, world["gh"], world["repo"]
    # no draft pull request (two bundles already in tests): only then is the head free to take late changes
    monkeypatch.setattr(batch, "_open_prepared", lambda *a, **k: 0)
    n, b = _tested_batch(w)
    assert batch.prepare_next(repo, gh, POL, push=w["push"])["state"] == "prepared"
    w["pr"](5, "feat/e", card="e.txt")                      # green after "prepared", before the bundle opens
    gh.merge(n, b["head"])
    out = batch.run(repo, gh, pol=RUN, push=w["push"], builder=_no_build, waiter=lambda m: {"ok": True})
    assert out["ok"] and sorted(out["merged"]) == [3, 4, 5], out
    used = [r for r in batch.read_journal(repo) if r["kind"] == "prepared-used"]
    assert used[-1]["late"] == [5]


def test_a_late_change_that_conflicts_is_left_out_and_named(world, monkeypatch):
    w, gh, repo = world, world["gh"], world["repo"]
    # no draft pull request (two bundles already in tests): only then is the head free to take late changes
    monkeypatch.setattr(batch, "_open_prepared", lambda *a, **k: 0)
    n, b = _tested_batch(w)
    batch.prepare_next(repo, gh, POL, push=w["push"])
    w["pr"](5, "feat/e", card="e.txt")
    w["pr"](6, "feat/f", shared="x\n")
    w["pr"](7, "feat/g", shared="y\n")                      # conflicts with 6 once 6 is joined
    gh.merge(n, b["head"])
    out = batch.run(repo, gh, pol=RUN, push=w["push"], builder=_no_build, waiter=lambda m: {"ok": True})
    assert 5 in out["merged"] and 6 in out["merged"] and 7 not in out["merged"], out
    assert any(r["kind"] == "left-out" and r["pr"] == 7 for r in batch.read_journal(repo))


def test_status_counts_left_out_per_file_today():
    rows = [{"kind": "left-out", "at": "2026-12-29 10:00:00", "files": ["a.yaml", "b.py"]},
            {"kind": "left-out", "at": "2026-12-29 11:00:00", "files": ["a.yaml"]},
            {"kind": "left-out", "at": "2026-12-28 11:00:00", "files": ["a.yaml"]}]
    assert batch.left_per_file(rows, "2026-12-29") == {"a.yaml": 2, "b.py": 1}
    assert batch.status_lines({"last": [], "left_per_file": {"a.yaml": 2}})[-1] == "left out today: 2x a.yaml"
