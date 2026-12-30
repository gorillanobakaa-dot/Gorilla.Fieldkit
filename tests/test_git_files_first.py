"""A round reads from git's own small files what a started git would only read there (rule
loop.read-the-file-before-starting-the-program). Each answer is compared with git's own, then git is taken away."""
import subprocess

import pytest

from fieldkit import proc
from fieldkit.core import installed, sync
from fieldkit.lifecycle import aarwake, keeper, slotfill, worktrees
from fieldkit.method import mainred
from fieldkit.roadmap import core as roadmap

URL = "https://github.com/o/r.git"


def git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                          capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "work"
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
    git(r, "commit", "-q", "--allow-empty", "-m", "one")
    git(r, "remote", "add", "origin", URL)
    git(r, "update-ref", "refs/remotes/origin/main", "HEAD")
    return r


@pytest.fixture
def no_git(monkeypatch):
    """After this no program can be started through Fieldkit's door; the test gets the list of the tries."""
    tried = []

    def refuse(cmd, **k):
        tried.append(list(map(str, cmd)))
        raise OSError("no program may start here")
    monkeypatch.setattr(proc, "run", refuse)
    monkeypatch.setattr(proc, "Popen", refuse)
    monkeypatch.setattr(worktrees, "_git", lambda repo, *a, **k: (tried.append(list(a)), (1, ""))[1])
    return tried


def test_where_main_stands_and_who_origin_is_need_no_program(repo, no_git):
    head = git(repo, "rev-parse", "HEAD")
    p = keeper.Ports(repo)
    p.fetch_main = lambda: None
    assert p.main_at() == aarwake._head(p) == roadmap._sha(repo, "origin/main") == head
    assert slotfill.origin_url(repo, lambda: "asked") == roadmap._origin(repo) == URL
    assert sync._slug(repo) == "o/r" and no_git == []


def test_a_linked_work_folder_gives_the_same_answers(repo, tmp_path, no_git):
    git(repo, "worktree", "add", "-q", "--detach", str(tmp_path / "wt"))
    assert installed.origin_of(tmp_path / "wt") == URL and installed.level_at(tmp_path / "wt", "refs/remotes/origin/main")


@pytest.mark.parametrize("extra", ['[include]\n\tpath = other\n', '[url "https://x/"]\n\tinsteadOf = https://github.com/\n',
                                   '[remote "origin"]\n\turl = https://github.com/a/b\n'])
def test_settings_only_git_can_read_are_left_to_git(repo, extra):
    with open(repo / ".git" / "config", "a", encoding="utf-8") as f:
        f.write(extra)
    assert installed.origin_of(repo) is None


def test_another_host_and_no_origin_are_left_to_git(repo):
    git(repo, "remote", "set-url", "origin", "gh:o/r")
    assert installed.origin_of(repo) is None
    git(repo, "remote", "remove", "origin")
    assert installed.origin_of(repo) is None and slotfill.origin_url(repo, lambda: "asked") == "asked"


def test_a_level_checkout_counts_nothing_and_a_moved_one_is_counted(repo, monkeypatch):
    git(repo, "checkout", "-q", "--detach")
    asked, real = [], proc.run
    monkeypatch.setattr(proc, "run", lambda cmd, **k: (asked.append(cmd[3]), real(cmd, **k))[1])
    row = sync.state(repo, fetch=False)
    assert (row["verdict"], row["ahead"], row["behind"], row["upstream"]) == ("IN-SYNC", 0, 0, "origin/main")
    assert asked == ["status"], "a level checkout is asked only for its changed files"
    git(repo, "commit", "-q", "--allow-empty", "-m", "two")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "checkout", "-q", "--detach", "HEAD~1")
    row = sync.state(repo, fetch=False)
    assert (row["verdict"], row["ahead"], row["behind"]) == ("BEHIND", 0, 1)
    assert installed.inspect(repo)["behind"] == 1


def test_a_text_of_main_starts_one_program(repo, monkeypatch):
    (repo / "a.md").write_text("on main")
    git(repo, "add", "."), git(repo, "commit", "-qm", "a"), git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / "a.md").write_text("changed here")
    asked, real = [], proc.run
    monkeypatch.setattr(proc, "run", lambda cmd, **k: (asked.append(cmd[3]), real(cmd, **k))[1])
    assert slotfill._git_main_text(repo, repo / "a.md") == "on main" and asked == ["show"]


def test_the_red_main_step_asks_for_the_runs_once(monkeypatch, tmp_path):
    monkeypatch.setattr(mainred, "_failed_path", lambda: tmp_path / "f.json")
    asked, gone = [], []

    class GH:
        slug = "o/r"

        def _json(self, *a):
            asked.append(a[:2])
            if a[:2] == ("run", "view"):
                return {"jobs": [{"name": "shard 1", "conclusion": "failure"}]}
            return [{"databaseId": n, "status": s, "conclusion": "", "headSha": sha, "event": "push", "url": "u", "attempt": 1}
                    for n, s, sha in ((3, "queued", "c"), (2, "in_progress", "b"))] if a[:2] == ("run", "list") else {}

    class P:
        def gh(self):
            return GH()

        def main_state(self):
            return mainred.read(GH())
    from fieldkit.github import ghact
    monkeypatch.setattr(ghact, "supersede", lambda rid, repo: gone.append(rid) or {"result": "done"})
    mainred.rule_main_red(P(), {}, {}, {"now": 5, "wake": []})
    assert asked.count(("run", "list")) == 1 and gone == [2], "one list, and the same run is still cancelled on proof"
