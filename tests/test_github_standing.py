"""The saved GitHub speed choice and the one screen: once per version, never a block, never without a choice."""
from pathlib import Path

import pytest

from fieldkit.github import standing
from fieldkit.github.engine import GhError

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setattr(standing, "folder", lambda: tmp_path / "gh")
    monkeypatch.setattr(standing, "version", lambda: "1.0")


def _gap(repo="me/a"):
    g = {"id": "approvals", "title": "Approvals required", "effect": "Nothing merges unattended.", "cost": "blocks",
         "hard": False, "set": None, "now": 1, "wanted": 0}
    return {"repo": repo, "gaps": [g], "unknown": [], "merges_per_day_now": 0, "merges_per_day_profile": 2880}


def _clean(repo):
    return {"repo": repo, "gaps": [], "unknown": [], "merges_per_day_now": 2880, "merges_per_day_profile": 2880}


class Rig:
    def __init__(self, repos, gappy=("me/a",)):
        self.repos, self.gappy, self.audits, self.applied, self.items = list(repos), set(gappy), [], [], []

    def kw(self, present=False, answers=()):
        ans = iter(answers)
        return dict(lister=lambda: list(self.repos), auditor=self.audit, applier=self.apply,
                    present=lambda: present, item=lambda res: self.items.append(res), out=lambda *_: None,
                    ask=lambda _p: next(ans))

    def audit(self, repo, profile="long-horizon"):
        self.audits.append(repo)
        return _gap(repo) if repo in self.gappy else _clean(repo)

    def apply(self, repo, choice, out=print):
        self.applied.append((repo, choice))
        return {"repo": repo, "choice": choice, "changed": [], "failed": []}


def test_unattended_without_choice_changes_nothing_and_files_one_item():
    r = Rig(["me/a", "me/b"])
    assert standing.welcome(**r.kw(present=False)) == 0
    assert r.applied == [] and len(r.items) == 1
    assert standing.decision() is None


def test_person_picks_once_and_it_is_applied_to_every_gap_repo():
    r = Rig(["me/a", "me/b"], gappy=("me/a", "me/b"))
    assert standing.welcome(**r.kw(present=True, answers=["1"])) == 0
    assert standing.decision()["choice"] == "long-horizon"
    assert r.applied == [("me/a", "long-horizon"), ("me/b", "long-horizon")]
    assert r.items == []


def test_saved_choice_applies_to_a_new_repo_without_asking():
    r = Rig(["me/a"])
    standing.welcome(**r.kw(present=True, answers=["1"]))
    r.repos.append("me/new")
    r.gappy.add("me/new")
    r.applied.clear()
    assert standing.welcome(**r.kw(present=False)) == 0       # nobody present, no question
    assert r.applied == [("me/new", "long-horizon")]


def test_audit_runs_once_per_version_and_repo():
    r = Rig(["me/a", "me/b"], gappy=())
    standing.welcome(**r.kw())
    standing.welcome(**r.kw())
    assert sorted(r.audits) == ["me/a", "me/b"]               # the second call audited nothing
    r.repos.append("me/c")
    standing.welcome(**r.kw())
    assert r.audits.count("me/c") == 1 and r.audits.count("me/a") == 1
    standing.version = lambda: "1.1"                          # a new Fieldkit version: everything once more
    standing.welcome(**r.kw())
    assert r.audits.count("me/a") == 2


def test_leave_is_remembered_and_changes_nothing():
    r = Rig(["me/a"])
    standing.welcome(**r.kw(present=True, answers=["3"]))
    assert standing.decision()["choice"] == "leave" and r.applied == []
    standing.version = lambda: "2.0"
    standing.welcome(**r.kw())
    assert r.applied == [] and r.items == []


def test_anything_else_asks_again_next_time():
    r = Rig(["me/a"])
    standing.welcome(**r.kw(present=True, answers=["x"]))
    assert standing.decision() is None and r.applied == []
    assert standing.audited().get("me/a") is None


def test_unreadable_github_changes_nothing():
    def boom():
        raise GhError("To get started, sign in")
    r = Rig(["me/a"])
    kw = r.kw()
    kw["lister"] = boom
    assert standing.welcome(**kw) == 0 and r.applied == [] and r.items == []


def test_new_choice_resets_the_audit_stamp():
    standing.mark(["me/a"])
    standing.set_decision("long-horizon")
    assert standing.audited() == {}


def test_apply_standing_leave_does_nothing_and_extras_skip_safety():
    calls = []
    assert standing.apply_standing("me/a", "leave", apply_profile=lambda *a, **k: calls.append(a),
                                   api=lambda *a: calls.append(a))["changed"] == []
    assert calls == []


def test_screen_is_one_plain_screen_with_three_choices():
    text = standing.screen([_gap()])
    assert "holding you back" in text and "2880" in text
    assert all(f"  {i}. " in text for i in (1, 2, 3))


def test_installers_and_doctor_call_the_welcome():
    assert "github welcome" in (ROOT / "install.sh").read_text(encoding="utf-8")
    assert "github welcome" in (ROOT / "install.ps1").read_text(encoding="utf-8")
    assert "standing.welcome" in (ROOT / "fieldkit/method/shipdoctor.py").read_text(encoding="utf-8")
    assert "standing.hook_line" in (ROOT / "fieldkit/core/installed.py").read_text(encoding="utf-8")


def test_hook_line_quiet_after_audit():
    assert "fieldkit github welcome" in standing.hook_line()
    standing.mark(["me/a"])
    assert standing.hook_line() == ""
