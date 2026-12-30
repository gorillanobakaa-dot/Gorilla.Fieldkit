"""fieldkit permanence check: uncommitted, unpushed, unmerged work (fieldkit/lifecycle/permanence.py)."""
import json
import subprocess
from pathlib import Path

from fieldkit.lifecycle import permanence as pm


def git(cwd, *a):
    subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True,
                   capture_output=True)


def make(tmp_path):
    """a bare origin with main, and a clone on a feature branch (a fixture the check reads like any worktree)."""
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True)
    (seed / "a.txt").write_text("a\n")
    git(seed, "add", "-A")
    git(seed, "commit", "-qm", "seed")
    git(seed, "push", "-q", str(origin), "main")
    wt = tmp_path / "wt"
    subprocess.run(["git", "clone", "-q", str(origin), str(wt)], check=True)
    git(wt, "checkout", "-qb", "feat/x")
    return wt


def scan(wt, **kw):
    return pm.scan_worktree(wt, gh=kw.pop("gh", lambda r, b: []), alive=lambda pid: False, parked=lambda b: False, **kw)


def kinds(fs):
    return [f["kind"] for f in fs]


def test_clean_worktree_has_no_finding(tmp_path):
    assert scan(make(tmp_path)) == []


def test_tracked_change_and_untracked_file_are_uncommitted(tmp_path):
    wt = make(tmp_path)
    (wt / "a.txt").write_text("changed\n")
    (wt / "new.py").write_text("x\n")
    fs = scan(wt)
    assert kinds(fs) == ["UNCOMMITTED"] and fs[0]["blocking"] and "2 file(s)" in fs[0]["detail"]
    assert "git add -A" in fs[0]["next"] and "NEXT:" in pm.line(fs[0])


def test_state_and_ignored_files_do_not_count(tmp_path):
    wt = make(tmp_path)
    (wt / ".gitignore").write_text("*.log\n")
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "ignore")
    (wt / "x.log").write_text("x")
    (wt / "state").mkdir()
    (wt / "state" / "plan.md").write_text("x")
    assert "UNCOMMITTED" not in kinds(scan(wt))


def test_commit_on_no_remote_is_unpushed_and_blocks(tmp_path):
    wt = make(tmp_path)
    (wt / "b.txt").write_text("b")
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "b")
    fs = scan(wt)
    assert kinds(fs) == ["UNPUSHED"] and fs[0]["blocking"] and "ship push --auto" in fs[0]["next"]


def test_pushed_branch_never_opened_is_unmerged_not_blocking(tmp_path):
    wt = make(tmp_path)
    (wt / "b.txt").write_text("b")
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "b")
    git(wt, "push", "-q", "-u", "origin", "feat/x")
    fs = scan(wt)
    assert kinds(fs) == ["UNMERGED"] and not fs[0]["blocking"] and "never opened" in fs[0]["detail"]


def test_open_pr_with_a_live_wait_is_waiting_without_one_unmerged(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_CIWAIT_DIR", str(tmp_path / "waits"))
    wt = make(tmp_path)
    (wt / "b.txt").write_text("b")
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "b")
    git(wt, "push", "-q", "-u", "origin", "feat/x")
    gh = lambda r, b: [{"number": 7, "state": "OPEN", "url": "u/7", "headRefOid": "x"}]  # noqa: E731
    assert kinds(scan(wt, gh=gh)) == ["UNMERGED"]
    from fieldkit.method import ci_wake
    ci_wake.begin(7, "s", pid=1234)
    fs = pm.scan_worktree(wt, gh=gh, alive=lambda pid: True, parked=lambda b: False)
    assert kinds(fs) == ["WAITING"] and not fs[0]["blocking"]


def test_merged_pr_at_head_is_permanent_and_gh_down_is_no_finding(tmp_path):
    wt = make(tmp_path)
    (wt / "b.txt").write_text("b")
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "b")
    git(wt, "push", "-q", "-u", "origin", "feat/x")
    head = subprocess.run(["git", "-C", str(wt), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    assert scan(wt, gh=lambda r, b: [{"number": 7, "state": "MERGED", "url": "u", "headRefOid": head}]) == []
    assert scan(wt, gh=lambda r, b: None) == []


def test_closed_pr_is_unmerged(tmp_path):
    wt = make(tmp_path)
    (wt / "b.txt").write_text("b")
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "b")
    git(wt, "push", "-q", "-u", "origin", "feat/x")
    fs = scan(wt, gh=lambda r, b: [{"number": 7, "state": "CLOSED", "url": "u/7", "headRefOid": "x"}])
    assert kinds(fs) == ["UNMERGED"] and "closed" in fs[0]["detail"]


def test_stop_reasons_block_only_uncommitted_and_unpushed():
    fs = [{"kind": "UNMERGED", "blocking": False, "root": "r", "branch": "b", "detail": "d", "next": "n", "age_h": 5},
          {"kind": "UNPUSHED", "blocking": True, "root": "r", "branch": "b", "detail": "d", "next": "n", "age_h": 5}]
    r = pm.stop_reasons("t", scan_fn=lambda session: fs)
    assert len(r) == 1 and r[0].startswith("PERMANENCE: UNPUSHED")
    assert pm.stop_reasons("t", scan_fn=lambda session: 1 / 0) == []          # fails open


def test_archive_refused_with_findings_and_open_without():
    bad = [{"kind": "UNCOMMITTED", "blocking": True, "root": "r", "branch": "b", "detail": "d", "next": "n", "age_h": 0}]
    call = {"tool_name": "mcp__x__archive_session", "tool_input": {"session_id": "self"}, "transcript_path": "t"}
    assert "ARCHIVE REFUSED" in pm.archive_refusal(call, scan_fn=lambda session: bad)
    assert pm.archive_refusal(call, scan_fn=lambda session: []) is None
    assert pm.archive_refusal(dict(call, tool_name="Bash"), scan_fn=lambda session: bad) is None
    assert pm.archive_refusal(call, scan_fn=lambda session: 1 / 0) is None


def test_session_scope_reads_edits_from_the_transcript(tmp_path):
    wt = make(tmp_path)
    f = wt / "a.txt"
    tp = tmp_path / "s.jsonl"
    tp.write_text(json.dumps({"cwd": str(tmp_path), "message": {"content": [
        {"type": "tool_use", "name": "Edit", "input": {"file_path": str(f)}}]}}) + "\n")
    roots, edited = pm.session_scope(tp)
    assert wt.resolve() in roots and str(f.resolve()) in edited


def test_main_checkout_counts_only_files_the_session_edited(tmp_path):
    wt = make(tmp_path)
    (wt / "mine.txt").write_text("1")
    (wt / "theirs.txt").write_text("2")
    fs = scan(wt, edited={str((wt / "mine.txt").resolve())}, only_edited=True)
    assert kinds(fs) == ["UNCOMMITTED"] and "1 file(s)" in fs[0]["detail"]


def test_stale_lists_old_unpushed_and_unmerged_only():
    mk = lambda k, a: {"kind": k, "age_h": a}  # noqa: E731
    got = pm.stale([mk("UNPUSHED", 3), mk("UNPUSHED", 1), mk("UNMERGED", 2), mk("UNCOMMITTED", 9)])
    assert [f["kind"] for f in got] == ["UNPUSHED", "UNMERGED"]


def test_keeper_rule_says_stale_work_in_the_room_and_never_starts_a_model():
    from fieldkit.lifecycle import keeper

    class P:
        def permanence(self, now=None):
            return [{"kind": "UNPUSHED", "age_h": 3.0, "root": "/x/wt", "branch": "feat/a", "detail": "2 ahead", "next": "ship"}]
    ctx = {"wake": [], "now": 0}
    assert keeper.rule_permanence(P(), {"stale_after_h": 2}, {}, ctx) == []
    assert ctx["wake"][0]["key"].startswith("stale:") and "3.0 h old" in ctx["wake"][0]["line"]
    ctx = {"wake": [], "now": 0}
    keeper.rule_permanence(P(), {"stale_after_h": 5}, {}, ctx)
    assert ctx["wake"] == []


def test_a_relative_or_foreign_path_is_never_the_current_worktree(tmp_path):
    assert pm._toplevel("C:/work") is None and pm._toplevel("relative/dir") is None
    tp = tmp_path / "s.jsonl"
    tp.write_text(json.dumps({"cwd": "C:/work", "message": {"content": []}}) + "\n")
    assert pm.session_scope(tp) == (set(), set())


def test_merged_pr_with_a_different_head_oid_but_merged_after_the_commit_is_permanent(tmp_path):
    wt = make(tmp_path)
    (wt / "b.txt").write_text("b")
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", "b")
    git(wt, "push", "-q", "-u", "origin", "feat/x")
    pr = {"number": 7, "state": "MERGED", "url": "u", "headRefOid": "other", "mergedAt": "2999-01-01T00:00:00Z"}
    assert scan(wt, gh=lambda r, b: [pr]) == []
    assert kinds(scan(wt, gh=lambda r, b: [dict(pr, mergedAt="2000-01-01T00:00:00Z")])) == ["UNMERGED"]


def test_a_session_scoped_scan_matches_worktrees_from_files_without_listing_them(tmp_path, monkeypatch):
    wt = make(tmp_path)
    linked = tmp_path / "linked"
    git(wt, "worktree", "add", "-q", "-b", "feat/linked", str(linked))
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q")

    def no_list(repo):
        raise AssertionError("git worktree list ran for a session-scoped scan")
    monkeypatch.setattr(pm, "worktrees", no_list)
    scope = {linked.resolve(), other.resolve()}
    assert list(pm._candidates([wt], scope)) == [linked.resolve()]
    assert list(pm._candidates([linked], {wt.resolve()})) == [wt.resolve()]
    assert list(pm._candidates([wt], set())) == []


def test_full_scan_reports_dirty_files_in_all_fifty_worktrees(tmp_path, monkeypatch):
    from fieldkit.core import sync

    roots = []
    for name in ("first", "second"):
        folder = tmp_path / name
        folder.mkdir()
        root = make(folder)
        roots.append(root)
        for index in range(25):
            tree = root if index == 0 else folder / f"linked-{index}"
            if index:
                git(root, "worktree", "add", "-q", "--detach", str(tree), "HEAD")
            (tree / "unpublished.txt").write_text("pending")

    monkeypatch.setattr(sync, "repos", lambda extra: roots)
    findings = pm.scan()
    dirty = {Path(f["root"]).resolve() for f in findings if f["kind"] == "UNCOMMITTED"}
    assert dirty == {path.parent.resolve() for path in tmp_path.rglob("unpublished.txt")}
    assert len(dirty) == 50


def test_keeper_permanence_scans_once_per_beat_and_keeps_the_entries():
    from fieldkit.lifecycle import keeper
    calls = []

    class P:
        def permanence(self, now=None):
            calls.append(now)
            return [{"kind": "UNPUSHED", "age_h": 3.0, "root": "/x/wt", "branch": "feat/a", "detail": "2 ahead", "next": "ship"}]
    st = {}
    cfg = {"stale_after_h": 2, "every_min": 30}
    for now in (1000, 1300, 1000 + 1800):
        ctx = {"wake": [], "now": now}
        keeper.rule_permanence(P(), cfg, st, ctx)
        assert len(ctx["wake"]) == 1
    assert calls == [1000, 2800]


def _count(monkeypatch):
    calls, real = [], pm._run_git
    monkeypatch.setattr(pm, "_run_git", lambda root, args, timeout=30: calls.append(args) or real(root, args, timeout))
    return calls


def test_folders_that_stand_on_no_branch_are_asked_about_together(tmp_path, monkeypatch, capsys):
    """2026-12-30: 127 such folders cost 440 programs at every scan. Twelve cost what two cost."""
    from fieldkit.core import sync
    root = make(tmp_path)
    monkeypatch.setattr(sync, "repos", lambda extra: [root])
    calls, cost = _count(monkeypatch), []
    for upto in (2, 12):
        for i in range(len(list(tmp_path.glob("linked-*"))), upto):
            git(root, "worktree", "add", "-q", "--detach", str(tmp_path / f"linked-{i}"), "HEAD")
        calls.clear()
        assert pm.scan(keeper=True, gh_open=lambda r: set(), parked=lambda b: False) == []
        cost.append(len(calls))
        assert f"skipped {upto + 1} worktrees" in capsys.readouterr().out
    assert cost[0] == cost[1], calls


def test_a_folder_on_no_branch_with_its_own_commit_is_still_looked_at(tmp_path, monkeypatch):
    from fieldkit.core import sync
    root = make(tmp_path)
    monkeypatch.setattr(sync, "repos", lambda extra: [root])
    tree = tmp_path / "linked"
    git(root, "worktree", "add", "-q", "--detach", str(tree), "HEAD")
    (tree / "b.txt").write_text("b")
    git(tree, "add", "-A")
    git(tree, "commit", "-qm", "only here")
    found = pm.scan(keeper=True, gh_open=lambda r: set(), parked=lambda b: False)
    assert [(f["kind"], Path(f["root"]).resolve()) for f in found] == [("UNPUSHED", tree.resolve())]


def test_one_question_answers_the_end_of_a_turn(tmp_path, monkeypatch):
    """The Stop hook asks this at the end of every turn: a clean, sent branch is one program, not six."""
    wt = make(tmp_path)
    git(wt, "push", "-q", "-u", "origin", "feat/x")
    calls = _count(monkeypatch)
    assert scan(wt, blocking_only=True) == []
    assert len(calls) == 1, calls


def test_the_one_question_reads_every_kind_of_change(tmp_path):
    wt = make(tmp_path)
    git(wt, "push", "-q", "-u", "origin", "feat/x")
    (wt / "a.txt").write_text("mine")
    git(wt, "commit", "-qam", "mine")
    git(wt, "checkout", "-qb", "other", "origin/main")
    (wt / "a.txt").write_text("theirs")
    git(wt, "commit", "-qam", "theirs")
    subprocess.run(["git", "-C", str(wt), "-c", "user.email=t@t", "-c", "user.name=t", "merge", "feat/x"], capture_output=True)
    (wt / "two words.txt").write_text("n")
    got = pm._status(wt)
    assert sorted(p.strip('"') for p in got["files"]) == ["a.txt", "two words.txt"]
    assert (got["branch"], got["up"], got["ahead"]) == ("other", "origin/main", 1)


def test_an_upstream_that_is_gone_is_no_upstream(tmp_path):
    wt = make(tmp_path)
    git(wt, "push", "-q", "-u", "origin", "feat/x")
    git(wt, "update-ref", "-d", "refs/remotes/origin/feat/x")
    assert pm._status(wt)["up"] is None
