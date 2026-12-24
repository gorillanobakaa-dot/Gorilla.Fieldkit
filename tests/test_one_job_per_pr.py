"""One pull request, one repair job (2026-12-22: the keeper put a second job on PR 2290 while the first one was at work)."""
import pytest

from fieldkit import proc
from fieldkit.lifecycle import keeper, prwake, tasks

PR = {"number": 2290, "headRefOid": "d" * 40, "headRefName": "feat/x", "mergeable": "CONFLICTING"}


class Port:
    def parked(self, branch):
        return False


@pytest.fixture
def started(monkeypatch, tmp_path):
    got = []
    monkeypatch.setattr(keeper, "_brief_dir", lambda: tmp_path)
    monkeypatch.setattr(keeper, "after_start", lambda p, ctx: None)
    monkeypatch.setattr(keeper, "_start", lambda p, rule, key, bp, what, ctx, **kw: got.append(what) or {"ok": True, "what": what})
    return got


def _pass(job, live, monkeypatch):
    monkeypatch.setattr(tasks, "is_live", lambda t, now, alive: live)
    st = {"done": {}}
    keeper._conflict_repairs(Port(), {}, st, {"led": {"T-1": {"id": "T-1", "status": "started", **job}}, "prs": [PR], "now": 0.0,
                                              "stamp": "now"})
    return st


@pytest.mark.parametrize("job", [{"title": "Rust wave 2: finish PR 2290"}, {"title": "x", "brief": "state/briefs/finish-pr2290.md"},
                                 {"title": "Repair PR #2290 (feat/x)"}])
def test_a_pr_with_a_live_job_gets_no_second_one_and_is_looked_at_again(started, monkeypatch, job):
    st = _pass(job, True, monkeypatch)
    assert started == [] and st["done"] == {}


@pytest.mark.parametrize("job,live", [({"title": "finish PR 2290"}, False), ({"title": "finish PR 22901"}, True),
                                      ({"title": "finish PR 229"}, True)])
def test_a_dead_job_or_another_pr_does_not_block_the_repair(started, monkeypatch, job, live):
    _pass(job, live, monkeypatch)
    assert len(started) == 1


def _worktree(tmp_path, head):
    """A linked worktree as git writes it: `.git` is a file that names the folder where HEAD is."""
    git, wt = tmp_path / "main" / ".git" / "worktrees" / "w", tmp_path / "w"
    git.mkdir(parents=True)
    wt.mkdir()
    (git / "HEAD").write_text(head + "\n", encoding="utf-8")
    (wt / ".git").write_text(f"gitdir: {git.as_posix()}\n", encoding="utf-8")
    return str(wt)


@pytest.mark.parametrize("head,jobs", [("ref: refs/heads/feat/x", 0), ("ref: refs/heads/feat/x-2", 1), ("d" * 40, 1)])
def test_the_job_whose_worktree_stands_on_the_branch_owns_the_pr(started, monkeypatch, tmp_path, head, jobs):
    """2026-12-22: PR 2347 got a second job while the one that made it was merging main; no title named the number."""
    _pass({"title": "Rust wave 5, round 4", "worktree": _worktree(tmp_path, head)}, True, monkeypatch)
    assert len(started) == jobs


def test_a_worktree_that_is_gone_owns_nothing(started, monkeypatch, tmp_path):
    _pass({"title": "Rust wave 5", "worktree": str(tmp_path / "gone")}, True, monkeypatch)
    assert len(started) == 1


@pytest.mark.parametrize("live,jobs", [(True, 0), (False, 1)])
def test_a_red_pr_with_its_own_live_job_gets_no_fix_job(started, monkeypatch, tmp_path, live, jobs):
    monkeypatch.setattr(tasks, "is_live", lambda t, now, alive: live)

    class Red(Port):
        def own_red_heads(self, branch):
            return ["d" * 40]

        def failed_log(self, head):
            return []
    st = {"done": {}}
    keeper.rule_red_fix(Red(), {}, st, {"led": {"T-1": {"id": "T-1", "status": "started", "title": "Rust wave 5",
                                                       "worktree": _worktree(tmp_path, "ref: refs/heads/feat/x")}},
                                        "prs": [dict(PR, mergeable="MERGEABLE")], "now": 0.0, "stamp": "now", "wake": [],
                                        "ci": lambda sha: ("red", "")})
    assert len(started) == jobs and bool(st["done"]) == bool(jobs)


def _git(repo, *a):
    r = proc.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                 capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


@pytest.fixture
def repo(tmp_path):
    """A clone whose main changed line 1 of a file; `fix/real` changed the same line, `fix/apart` changed another file."""
    up, here = tmp_path / "up", tmp_path / "here"
    up.mkdir()
    _git(up, "init", "-q", "-b", "main")
    (up / "a.txt").write_text("one\n", encoding="utf-8")
    _git(up, "add", "-A")
    _git(up, "commit", "-qm", "start")
    for branch, name in (("fix/real", "a.txt"), ("fix/apart", "b.txt")):
        _git(up, "switch", "-q", "-c", branch, "main")
        (up / name).write_text(branch + "\n", encoding="utf-8")
        _git(up, "add", "-A")
        _git(up, "commit", "-qm", branch)
    _git(up, "switch", "-q", "main")
    (up / "a.txt").write_text("main moved\n", encoding="utf-8")
    _git(up, "commit", "-qam", "main moved")
    _git(tmp_path, "clone", "-q", str(up), str(here))
    return up, here


def _pr(up, branch, head=None, checks=True):
    return {"number": 7, "headRefName": branch, "headRefOid": head or _git(up, "rev-parse", branch), "mergeable": "CONFLICTING",
            "mergeStateStatus": "DIRTY", "autoMergeRequest": {"x": 1}, "statusCheckRollup": [{"conclusion": "SUCCESS"}] if checks else []}


@pytest.mark.parametrize("branch,head,checks,work", [
    ("fix/real", None, True, True), ("fix/apart", None, True, False),
    ("fix/apart", "fix/real", True, False),              # the list shows a conflicting head; its branch has moved on
    ("fix/apart", None, False, True)])                   # joins here, but pushed while it conflicted: no check, no batch
def test_a_conflict_that_is_gone_here_starts_no_job_and_wakes_nobody(started, repo, branch, head, checks, work):
    """2026-12-24: 22 pull requests "conflicted" on GitHub, 5 of them joined main here in 0.3 s; each got a paid job."""
    up, here = repo
    pr = _pr(up, branch, head and _git(up, "rev-parse", head), checks)
    port = Port()
    port.repo = str(here)
    st = {"done": {}}
    keeper._conflict_repairs(port, {}, st, {"led": {}, "prs": [pr], "now": 0.0, "stamp": "now"})
    told = prwake.conflicts([pr], "o/r", 0.0, {}, prwake.joiner(str(here)))
    assert (len(started), len(st["done"]), len(told)) == ((1, 1, 1) if work else (0, 0, 0))


def test_one_fetch_answers_every_question_and_a_told_conflict_is_not_asked_again(repo):
    up, here = repo
    asked = []
    gone = prwake.joiner(str(here), run=lambda cmd, **kw: asked.append(cmd[3]) or proc.run(cmd, **kw))
    real, apart = _pr(up, "fix/real"), _pr(up, "fix/apart")
    assert not gone(real) and gone(apart) and asked.count("fetch") == 1
    told = {f"o/r:conflict:7:{real['headRefOid']}": 1.0}
    assert prwake.conflicts([real], "o/r", 0.0, told, lambda pr: pytest.fail("asked about a conflict already told")) == []
