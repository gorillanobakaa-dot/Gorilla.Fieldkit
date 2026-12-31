"""A keeper round does one now-and-then chore at most (dont rule loop.one-chore-a-round)."""
import time

from fieldkit.github import kpi
from fieldkit.lifecycle import keeper


def test_two_chores_that_are_due_together_take_two_rounds():
    """2026-12-31: the plan count, the timers and the memory look met in one round: 12 seconds of a 2010 processor, not 4."""
    class P:
        def timers_failing(self):
            return []

        def progress(self):
            return "PROGRESS: 1 left"
    st, done = {}, []
    for minute in (0, 5):
        ctx = {"now": 1e9 + 60 * minute, "wake": []}
        keeper.rule_timer_failed(P(), {"every_min": 30}, st, ctx)
        done.append((bool(st.get("timers_read_at")), bool(keeper.rule_progress(P(), {"every_h": 1}, st, ctx))))
    assert done == [(True, False), (True, True)]


def test_the_folder_check_reads_each_repository_once(tmp_path, monkeypatch):
    """2026-12-30: the main checkout and the installed copy are one repository, and its work folders were walked twice."""
    import subprocess

    from fieldkit.core import sync
    from fieldkit.tidy import inventory

    def git(cwd, *a):
        subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True, capture_output=True)
    main, linked, other = tmp_path / "main", tmp_path / "linked", tmp_path / "other"
    for r in (main, other):
        r.mkdir()
        git(r, "init", "-q")
        git(r, "commit", "-q", "--allow-empty", "-m", "one")
    git(main, "worktree", "add", "-q", "--detach", str(linked))
    seen = []
    monkeypatch.setattr(sync, "repos", lambda *a, **k: [linked, other, main, tmp_path / "gone"])
    monkeypatch.setattr(inventory, "snapshot", lambda repo, counted: seen.append((repo, len(counted))) or {"open": []})
    st, looked = {}, []
    monkeypatch.setattr(inventory, "dirty", lambda folder: looked.append(folder) or 0)
    keeper.rule_tidy(object(), {"every_h": 2}, st, {"now": 10**9, "wake": []})
    assert len(looked) == keeper.TIDY_FOLDERS == 2 and not seen and not st.get("done"), "two work folders a round, no more"
    keeper.rule_tidy(object(), {"every_h": 2}, st, {"now": 10**9 + 300, "wake": []})
    assert len(looked) == 3 and seen == [(linked, 3), (other, 3), (tmp_path / "gone", 3)] and st["done"]["tidy_status_at"] == 10**9 + 300
    keeper.rule_tidy(object(), {"every_h": 2}, st, {"now": 10**9 + 600, "wake": []})
    assert len(looked) == 3 and not st["tidy_walk"], "the next walk begins two hours later"


def test_a_folder_read_before_is_not_read_again(tmp_path):
    import subprocess

    from fieldkit.tidy import inventory
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, capture_output=True)
    (tmp_path / "new.txt").write_text("x")
    folder, = inventory.folders(tmp_path)
    assert inventory.dirty(folder) == 1 and inventory.folders(tmp_path / "gone") == []
    said = lambda counted: [x for x in inventory.snapshot(tmp_path, counted=counted)["open"] if "dirty paths" in x]      # noqa: E731
    assert said({folder: 7}) == [f"{folder}: 7 dirty paths"] and said({}) == [f"{folder}: 1 dirty paths"]


def test_a_still_day_is_counted_once_an_hour(tmp_path, monkeypatch):
    """2026-12-31: a pass is two seconds of a 2010 processor and ran every quarter of an hour, also with nothing to count."""
    home = tmp_path
    monkeypatch.setattr(kpi, "home", lambda: home)
    started, now = [], time.time()

    class P:
        repo = "."
    (home / "kpi.json").write_text("{}", encoding="utf-8")
    for minutes, ctx in ((20, {"prs": [], "led": {"T-1": {"status": "done"}}}), (20, {"prs": [{"number": 1}], "led": {}}),
                         (20, {"prs": [], "led": {"T-1": {"status": "started"}}}), (61, {"prs": [], "led": {}})):
        kpi.rule_kpi(P(), {}, {}, {**ctx, "now": now + minutes * 60}, start=lambda repo, m=minutes: started.append(m))
    assert started == [20, 20, 61]
