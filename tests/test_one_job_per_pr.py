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


ROW = '- {{file: a.py, swap: ["{0}", "x"], why: "{0}"}}\n'


@pytest.fixture
def repo(tmp_path):
    """A clone whose main changed line 1 of a file; `fix/real` changed the same line, `fix/apart` changed another file,
    `fix/rows` added a row where main added one too: only our merge rules join that, and the clone's own config has none."""
    up, here = tmp_path / "up", tmp_path / "here"
    up.mkdir()
    _git(up, "init", "-q", "-b", "main")
    (up / "a.txt").write_text("one\n", encoding="utf-8")
    rows = up / "tests" / "x_mutations.yaml"
    rows.parent.mkdir()
    rows.write_text(ROW.format("start"), encoding="utf-8")
    (up / ".gitattributes").write_text("tests/*mutations*.yaml merge=fieldkit-generated\n", encoding="utf-8")
    _git(up, "add", "-A")
    _git(up, "commit", "-qm", "start")
    for branch, name in (("fix/real", "a.txt"), ("fix/apart", "b.txt"), ("fix/rows", "tests/x_mutations.yaml")):
        _git(up, "switch", "-q", "-c", branch, "main")
        old = (up / name).read_text(encoding="utf-8") if name.endswith(".yaml") else ""
        (up / name).write_text(old + (ROW.format(branch) if old else branch + "\n"), encoding="utf-8")
        _git(up, "add", "-A")
        _git(up, "commit", "-qm", branch)
    _git(up, "switch", "-q", "main")
    (up / "a.txt").write_text("main moved\n", encoding="utf-8")
    rows.write_text(ROW.format("start") + ROW.format("main"), encoding="utf-8")
    _git(up, "commit", "-qam", "main moved")
    _git(tmp_path, "clone", "-q", str(up), str(here))
    return up, here


def _pr(up, branch, head=None, checks=True):
    return {"number": 7, "headRefName": branch, "headRefOid": head or _git(up, "rev-parse", branch), "mergeable": "CONFLICTING",
            "mergeStateStatus": "DIRTY", "autoMergeRequest": {"x": 1}, "statusCheckRollup": [{"conclusion": "SUCCESS"}] if checks else []}


@pytest.mark.parametrize("branch,head,checks,work", [
    ("fix/real", None, True, True), ("fix/apart", None, True, False), ("fix/rows", None, True, False),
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
    gone = prwake.joiner(str(here), run=lambda cmd, **kw: asked.append(cmd[5]) or proc.run(cmd, **kw))
    real, apart = _pr(up, "fix/real"), _pr(up, "fix/apart")
    assert not gone(real) and gone(apart) and asked.count("fetch") == 1
    told = {f"o/r:conflict:7:{real['headRefOid']}": 1.0}
    assert prwake.conflicts([real], "o/r", 0.0, told, lambda pr: pytest.fail("asked about a conflict already told")) == []


NOW = {"state": "OPEN", "headRefOid": "d" * 40, "mergeable": "CONFLICTING"}


@pytest.mark.parametrize("now,jobs", [(NOW, 1), ({}, 1), (dict(NOW, mergeable="MERGEABLE"), 0), (dict(NOW, mergeable="UNKNOWN"), 0),
                                      (dict(NOW, headRefOid="e" * 40), 0), (dict(NOW, state="MERGED"), 0)])
def test_the_pr_is_asked_again_right_before_its_job_starts(started, monkeypatch, now, jobs):
    """2026-12-24: the pass read its list at 00:25 and at 00:45 put three jobs on conflicts repaired since 00:33."""
    asked = []
    monkeypatch.setattr(Port, "pr_now", lambda self, n: asked.append(n) or now, raising=False)
    st = _pass({"title": "another"}, False, monkeypatch)
    assert asked == [2290] and len(started) == jobs and bool(st["done"]) == bool(jobs)


@pytest.mark.parametrize("now,jobs", [(dict(NOW, mergeable="MERGEABLE"), 1), (dict(NOW, headRefOid="e" * 40), 0)])
def test_a_red_pr_pushed_again_since_the_list_gets_no_job(started, monkeypatch, now, jobs):
    class Red(Port):
        def own_red_heads(self, branch):
            return ["d" * 40]

        def failed_log(self, head):
            return []

        def pr_now(self, n):
            return now
    keeper.rule_red_fix(Red(), {}, {"done": {}}, {"led": {}, "prs": [dict(PR, mergeable="MERGEABLE")], "now": 0.0, "stamp": "now",
                                                  "wake": [], "ci": lambda sha: ("red", "")})
    assert len(started) == jobs


BATCH = {"number": 3069, "headRefOid": "b" * 40, "headRefName": "night/batch-1", "title": "batch batch-1: 2 PRs", "mergeable": "MERGEABLE"}


@pytest.mark.parametrize("batch,members,ci,jobs", [
    ({}, [2290, 7], "pending", 0), ({}, [7], "pending", 1), ({}, [2290], "red", 1), ({"mergeable": "CONFLICTING"}, [2290], "pending", 1),
    ({"title": "my own branch"}, [2290], "pending", 1), ({}, None, "pending", 1)])
def test_a_pr_that_rides_in_an_open_batch_gets_no_repair_job(started, monkeypatch, batch, members, ci, jobs):
    body = "no list" if members is None else f'x\n<!-- fieldkit-batch {{"full": true, "members": {members}}} -->\n'
    monkeypatch.setattr(Port, "pr_body", lambda self, n: body, raising=False)
    st = {"done": {}}
    keeper._conflict_repairs(Port(), {}, st, {"led": {}, "prs": [PR, dict(BATCH, **batch)], "now": 0.0, "stamp": "now",
                                              "ci": lambda sha: (ci, "")})
    assert len(started) == jobs and bool(st["done"]) == bool(jobs)   # not marked done: looked at again when the batch ends


@pytest.mark.parametrize("live", [False, True])
def test_the_folder_of_an_ended_job_lets_the_branch_go(started, monkeypatch, tmp_path, live):
    """2026-12-24: git gives a branch to one folder at a time; the repair job made up a name of its own and its push was
    refused. The old folder keeps its files, its staged work and its commit; the folder of a live job is not touched."""
    from fieldkit import proc

    def git(d, *a):
        r = proc.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(d), *a], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()
    main, old, new = tmp_path / "main", tmp_path / "old", tmp_path / "new"
    main.mkdir()
    git(main, "init", "-q", "-b", "main")
    git(main, "commit", "-q", "--allow-empty", "-m", "one")
    git(main, "worktree", "add", "-q", "-b", "feat/x", str(old))
    git(main, "worktree", "add", "-q", "--detach", str(new))
    (old / "half.txt").write_text("not finished", encoding="utf-8")
    git(old, "add", "half.txt")
    head = git(old, "rev-parse", "HEAD")
    monkeypatch.setattr(tasks, "is_live", lambda t, now, alive: live)
    keeper._start_repair(None, PR, "k", None, "w", {"led": {"T-1": {"id": "T-1", "worktree": str(old)}}, "now": 0.0})
    assert started == ["w"] and git(old, "rev-parse", "HEAD") == head and git(old, "status", "--short") == "A  half.txt"
    assert git(old, "branch", "--show-current") == ("feat/x" if live else "")
    if not live:
        git(new, "switch", "-q", "-C", "feat/x", "main")


def test_a_repair_job_is_told_to_make_no_second_branch():
    text = keeper.conflict_brief(PR, "G1")
    assert "make no second branch" in text and "a call of its own" in text and "ci-wait 2290 --merge" in text


def _repo_with(tmp_path, branch, words):
    def git(d, *a):
        r = proc.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(d), *a], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    main = tmp_path / "main"
    main.mkdir()
    git(main, "init", "-q", "-b", "main")
    git(main, "commit", "-q", "--allow-empty", "-m", "one")
    git(main, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(main, "worktree", "add", "-q", "-b", branch, str(tmp_path / "held"))
    git(tmp_path / "held", "commit", "-q", "--allow-empty", "-m", words)
    git(main, "update-ref", f"refs/remotes/origin/{branch}", branch)
    port = Port()
    port.repo = main
    return port


def test_a_branch_a_session_has_open_starts_no_paid_job(started, tmp_path):
    """28 of 185 repair jobs in seven days started a model to learn that another folder has the branch."""
    port, ctx = _repo_with(tmp_path, "feat/x", "work"), {"led": {}, "now": 0.0, "retry": []}
    a = keeper._start_repair(port, PR, "k", None, "w", ctx)
    assert started == [] and not a["ok"] and ctx["retry"] == ["k"] and "held" in a["what"] and "fk ship update" in a["what"]
    keeper._start_repair(port, dict(PR, headRefName="feat/other"), "k", None, "w", ctx)
    assert started == ["w"] and ctx["retry"] == ["k"]


def test_a_repair_names_the_open_plan_row_of_its_own_pull_request(monkeypatch, tmp_path):
    from fieldkit import planrows
    monkeypatch.setattr(planrows, "load", lambda _root: {"G1.1": {"state": "DONE: x"}, "G1.2": {"state": "PARTLY: y"}})
    port, ctx = _repo_with(tmp_path, "feat/x", "work (G1.1, G1.2)"), {"led": {}}
    assert keeper._plan_for(port, {}, ctx, PR) == "G1.2"
    assert keeper._plan_for(port, {"plan": "G9.9"}, ctx, dict(PR, headRefName="feat/none")) == "G9.9"
    assert keeper._plan_for(Port(), {}, ctx, dict(PR, title="faster (G1.2)")) == "G1.2"
