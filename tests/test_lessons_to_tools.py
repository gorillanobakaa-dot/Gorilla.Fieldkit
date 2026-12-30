# Version: 1.0.0 · updated 26-10-28-19-02
"""2026-10-28's lessons made checks (HARNESS-PLAN I8, docs/LESSONS.yaml): each job in its own worktree, no second
start of the same brief, a sync exit code a waiter can trust, and the plan line counting lessons with no tool."""
import json
import os
import subprocess
from pathlib import Path

import pytest

from fieldkit import plan
from fieldkit.core import sync
from fieldkit.lifecycle import tasks
from fieldkit.lifecycle import worktrees
from fieldkit.lifecycle.worktrees import Refused, make as real_make, reap as real_reap   # before conftest stubs them

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

NOW = 1_790_000_000
NOGIT = lambda *a, **k: type("R", (), {"returncode": 1, "stdout": ""})()                 # noqa: E731


@pytest.fixture(autouse=True)
def iso(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LIFECYCLE_DIR", str(tmp_path / "lc"))       # the ledger: never the checkout's state/
    monkeypatch.setenv("FIELDKIT_ROOM_DIR", str(tmp_path / "room"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    (tmp_path / "room").mkdir()
    from fieldkit.autopilot import room
    monkeypatch.setattr(room, "ROOM_DIR", tmp_path / "room")


def _g(d, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(d), *a],
                          check=True, capture_output=True, text=True).stdout.strip()


def _repo(tmp_path):
    hub = tmp_path / "hub.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(hub)], check=True)
    co = tmp_path / "checkout"
    subprocess.run(["git", "clone", "-q", str(hub), str(co)], check=True, capture_output=True)
    (co / "a.txt").write_text("1\n")
    _g(co, "add", "-A")
    _g(co, "commit", "-qm", "one")
    _g(co, "push", "-q", "origin", "HEAD:main")
    _g(co, "fetch", "-q", "origin")
    return co


def brief(tmp_path, text="Do the job.\nMore. Plan G15.4.", name="brief.md"):
    p = tmp_path / name
    if text.strip():                    # G11.39: a job brief opens with a plain title
        text = f"# Alpha bravo {text.strip().splitlines()[0]}\nTHE REAL QUESTION: does the job ship?\nACCEPT: file brief.md exists\n\n{text}"
    p.write_text(text, encoding="utf-8")
    return p


# ---- L-20261028-6: every job in its own worktree ---------------------------------------------------------------

def test_a_job_gets_its_own_worktree_at_origin_main_and_it_goes_once_its_branch_is_on_origin(tmp_path):
    co, root = _repo(tmp_path), tmp_path / "scratch"
    _g(co, "switch", "-qc", "feat/elsewhere")                    # the main checkout is on another branch
    a, why = real_make(co, "T-1-a", root=root)
    b, _ = real_make(co, "T-2-b", root=root)
    assert a and b and a != b and a.parent == root and "own worktree" in why
    assert _g(a, "rev-parse", "HEAD") == _g(co, "rev-parse", "origin/main")
    assert _g(co, "rev-parse", "--abbrev-ref", "HEAD") == "feat/elsewhere"          # untouched by the jobs
    with pytest.raises(Refused, match="never shares a tree"):
        real_make(co, "T-1-a", root=root)
    assert real_make(tmp_path / "scratch", "T-3", root=tmp_path / "s2")[0] is None   # outside git: in place
    Path(str(a) + ".json").write_text(json.dumps({"pid": 99}))
    Path(str(b) + ".json").write_text(json.dumps({"pid": 98}))
    _g(a, "switch", "-qc", "feat/job-a")
    (a / "b.txt").write_text("2\n")
    _g(a, "add", "-A")
    _g(a, "commit", "-qm", "job a")
    r = real_reap(co, root=root, alive=lambda pid: pid == 98, remove_kept=False)
    assert r["removed"] == [] and any(w == worktrees.KEPT_STAYS for p, w in r["kept"] if Path(p).name == a.name)
    assert any("running" in w for p, w in r["kept"] if Path(p).name == b.name)
    _g(a, "push", "-q", "origin", "feat/job-a")                  # shipped
    (a / "c.txt").write_text("dirty\n")
    _g(a, "add", "c.txt")
    r = real_reap(co, root=root, alive=lambda pid: False, remove_kept=False)
    assert [Path(p).name for p in r["removed"]] == [b.name] and not b.exists()      # clean at origin/main, ended
    assert any(w == worktrees.KEPT_STAYS for p, w in r["kept"] if Path(p).name == a.name)
    _g(a, "reset", "-q", "--hard")
    r = real_reap(co, root=root, alive=lambda pid: False)
    assert [Path(p).name for p in r["removed"]] == [a.name] and not a.exists() and not b.exists()
    assert _g(co, "rev-parse", "feat/job-a")                     # the branch stays; only the tree went


def test_reap_never_touches_a_worktree_it_did_not_make(tmp_path):
    co, root = _repo(tmp_path), tmp_path / "scratch"
    other = root / "wt-lessons"
    root.mkdir()
    _g(co, "worktree", "add", "-q", "--detach", str(other), "origin/main")
    Path(str(other) + ".json").write_text(json.dumps({"pid": 5}))
    assert real_reap(co, root=root, alive=lambda pid: False)["removed"] == [] and other.exists()


def test_a_folder_the_delete_rules_refuse_stays_with_their_words(tmp_path, monkeypatch):
    co, root = _repo(tmp_path), tmp_path / "scratch"
    wt, _ = real_make(co, "T-1-a", root=root)
    Path(str(wt) + ".json").write_text(json.dumps({"pid": 99}))
    from fieldkit.desk import saferemove
    monkeypatch.setattr(saferemove, "assess", lambda *a, **k: (None, "a link in it points outside"))
    r = real_reap(co, root=root, alive=lambda pid: False)
    assert r["removed"] == [] and wt.exists() and "points outside" in _kept(r, wt)


def _row(**r):
    """One line in the job ledger of this test (the current month's file)."""
    with open(tasks.ledger_path(), "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(r) + "\n")

def _shipped(wt, branch):
    """A commit in the job's folder, pushed to its own branch on origin."""
    _g(wt, "switch", "-qc", branch)
    (wt / "job.txt").write_text(branch + "\n")
    _g(wt, "add", "-A")
    _g(wt, "commit", "-qm", "job")
    _g(wt, "push", "-q", "origin", branch)

def _kept(r, wt):
    return " ".join(w for p, w in r["kept"] if Path(p).name == wt.name)

def test_a_folder_with_no_process_record_goes_when_the_ledger_says_its_job_ended(tmp_path):
    """2026-12-22: 91 of 181 job folders had no record beside them (a job that waited for the model login is
    relaunched without one), so nothing ever removed them."""
    co, root = _repo(tmp_path), tmp_path / "scratch"
    a, _ = real_make(co, "T-1-a", root=root)
    r = real_reap(co, root=root, alive=lambda pid: pid == 7)
    assert r["removed"] == [] and "a person looks" in _kept(r, a)        # no record, no such job: nothing is known
    _row(id="T-1-a", status="started", on="here", pid=7, at="2026-12-22 10:00:00")
    r = real_reap(co, root=root, alive=lambda pid: pid == 7)
    assert r["removed"] == [] and "live" in _kept(r, a)                  # the ledger says it runs
    _row(id="T-1-a", status="done")
    head = _g(a, "rev-parse", "HEAD")
    r = real_reap(co, root=root, alive=lambda pid: pid == 7)             # ended, and PID 7 still runs (another program)
    assert [Path(p).name for p in r["removed"]] == [a.name] and not a.exists()
    line = json.loads((tmp_path / "lc" / "reaped.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert line["task"] == "T-1-a" and line["head"] == head and head in line["restore"] and "worktree add" in line["restore"]

def test_a_job_that_ended_in_an_older_month_is_found_in_that_months_file(tmp_path):
    co, root = _repo(tmp_path), tmp_path / "scratch"
    a, _ = real_make(co, "T-1-a", root=root)
    (tmp_path / "lc").mkdir(exist_ok=True)
    (tmp_path / "lc" / "tasks-202601.jsonl").write_text(
        json.dumps({"id": "T-1-a", "status": "started", "on": "here", "pid": 7}) + "\n" + "not json\n"
        + json.dumps({"id": "T-1-a", "status": "done"}) + "\n", encoding="utf-8")
    _row(id="T-2-b", status="started", on="here", pid=8, at="2026-12-22 10:00:00")
    assert "T-1-a" not in tasks.ledger()                                 # an ordinary read sees the current month only
    r = real_reap(co, root=root, alive=lambda pid: False)
    assert [Path(p).name for p in r["removed"]] == [a.name]

def test_a_stopped_job_keeps_its_folder_until_its_commits_are_in_main(tmp_path):
    co, root = _repo(tmp_path), tmp_path / "scratch"
    a, _ = real_make(co, "T-1-a", root=root)
    _shipped(a, "feat/job-a")
    _row(id="T-1-a", status="failed")
    kw = {"root": root, "alive": lambda pid: False, "remove_kept": False, "keep_dest": tmp_path / "kept"}
    r = real_reap(co, **kw)
    assert r["removed"] == [] and worktrees.KEPT_STAYS in _kept(r, a) and a.exists()   # on origin, not in main
    _g(a, "push", "-q", "origin", "feat/job-a:main")                     # merged
    r = real_reap(co, **kw)
    assert [Path(p).name for p in r["removed"]] == [a.name]

def test_a_job_whose_result_is_not_judged_yet_keeps_its_folder(tmp_path):
    """2026-12-22: merged jobs 341f34 and 24a1f0 read as failed: the folder went before the acceptance command ran."""
    co, root = _repo(tmp_path), tmp_path / "scratch"
    a, _ = real_make(co, "T-1-a", root=root)
    Path(str(a) + ".json").write_text(json.dumps({"pid": 7}))
    _row(id="T-1-a", status="started", on="here", pid=7, at="2026-12-22 10:00:00", accept="file job.txt exists")
    r = real_reap(co, root=root, alive=lambda pid: False)                # its process ended; clean, at origin/main
    assert r["removed"] == [] and "live" in _kept(r, a) and a.exists()
    _row(id="T-1-a", status="done", verdict="pass")
    r = real_reap(co, root=root, alive=lambda pid: False)
    assert [Path(p).name for p in r["removed"]] == [a.name]

def test_a_folder_another_live_job_works_in_stays(tmp_path):
    from fieldkit.lifecycle import joblease
    co, root = _repo(tmp_path), tmp_path / "scratch"
    a, _ = real_make(co, "T-1-a", root=root)
    _row(id="T-1-a", status="done")
    joblease.take("T-9-repair", 55, worktree=str(a), alive=lambda pid: pid == 55, host="h")
    import socket
    lease = joblease._path("T-9-repair")
    lease.write_text(json.dumps({**json.loads(lease.read_text(encoding="utf-8")), "host": socket.gethostname(),
                                 "born": None}), encoding="utf-8")
    r = real_reap(co, root=root, alive=lambda pid: pid == 55)
    assert r["removed"] == [] and "live" in _kept(r, a) and a.exists()   # a repair of the ended job runs in its folder
    r = real_reap(co, root=root, alive=lambda pid: False)                # the repair's process is gone
    assert [Path(p).name for p in r["removed"]] == [a.name]

def test_an_unreadable_ledger_deletes_nothing(tmp_path, monkeypatch):
    co, root = _repo(tmp_path), tmp_path / "scratch"
    a, _ = real_make(co, "T-1-a", root=root)
    Path(str(a) + ".json").write_text(json.dumps({"pid": 99}))
    def broken():
        raise OSError("the disk is busy")
    monkeypatch.setattr(tasks, "ledger", broken)
    r = real_reap(co, root=root, alive=lambda pid: False)
    assert r["removed"] == [] and a.exists()

def test_a_pass_deletes_a_few_folders_and_the_next_pass_goes_on_where_it_stopped(tmp_path):
    co, root = _repo(tmp_path), tmp_path / "scratch"
    wts = [real_make(co, f"T-{i}-x", root=root)[0] for i in (1, 2, 3)]
    for i in (1, 2, 3):
        _row(id=f"T-{i}-x", status="done")
    r = real_reap(co, root=root, alive=lambda pid: False, limit=1)
    assert len(r["removed"]) == 1 and sum("next one goes on" in w for _, w in r["kept"]) == 2
    (wts[1] / "new.txt").write_text("unshipped\n")                       # the second folder can never go
    seen = []
    for _ in range(4):                                                   # one folder looked at per pass
        r = real_reap(co, root=root, alive=lambda pid: False, look=1)
        seen += [Path(p).name for p in r["removed"]]
    assert seen == [wts[2].name] and wts[1].exists()                     # the refused folder did not hold the pass up

def test_origin_is_asked_once_a_pass_and_no_answer_deletes_nothing(tmp_path):
    from fieldkit import proc as fkproc
    co, root = _repo(tmp_path), tmp_path / "scratch"
    wts = [real_make(co, f"T-{i}-x", root=root)[0] for i in (1, 2, 3)]
    for i in (1, 2, 3):
        _row(id=f"T-{i}-x", status="done")
    asked = []
    def down(cmd, *a, **k):
        if "fetch" in cmd:
            asked.append(cmd)
            return type("R", (), {"returncode": 1, "stdout": "no network", "stderr": ""})()
        return fkproc.run(cmd, *a, **k)
    r = real_reap(co, root=root, alive=lambda pid: False, run=down)
    assert r["removed"] == [] and all(w.exists() for w in wts) and len(asked) == 1
    assert sum("could not be asked" in w for _, w in r["kept"]) == 3
    def up(cmd, *a, **k):
        if "fetch" in cmd:
            asked.append(cmd)
        return fkproc.run(cmd, *a, **k)
    del asked[:]
    r = real_reap(co, root=root, alive=lambda pid: False, run=up)
    assert len(r["removed"]) == 3 and len(asked) == 1                    # 39 s for 63 folders when each one asked


def _gitdir(wt):
    return Path(wt) / (Path(wt) / ".git").read_text(encoding="utf-8").strip()[len("gitdir:"):].strip()


def test_a_folder_kept_for_a_local_reason_is_not_asked_about_again_until_its_files_change(tmp_path):
    """2026-12-25: 42 kept folders (a stash, an unfinished rebase) were asked about in every pass, 9 git calls each:
    about 300 git processes every ten minutes for answers that could not have changed."""
    from fieldkit import proc as fkproc
    co, root, seen = _repo(tmp_path), tmp_path / "scratch", tmp_path / "seen.json"
    wts = [real_make(co, f"T-{i}-x", root=root)[0] for i in (1, 2, 3)]
    for i, wt in zip((1, 2, 3), wts):
        _row(id=f"T-{i}-x", status="done")
        (_gitdir(wt) / "MERGE_HEAD").write_text(_g(wt, "rev-parse", "HEAD") + "\n")      # a merge nobody finished
    calls = []
    def counting(cmd, *a, **k):
        calls.append(" ".join(map(str, cmd)))
        return fkproc.run(cmd, *a, **k)
    def one_pass():
        del calls[:]
        r = real_reap(co, root=root, alive=lambda pid: False, run=counting, seen=seen)
        return r, sum(" status " in c for c in calls), len(calls)
    r, looks, first = one_pass()
    assert r["removed"] == [] and looks == 3 and all("not finished" in w for _, w in r["kept"])
    r, looks, again = one_pass()
    assert r["removed"] == [] and looks == 0 and again <= 2 < first       # the checkout and the list of folders: no more
    assert len(r["kept"]) == 3 and all("not finished" in w for _, w in r["kept"])
    assert not any(" fetch " in c for c in calls)                         # nothing to look at: origin is not asked
    (_gitdir(wts[0]) / "MERGE_HEAD").unlink()                             # the person ended the merge in one folder
    r, looks, _n = one_pass()
    assert looks == 1 and [Path(p).name for p in r["removed"]] == [wts[0].name] and len(r["kept"]) == 2
    assert sorted(json.loads(seen.read_text(encoding="utf-8"))) == sorted(w.name for w in wts[1:])   # the gone one left


def test_a_stash_of_another_job_asks_about_no_kept_folder_again(tmp_path):
    """2026-12-30: `git stash` and `pop` of any job wrote the one shared stash log again; all 60 remembered answers were
    thrown away and the next two passes cost 183 and 55 CPU-seconds, against 1 to 7."""
    co, root = _repo(tmp_path), tmp_path / "scratch"
    wt, half = (real_make(co, f"T-{i}-x", root=root)[0] for i in (1, 2))
    log = _gitdir(wt).parent.parent / "logs" / "refs" / "stash"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("0 1 one\n1 2 two\n", encoding="utf-8")
    memo = {}
    worktrees._remember(memo, wt, worktrees.LOCAL_WHY[0])
    worktrees._remember(memo, half, worktrees.LOCAL_WHY[1])
    memo = json.loads(json.dumps(memo))                                   # as the next pass reads it from the disk

    def known(path):
        return worktrees._known(dict(memo), path, {"kept": []})
    assert known(wt) and known(half)
    log.write_text("0 1 one\n1 2 two\n2 3 three\n", encoding="utf-8")     # another job's stash
    assert known(wt) and known(half)
    log.write_text("0 1 one\n1 2 two\n", encoding="utf-8")                # and its pop
    os.utime(log, (1, 1))
    assert known(wt) and known(half)
    log.write_text("0 2 two\n", encoding="utf-8")                         # an entry the answer was read from is gone
    assert not known(wt) and known(half)
    log.unlink()
    assert not known(wt) and known(half)


def test_a_remembered_answer_is_only_ever_a_reason_to_keep(tmp_path):
    co, root, seen = _repo(tmp_path), tmp_path / "scratch", tmp_path / "seen.json"
    wt = real_make(co, "T-1-x", root=root)[0]
    _row(id="T-1-x", status="done")
    seen.write_text(json.dumps({wt.name: {"why": "safe to delete", "sig": worktrees._sign(wt)}}), encoding="utf-8")
    assert worktrees._known(json.loads(seen.read_text(encoding="utf-8")), wt, {"kept": []}) is False   # not a local reason
    r = real_reap(co, root=root, alive=lambda pid: False, seen=seen)
    assert [Path(p).name for p in r["removed"]] == [wt.name]              # git was asked, and it said the work is on origin
    memo = {}
    worktrees._remember(memo, wt, "commit 123 is not on origin yet (not pushed)")       # origin can change this one
    wt = real_make(co, "T-2-y", root=root)[0]                             # the first folder was removed by the pass above
    assert worktrees._sign(wt) is not None                                 # the case is there: it could be remembered
    assert memo == {}
    worktrees._remember(memo, wt, worktrees.LOCAL_WHY[0])                  # a stash reason, and no stash log to watch
    assert worktrees._sign(wt)[3] is None and memo == {}
    worktrees._remember(memo, wt, worktrees.LOCAL_WHY[1])                  # an unfinished operation rests on its marks
    assert list(memo) == [wt.name]

def _two_projects(tmp_path, monkeypatch, each=1):
    """Two projects with ended, merged jobs whose folders stand in one scratch root -> (checkout 1, root, the folders)."""
    monkeypatch.setattr(worktrees, "reap", real_reap)
    (tmp_path / "p1").mkdir()
    (tmp_path / "p2").mkdir()
    co1, co2, root, wts = _repo(tmp_path / "p1"), _repo(tmp_path / "p2"), tmp_path / "scratch", []
    for co, tag in ((co1, "a"), (co2, "b")):
        for i in range(each):
            wts.append(real_make(co, f"T-{i}-{tag}", root=root)[0])
            _row(id=f"T-{i}-{tag}", status="done")
    return co1, root, wts


def test_the_background_pass_cleans_the_job_folders_of_every_project(tmp_path, monkeypatch):
    """2026-12-22: the keeper cleaned for one project; 43 of 229 job folders were another project's and stayed for good."""
    co1, root, wts = _two_projects(tmp_path, monkeypatch)
    assert [p.parent.name for p in worktrees.repos_of(root)] == ["p1", "p2"]
    r = worktrees.reap_everywhere(co1, root=root, alive=lambda pid: False)
    assert sorted(Path(p).name for p in r["removed"]) == sorted(w.name for w in wts) and len(r["repos"]) == 2
    assert not any(w.exists() for w in wts)
    said = json.loads((tmp_path / "lc" / "reap-last.json").read_text(encoding="utf-8"))
    assert said["removed"] == 2 and len(said["repos"]) == 2


def test_the_background_pass_has_one_budget_for_all_projects_and_says_why_folders_stay(tmp_path, monkeypatch):
    co1, root, wts = _two_projects(tmp_path, monkeypatch, each=2)
    (wts[0] / "new.txt").write_text("unshipped\n")                      # the first folder can never go
    r = worktrees.reap_everywhere(co1, root=root, alive=lambda pid: False, limit=2, remove_kept=False)
    assert len(r["removed"]) == 2 and sum(w.exists() for w in wts) == 2, "2 for the pass, not 2 for each project"
    said = json.loads((tmp_path / "lc" / "reap-last.json").read_text(encoding="utf-8"))
    assert said["kept_why"].get(worktrees._why(worktrees.KEPT_STAYS)) == 1, said


def test_a_second_background_pass_leaves_at_once_while_the_first_still_runs(tmp_path, monkeypatch):
    """The lock is the system's: held while the first pass's process lives, gone with it; no clock decides."""
    from fieldkit.desk import saferemove
    co1, root, wts = _two_projects(tmp_path, monkeypatch)
    lock = tmp_path / "lc" / "reap.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "a+b") as held:
        assert saferemove._try_lock(held)
        r = worktrees.reap_everywhere(co1, root=root, alive=lambda pid: False)
        assert r.get("busy") and r["removed"] == [] and all(w.exists() for w in wts)
    r = worktrees.reap_everywhere(co1, root=root, alive=lambda pid: False)
    assert not r.get("busy") and len(r["removed"]) == 2


def test_each_pass_begins_at_another_project_so_none_starves(tmp_path, monkeypatch):
    """The budget is shared; with the same project always first, a project with many folders took all of it."""
    co1, root, wts = _two_projects(tmp_path, monkeypatch, each=2)
    gone = []
    for _ in range(2):
        r = worktrees.reap_everywhere(co1, root=root, alive=lambda pid: False, limit=1)
        gone += [Path(p).name[-1] for p in r["removed"]]
    assert sorted(gone) == ["a", "b"], gone                              # one folder of each project, not two of the first


def test_a_stopped_job_is_judged_by_the_default_branch_of_its_own_project(tmp_path, monkeypatch):
    """2026-12-22: Gorilla.firefox has no origin/main; every stopped job there read as 'commits that are not in main'."""
    co, root = _repo(tmp_path), tmp_path / "scratch"
    _g(co, "push", "-q", "origin", "HEAD:trunk")
    _g(tmp_path / "hub.git", "symbolic-ref", "HEAD", "refs/heads/trunk")  # the project's default branch is trunk
    _g(co, "push", "-q", "origin", "--delete", "main")
    _g(co, "fetch", "-q", "--prune", "origin")
    _g(co, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
    a, _ = real_make(co, "T-1-a", root=root)
    _shipped(a, "feat/job-a")
    _row(id="T-1-a", status="failed")
    monkeypatch.setattr(worktrees, "keep_work", lambda *x, **k: (None, "a repair may need it"))   # not judged merged: it would need its work kept
    r = real_reap(co, root=root, alive=lambda pid: False)
    assert r["removed"] == [] and "a repair may need it" in _kept(r, a)  # on origin, not in trunk
    _g(a, "push", "-q", "origin", "feat/job-a:trunk")                    # merged into the project's default branch
    r = real_reap(co, root=root, alive=lambda pid: False)
    assert [Path(p).name for p in r["removed"]] == [a.name]


def test_a_stopped_job_of_a_project_with_no_default_branch_is_kept_with_true_words(tmp_path):
    co, root = _repo(tmp_path), tmp_path / "scratch"
    a, _ = real_make(co, "T-1-a", root=root)
    _row(id="T-1-a", status="failed")
    _g(co, "config", "--unset-all", "remote.origin.fetch")               # like Gorilla.firefox: no remote-tracking refs
    _g(co, "update-ref", "-d", "refs/remotes/origin/main")
    r = real_reap(co, root=root, alive=lambda pid: False)
    assert r["removed"] == [] and a.exists()
    assert "default branch of the project cannot be told" in _kept(r, a) and "not in main" not in _kept(r, a)


def test_a_project_the_pass_cannot_read_does_not_stop_the_others_and_is_said(tmp_path, monkeypatch):
    co1, root, wts = _two_projects(tmp_path, monkeypatch)
    def one_broken(repo, **kw):
        if Path(repo).parent.name == "p1":
            raise RuntimeError("its git answers nothing")
        return real_reap(repo, **kw)
    monkeypatch.setattr(worktrees, "reap", one_broken)
    r = worktrees.reap_everywhere(co1, root=root, alive=lambda pid: False)
    assert [Path(p).name for p in r["removed"]] == [wts[1].name] and wts[0].exists()
    assert any("failed for this project: RuntimeError" in w for _, w in r["kept"])
    said = json.loads((tmp_path / "lc" / "reap-last.json").read_text(encoding="utf-8"))
    assert said["removed"] == 1 and any("failed for this project" in k for k in said["kept_why"])


def test_the_keepers_pass_is_the_one_for_every_project_and_asks_no_status_stamp(tmp_path, monkeypatch):
    """2026-12-22: the keeper's pass went through the ten-minute stamp of a status read, so a person reading the job
    list made it leave with nothing done; and it looked at 16 folders a pass, most of them folders that must stay."""
    from fieldkit.lifecycle import keeper
    seen = []
    monkeypatch.setattr(keeper.fkproc, "Popen", lambda argv, **kw: seen.append(argv) or type("P", (), {"pid": 5})())
    assert keeper.Ports(repo=tmp_path).folders_clean() == 5
    assert "worktrees.reap_pass(sys.argv[1])" in seen[0][2] and "_reap_now" not in seen[0][2]
    # polite before it deletes, and a loop that pays for itself: the next test
    assert seen[0][-1] == str(tmp_path)


def test_the_folder_pass_is_a_loop_that_rests_and_records(monkeypatch):
    """The keeper's background pass ends after the round that started it, so the round's record never held its git
    calls (766 in 100 seconds, 2026-12-25). It is polite first, rests while it owes, and records itself."""
    from fieldkit.core import lowprio
    from fieldkit.hog import registry
    did = []
    monkeypatch.setattr(lowprio, "lower", lambda: did.append("lower") or True)
    monkeypatch.setattr(registry, "count_children", lambda: did.append("count") or True)
    monkeypatch.setattr(worktrees, "reap_everywhere", lambda repo: did.append(("reap", repo)) or {"removed": []})
    monkeypatch.setattr(registry, "note_loop", lambda name: did.append(("note", name)))
    monkeypatch.setattr(registry, "rest_left", lambda name: 90 if name == "job folders" else 0)
    assert worktrees.reap_pass("R") is None and did == ["lower"], "a pass that owes rest asks git nothing"
    monkeypatch.setattr(registry, "rest_left", lambda name: 0)
    assert worktrees.reap_pass("R") == {"removed": []}
    assert did == ["lower", "lower", "count", ("reap", "R"), ("note", "job folders")]
    assert worktrees.LOOK_BG >= worktrees.REAP_BG and worktrees.REAP_BG * 144 >= 2 * 2000   # a pass deletes only what it looked at


def test_the_reap_stamp_lies_with_the_ledger_not_in_a_new_folder_of_the_checkout(tmp_path):
    from fieldkit import lifecycle
    W = type("W", (), {"reap": staticmethod(lambda repo: {"removed": ["x"], "kept": [], "told": []})})
    assert lifecycle._reap_now(W, "r", now=1000.0)["removed"] == ["x"]
    assert (tmp_path / "lc" / "reap.stamp").is_file()

def test_task_start_here_runs_the_job_in_the_worktree_it_made(tmp_path):
    made = []
    rec = tasks.start(brief(tmp_path), cwd=tmp_path, launch=lambda a: {"pid": 7, "log": "L"}, now=NOW,
                      worktree=lambda repo, tid: made.append((repo, tid)) or (tmp_path / "wt-job-x", "own worktree"))
    assert made == [(tmp_path.resolve(), rec["id"])] and rec["worktree"] == str(tmp_path / "wt-job-x")
    assert f"cwd: {tmp_path / 'wt-job-x'}" in Path(rec["runbook"]).read_text(encoding="utf-8")
    assert json.loads((tmp_path / "wt-job-x.json").read_text())["pid"] == 7


def test_no_worktree_in_a_git_repository_means_the_job_is_not_started(tmp_path, monkeypatch):
    def no(repo, name):
        raise Refused("git worktree add x failed: disk full")
    launched = []
    rec = tasks.start(brief(tmp_path), cwd=tmp_path, launch=launched.append, now=NOW, worktree=no)
    assert rec["status"] == "not-started" and "disk full" in rec["answer"] and launched == []
    assert tasks.ledger()[rec["id"]]["status"] == "not-started"
    from fieldkit.peers import link
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path))
    (tmp_path / "link.yaml").write_text("allow_start: [claude]\ncwd: " + str(tmp_path).replace("\\", "/") + "\n")
    link.approve(confirm=True, say=lambda m: None)
    ok, why = link.start_session("claude", "fieldkit-task T-9-z", "win", popen=lambda *a, **k: launched.append(a),
                                 inbox_add=lambda *a, **k: None, flags_fn=lambda: set(), sleep=lambda s: None,
                                 check_fn=lambda a: (True, ""), follow=lambda *a: None, worktree=no)
    assert not ok and "no worktree of its own" in why and launched == []


def test_the_cable_listener_starts_its_job_in_its_own_worktree(tmp_path, monkeypatch):
    from fieldkit.peers import link
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path))
    (tmp_path / "link.yaml").write_text("allow_start: [claude]\ncwd: " + str(tmp_path).replace("\\", "/") + "\n")
    link.approve(confirm=True, say=lambda m: None)
    seen, wt = {}, tmp_path / "wt-job-T-9-z"
    proc = type("P", (), {"pid": 7, "poll": lambda self: None})()
    ok, why = link.start_session("claude", "fieldkit-task T-9-z", "win",
                                 popen=lambda argv, **k: seen.update(argv=argv, cwd=k["cwd"]) or proc,
                                 inbox_add=lambda *a, **k: None, flags_fn=lambda: set(), sleep=lambda s: None,
                                 check_fn=lambda a: (True, ""), follow=lambda *a: seen.update(follow=a),
                                 worktree=lambda repo, name: (wt, f"own worktree {wt} ({name})"))
    assert ok and seen["cwd"] == str(wt) and str(wt) in seen["argv"] and "T-9-z" in why
    assert seen["follow"][1] == str(tmp_path).replace("\\", "/")      # branches are refs of the checkout: found there
    assert json.loads((tmp_path / "wt-job-T-9-z.json").read_text())["pid"] == 7


# ---- L-20261028-7: no second start of the same brief --------------------------------------------------------------

def test_a_second_start_of_the_same_brief_is_refused_while_the_first_runs(tmp_path, monkeypatch, capsys):
    from fieldkit import lifecycle as lc
    from fieldkit.peers import peers
    monkeypatch.setattr(peers, "pid_alive", lambda pid: True)
    launched = []
    go = lambda a: launched.append(a) or {"pid": 7}                                     # noqa: E731
    first = tasks.start(brief(tmp_path), cwd=tmp_path, launch=go, now=NOW)
    with pytest.raises(tasks.AlreadyStarted) as e:
        tasks.start(brief(tmp_path, name="copy.md"), cwd=tmp_path, launch=go, now=NOW + 60)    # same text
    assert first["id"] in str(e.value) and "--again" in str(e.value) and len(launched) == 1
    with pytest.raises(tasks.AlreadyStarted):                                           # same title, other text
        tasks.start(brief(tmp_path, "Do the job.\nOther words O3.", "b2.md"), cwd=tmp_path, launch=go, now=NOW + 60)
    with pytest.raises(tasks.AlreadyStarted):                                           # on another machine too
        tasks.start(brief(tmp_path), on="vaio", now=NOW + 60,
                    call=lambda req, timeout, device: {"ok": True, "started": True})
    again = tasks.start(brief(tmp_path), cwd=tmp_path, launch=go, now=NOW + 61, again=True)
    assert again["status"] == "started" and len(launched) == 2
    monkeypatch.setattr(tasks.time, "time", lambda: NOW + 120)
    assert lc.cmd_task(["start", str(brief(tmp_path)), "--cwd", str(tmp_path)]) == 3
    assert "NOT STARTED  already started" in capsys.readouterr().out


def test_a_finished_died_or_overdue_twin_does_not_block(tmp_path, monkeypatch):
    from fieldkit.peers import peers
    alive = {"v": True}
    monkeypatch.setattr(peers, "pid_alive", lambda pid: alive["v"])
    go = lambda a: {"pid": 7}                                                           # noqa: E731
    a = tasks.start(brief(tmp_path), cwd=tmp_path, launch=go, now=NOW, wall=30)
    twin = lambda at: tasks.running_twin(a["hash"], a["title"], at)     # asked itself: --again goes past the answer  # noqa: E731
    assert twin(NOW + 1)["id"] == a["id"]
    tasks.report(a["id"], "done", source="verdict")                    # judged: a computer with no reviewer leaves it open
    assert twin(NOW + 1) is None
    b = tasks.start(brief(tmp_path), cwd=tmp_path, launch=go, now=NOW + 1, wall=30, again="rerun a done job")  # done: free again with a reason
    assert twin(NOW + 2)["id"] == b["id"]
    alive["v"] = False
    assert twin(NOW + 2) is None                                       # its process is gone: it blocks nothing
    c = tasks.start(brief(tmp_path), cwd=tmp_path, launch=go, now=NOW + 2, wall=30, again="rerun a dead job")      # b's process is gone
    alive["v"] = True
    with pytest.raises(tasks.AlreadyStarted):
        tasks.start(brief(tmp_path), cwd=tmp_path, launch=go, now=NOW + 2 + 59 * 60)      # c still in budget
    assert twin(NOW + 2 + 61 * 60) is None                             # past its limit + slack: it blocks nothing
    d = tasks.start(brief(tmp_path), cwd=tmp_path, launch=go, now=NOW + 2 + 61 * 60, again="rerun an overdue job")      # past wall + slack
    assert b["status"] == c["status"] == d["status"] == "started"


# ---- L-20261028-8: sync's exit code and words a waiter can trust -------------------------------------------------

ROWS_BAD = [{"repo": "a", "ok": True, "verdict": "IN-SYNC", "why": "main = origin/main"},
            {"repo": "b", "ok": False, "verdict": "IN-SYNC", "why": "feat = origin/feat; origin/main has 2 commit(s)"}]


def test_sync_not_in_sync_is_exit_3_and_never_says_in_sync(capsys, monkeypatch):
    out = "\n".join(sync.lines(ROWS_BAD))
    assert "IN SYNC" not in out and "IN-SYNC" not in out.splitlines()[1] and out.splitlines()[-1].startswith(
        "SYNC: DIFFERS")
    assert sync.exit_code(ROWS_BAD) == 3 and sync.exit_code(ROWS_BAD[:1]) == 0 and sync.exit_code([]) == 3
    j = sync.as_json(ROWS_BAD)
    assert j["in_sync"] is False and j["exit"] == 3 and [r["verdict"] for r in j["repos"]] == ["IN-SYNC", "IN-SYNC"]
    assert sync.lines(ROWS_BAD[:1])[-1] == "SYNC: OK"
    from fieldkit import cli
    monkeypatch.setattr(sync, "run", lambda **k: ROWS_BAD)
    assert cli.main(["sync", "--json", "--no-fetch"]) == 3
    assert json.loads(capsys.readouterr().out)["in_sync"] is False
    monkeypatch.setattr(sync, "run", lambda **k: ROWS_BAD[:1])
    assert cli.main(["sync", "--no-fetch"]) == 0 and capsys.readouterr().out.strip().endswith("SYNC: OK")


# ---- docs/LESSONS.yaml on the plan line --------------------------------------------------------------------------

def test_the_plan_line_counts_lessons_with_no_tool_or_no_test(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_x.py").write_text("")
    (tmp_path / plan.PLAN).write_text("## Order\n| phase | items |\n|---|---|\n| 1 | R1 |\n\n| R1 | x | PLANNED |\n")
    assert "LESSONS.yaml missing" in plan.next_(tmp_path, run=NOGIT)["line"]
    (tmp_path / plan.LESSONS).write_text(
        "lessons:\n"
        "  - {id: L-1, what: a, tool: t, test: tests/test_x.py}\n"
        "  - {id: L-2, what: b, tool: '', test: tests/test_x.py}\n"
        "  - {id: L-3, what: c, tool: t, test: tests/test_missing.py}\n"
        "  - {id: L-4, what: d, tool: t}\n")
    r = plan.next_(tmp_path, run=NOGIT)
    assert r["lessons"] == {"total": 4, "untooled": ["L-2", "L-3", "L-4"]}
    assert r["line"].endswith("; lessons with no tool yet: 3 of 4")
    (tmp_path / plan.LESSONS).write_text("lessons:\n  - {id: L-1, what: a, tool: t, test: tests/test_x.py}\n")
    assert "lessons" not in plan.next_(tmp_path, run=NOGIT)["line"]


def test_the_line_of_the_one_master_plan_counts_the_lessons_too(tmp_path):
    (tmp_path / "docs" / "plan" / "rows").mkdir(parents=True)
    (tmp_path / "docs" / "plan" / "rows" / "G1.1.md").write_text("---\nstate: PLANNED\nplan: x\n---\nOne thing.\n")
    (tmp_path / plan.LESSONS).write_text("lessons:\n  - {id: L-1, what: a, tool: '', test: tests/test_x.py}\n")
    assert plan.next_(tmp_path, run=NOGIT)["line"].endswith("; lessons with no tool yet: 1 of 1")


def test_every_lesson_in_this_checkout_names_a_tool_and_a_test_that_exists():
    ls = plan.lessons(plan.ROOT)
    assert ls and ls["total"] >= 10 and ls["untooled"] == []


@pytest.fixture(autouse=True)
def _multi_mode_for_task_start(monkeypatch):
    """These tests start several jobs or send one to a peer; the Solo/Multiplayer gate (routing.yaml) is tested in
    tests/test_routing.py, so here the mode is multi."""
    monkeypatch.setenv("FIELDKIT_ROUTING_MODE", "multi")
