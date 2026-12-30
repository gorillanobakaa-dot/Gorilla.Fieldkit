"""G19.132: a part of one round asks a question once. Every test counts the programs started; the number the old code
started is in its docstring, and tests/g19_132_one_round_mutations.yaml puts the old code back."""
import functools
import json
import os
import re
import subprocess
import types

import pytest

from fieldkit import proc
from fieldkit.core import editable, installed, livehere, sync
from fieldkit.hookd import hookprogram
from fieldkit.lifecycle import jobtruth, keeper, slotfill
from fieldkit.method import batch, mergeproof
from fieldkit.zero import schedule


def git(folder, *a):
    return subprocess.run(["git", "-C", str(folder), "-c", "user.email=t@t", "-c", "user.name=t", *a],
                          capture_output=True, text=True, check=True).stdout.strip()


def commit(repo, name, text):
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", f"{name} {text}")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    commit(path, "fieldkit/a.py", "A = 1\n")
    return path


@pytest.fixture
def started(monkeypatch):
    """Every program the code starts through fieldkit.proc.run, which still runs."""
    seen, real = [], proc.run
    monkeypatch.setattr(proc, "run", lambda args, **kw: (seen.append(list(args)), real(args, **kw))[1])
    return seen


# --- the timer rule ------------------------------------------------------------------------------------------------
def test_the_whole_timer_rule_starts_ten_programs_for_nine_timers(monkeypatch):
    """Before: 21 (the names twice, one task text per timer, one last result per timer, the text of the failed one)."""
    ours, seen = [f"Fieldkit timer {i}" for i in range(9)], []
    task = "<Task version=\"1.2\"><Settings><Enabled>true</Enabled></Settings><WorkingDirectory>C:\\Work\\New</WorkingDirectory></Task>"

    def run(args, **kw):
        seen.append(args)
        name = args[args.index("/TN") + 1] if "/TN" in args else ""
        if "/XML" in args:
            out = task if name else "<Tasks>\n" + "".join(f"<!-- \\{n} -->\n{task}\n" for n in [*ours, "OneOther"]) + "</Tasks>"
        elif "/V" in args:
            out = "".join(f'"PC","\\{n}","N/A","Ready","Interactive only","1/1/2026 1:00:00 AM","{int(n in (ours[3], "OneOther"))}","N/A"\n'
                          for n in ([name] if name else [*ours, "OneOther"]))
        else:
            out = "".join(f'"\\{n}","N/A","Ready"\n' for n in [*ours, "OneOther"])
        return types.SimpleNamespace(stdout=out, returncode=0)
    monkeypatch.setattr(schedule, "timer_texts", functools.partial(schedule.timer_texts, run=run))
    for name in ("move_timers", "failing"):
        monkeypatch.setattr(schedule, name, functools.partial(getattr(schedule, name), run=run, platform="win32"))
    monkeypatch.setattr(installed, "updated_folder", lambda *a, **k: "C:\\Work\\New")
    st = {}
    acts = keeper.rule_timer_failed(keeper.Ports("C:\\Work\\Old"), {"every_min": 30}, st, {"now": 10_000, "wake": []})
    assert [a["what"] for a in acts] == ["the timer Fieldkit timer 3 ends with code 1"]      # OneOther is not ours
    assert len(seen) == 10, seen                       # one listing, then the last result of each timer of ours
    assert not [a for a in seen if "/V" in a and "/TN" not in a], "the table of every task costs 3.7 CPU-seconds"


# --- the installed copy, the checkouts, the job folders --------------------------------------------------------------
def test_where_a_folder_stands_is_read_from_gits_files_and_is_never_old(repo, tmp_path, started):
    """Before: one git program for each question."""
    side = tmp_path / "side"
    git(repo, "worktree", "add", "-q", "--detach", str(side))
    first = git(repo, "rev-parse", "HEAD")
    assert mergeproof.rev(repo, "HEAD") == mergeproof.rev(repo, "refs/heads/main") == mergeproof.rev(side, "HEAD") == first
    assert installed.branch_of(repo) == "main" and installed.branch_of(side) == ""
    assert os.path.samefile(mergeproof.common_dir(side), repo / ".git") and installed._same_common_dir(repo, side)
    second = commit(repo, "b.txt", "2")
    assert mergeproof.rev(repo, "HEAD") == second != first and mergeproof.rev(side, "HEAD") == first
    git(repo, "pack-refs", "--all")
    assert mergeproof.rev(repo, "refs/heads/main") == second
    assert started == []
    assert mergeproof.rev(repo, "HEAD~1") == first and len(started) == 1       # anything but a plain name is git's


def test_the_state_of_a_checkout_asks_git_for_no_commit_it_can_read(repo, tmp_path, started):
    """Before: two more `git rev-parse` per checkout (its branch, the upstream's commit)."""
    copy = tmp_path / "copy"
    subprocess.run(["git", "clone", "-q", str(repo), str(copy)], check=True)
    row = sync.state(copy, fetch=False)
    assert (row["branch"], row["verdict"], row["upstream_sha"]) == ("main", "IN-SYNC", git(repo, "rev-parse", "HEAD"))
    assert [a for a in started if "rev-parse" in a and a[-1] not in ("@{u}", "origin/HEAD")] == []


def test_the_folders_of_many_jobs_ask_for_the_address_of_their_repository_once_a_round(repo, tmp_path, started):
    """Before: two programs per job folder, eight here. Now none; one a round where only git can read the settings."""
    git(repo, "remote", "add", "origin", "https://github.com/someone/Thing.git")
    jobs = [tmp_path / f"job{i}" for i in range(4)]
    for i, job in enumerate(jobs):
        git(repo, "worktree", "add", "-q", "-b", f"fix/{i}", str(job))
    assert [jobtruth.repos_of({"worktree": str(j)}) for j in jobs] == [["someone/Thing"]] * 4 and started == []
    with open(repo / ".git" / "config", "a", encoding="utf-8") as f:
        f.write("[include]\n\tpath = not-there\n")
    slotfill.round_begin()
    try:
        assert [jobtruth._worktree_branch(j) for j in jobs] == [f"fix/{i}" for i in range(4)]
        assert [jobtruth.repos_of({"worktree": str(j)}) for j in jobs] == [["someone/Thing"]] * 4
        assert len(started) == 1, started
    finally:
        slotfill.round_end()
    jobtruth.repos_of({"worktree": str(jobs[0])})
    assert len(started) == 2, "nothing is kept outside a round"


def test_two_folders_on_one_commit_ask_once_for_the_hook_programs_source(monkeypatch):
    seen, at = [], {"a": "1" * 40, "b": "1" * 40, "c": "2" * 40}
    monkeypatch.setattr(hookprogram, "_SOURCE_IDS", {})
    monkeypatch.setattr(installed, "commit_of", lambda tree, ref="HEAD": at[tree])
    monkeypatch.setattr(proc, "run", lambda args, **kw: (seen.append(args), types.SimpleNamespace(returncode=0, stdout="id\n"))[1])
    assert [hookprogram.source_id(t) for t in "ab"] == ["id", "id"] and len(seen) == 1
    assert hookprogram.source_id("c") == "id" and len(seen) == 2


def test_a_live_repair_goes_back_with_one_question_for_all_its_files():
    """Before: one `git cat-file` per file, and a `git apply --check` before every `git apply`."""
    calls, files = [], [f"fieldkit/f{i}.py" for i in range(20)]

    def answers(**codes):
        def run(tree, *a):
            calls.append(a)
            return codes.get(a[0].replace("-", "_"), 0), "\0".join(files[:19]) + "\0" if a[0] == "ls-tree" else "", "no fit"
        return run
    assert livehere._in_commit("t", files, answers()) == files[:19] and len(calls) == 1
    calls.clear()
    assert livehere._in_commit("t", files, answers(ls_tree=1)) == files and len(calls) == 21     # unread: asked one by one
    calls.clear()
    assert livehere._put_on("t", "p.patch", answers()) == "yes" and calls == [("apply", "p.patch")]
    assert livehere._put_on("t", "p.patch", answers(apply=1)) == "no fit"


# --- the rebuild of the copy `fk` runs -------------------------------------------------------------------------------
def test_an_update_of_plan_rows_alone_rebuilds_nothing(repo, tmp_path):
    """Before: pip and a full compile, about 95 CPU-seconds, at every moved commit."""
    pips, stamp = [], tmp_path / "stamp.json"

    def run(args, **kw):
        if args[0] == "git":
            return subprocess.run(args, capture_output=True, text=True)
        if "pip" in args:
            pips.append(args)
        return types.SimpleNamespace(returncode=0, stdout="/x/site-packages/fieldkit/__init__.py\n", stderr="")

    def rebuilt():
        had = len(pips)
        assert editable.wheel(repo, run=run, stamp=stamp) == 0
        assert editable.read_stamp(stamp)["commit"] == git(repo, "rev-parse", "HEAD")
        return len(pips) > had
    assert rebuilt()
    commit(repo, "docs/plan/rows/X1.md", "state: OPEN")
    assert not rebuilt()
    commit(repo, "fieldkit/a.py", "A = 2\n")
    assert rebuilt()
    commit(repo, "docs/plan/rows/X1.md", "state: DONE")
    (repo / "fieldkit" / "a.py").write_text("A = 3\n", encoding="utf-8")
    assert rebuilt(), "a changed file that is not committed is not in the commit the note names"
    git(repo, "checkout", "--", ".")
    commit(repo, "docs/plan/rows/X1.md", "state: OPEN again")
    assert rebuilt(), "the copy in use was built from a changed folder"


# --- the merge queue -------------------------------------------------------------------------------------------------
class Hub(batch.BatchGH):
    """GitHub behind `gh`: every call is counted."""

    def __init__(self, states, heads=None, one_question=True):
        self.slug, self.states, self.heads, self.works, self.calls = "o/r", states, heads or {}, one_question, []

    def _row(self, n):
        return {"number": n, "state": self.states[n], "headRefOid": self.heads.get(n, f"h{n}")}

    def _gh(self, *args, timeout=120):
        self.calls.append(args[:3])
        if args[0] == "api":
            asked = [int(n) for n in re.findall(r"pullRequest\(number: (\d+)\)", args[-1])]
            return (0, json.dumps({"data": {"repository": {f"p{n}": self._row(n) for n in asked}}}), "") if self.works else (1, "", "no")
        return 0, json.dumps(self._row(int(args[2]))) if args[1] == "view" else "", ""


def _members(*numbers):
    return [{"pr": n, "head": f"h{n}"} for n in numbers]


def test_the_queue_asks_once_what_became_of_all_its_requests():
    """Before: one `gh pr view` per request, 20 here."""
    states = {n: "OPEN" for n in range(1, 21)} | {3: "MERGED", 4: "CLOSED"}
    queue = [(_members(*range(1, 11)), 0), (_members(*range(11, 21)), 1)]
    for hub, calls in ((Hub(states), 1), (Hub(states, one_question=False), 21)):    # one that fails: each is asked alone
        left = batch.still_open(hub, queue, 1)
        assert [m["pr"] for group, _ in left for m in group] == [n for n in range(1, 21) if n not in (3, 4)]
        assert len(hub.calls) == calls, hub.calls


def test_the_batches_nobody_wrote_down_as_merged_are_asked_in_one_question(repo, monkeypatch):
    """Before: one `gh pr view` per batch, up to 20 in every run of the queue."""
    monkeypatch.setattr(keeper, "merge_done", lambda *a, **k: None)
    for n in range(1, 11):
        batch.journal(repo, "built", branch=f"night/{n}", head="h", members=[100 + n], left=[])
        batch.journal(repo, "ci", pr=n, branch=f"night/{n}", state="green")
    hub = Hub({n: "MERGED" if n == 7 else "OPEN" for n in range(1, 11)})
    assert batch.note_merged(repo, hub) == [7] and len(hub.calls) == 1, hub.calls


def test_a_batch_built_ahead_checks_the_heads_of_its_members_in_one_question():
    hit = {"ahead_pr": 9, "members": _members(1, 2, 3)}
    same, moved = Hub(dict.fromkeys((1, 2, 3), "OPEN")), Hub(dict.fromkeys((1, 2, 3), "OPEN"), heads={2: "newer"})
    assert batch._unless_pushed(same, hit) == hit and len(same.calls) == 1, same.calls
    assert batch._unless_pushed(moved, hit) is None and ("pr", "close", "9") in moved.calls


def test_a_member_still_open_after_the_merge_is_read_again_right_before_it_is_closed():
    hub = Hub({9: "MERGED", 1: "MERGED", 2: "MERGED", 3: "OPEN"})
    assert batch._land(hub, 9, "h9", _members(1, 2, 3)) == ""
    assert [c[:2] for c in hub.calls] == [("pr", "view"), ("api", "graphql"), ("pr", "view"), ("pr", "close")]
    assert hub.calls[2][2] == hub.calls[3][2] == "3"


# --- the plan flip shipment ------------------------------------------------------------------------------------------
def test_the_shipment_of_plan_rows_does_not_compile_its_throwaway_folder(tmp_path, monkeypatch):
    """Before: the checkout hook compiled 1,271 files of a folder that lives a few minutes (61 s, now 17 s)."""
    monkeypatch.delenv("FIELDKIT_COMPILE_LATER", raising=False)
    seen = []
    monkeypatch.setattr(proc, "run", lambda args, **kw: seen.append((args[:3], (kw.get("env") or {}).get("FIELDKIT_COMPILE_LATER"))))
    monkeypatch.setattr(keeper, "flip_pr", lambda run, *a, **k: (run("git", "worktree", "add"), (True, "pr"))[1])
    ports = keeper.Ports(str(tmp_path))
    monkeypatch.setattr(ports, "gh", lambda: types.SimpleNamespace(slug="o/r", _json=lambda *a: []), raising=False)
    assert ports.ship_flips_now({"docs/ROW.md": "x"}, ["G1"]) == (True, "pr")
    assert seen == [(["git", "worktree", "add"], "1")] and "FIELDKIT_COMPILE_LATER" not in os.environ
