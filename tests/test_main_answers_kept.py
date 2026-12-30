"""2026-12-30: with nothing new on main every keeper round started seven programs to read the same words of main again.
An answer that belongs to one commit is kept on disk until main moves (lifecycle/mainkept.py); real git, no stand-in."""
import json
import subprocess

import pytest

from fieldkit import proc
from fieldkit.core import installed
from fieldkit.lifecycle import keeper, mainkept, slotfill

ROW = "---\nstate: {}\nplan: a row\n---\nText.\n"


def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                          check=True, capture_output=True, text=True).stdout.strip()


def _main(repo, state):
    """main gets a new commit that names the row."""
    f = repo / slotfill.ROWS_REL / "G1.1.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(ROW.format(state).encode())
    git(repo, "add", "."), git(repo, "commit", "-qm", f"G1.1 is {state}")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    git(tmp_path, "init", "-q", "-b", "main", str(r))
    _main(r, "OPEN")
    monkeypatch.setattr(mainkept, "path", lambda: tmp_path / "state" / "main-answers.json")
    return r


@pytest.fixture
def asked(monkeypatch):
    seen, real = [], proc.run
    monkeypatch.setattr(proc, "run", lambda cmd, **k: (seen.append(cmd[3]), real(cmd, **k))[1])
    return seen


def _round(repo):
    with slotfill.one_round():
        rows = slotfill.main_file_rows(repo)
        return (rows[0]["state"], slotfill.git_main_text(repo, repo / "docs" / "no-such-file.md"),
                len(slotfill.git_row_hits(repo, "G1.1")))


def test_the_second_round_starts_nothing_and_a_new_commit_is_read(repo, asked):
    first = _round(repo)
    assert first[:2] == ("OPEN", None) and {"ls-tree", "cat-file", "show", "log"} <= set(asked)
    asked.clear()
    assert _round(repo) == first and asked == [], "the same words of the same commit were read again"
    _main(repo, "DONE")
    asked.clear()
    assert _round(repo)[0] == "DONE", "an answer of the old commit was given for the new one"
    assert "cat-file" in asked
    assert json.loads(mainkept.path().read_text())["sha"] == git(repo, "rev-parse", "HEAD")


def test_a_failed_answer_is_never_kept(repo, monkeypatch):
    real = proc.run
    monkeypatch.setattr(proc, "run", lambda cmd, **k: subprocess.CompletedProcess(cmd, 1, b"" if "log" not in cmd else "", b""))
    with slotfill.one_round():
        assert slotfill.main_file_rows(repo) is None
        assert slotfill.git_main_text(repo, repo / "docs/plan/rows/G1.1.md") is None
        assert slotfill._log_ids(repo, "-n1") == []
    monkeypatch.setattr(proc, "run", real)
    with slotfill.one_round():
        assert slotfill.git_main_text(repo, repo / "docs/plan/rows/G1.1.md") == ROW.format("OPEN")
        assert slotfill.main_file_rows(repo)[0]["row"] == "G1.1" and len(slotfill._log_ids(repo, "-n1")) == 1


def test_outside_a_round_every_question_is_asked(repo, asked):
    for _ in range(2):
        slotfill.git_main_text(repo, repo / "docs/plan/rows/G1.1.md")
    assert asked == ["show", "show"] and not mainkept.path().exists()


def test_the_kept_answers_stay_few(repo):
    with slotfill.one_round():
        for i in range(mainkept.MOST + 30):
            assert mainkept.ask(repo, f"q{i}", lambda i=i: i) == i
    assert len(json.loads(mainkept.path().read_text())["said"]) == mainkept.MOST


def test_the_time_of_the_newest_merge_is_asked_once_per_commit(repo, monkeypatch):
    p, seen = keeper.Ports(), []

    class GH:
        def _json(self, *a):
            seen.append(a)
            return {"commit": {"committer": {"date": f"day {len(seen)}"}}}
    monkeypatch.setattr(p, "gh", lambda: GH())
    monkeypatch.setattr(p, "repo", repo, raising=False)
    level = [True]
    monkeypatch.setattr(installed, "nothing_new_on_main", lambda tree: level[0])

    def look():
        with slotfill.one_round():
            return p._main_date("o/r")
    assert [look(), look()] == ["day 1", "day 1"], "the time of one commit was asked twice"
    level[0] = False                                     # GitHub has a newer commit than this folder
    assert look() == "day 2"


def test_two_clones_of_one_address_ask_once_where_main_is(repo, tmp_path, monkeypatch):
    other = tmp_path / "clone"
    git(tmp_path, "clone", "-q", str(repo), str(other))
    git(repo, "remote", "add", "origin", "https://github.com/O/R.git")
    git(other, "remote", "set-url", "origin", "https://github.com/o/r.git")
    seen = []
    monkeypatch.setattr(installed, "_git", lambda tree, *a: seen.append(str(tree)) or (0, "a" * 40 + "\trefs/heads/main", ""))
    with slotfill.one_round():
        for tree in (repo, other, repo):
            assert installed.remote_main(tree, installed._gitdirs(tree)[1]) == "a" * 40
    assert len(seen) == 1, seen
