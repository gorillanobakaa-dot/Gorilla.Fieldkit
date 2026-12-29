"""G19.480: a finished change that conflicts with main is brought up to date by a program, before any model job."""
import pytest

from fieldkit.lifecycle import conflictjoin, keeper

HEAD = "d" * 40
PR = {"number": 3628, "headRefOid": HEAD, "headRefName": "fix/x", "mergeable": "CONFLICTING"}


class Git:
    """git as the join asks it: the branch on GitHub, a local branch or none, the work folder made and removed."""
    def __init__(self, remote=HEAD, local=None):
        self.remote, self.local, self.calls = remote, local, []

    def __call__(self, repo, *a):
        self.calls.append(a)
        if a[:1] == ("rev-parse",):
            ref = self.remote if "remotes" in a[-1] else self.local
            return (0, ref) if ref else (1, "")
        return 0, ""


class Run:
    def __init__(self, code=0):
        self.code, self.argv = code, []

    def __call__(self, argv, **kw):
        self.argv.append(argv)
        return type("R", (), {"returncode": self.code, "stdout": "NEXT: declared final\n", "stderr": ""})()


@pytest.fixture(autouse=True)
def scratch(monkeypatch, tmp_path):
    monkeypatch.setattr(conflictjoin.worktrees, "scratch_root", lambda: tmp_path)


def _merged(repo):
    return {"ok": True, "state": "merged", "proof": "55 from-main"}


def test_a_branch_that_joins_main_is_sent_with_no_model():
    """2026-12-27: pull requests 3628 and 3765 needed only `ship update` and `ship push --auto`."""
    git, run = Git(), Run()
    ok, said = conflictjoin.join("repo", PR, git=git, run=run, update=_merged)
    assert ok and "main joined and sent" in said
    assert run.argv[0][3:6] == ["ship", "push", "--auto"], "sent through the one door, never a raw push"
    assert ("worktree", "add", "-b", "fix/x") == git.calls[3][:4], "no local branch: one is made at the head GitHub has"
    assert git.calls[-1][:2] == ("worktree", "remove"), "the scratch folder goes away again"


def test_a_real_conflict_sends_nothing_and_says_why():
    git, run = Git(), Run()
    ok, said = conflictjoin.join("repo", PR, git=git, run=run,
                                 update=lambda repo: {"ok": False, "state": "conflict", "error": "tests/test_batch.py"})
    assert not ok and "conflict" in said and run.argv == []
    assert git.calls[-1][:2] == ("worktree", "remove")


def test_a_refused_send_is_not_called_joined():
    ok, said = conflictjoin.join("repo", PR, git=Git(), run=Run(code=3), update=_merged)
    assert not ok and "refused" in said


def test_unsent_commits_under_the_same_name_are_left_alone():
    git, run = Git(local="e" * 40), Run()
    ok, said = conflictjoin.join("repo", PR, git=git, run=run, update=_merged)
    assert not ok and "other commits" in said and run.argv == []
    assert not any(a[:2] == ("worktree", "add") for a in git.calls)


def test_a_branch_that_moved_is_read_again_by_the_next_round():
    git = Git(remote="f" * 40)
    ok, said = conflictjoin.join("repo", PR, git=git, run=Run(), update=_merged)
    assert not ok and "moved" in said and not any(a[:1] == ("worktree",) for a in git.calls)


# ---------------------------------------------------------------- the keeper's conflict rule asks the program first

class Port:
    def __init__(self, ok):
        self.ok, self.asked = ok, []

    def parked(self, branch):
        return False

    def join_conflict(self, pr):
        self.asked.append(pr["number"])
        return self.ok, "main joined and sent" if self.ok else "main does not join by itself (conflict)"


@pytest.fixture
def started(monkeypatch, tmp_path):
    got = []
    monkeypatch.setattr(keeper, "_brief_dir", lambda: tmp_path)
    monkeypatch.setattr(keeper, "after_start", lambda p, ctx: None)
    monkeypatch.setattr(keeper, "_start", lambda p, rule, key, bp, what, ctx, **kw: got.append(what) or {"ok": True, "what": what})
    return got


def _round(port, st):
    return keeper._conflict_repairs(port, {}, st, {"led": {}, "prs": [PR], "now": 0.0, "stamp": "now", "retry": []})


def test_a_conflict_the_program_joins_starts_no_job(started):
    port, st = Port(True), {"done": {}}
    out = _round(port, st)
    assert started == [] and port.asked == [3628]
    assert [a["rule"] for a in out] == ["conflict_join"] and "main joined and sent" in out[0]["what"]


def test_a_conflict_the_program_cannot_join_gets_its_repair_job_and_the_reason_is_written(started):
    port, st = Port(False), {"done": {}}
    out = _round(port, st)
    assert len(started) == 1 and "a repair job is next" in out[0]["what"]
    st["done"] = {k: v for k, v in st["done"].items() if k.startswith("join:")}    # the job did not start: asked again
    _round(port, st)
    assert port.asked == [3628], "the program is asked once per head, never every round"
    assert len(started) == 2, "the repair job is offered again; the program is not"


def test_g19_480_only_adds_sees_removed_lines():
    from fieldkit.method import mergeproof
    assert mergeproof.only_adds(["a", "b"], ["a", "x", "b"])
    assert not mergeproof.only_adds(["a", "b"], ["a", "c"])
    assert not mergeproof.only_adds(["a", "b"], ["a"])


def _g(cwd, *a):
    import subprocess
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, capture_output=True, text=True)


def test_g19_480_two_tests_added_at_one_place_are_both_kept(tmp_path):
    from fieldkit.method import mergeproof
    f = tmp_path / "t.py"
    f.write_text("def a():\n    pass\n", encoding="utf-8")
    _g(tmp_path, "init", "-q", "-b", "main")
    _g(tmp_path, "add", "."), _g(tmp_path, "commit", "-qm", "base")
    _g(tmp_path, "switch", "-qc", "side")
    f.write_text("def a():\n    pass\n\ndef one():\n    pass\n", encoding="utf-8")
    _g(tmp_path, "commit", "-qam", "one")
    _g(tmp_path, "switch", "-q", "main")
    f.write_text("def a():\n    pass\n\ndef two():\n    pass\n", encoding="utf-8")
    _g(tmp_path, "commit", "-qam", "two")
    assert _g(tmp_path, "merge", "--no-commit", "side").returncode != 0
    assert mergeproof._keep_both(str(tmp_path), "t.py")
    text = f.read_text(encoding="utf-8")
    assert "def one" in text and "def two" in text and "<<<<" not in text


def test_g19_480_a_changed_line_stays_a_conflict(tmp_path):
    from fieldkit.method import mergeproof
    f = tmp_path / "t.py"
    f.write_text("x = 1\n", encoding="utf-8")
    _g(tmp_path, "init", "-q", "-b", "main")
    _g(tmp_path, "add", "."), _g(tmp_path, "commit", "-qm", "base")
    _g(tmp_path, "switch", "-qc", "side")
    f.write_text("x = 2\n", encoding="utf-8")
    _g(tmp_path, "commit", "-qam", "one")
    _g(tmp_path, "switch", "-q", "main")
    f.write_text("x = 3\n", encoding="utf-8")
    _g(tmp_path, "commit", "-qam", "two")
    _g(tmp_path, "merge", "--no-commit", "side")
    assert not mergeproof._keep_both(str(tmp_path), "t.py")


def test_g19_480_an_ended_job_with_the_same_head_is_offered_again_until_the_tries_are_used(started):
    key = f"conflict:{PR['headRefName']}:{PR['headRefOid']}"
    port, st = Port(False), {"done": {key: "then", "join:" + key: "then"}, "conflict_tries": {key: 1}}
    _round(port, st)
    assert len(started) == 1, "a job ended and left the head as it was: it is offered again"
    st["conflict_tries"][key] = keeper.CONFLICT_TRIES
    _round(port, st)
    assert len(started) == 1, "the tries are used: no further job for this head"
