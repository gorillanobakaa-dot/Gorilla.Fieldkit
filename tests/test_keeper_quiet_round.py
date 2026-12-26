"""G19.132: a keeper round in which nothing changed starts at most 25 programs. Every program start of the parts goes
through `fieldkit.proc.run`; this test counts them there (nothing between is replaced), per part.
Counted on fakes, not on the laptop."""
import subprocess

import pytest

from fieldkit import proc as fkproc
from fieldkit.core import installed, sync
from fieldkit.lifecycle import keeper, slotfill

SHA = "a" * 40


@pytest.fixture
def tree(tmp_path):
    gd = tmp_path / ".git"
    (gd / "refs" / "remotes" / "origin").mkdir(parents=True)
    (gd / "refs" / "heads").mkdir(parents=True)
    (gd / "HEAD").write_text("ref: refs/heads/main\n")
    (gd / "refs" / "heads" / "main").write_text(SHA + "\n")
    (gd / "refs" / "remotes" / "origin" / "main").write_text(SHA + "\n")
    return tmp_path


class _Programs:
    """Answers each program the parts may start and writes down who started it."""

    def __init__(self, remote):
        self.remote, self.part, self.starts = remote, "", []

    def __call__(self, argv, *a, **k):
        self.starts.append((self.part, tuple(argv[3:] if argv[1:2] == ["-C"] else argv)))
        git = list(argv)
        out = ""
        if "ls-remote" in git:
            out = f"{self.remote}\trefs/heads/main" if self.remote else ""
        elif "rev-list" in git:
            out = "0\t0"
        elif "rev-parse" in git:
            out = SHA
        return subprocess.CompletedProcess(argv, 0 if (out or "ls-remote" not in git) else 1, out, "")

    def per_part(self):
        out = {}
        for part, _ in self.starts:
            out[part] = out.get(part, 0) + 1
        return out


def _wire(monkeypatch, tree, remote):
    run = _Programs(remote)
    monkeypatch.setattr(fkproc, "run", run)
    monkeypatch.setattr(installed, "locate", lambda *a, **k: str(tree))
    monkeypatch.setattr(sync, "repos", lambda *a, **k: [tree])
    return run


def _parts(p, run):
    for part, call in (("installed_sync", p.installed_sync), ("stale_checkout", p.checkout_rows)):
        run.part = part
        call()


def test_a_quiet_round_starts_at_most_25_programs_and_asks_github_once(tree, monkeypatch):
    run = _wire(monkeypatch, tree, SHA)
    p = keeper.Ports(repo=str(tree))
    slotfill.round_begin()
    try:
        for _ in range(3):                               # every part that reads the tree asks in the same round
            _parts(p, run)
    finally:
        slotfill.round_end()
    assert len(run.starts) <= 25, f"starts per part: {run.per_part()}: {run.starts}"
    assert run.per_part() == {"installed_sync": 1}, f"a part fetched or asked git with nothing changed: {run.starts}"


def test_a_part_with_a_change_does_its_full_work_and_a_kept_answer_dies_with_the_change(tree, monkeypatch):
    run = _wire(monkeypatch, tree, SHA)
    p = keeper.Ports(repo=str(tree))
    slotfill.round_begin()
    try:
        _parts(p, run)
        quiet = len(run.starts)
        run.remote = "b" * 40                            # main moved inside the round; a rule did something
        slotfill.round_changed([{"what": "merged"}])     # what `_tick` does after a rule's actions
        _parts(p, run)
    finally:
        slotfill.round_end()
    assert quiet == 1
    assert any("fetch" in c for _, c in run.starts[quiet:]), f"a moved main was answered from a kept answer: {run.starts}"


def test_a_failed_read_or_a_feature_branch_does_the_full_work(tree, monkeypatch):
    run = _wire(monkeypatch, tree, "")
    p = keeper.Ports(repo=str(tree))
    run.part = "installed_sync"
    p.installed_sync()
    assert any("fetch" in c for _, c in run.starts), "an unreadable remote is not proof of anything"
    run.remote = SHA
    (tree / ".git" / "HEAD").write_text("ref: refs/heads/feature\n")
    run.starts.clear()
    run.part = "stale_checkout"
    p.checkout_rows()
    assert any("fetch" in c for _, c in run.starts)


def test_the_look_between_reads_no_list_when_the_pass_list_has_nothing_to_batch(monkeypatch):
    class P:
        asked = 0

        def parked(self, b):
            return False

        def prs(self):
            P.asked += 1
            return []

    cfg = {"rules": {"batch_join": {"enabled": True, "run": True}}}
    monkeypatch.setitem(keeper.RULES, "batch_join", lambda *a: [])
    keeper._look_between(P(), cfg, {}, {"prs": [], "actions": []})
    assert P.asked == 0
    waiting = [{"number": 1, "headRefName": "x", "autoMergeRequest": {"enabledAt": "t"}, "isDraft": False}]
    keeper._look_between(P(), cfg, {}, {"prs": waiting, "actions": []})
    assert P.asked == 1, "a pass list with waiting requests must be read again: a batch may have closed"
