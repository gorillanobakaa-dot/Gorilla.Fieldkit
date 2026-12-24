"""Shipping and merging rules whose loss no test noticed (G17.107): each test calls the real function."""
import os
import subprocess

import pytest

from fieldkit.method import batch, mergeproof, ship

ADDR = "t" + "@" + "x.invalid"


def _git(repo, *args):
    cmd = ["git", "-c", "user.name=t", "-c", "commit.gpgsign=false", *args]
    return subprocess.run(cmd, cwd=repo, capture_output=True, text=True, check=True,
                          env={**os.environ, "GIT_AUTHOR_EMAIL": ADDR, "GIT_COMMITTER_EMAIL": ADDR}).stdout.strip()


def test_the_open_pr_list_brings_the_files_of_every_member():
    """The train's own list carries each member's files, so no PR is asked alone (a person would lose the overlap check)."""
    asked = []
    gh = object.__new__(batch.BatchGH)
    gh.slug = "o/r"
    gh._json = lambda *a: asked.append(a) or [{"number": 1, "files": [{"path": "a.py"}]}]
    rows = gh.batch_prs()
    fields = asked[0][asked[0].index("--json") + 1].split(",")
    assert "files" in fields and rows[0]["number"] == 1
    assert gh.listed == {1: ["a.py"]}


class _Run:
    def __init__(self):
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "https://github.com/o/r/releases/tag/v1", "")


def test_gh_release_the_mandate_door_refuses_with_its_own_state(monkeypatch, tmp_path):
    from fieldkit.core import sync
    monkeypatch.setattr(sync, "_slug", lambda repo: "o/r")
    run = _Run()
    r = ship.gh_release(tmp_path, "v1", ["--title", "v1"], mandate=lambda a, **k: ("ask", "no", None), run=run)
    assert r["state"] == "not-mandated" and run.calls == []


@pytest.mark.parametrize("bad", [["--target", "main"], ["--target=x"], ["-R", "other/repo"], ["--repo=o/x"], ["-t", "x"]])
def test_gh_release_refuses_commit_and_repository_from_the_caller_before_any_mandate(tmp_path, bad):
    def never(*a, **k):
        raise AssertionError("the mandate was asked for a call that must be refused first")
    run = _Run()
    r = ship.gh_release(tmp_path, "v1", bad, mandate=never, run=run)
    assert r["state"] == "bad-input" and run.calls == []


def test_push_tag_the_mandate_door_refuses_with_its_own_state(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / "f").write_text("x", encoding="utf-8")
    _git(tmp_path, "add", "f")
    _git(tmp_path, "commit", "-q", "-m", "c")
    _git(tmp_path, "tag", "-a", "v1", "-m", "r")
    r = ship.push_tag(str(tmp_path), "v1", mandate=lambda a, **k: ("ask", "no", None),
                      gate=lambda *a: {"ok": False, "state": "gate-was-reached"})
    assert r["state"] == "not-mandated" and not r["ok"]


def test_github_question_is_answered_with_git_own_line_merge_for_generated_files(tmp_path):
    """Both sides change one line of a file the driver owns: git's own line merge must call it a conflict."""
    _git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / ".gitattributes").write_text("c.txt merge=fieldkit-generated\n", encoding="utf-8")
    (tmp_path / "c.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    _git(tmp_path, "switch", "-q", "-c", "side")
    (tmp_path / "c.txt").write_text("one\nSIDE\nthree\n", encoding="utf-8")
    _git(tmp_path, "commit", "-q", "-am", "side")
    _git(tmp_path, "switch", "-q", "main")
    (tmp_path / "c.txt").write_text("one\nMAIN\nthree\n", encoding="utf-8")
    _git(tmp_path, "commit", "-q", "-am", "main")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", "main")
    _git(tmp_path, "switch", "-q", "side")
    assert mergeproof.conflicts_on_github(tmp_path) == ["c.txt"]
