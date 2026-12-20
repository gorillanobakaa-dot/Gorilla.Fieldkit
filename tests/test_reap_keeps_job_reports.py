"""P76: job reports a job wrote into its own worktree's state/jobs survive the worktree's cleanup."""
from fieldkit.lifecycle import worktrees


def test_job_reports_are_copied_to_the_main_checkout_before_the_tree_goes(tmp_path):
    wt, main = tmp_path / "wt-job-x", tmp_path / "main"
    rep = wt / "state" / "jobs" / "T-1" / "work" / "HANDOFF.md"
    rep.parent.mkdir(parents=True)
    rep.write_text("done: a\n", encoding="utf-8")
    old = main / "state" / "jobs" / "T-1" / "report.md"
    old.parent.mkdir(parents=True)
    old.write_text("main copy\n", encoding="utf-8")
    (wt / "state" / "jobs" / "T-1" / "report.md").write_text("tree copy\n", encoding="utf-8")
    assert worktrees._keep_job_reports(wt, main) == 1
    assert (main / "state" / "jobs" / "T-1" / "work" / "HANDOFF.md").read_text(encoding="utf-8") == "done: a\n"
    assert old.read_text(encoding="utf-8") == "main copy\n"          # never overwritten
    assert worktrees._keep_job_reports(tmp_path / "none", main) is None


def test_saferemove_delete_keeps_job_reports(monkeypatch, tmp_path):
    from fieldkit.desk import saferemove
    seen = []
    monkeypatch.setattr(worktrees, "_keep_job_reports", lambda p, m: seen.append((str(p), str(m))))
    monkeypatch.setattr(worktrees, "_keep_captures", lambda p: None)
    monkeypatch.setattr(saferemove, "_git", lambda *a, **k: (1, ""))
    wt = tmp_path / "wt-job-y"
    wt.mkdir()
    try:
        saferemove.delete({"path": str(wt), "main": str(tmp_path / "main"), "links": [],
                           "bytes": 0, "where": "origin", "ref": "x"}, run=lambda *a, **k: None)
    except Exception:  # noqa: BLE001 - only the keep call matters here
        pass
    assert seen and seen[0][0] == str(wt)
