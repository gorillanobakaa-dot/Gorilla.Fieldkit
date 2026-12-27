"""A change of a file only the owner changes never leaves this computer without the owner's yes (2026-12-24)."""
import json
import subprocess

import pytest

from fieldkit.autopilot import inbox
from fieldkit.method import ownerfiles

GUARD = "fieldkit/autopilot/budget.py"


@pytest.fixture(autouse=True)
def _inbox(tmp_path, monkeypatch):
    monkeypatch.setattr(inbox, "INBOX", tmp_path / "inbox")
    (tmp_path / "inbox").mkdir()
    for n, yes, says in ((1, True, GUARD), (2, None, GUARD), (3, True, "another file")):
        item = {"n": n, "state": "open", "what": f"change {says}", **({"approved": yes} if yes else {})}
        (tmp_path / "inbox" / f"{n:04d}-x.json").write_text(json.dumps(item), encoding="utf-8")


def test_the_list_of_proven_tools_is_the_owners_file():
    assert "codegate_proven.yaml" in ownerfiles.finding(["fieldkit/method/codegate_proven.yaml"], "a job lists itself")


def test_an_owner_only_file_is_refused_and_named():
    assert GUARD in ownerfiles.finding(["README.md", GUARD], "faster")
    assert ownerfiles.finding(["README.md", "fieldkit/autopilot/goal.py", "tests/test_budget.py"], "") is None


@pytest.mark.parametrize("n, passes", [(1, True), (2, False), (3, False), (9, False)])
def test_only_an_approved_item_that_names_the_file_opens_the_gate(n, passes):
    assert (ownerfiles.finding([GUARD], f"faster\n\nOwner-approved: inbox {n}\n") is None) is passes


def test_the_gate_reads_the_commits_however_the_change_was_typed(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path / "r"), "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True,
                       capture_output=True)

    f = tmp_path / "r" / GUARD
    f.parent.mkdir(parents=True)
    f.write_text("a = 1\n", encoding="utf-8")
    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "base")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    assert ownerfiles.gate(tmp_path / "r") is None
    f.write_text("a = 2\n", encoding="utf-8")                # a script wrote it; no hook saw it
    git("commit", "-qam", "faster")
    assert GUARD in ownerfiles.gate(tmp_path / "r")


def test_a_repository_git_cannot_read_does_not_pass(tmp_path):
    assert "could not be read" in ownerfiles.gate(tmp_path / "nothing")
