"""G19.132: a keeper round in which nothing changed starts at most 25 programs. The two parts that fetched on every round
(installed_sync, stale_checkout) first ask ONE shared question: is GitHub's main the sha this tree already holds."""
import pytest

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


class _Counter:
    def __init__(self, remote):
        self.remote, self.starts = remote, []

    def git(self, tree, *a):
        self.starts.append(a)
        if a[0] == "ls-remote":
            return (0, f"{self.remote}\trefs/heads/main", "") if self.remote else (1, "", "offline")
        return 1, "", "no"


def _wire(monkeypatch, tree, remote):
    c, full = _Counter(remote), []
    monkeypatch.setattr(installed, "_git", c.git)
    monkeypatch.setattr(installed, "locate", lambda *a, **k: str(tree))
    monkeypatch.setattr(sync, "repos", lambda *a, **k: [tree])
    monkeypatch.setattr(installed, "inspect", lambda t, fetch=False: full.append("inspect") or {"verdict": "BEHIND", "fetched": True})
    monkeypatch.setattr(installed, "sync", lambda *a, **k: {"verdict": "SYNCED", "ok": True, "action": "moved"})
    monkeypatch.setattr(sync, "state", lambda r, fetch=True: full.append("state") or {"repo": str(r), "verdict": "BEHIND"})
    monkeypatch.setattr(sync, "apply", lambda row: row)
    return c, full


def test_a_quiet_round_starts_at_most_25_programs_and_asks_github_once(tree, monkeypatch):
    c, full = _wire(monkeypatch, tree, SHA)
    p = keeper.Ports(repo=str(tree))
    slotfill.round_begin()
    try:
        for _ in range(3):                               # every part that reads the tree asks in the same round
            p.installed_sync()
            p.checkout_rows()
    finally:
        slotfill.round_end()
    assert full == [], f"a part did the full work with nothing changed: {full}"
    assert len(c.starts) <= 25 and len(c.starts) == 1, c.starts


def test_a_change_on_github_is_never_answered_from_a_kept_answer(tree, monkeypatch):
    c, full = _wire(monkeypatch, tree, SHA)
    p = keeper.Ports(repo=str(tree))
    slotfill.round_begin()
    p.installed_sync()
    slotfill.round_end()
    assert full == []
    c.remote = "b" * 40                                  # main moved before the next round
    slotfill.round_begin()
    try:
        p.installed_sync()
        p.checkout_rows()
    finally:
        slotfill.round_end()
    assert full.count("inspect") == 1 and full.count("state") == 1, full


def test_a_failed_read_or_a_feature_branch_does_the_full_work(tree, monkeypatch):
    c, full = _wire(monkeypatch, tree, "")
    p = keeper.Ports(repo=str(tree))
    p.installed_sync()
    assert full == ["inspect"], "an unreadable remote is not proof of anything"
    c.remote = SHA
    (tree / ".git" / "HEAD").write_text("ref: refs/heads/feature\n")
    full.clear()
    p.checkout_rows()
    assert full == ["state"]
