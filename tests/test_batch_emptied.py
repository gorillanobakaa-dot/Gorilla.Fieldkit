"""G19.468: a pull request whose own commits are all in main is closed, not batched, even with a merge of main on top."""
import subprocess

from fieldkit.method import batch


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                          capture_output=True, text=True, check=True).stdout.strip()


class GH:
    def __init__(self):
        self.closed = []

    def close(self, pr, why):
        self.closed.append(pr)


def test_member_with_all_commits_in_main_is_closed(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a").write_text("a")
    git(tmp_path, "add", "a")
    git(tmp_path, "commit", "-qm", "base")
    git(tmp_path, "switch", "-qc", "feat")
    (tmp_path / "b").write_text("b")
    git(tmp_path, "add", "b")
    git(tmp_path, "commit", "-qm", "own")
    git(tmp_path, "switch", "-q", "main")
    git(tmp_path, "merge", "-q", "--no-ff", "-m", "batch", "feat")
    git(tmp_path, "switch", "-qc", "later", "feat")        # the branch takes main in: a head main lacks, no commit of its own
    git(tmp_path, "merge", "-q", "--no-ff", "-m", "Merge main", "main")
    git(tmp_path, "switch", "-qc", "fresh", "main~1")
    (tmp_path / "c").write_text("c")
    git(tmp_path, "add", "c")
    git(tmp_path, "commit", "-qm", "new work")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "main")
    old, new = git(tmp_path, "rev-parse", "later"), git(tmp_path, "rev-parse", "fresh")
    assert git(tmp_path, "rev-list", "--count", old, "--not", "main") == "1"     # the case is there: a head main lacks
    gh = GH()
    got = batch.emptied(str(tmp_path), gh, [{"pr": 1, "head": old}, {"pr": 2, "head": new}])
    assert got == [1] and gh.closed == [1]


def test_member_of_an_open_batch_is_found_until_the_batch_ends(tmp_path, monkeypatch):
    rows = [{"kind": "opened", "pr": 50, "members": [7, 8]}]
    monkeypatch.setattr(batch, "read_journal", lambda repo, last=0, kinds=(): rows)
    assert batch.in_open_batch(".", 7) == 50
    assert batch.in_open_batch(".", 9) == 0
    rows.append({"kind": "merged", "pr": 50})
    assert batch.in_open_batch(".", 7) == 0
