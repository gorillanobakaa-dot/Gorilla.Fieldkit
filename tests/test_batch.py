"""fieldkit ship batch: a local bare repository plays GitHub; three PRs, one of them bad (plan P9, 2026-11-12).

Green path, a generated-file conflict regenerated, a real conflict left out, a red batch whose culprit is found in
<= log2(n)+1 runs, an infrastructure red that never bisects, and the item-8 selection (what a member's own green
head already proved is not run again).
"""
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit.method import batch, batchwatch, mergeproof as mp, strikes

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

GEN = """import hashlib, json, pathlib
cards = sorted(p.name for p in pathlib.Path("cards").glob("*.txt"))
out = json.dumps({"cards": cards}, indent=1) + "\\n"
import sys
if "--write" in sys.argv:
    pathlib.Path("index.json").write_text(out, encoding="utf-8", newline="\\n")
else:
    print(out, end="")
"""
POL = {"branch": "night/batch-{stamp}", "max": 10, "need_checks": ["windows", "ubuntu"],
       "generated": [{"path": "index.json", "regenerate": ["{python}", "gen.py", "--write"]}],
       "after_merge": ["index.json"], "culprit": {"max_rounds_extra": 1, "infra_reruns": True},
       "select": {"skip_proven": True, "overlap_risk": True}}


def git(repo, *a, check=True):
    r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)
    if check and r.returncode:
        raise AssertionError(f"git {' '.join(a)}: {r.stderr}")
    return r.stdout.strip()


def regen(repo):
    out = subprocess.run([sys.executable, "gen.py"], cwd=repo, capture_output=True, text=True, check=True).stdout
    Path(repo, "index.json").write_text(out, encoding="utf-8", newline="\n")


class FakeGH:
    slug = "o/r"

    def __init__(self, bare):
        self.bare, self.prs_, self.ci, self.closed, self.comments, self.merged = bare, {}, {}, [], [], []
        self.next_n, self.batch_prs_made, self.auto = 100, {}, []

    def add(self, n, branch, created, draft=False, auto=True, ci="green"):
        self.prs_[n] = {"number": n, "headRefName": branch, "baseRefName": "main", "isDraft": draft,
                        "createdAt": created, "state": "OPEN", "autoMergeRequest": {"x": 1} if auto else None}
        self.ci[n] = ci

    def head(self, branch):
        return git(self.bare, "rev-parse", f"refs/heads/{branch}")

    def batch_prs(self):
        for p in self.prs_.values():          # GitHub closes a pull request whose branch was deleted
            if p["state"] == "OPEN" and git(self.bare, "rev-parse", "--verify", "--quiet", f"refs/heads/{p['headRefName']}", check=False) == "":
                p["state"] = "CLOSED"
        return [dict(p, headRefOid=self.head(p["headRefName"])) for p in self.prs_.values() if p["state"] == "OPEN"]

    def required_ok(self, head, need):
        for n, p in self.prs_.items():
            if self.head(p["headRefName"]) == head:
                return self.ci[n], f"fake {self.ci[n]}"
        return "none", "unknown head"

    def pr(self, n):
        try:
            head = self.head(self.prs_[n]["headRefName"])
        except AssertionError:                  # the branch is gone from GitHub: the pull request is still there
            head = None
        return dict(self.prs_[n], headRefOid=head)

    def files(self, n):
        br = self.prs_[n]["headRefName"]
        return git(self.bare, "diff", "--name-only", f"main...{br}").split()

    def ready(self, n):
        self.prs_[n]["isDraft"] = False
        return True

    def create_pr(self, branch, base, title, body, draft=False):
        n = self.next_n
        self.next_n += 1
        self.prs_[n] = {"number": n, "headRefName": branch, "baseRefName": base, "isDraft": draft,
                        "createdAt": "2099", "state": "OPEN", "autoMergeRequest": None, "body": body}
        self.ci[n] = "green"
        return n, ""

    def auto_merge(self, n, head, base="main"):
        self.auto.append(n)
        return True, ""

    def merge(self, n, head):
        git(self.bare, "update-ref", "refs/heads/main", head)
        self.prs_[n]["state"] = "MERGED"
        self.merged.append(n)
        return True, ""

    def close(self, n, comment):
        self.prs_[n]["state"] = "CLOSED"
        self.closed.append((n, comment))
        return True, ""

    def comment(self, n, body):
        self.comments.append((n, body))
        return True, ""

    def base_head(self, base="main"):
        return self.head(base)


@pytest.fixture
def world(tmp_path, monkeypatch):
    for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "fieldkit-test", "GIT_COMMITTER_NAME": "t",
                 "GIT_COMMITTER_EMAIL": "fieldkit-test", "FIELDKIT_TESTCOST_DIR": str(tmp_path / "tc"),
                 "FIELDKIT_PARKED_FILE": str(tmp_path / "parked.json")}.items():
        monkeypatch.setenv(k, v)
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "clone", "-q", str(bare), str(seed)], check=True, capture_output=True)
    git(seed, "checkout", "-q", "-b", "main")
    (seed / "cards").mkdir()
    (seed / "cards" / "m.txt").write_text("m\n", encoding="utf-8")
    (seed / "gen.py").write_text(GEN, encoding="utf-8")
    (seed / "shared.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    regen(seed)
    git(seed, "add", "-A")
    git(seed, "commit", "-q", "-m", "seed")
    git(seed, "push", "-q", "-u", "origin", "main")
    repo = tmp_path / "zero"
    subprocess.run(["git", "clone", "-q", str(bare), str(repo)], check=True, capture_output=True)
    gh = FakeGH(bare)
    w = {"tmp": tmp_path, "bare": bare, "repo": repo, "gh": gh, "n": 0}

    def pr(n, branch, card=None, shared=None, test=None, **kw):
        d = tmp_path / f"s{n}"
        subprocess.run(["git", "clone", "-q", str(bare), str(d)], check=True, capture_output=True)
        git(d, "checkout", "-q", "-b", branch, "origin/main")
        if card:
            (d / "cards" / card).write_text(card + "\n", encoding="utf-8")
            regen(d)
        if shared:
            (d / "shared.txt").write_text(shared, encoding="utf-8")
        if test:
            (d / "tests").mkdir(exist_ok=True)
            (d / "tests" / f"test_{test[0]}.py").write_text(test[1], encoding="utf-8")
        git(d, "add", "-A")
        git(d, "commit", "-q", "-m", f"pr {n}")
        git(d, "push", "-q", "-u", "origin", branch)
        w["n"] += 1
        gh.add(n, branch, f"2026-11-12T0{w['n']}:00:00Z", **kw)
    w["pr"] = pr

    def push(work, base):                               # the mandate door is ship push; here the bare repo
        br = git(work, "branch", "--show-current")
        git(work, "push", "-q", "origin", f"HEAD:refs/heads/{br}", check=False)
        return {"ok": True, "branch": br}
    w["push"] = push
    # the fake repo has no tests/testmap.yaml: its files are not "unmapped" (F2.6 refuses those); no test covers them
    monkeypatch.setattr(batch, "tests_of", lambda repo, paths, base=None: set())
    return w


def no_parked(_branch):
    return None


def test_before_pr_ships_one_combined_tree_without_individual_prs(world):
    repo, bare, gh = world["repo"], world["bare"], world["gh"]
    for branch, filename, shared in (("feat/a", "a.txt", "ONE\ntwo\nthree\n"),
                                     ("feat/b", "b.txt", None), ("feat/conflict", "c.txt", "OTHER\ntwo\nthree\n")):
        git(repo, "checkout", "-qb", branch, "main")
        (repo / "cards" / filename).write_text(filename, encoding="utf-8")
        if shared:
            (repo / "shared.txt").write_text(shared, encoding="utf-8")
        regen(repo)
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", filename)

    shipped = []

    def shipper(work, *, base, title, body_file):
        branch = git(work, "branch", "--show-current")
        body = Path(body_file).read_text(encoding="utf-8")
        assert "fieldkit-batch" not in body  # Unproven members use the ordinary full-diff selection.
        push = world["push"](work, base)
        gh.create_pr(branch, base, title, body)
        shipped.append(branch)
        return push

    result = batch.before_pr(repo, ["feat/a", "feat/b", "feat/conflict"], pol=POL, shipper=shipper, gh=gh)
    assert result["ok"] and len(shipped) == len(gh.prs_) == 1
    assert [m["branch"] for m in result["members"]] == ["feat/a", "feat/b"]
    assert [m["source"] for m in result["left"]] == ["feat/conflict"]
    assert json.loads(git(bare, "show", f"refs/heads/{shipped[0]}:index.json"))["cards"] == ["a.txt", "b.txt", "m.txt"]
    assert git(bare, "for-each-ref", "--format=%(refname)", "refs/heads/feat/") == ""


def test_collect_with_only_reads_no_ci_of_a_pr_not_asked_for(world):
    """2026-12-09: `ship batch build --only 0` read the CI of every open PR; GitHub rate-limited the e2e jobs."""
    w, gh = world, world["gh"]
    w["pr"](2, "feat/b", card="b.txt")
    w["pr"](3, "feat/c", card="c.txt")
    asked = []
    real = gh.required_ok
    gh.required_ok = lambda head, need: asked.append(head) or real(head, need)
    assert batch.collect(gh, POL, parked=no_parked, only=[0]) == {"take": [], "left": [], "reads": 0, "unread": 0}
    assert asked == []
    assert [m["pr"] for m in batch.collect(gh, POL, parked=no_parked, only=[3])["take"]] == [3] and len(asked) == 1


def test_collect_reads_the_answers_side_by_side_and_keeps_the_oldest_first(world):
    """2026-12-23: 66 requests read one after another took 5 minutes of every batch."""
    import threading
    w, gh = world, world["gh"]
    for n in (1, 2, 3):
        w["pr"](n, f"feat/p{n}", card=f"p{n}.txt")
    together, real = threading.Barrier(3), gh.required_ok

    def ask(head, need):
        together.wait(60)                       # passes only when all three are asked at once
        return real(head, need)
    gh.required_ok = ask
    assert [m["pr"] for m in batch.collect(gh, POL, parked=no_parked)["take"]] == [1, 2, 3]


def test_collect_reads_no_ci_once_the_batch_is_full_and_stops_at_its_read_budget(world):
    """2026-12-10: e2e-ship-batch-collect read every open PR's CI on two runners and drained the CI token."""
    w, gh = world, world["gh"]
    for n in range(1, 9):
        w["pr"](n, f"feat/p{n}", card=f"p{n}.txt", ci="red" if n == 1 else "green")
    asked = []
    real = gh.required_ok
    gh.required_ok = lambda head, need: asked.append(head) or real(head, need)
    got = batch.collect(gh, POL, 1, parked=no_parked)
    assert [m["pr"] for m in got["take"]] == [2] and len(asked) == 2        # the red one, then the first green
    assert all("CI not read" in x["why"] for x in got["left"] if x["pr"] > 2)
    for n in range(2, 9):
        gh.ci[n] = "red"
    asked.clear()
    got = batch.collect(gh, POL, 1, parked=no_parked)
    assert got["take"] == [] and len(asked) == 4                             # budget max(2 x 1, 4)
    assert sum("read budget" in x["why"] for x in got["left"]) == 4
    assert (got["reads"], got["unread"]) == (4, 4)                           # G19.288 W22: the reads left are said


# -- 1. collect: only PRs green at their own head ----------------------------------------------------------------------
def test_collect_takes_only_green_nondraft_automerge_unparked_oldest_first(world):
    w, gh = world, world["gh"]
    w["pr"](5, "feat/e", card="e.txt")
    w["pr"](2, "feat/b", card="b.txt")
    w["pr"](3, "feat/red", card="r.txt", ci="red")
    w["pr"](4, "feat/draft", card="d.txt", draft=True)
    w["pr"](6, "feat/noauto", card="n.txt", auto=False)
    w["pr"](7, "feat/parked", card="p.txt")
    w["pr"](8, "feat/pending", card="q.txt", ci="pending")
    got = batch.collect(gh, POL, parked=lambda b: {"x": 1} if b == "feat/parked" else None)
    assert [m["pr"] for m in got["take"]] == [5, 2]                       # creation order, not number order
    why = {x["pr"]: x["why"] for x in got["left"]}
    assert "its own fix" in why[3] and "draft" in why[4] and "auto-merge" in why[6] and "parked" in why[7]
    assert "wait for it" in why[8]
    assert [m["pr"] for m in batch.collect(gh, POL, 1, parked=no_parked)["take"]] == [5]


# -- 2. build ------------------------------------------------------------------------------------------------------------
def test_build_regenerates_generated_conflict_and_leaves_a_real_conflict_out(world):
    w, gh = world, world["gh"]
    w["pr"](1, "feat/a", card="a.txt", shared="ONE\ntwo\nthree\n")
    w["pr"](2, "feat/b", card="b.txt")                                     # conflicts with #1 only in index.json
    w["pr"](3, "feat/c", card="c.txt", shared="uno\ntwo\nthree\n")         # a REAL conflict with #1 in shared.txt
    c = batch.collect(gh, POL, parked=no_parked)
    b = batch.build(w["repo"], c["take"], "main", POL, push=w["push"])
    assert b["ok"], b
    assert [m["pr"] for m in b["members"]] == [1, 2]
    assert b["left"] == [{"pr": 3, "why": "a real conflict in shared.txt", "files": ["shared.txt"]}]
    assert b["members"][1]["regenerated"] == ["index.json"]
    tip = b["branch"]
    idx = json.loads(git(w["bare"], "show", f"refs/heads/{tip}:index.json"))
    assert idx["cards"] == ["a.txt", "b.txt", "m.txt"]                    # the file is its generator's output
    assert git(w["bare"], "show", f"refs/heads/{tip}:shared.txt").startswith("ONE")
    kinds = [r["kind"] for r in batch.read_journal(w["repo"])]
    assert kinds.count("joined") == 2 and "left-out" in kinds
    built = [r for r in batch.read_journal(w["repo"]) if r["kind"] == "built"][-1]
    assert set(built["parts_s"]) == {"join", "hook", "generate", "push"}      # G19.571: seconds of each part


def test_a_generator_that_fails_leaves_the_pr_out_not_a_hand_edit(world):
    w, gh = world, world["gh"]
    w["pr"](1, "feat/a", card="a.txt")
    w["pr"](2, "feat/b", card="b.txt")
    bad = dict(POL, generated=[{"path": "index.json", "regenerate": ["{python}", "nonexistent.py"]}])
    b = batch.build(w["repo"], batch.collect(gh, POL, parked=no_parked)["take"], "main", bad, push=w["push"])
    assert [m["pr"] for m in b["members"]] == [1] and b["left"][0]["pr"] == 2 and "generator" in b["left"][0]["why"]


# -- 2b. the commit hook runs once per batch (G18.79) --------------------------------------------------------------------
HOOK = """#!/bin/sh
echo run >> "$FIELDKIT_TEST_HOOK_LOG"
if git diff --cached --name-only | grep -q '^cards/bad'; then echo "refused: a bad card"; exit 1; fi
if git diff --cached --name-only | grep -q '^cards/fix' && [ ! -f fixed.txt ]; then echo fixed > fixed.txt; git add fixed.txt; fi
exit 0
"""


def _hooked(w, monkeypatch):
    """A commit hook for the fake repository: counts its runs, refuses cards/bad*, writes fixed.txt for cards/fix*.
    -> a function that says how often it ran."""
    seed = w["tmp"] / "seed"
    (seed / "hooks").mkdir()
    (seed / "hooks" / "pre-commit").write_text(HOOK, encoding="utf-8", newline="\n")
    (seed / "hooks" / "post-commit").write_text('#!/bin/sh\necho after >> "$FIELDKIT_TEST_HOOK_LOG.after"\n',
                                                encoding="utf-8", newline="\n")
    git(seed, "add", "-A")
    git(seed, "update-index", "--chmod=+x", "hooks/pre-commit", "hooks/post-commit")
    git(seed, "commit", "-q", "-m", "the hook")
    git(seed, "push", "-q", "origin", "main")
    git(w["repo"], "config", "core.hooksPath", "hooks")
    log = w["tmp"] / "hook.log"
    monkeypatch.setenv("FIELDKIT_TEST_HOOK_LOG", log.as_posix())
    return lambda: len(log.read_text(encoding="utf-8").split()) if log.is_file() else 0


def _built(w, cards):
    for i, card in enumerate(cards, 1):
        w["pr"](i, f"feat/{card}", card=f"{card}.txt")
    take = batch.collect(w["gh"], POL, parked=no_parked)["take"]
    return batch.build(w["repo"], take, "main", POL, publish=False)


def _hook_rows(w):
    return [(r["members"], r["ok"]) for r in batch.read_journal(w["repo"]) if r["kind"] == "hook-once"]


def test_the_commit_hook_runs_once_for_the_whole_batch(world, monkeypatch):
    """2026-12-23, measured: 53 of the 57 s a member took to join were its commit hook (12 members = 11 minutes)."""
    runs = _hooked(world, monkeypatch)
    b = _built(world, ["a", "b", "c"])
    assert b["ok"] and [m["pr"] for m in b["members"]] == [1, 2, 3] and not b["left"], b
    assert runs() == 1                                                  # not once per member
    after = Path(str(world["tmp"] / "hook.log") + ".after")                # G18.93: --no-verify left this one running
    assert after.read_text(encoding="utf-8").split() == ["after"], "the hook after a commit: once, not once per member"
    assert _hook_rows(world) == [(3, True)]
    work = b["work"]
    assert git(work, "branch", "--show-current") == b["branch"] and git(work, "rev-parse", "HEAD") == b["head"]
    assert "hook once" not in git(work, "log", "--format=%s", "origin/main..HEAD")   # the check commit is thrown away
    assert json.loads(git(work, "show", "HEAD:index.json"))["cards"] == ["a.txt", "b.txt", "c.txt", "m.txt"]
    assert not git(work, "status", "--porcelain")


def test_a_member_the_hook_refuses_is_still_left_out_by_name(world, monkeypatch):
    runs = _hooked(world, monkeypatch)
    b = _built(world, ["a", "bad", "c"])
    assert b["ok"] and [m["pr"] for m in b["members"]] == [1, 3], b
    assert [x["pr"] for x in b["left"]] == [2] and "refused: a bad card" in b["left"][0]["why"], b["left"]
    assert runs() == 4                                                  # once for all three, then one each
    assert _hook_rows(world) == [(3, False)]
    assert "refused the joined tree" in [r["why"] for r in batch.read_journal(world["repo"]) if r["kind"] == "hook-once"][0]
    assert "bad.txt" not in git(b["work"], "ls-tree", "-r", "--name-only", "HEAD")


def test_a_file_the_hook_writes_itself_is_kept(world, monkeypatch):
    """The hook may stage a file of its own (the documentation map): the thrown-away check commit must not lose it."""
    runs = _hooked(world, monkeypatch)
    b = _built(world, ["a", "fix"])
    assert b["ok"] and [m["pr"] for m in b["members"]] == [1, 2], b
    assert git(b["work"], "show", "HEAD:fixed.txt") == "fixed"
    assert runs() == 3 and _hook_rows(world) == [(2, False)]


def test_one_member_alone_runs_its_own_hook(world, monkeypatch):
    runs = _hooked(world, monkeypatch)
    b = _built(world, ["a"])
    assert b["ok"] and [m["pr"] for m in b["members"]] == [1], b
    assert runs() == 1 and _hook_rows(world) == []


def _gated(w, monkeypatch, refuse, names=""):
    """The push door refuses a tree for which refuse(work) says so, as its static gates do. -> the alone-asks seen."""
    asked = []

    def push(work, base):
        if refuse(work):
            return {"ok": False, "state": "preflight", "error": "gate x: refused", "preflight": {"failed": [{"said": names}]}}
        return w["push"](work, base)

    def gate(work, base):
        asked.append(git(work, "log", "-1", "--format=%s"))
        return (False, "proof-rows: cards/bad.txt is refused -> FIX: mend it") if refuse(work) else (True, "")

    monkeypatch.setattr(batch, "_gate", gate)
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    return push, asked


def test_a_member_the_push_gates_refuse_alone_leaves_and_the_rest_merges(world, monkeypatch):
    """G18.94, 2026-12-23 14:26: 13 members, the push refused for two of them, the same 13 built again every round."""
    w, gh = world, world["gh"]
    for i, c in enumerate(["a", "bad", "c"], 1):
        w["pr"](i, f"feat/{c}", card=f"{c}.txt")
    push, asked = _gated(w, monkeypatch, lambda work: (Path(work) / "cards" / "bad.txt").exists(), "DEAD cards/bad.txt row 3")
    r = batch.run(w["repo"], gh, pol=POL, push=push, waiter=lambda n: {"ok": True})
    assert r["ok"] and sorted(r["merged"]) == [1, 3] and [x["pr"] for x in r["dropped"]] == [2], r
    assert len(asked) == 1 and "feat/bad" in asked[0], "only the member whose file the refusal names is asked alone"
    said = [body for n, body in gh.comments if n == 2]
    assert len(said) == 1 and "cards/bad.txt is refused" in said[0] and "the batch being built" in said[0], gh.comments
    assert str(w["tmp"]) not in said[0] and w["tmp"].as_posix() not in said[0], "no local path goes to GitHub"
    rows = batch.read_journal(w["repo"])
    assert [(x["pr"], x["head"]) for x in rows if x["kind"] == "dropped"] == [(2, gh.head("feat/bad"))]
    assert [x["pr"] for x in rows if x["kind"] == "gate-refused"] == [2]
    assert "alone on today's main" in (mp.state_dir(w["repo"]) / "batch-brief-2.md").read_text(encoding="utf-8")


def test_a_member_refused_only_in_the_joined_batch_leaves_and_the_rest_merges(world, monkeypatch):
    """G19.510, 2026-12-28 12:11: 16 changes, each green alone; one moved a file a rule named; nothing merged, 3 times."""
    w, gh = world, world["gh"]
    for i, c in enumerate(["a", "mover", "c"], 1):
        w["pr"](i, f"feat/{c}", card=f"{c}.txt")
    both = lambda work: all((Path(work) / "cards" / f"{c}.txt").exists() for c in ("a", "mover"))   # noqa: E731
    push, asked = _gated(w, monkeypatch, both, "rule x: proof cards/mover.txt is not a file here")
    r = batch.run(w["repo"], gh, pol=POL, push=push, waiter=lambda n: {"ok": True})
    assert r["ok"] and sorted(r["merged"]) == [1, 3] and [x["pr"] for x in r["dropped"]] == [2], r
    assert len(asked) == 1 and "feat/mover" in asked[0], "only the member the refusal names is asked alone"
    said = [body for n, body in gh.comments if n == 2]
    assert len(said) == 1 and "proof cards/mover.txt is not a file here" in said[0], gh.comments
    assert "joined with the other changes" in (mp.state_dir(w["repo"]) / "batch-brief-2.md").read_text(encoding="utf-8")


def test_a_refusal_that_names_every_member_or_got_no_clean_answer_puts_nobody_out():
    a, b = {"pr": 1}, {"pr": 2}
    assert batch.only_together([a, b], [a, b], [(a, ""), (b, "")], "said") == []
    assert batch.only_together([], [a, b], [(a, ""), (b, "")], "said") == []
    assert batch.only_together([a], [a, b], [(a, "slow: TimeoutExpired")], "said") == []
    assert [m["pr"] for m, why in batch.only_together([a], [a, b], [(a, "")], "said")] == [1]


def test_a_push_gate_that_ran_out_of_time_puts_nobody_out(world, monkeypatch):
    """G18.130, 2026-12-23 20:01: a slow answer from GitHub put three good members out and the batch was built twice."""
    w, gh = world, world["gh"]
    for i, c in enumerate("ab", 1):
        w["pr"](i, f"feat/{c}", card=f"{c}.txt")
    slow = ["TimeoutExpired: Command 'python' timed out after 80 seconds"]
    push, asked = _gated(w, monkeypatch, lambda work: bool(slow), slow[0])

    def once_slow(work, base):
        p = push(work, base)
        slow.clear()
        return p
    r = batch.run(w["repo"], gh, pol=POL, push=once_slow, waiter=lambda n: {"ok": True})
    assert r["ok"] and sorted(r["merged"]) == [1, 2] and not r["dropped"] and asked == [], r


def test_a_member_whose_own_ask_ran_out_of_time_stays(world, monkeypatch):
    w = world
    w["pr"](1, "feat/a", card="a.txt")
    monkeypatch.setattr(batch, "_gate", lambda work, base: (False, "slow: TimeoutExpired: Command 'python' timed out"))
    monkeypatch.setattr(batch, "merge_member", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(batch, "_ref", lambda m: "HEAD")
    start = mp.rev(w["repo"], "HEAD")
    assert batch.refused_alone(w["repo"], start, "night/x", [{"pr": 1}], POL, [], "main", "") == []


def test_a_refusal_that_names_no_member_is_not_built_again_until_a_head_or_main_changes(world, monkeypatch):
    w, gh = world, world["gh"]
    for i, c in enumerate("ab", 1):
        w["pr"](i, f"feat/{c}", card=f"{c}.txt")
    both = lambda work: all((Path(work) / "cards" / f"{c}.txt").exists() for c in "ab")   # noqa: E731 - only joined
    push, asked = _gated(w, monkeypatch, both)
    joins = lambda: sum(1 for x in batch.read_journal(w["repo"]) if x["kind"] == "joined")   # noqa: E731
    r = batch.run(w["repo"], gh, pol=POL, push=push, waiter=lambda n: {"ok": True})
    assert r["state"] == "push-refused" and not r["ok"] and len(asked) == 2 and joins() == 2, r
    assert not gh.comments and not r["dropped"], "each passes alone: nobody is blamed"
    r = batch.run(w["repo"], gh, pol=POL, push=push, waiter=lambda n: {"ok": True})
    assert r["state"] == "refused-unchanged" and joins() == 2, "the same heads on the same main: nothing is built"
    assert [x["kind"] for x in batch.status(w["repo"])["last"]][-1] == "stopped", "status shows the refusal"
    seed = w["tmp"] / "seed"                                  # main moves: the answer may differ, so it is built again
    (seed / "more.txt").write_text("x\n", encoding="utf-8")
    git(seed, "add", "-A")
    git(seed, "commit", "-q", "-m", "main moves")
    git(seed, "push", "-q", "origin", "main")
    r = batch.run(w["repo"], gh, pol=POL, push=push, waiter=lambda n: {"ok": True})
    assert r["state"] == "push-refused" and joins() == 4, r


def test_a_run_that_merged_starts_the_next_and_one_that_merged_nothing_ends_the_chain(monkeypatch, tmp_path):
    """G18.93, 2026-12-23: a batch merged at 13:37, the next run started at 14:01 with the keeper's pass; five green
    PRs waited. The run starts its successor (a new process: the code of that moment) only when it merged something."""
    started = []

    def start(repo):
        started.append(str(repo))
        return {"ok": True, "pid": 5}

    assert batch.follow("work", {"merged": [1, 2]}, start=start) == {"ok": True, "pid": 5}
    assert started == [os.path.abspath("work")], "named whole: the next run stands in another folder"
    assert batch.follow("work", {"merged": [], "state": "nothing-to-batch"}, start=start) is None, "the chain ends"
    assert batch.follow("work", {"state": "held"}, start=start) is None
    assert batch.follow("work", {"merged": [1]}, only=[1], start=start) is None, "--only is one asked batch"
    assert len(started) == 1
    monkeypatch.setattr(batch, "BatchGH", lambda repo: None)          # the command line asks it after every run
    monkeypatch.setattr(batch, "run", lambda *a, **k: {"ok": True, "state": "merged", "merged": [7]})
    monkeypatch.setattr(batchwatch, "start", start)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)  # the queue lock lives in the clone (G19.145)
    assert batch.main(["run", "--repo", str(tmp_path)]) == 0 and started[1:] == [str(tmp_path)]
    assert batch.main(["run", "--repo", str(tmp_path), "--only", "7"]) == 0 and len(started) == 2
    assert not batch.train.running(str(tmp_path)), "a finished run leaves the queue free for the next"


def _asked(world, monkeypatch, pol):
    """Three members through run(); -> (what the test picker was asked, the batch PR's text)."""
    w, gh = world, world["gh"]
    for i, c in enumerate("abc", 1):
        w["pr"](i, f"feat/{c}", card=f"{c}.txt")
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    asked = []
    monkeypatch.setattr(batch, "tests_of", lambda where, files, base=None: asked.append(sorted(files)) or {"tests/test_x.py"})
    r = batch.run(w["repo"], gh, pol=pol, push=w["push"], waiter=lambda n: {"ok": True})
    assert r["ok"] and sorted(r["merged"]) == [1, 2, 3], r
    return asked, gh.prs_[100]["body"]


def test_a_whole_suite_batch_asks_the_test_picker_once_for_all_members(world, monkeypatch):
    """2026-12-23: one ask per member (6 to 11 s each) for a list CI does not read when the whole suite runs."""
    asked, body = _asked(world, monkeypatch, POL)
    assert len(asked) == 1 and {"cards/a.txt", "cards/b.txt", "cards/c.txt"} <= set(asked[0]), asked
    assert '"tests": null' in body and '"full": true' in body


def test_a_selected_batch_still_asks_per_member_and_names_its_tests(world, monkeypatch):
    asked, body = _asked(world, monkeypatch, dict(POL, select=dict(POL["select"], full_suite=False)))
    assert len(asked) >= 3 and '"tests": [' in body and '"full"' not in body, (asked, body)


# -- 3. run: green ---------------------------------------------------------------------------------------------------------
def test_run_green_merges_one_pr_and_closes_the_members(world, monkeypatch):
    w, gh = world, world["gh"]
    for i, c in enumerate("abc", 1):
        w["pr"](i, f"feat/{c}", card=f"{c}.txt")
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    r = batch.run(w["repo"], gh, pol=POL, push=w["push"], waiter=lambda n: {"ok": True})
    assert r["ok"] and r["state"] == "merged" and sorted(r["merged"]) == [1, 2, 3], r
    assert gh.merged == [100] and gh.auto == [100]
    assert sorted(n for n, _ in gh.closed) == [1, 2, 3]                    # none was merged by GitHub itself here
    body = gh.prs_[100]["body"]
    assert all(f"#{i}" in body for i in (1, 2, 3)) and "fieldkit-batch" in body


def test_a_merge_github_refuses_closes_no_member_as_merged(world, monkeypatch):
    gh = world["gh"]
    for i, c in enumerate("abc", 1):
        world["pr"](i, f"feat/{c}", card=f"{c}.txt")
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    monkeypatch.setattr(gh, "merge", lambda n, head: (False, "Pull request is in draft state"))
    r = batch.run(world["repo"], gh, pol=POL, push=world["push"], waiter=lambda n: {"ok": True})
    assert r["state"] == "not-merged" and "draft" in r["error"] and r["merged"] == []
    assert gh.closed == [] and all(gh.prs_[n]["state"] == "OPEN" for n in (1, 2, 3))


@pytest.mark.parametrize("path, held", [("fieldkit/autopilot/hardlines.py", True), ("fieldkit/method/mutate.py", True),
                                        ("fieldkit/autopilot/toolrouter.py", False)])
def test_a_file_only_the_owner_may_change_never_rides_in_a_batch(world, path, held):
    gh = world["gh"]
    for i, c in enumerate("abc", 1):
        world["pr"](i, f"feat/{c}", card=f"{c}.txt")
    d = world["tmp"] / "s2"
    (d / path).parent.mkdir(parents=True, exist_ok=True)
    (d / path).write_text("x = 1\n", encoding="utf-8")
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "touches a guard file")
    git(d, "push", "-q", "origin", "HEAD")
    b = batch.build(world["repo"], _collect(gh)["take"], pol=POL, push=world["push"])
    assert [m["pr"] for m in b["members"]] == ([1, 3] if held else [1, 2, 3])
    assert [x["pr"] for x in b["left"] if "only the owner" in x["why"]] == ([2] if held else [])


def test_unmapped_file_refuses_the_batch_and_names_it_like_ci_tests(world, monkeypatch):
    """F2.6: batch and .github/ci_tests.py share one rule: an unmapped file fails closed and is named."""
    w, gh = world, world["gh"]
    for i, c in enumerate("ab", 1):
        w["pr"](i, f"feat/{c}", card=f"{c}.txt")
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    monkeypatch.setattr(batch, "tests_of", lambda *a, **k: (_ for _ in ()).throw(
        batch.Unmapped("no test covers fieldkit/x.py: map each in tests/testmap.yaml")))
    r = batch.run(w["repo"], gh, pol=POL, push=w["push"], waiter=lambda n: {"ok": True})
    assert not r["ok"] and r["state"] == "unmapped" and "fieldkit/x.py" in r["error"], r
    assert gh.merged == [] and 100 not in gh.prs_                      # no PR was opened
    last = batch.read_journal(w["repo"])[-1]                           # detached: the journal is the only witness
    assert last["kind"] == "stopped" and last["state"] == "unmapped" and "fieldkit/x.py" in last["why"], last


def test_one_unmapped_pr_is_left_out_and_the_rest_merge(world, monkeypatch):
    """2026-12-19: one file with no test kept batches of 36 to 50 PRs from opening a PR at all."""
    w, gh = world, world["gh"]
    for i, c in enumerate("abc", 1):
        w["pr"](i, f"feat/{c}", card=f"{c}.txt")
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    asked = []

    def tests_of(where, files, base=None):
        asked.append(str(where))
        if any(f.endswith("b.txt") for f in files):
            raise batch.Unmapped("no test covers cards/b.txt: map each in tests/testmap.yaml")
        return {"tests/test_x.py"}
    monkeypatch.setattr(batch, "tests_of", tests_of)
    r = batch.run(w["repo"], gh, pol=POL, push=w["push"], waiter=lambda n: {"ok": True})
    assert r["ok"] and r["merged"] == [1, 3], r
    assert [x["pr"] for x in r["left"]] == [2] and "b.txt" in r["left"][0]["why"], r["left"]
    assert asked and str(w["repo"]) not in asked                       # the joined tree is judged, not this checkout


def test_a_member_with_a_placeholder_identity_joins_as_one_commit_of_the_owner(world, monkeypatch):
    """2026-12-20: 89 of 104 open PRs had commits by your-email@example.com; the guard refused every batch with one."""
    w, gh = world, world["gh"]
    for i, c in enumerate("ab", 1):
        w["pr"](i, f"feat/{c}", card=f"{c}.txt")
    heads = {i: gh.head(f"feat/{c}") for i, c in enumerate("ab", 1)}
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    monkeypatch.setattr(batch, "_strangers", lambda work, rng: ["x"] if heads[1] in git(work, "rev-list", rng).split() else [])
    r = batch.run(w["repo"], gh, pol=POL, push=w["push"], waiter=lambda n: {"ok": True})
    assert r["ok"] and r["merged"] == [1, 2], r
    on_main = git(w["bare"], "rev-list", "main").split()
    assert heads[1] not in on_main and heads[2] in on_main              # only the placeholder one is carried
    assert json.loads(git(w["bare"], "show", "main:index.json"))["cards"] == ["a.txt", "b.txt", "m.txt"]
    assert 1 in [n for n, _ in gh.closed]                               # GitHub cannot see it as merged: closed with a note
    assert f"at {heads[1][:10]}" in git(w["bare"], "log", "--format=%B", "main")


def test_a_batch_never_shares_the_merge_trains_clone(world, monkeypatch):
    """2026-12-20: the train switched branches in the shared clone and the batch left out 31 of 31 PRs."""
    asked = []

    def clone_for(repo, purpose="train-clone"):
        asked.append(purpose)
        raise RuntimeError("stop here")
    monkeypatch.setattr(batch.train, "clone_for", clone_for)
    with pytest.raises(RuntimeError, match="stop here"):
        batch.build(world["repo"], [], pol=POL)
    assert asked == ["batch-clone"]


def _collect(gh):
    return {"take": [{"pr": p["number"], "branch": p["headRefName"], "head": p["headRefOid"]}
                                         for p in sorted(gh.batch_prs(), key=lambda p: p["createdAt"])], "left": []}


# -- 4. run: red, the culprit ------------------------------------------------------------------------------------------------
BAD = ("bad", "def test_y():\n    assert False\n")
OK = lambda name: (name, "def test_ok():\n    assert True\n")           # noqa: E731


def make_red_world(w, n_members, bad_index):
    for i in range(1, n_members + 1):
        t = BAD if i == bad_index else OK(f"ok{i}")
        w["pr"](i, f"feat/m{i}", card=f"m{i}.txt", test=t)


def red_waiter(w):
    def wait(n):
        br = w["gh"].prs_[n]["headRefName"]
        has_bad = subprocess.run(["git", "-C", str(w["bare"]), "cat-file", "-e", f"refs/heads/{br}:tests/test_bad.py"],
                                 capture_output=True).returncode == 0
        if has_bad:
            return {"ok": False, "state": "red", "log": ["FAILED tests/test_bad.py::test_y - assert False"]}
        return {"ok": True}
    return wait


def finder_with(tmap):
    return lambda log, files, repo, is_green=None: batch.find_culprit(log, files, repo, is_green, POL,
                                                                      tests_of_=lambda pr: tmap[pr])


@pytest.mark.parametrize("n,bad", [(3, 2), (4, 4), (5, 1)])
def test_red_batch_bisects_to_the_culprit_in_log2_runs_and_the_rest_merges(world, monkeypatch, n, bad):
    w, gh = world, world["gh"]
    make_red_world(w, n, bad)
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    # every member covers the failing test file: ownership alone cannot name the culprit, so it bisects
    tmap = {i: {"tests/test_bad.py"} for i in range(1, n + 1)}
    r = batch.run(w["repo"], gh, pol=POL, push=w["push"], waiter=red_waiter(w), finder=finder_with(tmap))
    assert r["ok"] and r["state"] == "merged", json.dumps(r, default=str)
    assert [d["pr"] for d in r["dropped"]] == [bad]
    assert r["dropped"][0]["how"] == "bisect"
    assert r["dropped"][0]["runs"] <= math.log2(n) + 1
    assert sorted(r["merged"]) == [i for i in range(1, n + 1) if i != bad]
    assert any(c[0] == bad and "Dropped from batch" in c[1] for c in gh.comments)
    brief = Path(r["dropped"][0]["brief"]).read_text(encoding="utf-8")
    assert f"PR #{bad}" in brief and "test_bad.py::test_y" in brief


def test_the_owners_of_a_failed_test_go_apart_and_the_rest_merges_in_one_run(world, monkeypatch):
    """G18.117: halves of six members took 7 runs to find the fifth; two owners apart take 5, and four merge at once."""
    w, gh, waits = world, world["gh"], []
    make_red_world(w, 6, 5)
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    tmap = {i: {"tests/test_bad.py"} if i in (4, 5) else {f"tests/test_ok{i}.py"} for i in range(1, 7)}
    inner = red_waiter(w)
    r = batch.run(w["repo"], gh, pol=POL, push=w["push"], waiter=lambda n: waits.append(n) or inner(n), finder=finder_with(tmap))
    assert r["ok"] and r["state"] == "merged" and [d["pr"] for d in r["dropped"]] == [5], json.dumps(r, default=str)
    merged = [sorted(x["members"]) for x in batch.read_journal(w["repo"]) if x["kind"] == "merged"]
    assert merged[0] == [1, 2, 3, 6] and sorted(r["merged"]) == [1, 2, 3, 4, 6]
    assert len(waits) == 5


def test_one_owner_of_every_failing_test_is_the_culprit_with_no_bisect_run(world, monkeypatch):
    w, gh = world, world["gh"]
    make_red_world(w, 3, 3)
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    tmap = {1: {"tests/test_ok1.py"}, 2: {"tests/test_ok2.py"}, 3: {"tests/test_bad.py"}}
    r = batch.run(w["repo"], gh, pol=POL, push=w["push"], waiter=red_waiter(w), finder=finder_with(tmap))
    assert r["dropped"][0]["pr"] == 3 and r["dropped"][0]["runs"] == 0 and r["state"] == "merged"
    assert "bisect-run" not in [x["kind"] for x in batch.read_journal(w["repo"])]


def _nobodys_world(w, monkeypatch, answers, rerun=(True, [7], "")):
    """Three green members, a batch whose waits answer `answers` in turn, a GitHub that can re-run failed jobs."""
    gh = w["gh"]
    for i, c in enumerate("abc", 1):
        w["pr"](i, f"feat/{c}", card=f"{c}.txt")
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    calls = {"rerun": [], "waits": 0, "slept": 0, "states": ["red", "red", "pending"]}
    gh.rerun_failed = lambda sha: (calls["rerun"].append(sha), rerun)[1]
    gh.ci_state = lambda sha: (calls["states"].pop(0) if calls["states"] else "pending", "")

    def wait(n):
        calls["waits"] += 1
        return answers[min(calls["waits"], len(answers)) - 1]

    def sleep(s):
        calls["slept"] += 1
    return gh, calls, wait, sleep


@pytest.mark.parametrize("word", ["unproven", "flake"])
def test_a_batch_red_that_is_nobodys_re_runs_its_failed_jobs_once_and_merges(world, monkeypatch, word):
    gh, calls, wait, sleep = _nobodys_world(world, monkeypatch, [{"ok": False, "state": word}, {"ok": True}])
    r = batch.run(world["repo"], gh, pol=POL, push=world["push"], waiter=wait, sleep=sleep)
    assert r["ok"] and r["state"] == "merged" and sorted(r["merged"]) == [1, 2, 3], json.dumps(r, default=str)
    assert len(calls["rerun"]) == 1 and calls["waits"] == 2 and calls["slept"] == 2     # waited while it still read red
    kinds = [(x["kind"], x.get("state") or x.get("was")) for x in batch.read_journal(world["repo"])]
    assert ("ci", word) in kinds and ("rerun", word) in kinds and ("ci", "green") in kinds
    assert not any(n == 100 for n, _ in gh.closed)                              # the batch was merged, never rebuilt


def test_a_batch_repaired_by_a_push_is_re_run_and_merged_at_its_new_head(world, monkeypatch):
    """2026-12-24, batch PR 3085: repaired by a push, it was re-run at the head it was built with: seven minutes lost."""
    gh, calls, wait, sleep = _nobodys_world(world, monkeypatch, [{"ok": False, "state": "unproven"}, {"ok": True}])
    seed = world["tmp"] / "s1"

    def repaired_then_wait(n):
        if not calls["waits"]:
            br = gh.prs_[n]["headRefName"]
            git(seed, "fetch", "-q", "origin", br)
            git(seed, "checkout", "-q", "-b", "repair", "FETCH_HEAD")
            git(seed, "commit", "-q", "--allow-empty", "-m", "the repair")
            git(seed, "push", "-q", "origin", f"HEAD:refs/heads/{br}")
        return wait(n)
    r = batch.run(world["repo"], gh, pol=POL, push=world["push"], waiter=repaired_then_wait, sleep=sleep)
    new = git(seed, "rev-parse", "HEAD").strip()
    assert r["ok"] and calls["rerun"] == [new] and gh.head("main") == new, json.dumps(r, default=str)


def test_a_second_red_that_is_nobodys_is_not_re_run_again_and_the_batch_stays_open(world, monkeypatch):
    gh, calls, wait, sleep = _nobodys_world(world, monkeypatch, [{"ok": False, "state": "unproven", "why": "w"}])
    r = batch.run(world["repo"], gh, pol=POL, push=world["push"], waiter=wait, sleep=sleep)
    assert not r["ok"] and r["state"] == "unproven" and r["merged"] == [] and "stays open" in r["next"]
    assert len(calls["rerun"]) == 1 and calls["waits"] == 2 and gh.closed == [] and gh.merged == []


@pytest.mark.parametrize("answer,rerun", [({"ok": False, "state": "main-red"}, (True, [7], "")),       # main's own red
                                          ({"ok": False, "state": "unproven"}, (False, [], "no failed run"))])
def test_mains_red_and_a_refused_re_run_wait_once_only(world, monkeypatch, answer, rerun):
    gh, calls, wait, sleep = _nobodys_world(world, monkeypatch, [answer], rerun)
    r = batch.run(world["repo"], gh, pol=POL, push=world["push"], waiter=wait, sleep=sleep)
    assert r["state"] == answer["state"] and calls["waits"] == 1 and calls["slept"] == 0 and gh.merged == []
    assert len(calls["rerun"]) == (0 if answer["state"] == "main-red" else 1)


T_OTHER = "tests/test_other.py::test_t"


def _twice_world(w, monkeypatch, n_members, red_with):
    """`n_members` green PRs; a batch that holds one of `red_with` is red on ONE test no member owns, on every run."""
    gh = w["gh"]
    for i in range(1, n_members + 1):
        w["pr"](i, f"feat/m{i}", card=f"m{i}.txt")
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    gh.rerun_failed = lambda sha: (True, [7], "")
    gh.ci_state = lambda sha: ("pending", "")
    waits = []

    def wait(n):
        br = gh.prs_[n]["headRefName"]
        waits.append(br)
        if any(subprocess.run(["git", "-C", str(w["bare"]), "cat-file", "-e", f"refs/heads/{br}:cards/m{i}.txt"],
                              capture_output=True).returncode == 0 for i in red_with):
            return {"ok": False, "state": "unproven", "log": [f"FAILED {T_OTHER} - assert False"]}
        return {"ok": True}
    return gh, wait, waits, finder_with({i: {f"tests/test_ok{i}.py"} for i in range(1, n_members + 1)})


def test_a_batch_red_twice_on_the_same_test_is_searched_and_the_rest_merges(world, monkeypatch):
    """G18.84 (batch PR 2662, 2026-12-23): one test red on both runs. The batch stayed open, the next pass closed it and
    built the same four members again. Now it is split like any red: three merge, the one that breaks the test is told."""
    gh, wait, waits, finder = _twice_world(world, monkeypatch, 4, red_with=[3])
    r = batch.run(world["repo"], gh, pol=POL, push=world["push"], waiter=wait, finder=finder, sleep=lambda s: None)
    assert r["ok"] and r["state"] == "merged" and sorted(r["merged"]) == [1, 2, 4], json.dumps(r, default=str)
    assert [(d["pr"], d["how"]) for d in r["dropped"]] == [(3, "alone on main, the same test red on two runs")]
    assert r["unattributed"] == [] and len(waits) == 8           # the four twice, [1,2], [3,4] twice, [3] twice, [4]
    rows = batch.read_journal(world["repo"])
    assert [x["tests"] for x in rows if x["kind"] == "red-twice"] == [[T_OTHER]] * 3
    assert "nobodys-test" not in [x["kind"] for x in rows]
    assert [x["pr"] for x in rows if x["kind"] == "dropped" and x.get("head")] == [3]      # it waits for a new commit
    assert any(n == 3 and T_OTHER in body for n, body in gh.comments) and gh.prs_[3]["state"] == "OPEN"


def test_a_test_red_on_two_systems_is_searched_with_no_re_run(world, monkeypatch):
    """Batch PR 2922 (2026-12-23): the first log held the same red from both systems; the batch was re-run for 12 minutes."""
    gh, wait, waits, finder = _twice_world(world, monkeypatch, 4, red_with=[3])
    asked = []
    gh.rerun_failed = lambda sha: asked.append(sha) or (True, [7], "")

    def both(n):
        res = wait(n)
        return res if res.get("ok") else {**res, "log": [*res["log"], batch.train.TWO_SYSTEMS + T_OTHER]}
    r = batch.run(world["repo"], gh, pol=POL, push=world["push"], waiter=both, finder=finder, sleep=lambda s: None)
    assert r["ok"] and sorted(r["merged"]) == [1, 2, 4] and asked == [], json.dumps(r, default=str)
    assert [d["pr"] for d in r["dropped"]] == [3] and len(waits) == 5            # the four, [1,2], [3,4], [3], [4]


def test_a_test_red_twice_in_every_group_is_nobodys_and_is_searched_for_once(world, monkeypatch):
    gh, wait, waits, finder = _twice_world(world, monkeypatch, 2, red_with=[1, 2])
    r = batch.run(world["repo"], gh, pol=POL, push=world["push"], waiter=wait, finder=finder, sleep=lambda s: None)
    assert not r["ok"] and r["state"] == "unexplained" and r["merged"] == [] and r["dropped"] == [], json.dumps(r, default=str)
    assert sorted(x["pr"] for x in r["unattributed"]) == [1, 2] and set(r["unattributed"][0]) == {"pr", "why", "log"}
    assert gh.comments == [] and batch.nobodys_tests(world["repo"]) == {T_OTHER}      # nobody is blamed for main's test
    log = [f"FAILED {T_OTHER} - assert False"]
    assert batch.red_twice(world["repo"], log, log) == []        # the next red on it stays open: no second search
    assert batch.red_twice(world["repo"], log + ["FAILED tests/test_n.py::test_n - x"], log + [
        "FAILED tests/test_n.py::test_n - x"]) == ["tests/test_n.py::test_n"]              # another test is still searched
    batch.journal(world["repo"], "merged", pr=9, members=[9])
    assert batch.red_twice(world["repo"], log, log) == [T_OTHER]                 # a batch merged since: the test passed
    assert batch.red_twice(world["repo"], log, ["FAILED tests/test_z.py::test_z - x"]) == []     # two different accidents


def test_a_refused_re_run_is_one_run_and_never_a_search(world, monkeypatch):
    red = {"ok": False, "state": "unproven", "log": [f"FAILED {T_OTHER} - assert False"]}
    gh, calls, wait, sleep = _nobodys_world(world, monkeypatch, [red], rerun=(False, [], "no failed run"))
    r = batch.run(world["repo"], gh, pol=POL, push=world["push"], waiter=wait, sleep=sleep)
    assert r["state"] == "unproven" and calls["waits"] == 1 and gh.closed == [] and "stays open" in r["next"]


def test_an_infrastructure_red_re_runs_and_never_bisects():
    log = ["Temporary failure resolving 'archive.ubuntu.com'", "E: Failed to fetch http://x"]
    got = batch.find_culprit(log, {1: ["a"], 2: ["b"]}, is_green=lambda s: pytest.fail("bisected an infra red"), pol=POL)
    assert got["state"] == "infra"


def test_a_log_nobody_explains_goes_to_a_model_not_a_guess():
    got = batch.find_culprit(["Segmentation fault"], {1: ["a"]}, pol=POL)
    assert got["state"] == "unexplained" and "counsel" in got["next"]


def test_a_failed_test_named_in_an_infra_looking_log_is_never_infra():
    log = ["Temporary failure resolving 'x'", "FAILED tests/test_a.py::test_x - boom"]
    got = batch.find_culprit(log, {1: ["a"]}, pol=POL, tests_of_=lambda pr: {"tests/test_a.py"})
    assert got["state"] == "culprit" and got["pr"] == 1


# -- the pure parts --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("n", [2, 3, 5, 8, 13, 50])
def test_bisect_finds_each_position_within_the_budget(n):
    members = list(range(n))
    for bad in members:
        seen = []

        def is_green(subset, bad=bad):
            seen.append(len(subset))
            return bad not in subset
        got, runs = batch.bisect(members, is_green)
        assert got == bad and runs == len(seen) <= batch.runs_allowed(n, POL)


def test_attribute_one_owner_many_owners_and_no_owner():
    assert batch.attribute({"t1.py"}, {1: {"t1.py"}, 2: {"t2.py"}}) == ("culprit", 1)
    assert batch.attribute({"t1.py", "t2.py"}, {1: {"t1.py", "t2.py"}, 2: {"t2.py"}}) == ("culprit", 1)
    assert batch.attribute({"t1.py"}, {1: {"t1.py"}, 2: {"t1.py"}}) == ("candidates", [1, 2])
    assert batch.attribute({"t1.py", "t2.py"}, {1: {"t1.py"}, 2: {"t2.py"}}) == ("candidates", [1, 2])
    assert batch.attribute({"tx.py"}, {1: {"t1.py"}, 2: {"t2.py"}}) == ("candidates", [1, 2])


def test_a_failed_file_nobody_owns_does_not_clear_the_one_member_that_owns_the_real_failure():
    """Batch PR 2777 (2026-12-23): `tests/t.py` was a name inside a source line the traceback printed. It had no owner,
    so no member owned EVERY failed file and 22 members were split in halves for a test one member's change broke."""
    owners = {1: {"tests/a.py"}, 2: {"tests/b.py"}, 3: {"tests/b.py"}}
    assert batch.attribute({"tests/t.py", "tests/a.py"}, owners) == ("culprit", 1)
    assert batch.attribute({"tests/t.py", "tests/b.py"}, owners) == ("candidates", [2, 3])
    assert batch.attribute({"tests/t.py"}, owners) == ("candidates", [1, 2, 3])          # nobody's alone: everybody, as before


# -- item 8: do not re-test what a member's green head proved ------------------------------------------------------------------
def test_select_runs_only_overlap_and_batch_written_files(monkeypatch):
    cover = {"a.py": {"tests/t_a.py", "tests/t_ab.py"}, "b.py": {"tests/t_b.py", "tests/t_ab.py"},
             "c.py": {"tests/t_c.py"}, "gen.json": {"tests/t_gen.py"}}
    monkeypatch.setattr(batch, "tests_of", lambda repo, paths, base=None: set().union(*[cover[p] for p in paths]))
    got = batch.select(".", {1: ["a.py"], 2: ["b.py"], 3: ["c.py"]}, regenerated=["gen.json"], pol=POL)
    assert got["tests"] == ["tests/t_ab.py", "tests/t_gen.py"]
    assert got["proven"] == ["tests/t_a.py", "tests/t_b.py", "tests/t_c.py"]
    assert got["owners"]["tests/t_ab.py"] == [1, 2]
    off = dict(POL, select={"skip_proven": False, "overlap_risk": True})
    assert len(batch.select(".", {1: ["a.py"], 2: ["b.py"], 3: ["c.py"]}, pol=off)["tests"]) == 4


def test_policy_file_is_data_with_the_generated_files_the_owner_named():
    pol = batch.policy()
    paths = [g["path"] for g in pol["generated"]]
    assert {"fieldkit/desk/platform_index.json", "fieldkit/desk/tools.yaml", "docs/groups.yaml",
            "docs/PLATFORMS.md"} <= set(paths)
    assert pol["branch"].startswith("night/")                           # inside the mandate's push patterns
    assert pol["shards"]["default"] == 16


def test_body_lists_every_member_and_what_was_left_out():
    body = batch.body_of([{"pr": 1, "branch": "feat/a", "head": "a" * 40}], [{"pr": 9, "why": "conflict"}])
    assert "#1" in body and "#9: conflict" in body and body.count("fieldkit-batch") == 1


def test_failures_with_no_common_owner_bisect_among_every_owner():
    from fieldkit.method import batch
    kind, pool = batch.attribute({"tests/a.py", "tests/b.py"}, {1: {"tests/a.py"}, 2: {"tests/b.py"}, 3: {"tests/c.py"}})
    assert (kind, pool) == ("candidates", [1, 2])


def job_branches(repo, *changes):
    for branch, filename, shared in changes:
        git(repo, "checkout", "-qb", branch, "main")
        (repo / "cards" / filename).write_text(filename, encoding="utf-8")
        if shared:
            (repo / "shared.txt").write_text(shared, encoding="utf-8")
        regen(repo)
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", filename)


def test_job_ships_held_branches_as_one_pr_and_a_retry_keeps_it(world):
    repo, bare, gh = world["repo"], world["bare"], world["gh"]
    job_branches(repo, ("feat/a", "a.txt", "ONE\ntwo\nthree\n"), ("feat/conflict", "c.txt", "OTHER\ntwo\nthree\n"),
                 ("feat/b", "b.txt", None))
    shipped = []

    def shipper(work, *, base, title="", body_file=""):
        branch = git(work, "branch", "--show-current")
        push = world["push"](work, base)
        if branch not in shipped:
            gh.create_pr(branch, base, title, "")
        shipped.append(branch)
        return push

    def alone():
        raise AssertionError("a job of several branches must not take the normal path")

    for held in ("feat/a", "feat/conflict"):
        git(repo, "checkout", "-q", held)
        assert batch.job_ship(repo, "j1", hold=True)["state"] == "held"
    assert not gh.prs_ and git(bare, "for-each-ref", "--format=%(refname)", "refs/heads/feat/") == ""
    git(repo, "checkout", "-q", "feat/b")
    kw = {"pol": POL, "shipper": shipper, "gh": gh, "normal": alone}
    first = batch.job_ship(repo, "j1", **kw)
    assert [m["branch"] for m in first["members"]] == ["feat/a", "feat/b"]
    assert [m["source"] for m in first["left"]] == ["feat/conflict"]
    # main moves, then the job is retried: same batch branch, still one PR
    git(repo, "checkout", "-q", "main")
    (repo / "later.txt").write_text("later", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "later")
    git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-q", "feat/b")
    batch.job_ship(repo, "j1", **kw)
    assert len(shipped) == 2 and shipped[0] == shipped[1] and len(gh.prs_) == 1


def test_job_with_one_branch_takes_the_normal_path_and_a_parked_one_is_refused(world, monkeypatch):
    from fieldkit.method import strikes
    repo = world["repo"]
    job_branches(repo, ("feat/a", "a.txt", None))
    assert batch.job_ship(repo, "j2", normal=lambda: {"ok": True, "state": "normal"})["state"] == "normal"
    monkeypatch.setattr(strikes, "parked_for", lambda branch, **k: {"why": "two strikes"})
    monkeypatch.setattr(strikes, "refusal", lambda branches: f"{branches} parked")
    with pytest.raises(RuntimeError):
        batch.job_ship(repo, "j2", normal=lambda: {"ok": True})


def test_keeper_tick_alone_turns_three_waiting_prs_into_one_batch(world, monkeypatch):
    """The e2e proof (owner 2026-12-06): three PRs wait with auto-merge on, one is BEHIND; ONE keeper tick, no agent call,
    ends in ONE batch PR with all three members, one auto-merge, one merge. A bare repository plays GitHub."""
    from fieldkit.lifecycle import keeper
    w, gh = world, world["gh"]
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(w["tmp"] / "k"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    for i, c in enumerate("abc", 1):
        w["pr"](i, f"feat/{c}", card=f"{c}.txt")
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    started = []

    class Ports:
        repo = str(w["repo"])
        def ledger(self): return {}
        def prs(self):
            return [dict(p, mergeStateStatus="BEHIND" if p["number"] > 1 else "CLEAN") for p in gh.batch_prs()]
        def ci_state(self, sha): return ("green", "")
        def parked(self, b): return False
        def watch_findings(self, led): return []
        def room(self, obj, detail): pass
        def timer_off(self): return "removed"
        def update_branch(self, n, head): raise AssertionError("one update-branch each is the old serial queue")
        def batch_alive(self, pid): return False
        def batch_start(self):                           # the real one spawns `ship batch run`; here the same function runs inline
            started.append(batch.run(w["repo"], gh, pol=POL, push=w["push"], waiter=lambda n: {"ok": True}))
            return {"ok": True, "pid": 1}

    cfg = {"every_min": 5, "hours": 24, "rules": {"batch_join": {"enabled": True}, "behind_update": {"enabled": True}}}
    r = keeper.tick(Ports(), cfg, 1.8e9)
    assert any(a["rule"] == "batch_join" and a["ok"] for a in r["actions"]), r["actions"]
    assert len(started) == 1 and started[0]["state"] == "merged" and sorted(started[0]["merged"]) == [1, 2, 3], started
    assert gh.merged == [100] and gh.auto == [100] and list(gh.prs_).count(100) == 1, "ONE batch PR, merged once"


def test_a_generator_exit_listed_in_ok_exit_is_not_a_failure(tmp_path):
    """`parity os --write` writes docs/PLATFORMS.md and exits 3 (open gaps, findings): the batch goes on. Any exit
    not in ok_exit still fails (G11.31: every batch build stopped at generator-failed)."""
    (tmp_path / "g.py").write_text("import sys; open('out.md','w').write('x'); sys.exit(3)\n", encoding="utf-8")
    pol = {"generated": [{"path": "out.md", "regenerate": ["{python}", "g.py"], "ok_exit": [0, 3]}]}
    assert batch._regenerate(tmp_path, pol, ["out.md"]) == ["out.md"]
    pol["generated"][0]["ok_exit"] = [0]
    with pytest.raises(RuntimeError):
        batch._regenerate(tmp_path, pol, ["out.md"])
    del pol["generated"][0]["ok_exit"]
    with pytest.raises(RuntimeError):
        batch._regenerate(tmp_path, pol, ["out.md"])


def test_a_batch_asks_for_the_whole_suite_by_default_and_can_be_switched_off():
    assert batch.full_suite() is True
    assert batch.full_suite({"select": {"full_suite": False}}) is False
    m = [{"pr": 1, "branch": "feat/a", "head": "a" * 40}]
    assert '"full": true' in batch.body_of(m, [], ["tests/a.py"], full=True)
    assert '"full"' not in batch.body_of(m, [], ["tests/a.py"])


def test_the_train_stands_in_the_folder_that_follows_every_merge(monkeypatch, tmp_path):
    """G18.81: `python -m fieldkit` takes the code of the folder it stands in. The train stood in the working folder,
    which moves only to a green main, so merged train repairs did not run (2026-12-23). --repo still names the
    repository; with no such folder the working folder is used, as before."""
    inst, repo, seen = tmp_path / "Fieldkit-installed", tmp_path / "work", []
    (inst / "fieldkit").mkdir(parents=True)
    repo.mkdir()

    class Started:
        pid = 2_000_000_001

    def popen(argv, **kw):
        seen.append((argv, kw))
        return Started()

    monkeypatch.setenv("FIELDKIT_INSTALLED_DIR", str(inst))
    monkeypatch.setattr(batchwatch, "_dir", lambda: tmp_path)
    monkeypatch.setattr(batchwatch.fkproc, "Popen", popen)
    monkeypatch.setattr("fieldkit.core.procs.record", lambda *a, **k: None)
    assert batchwatch.start(repo, now=1.0) == {"ok": True, "pid": 2_000_000_001}
    argv, kw = seen[0]
    assert kw["cwd"] == str(inst), "the train runs the merged code"
    assert argv[-2:] == ["--repo", str(repo)], "the repository is named, never taken from the standing folder"
    assert json.loads((tmp_path / "batch-inflight.json").read_text(encoding="utf-8"))["repo"] == str(repo)
    monkeypatch.setattr("fieldkit.core.installed.updated_folder", lambda default=None, env=None: default)
    assert batchwatch.start(repo, now=2.0)["ok"] and seen[1][1]["cwd"] == str(repo), "one plain copy: as before"


def test_a_started_run_leaves_what_it_said_and_status_shows_the_end_of_it(monkeypatch, tmp_path):
    """G18.90, 2026-12-23: the run the keeper started at 12:20 was gone with no journal row; its output had gone to
    the null device. The starter gives the run one log file (the run before is kept once); status shows its end."""
    seen = []

    class Started:
        pid = 2_000_000_077

    def popen(argv, **kw):
        if hasattr(kw["stdout"], "write"):
            kw["stdout"].write(b"line %d\n" % len(seen) + b"x" * 5000 + b"\nTraceback: the reason\n")
        seen.append(kw)
        return Started()

    monkeypatch.setattr(batchwatch, "_dir", lambda: tmp_path)
    monkeypatch.setattr(batchwatch.fkproc, "Popen", popen)
    monkeypatch.setattr("fieldkit.core.procs.record", lambda *a, **k: None)
    assert batchwatch.last_run() is None, "nothing was started yet"
    assert batchwatch.start(tmp_path, now=1.0)["ok"] and batchwatch.start(tmp_path, now=2.0)["ok"]
    assert seen[0]["stderr"] == batchwatch.subprocess.STDOUT, "errors land in the same file"
    both = (tmp_path / "batch-run.log").read_bytes()
    assert both.startswith(b"== run started 1970-01-01 00:00:01 UTC\nline 0") and b"00:00:02 UTC\nline 1" in both, \
        "the next start does not wipe what the run before said"
    assert [p.name for p in tmp_path.glob("batch-run*")] == ["batch-run.log"], "under the cap: one file"
    monkeypatch.setattr(batchwatch, "RUN_LOG_CAP", 100)   # over the cap: the file moves aside once, a new one starts
    assert batchwatch.start(tmp_path, now=2.5)["ok"]
    assert (tmp_path / "batch-run.prev.log").read_bytes() == both
    assert b"line 0" not in (tmp_path / "batch-run.log").read_bytes() and b"line 2" in (tmp_path / "batch-run.log").read_bytes()
    assert sorted(p.name for p in tmp_path.glob("batch-run*")) == ["batch-run.log", "batch-run.prev.log"]
    run = batchwatch.last_run(alive=lambda pid: False)
    assert run["pid"] == 2_000_000_077 and run["alive"] is False and run["tail"][-1] == "Traceback: the reason"
    assert sum(len(x) for x in run["tail"]) <= 2000, "the end of the file, never all of it"
    monkeypatch.setattr(batch, "read_journal", lambda repo, last=0, kinds=(): [])
    said = batch.status_lines(dict(batch.status("."), run=run))
    assert said[0] == "no batch yet" and "pid 2000000077, ended" in said[1] and said[-1] == "  Traceback: the reason"
    assert batch.status_lines({"last": [], "run": None}) == ["no batch yet"]
    held = tmp_path / "held"                               # a log nobody can open (a folder stands there): the run starts
    (held / "batch-run.log").mkdir(parents=True)
    (held / "batch-run.prev.log" / "kept").mkdir(parents=True)
    monkeypatch.setattr(batchwatch, "_dir", lambda: held)
    assert batchwatch.start(tmp_path, now=3.0)["ok"] and seen[-1]["stdout"] == batchwatch.subprocess.DEVNULL


def test_one_list_call_brings_the_files_of_every_open_pr_and_no_view_follows():
    """2026-12-23: `ship overlap` (part of every push) asked `gh pr view N` once per open PR: 46 calls, 28 s; the train
    asked the same per member, three times a batch. The list call carries the files."""
    from fieldkit.method import train

    calls = []
    rows = [{"number": 7, "headRefName": "fix/a", "files": [{"path": "a.py"}, {"path": "b.py"}]},
            {"number": 8, "headRefName": "fix/b", "files": []},
            {"number": 9, "headRefName": "fix/big", "files": [{"path": f"f{i}"} for i in range(train.FILES_PAGE)]}]

    class GH(batch.BatchGH):
        def __init__(self):
            self.slug = "o/r"

        def _gh(self, *args, timeout=120):
            calls.append(args[:2])
            return 0, json.dumps(rows if args[1] == "list" else {"files": [{"path": "asked-alone.py"}]}), ""

    for listing in ("prs", "batch_prs"):
        gh, calls[:] = GH(), []
        assert getattr(gh, listing)() == rows
        assert gh.files(7) == ["a.py", "b.py"] and gh.files(8) == [] and calls == [("pr", "list")]
        assert gh.files(9) == ["asked-alone.py"]            # a full page may be cut short: that one is asked alone
        assert gh.files(10) == ["asked-alone.py"]           # a PR the list did not hold
        assert calls == [("pr", "list"), ("pr", "view"), ("pr", "view")]
    assert GH().files(7) == ["asked-alone.py"]              # nothing listed yet: asked, as before


SCAN_LOG = ["FAILED tests/test_scan.py::test_every_card_loads - AssertionError: not a card that loads: ['b.txt']",
            "E   AssertionError: not a card that loads: ['b.txt']"]


def test_a_failed_test_that_names_one_members_file_drops_it_with_no_re_run_and_no_halves(world, monkeypatch):
    """2026-12-23, batch PR 2731: 35 members, a test that reads every proof file named the one of PR 2711; nobody
    "owned" that test, so the batch was re-run and then split in halves: 50 minutes."""
    red = {"ok": False, "state": "unproven", "log": SCAN_LOG}
    gh, calls, wait, sleep = _nobodys_world(world, monkeypatch, [red, {"ok": True}])
    r = batch.run(world["repo"], gh, pol=POL, push=world["push"], waiter=wait, sleep=sleep)
    assert r["ok"] and r["state"] == "merged" and sorted(r["merged"]) == [1, 3], json.dumps(r, default=str)
    assert calls["rerun"] == [] and calls["waits"] == 2                 # one red run, one green run, nothing else
    d = r["dropped"][0]
    assert d["pr"] == 2 and d["runs"] == 0 and "cards/b.txt" in d["how"]
    assert any(c[0] == 2 and "Dropped from batch" in c[1] for c in gh.comments)


def test_who_is_named_is_read_only_from_what_failed_tests_said_and_only_for_a_file_of_one_member():
    files = {1: ["cards/a.txt", "gen.out", "docs/README.md"], 2: ["cards/b.txt", "gen.out", "tests/test_scan.py"],
             3: ["tools/README.md", "fieldkit/cli.py"]}
    named = lambda *lines, skip=(): batch.named_members(list(lines), files, skip)
    assert named(*SCAN_LOG, skip={"tests/test_scan.py"}) == {2: ["cards/b.txt"]}
    assert named("E   bad file /work/r/r/cards/a.txt.") == {1: ["cards/a.txt"]}                  # the runner's full path
    assert named(r"E   assert 'D:\a\r\r\cards\b.txt' == ''") == {2: ["cards/b.txt"]}
    assert named("E         cards/a.txt:152") == {1: ["cards/a.txt"]}      # a list inside the reason is indented deeper (3046)
    assert named("E   gen.out is stale") == {}                           # two members change it: nobody is named
    assert named("E   README.md has no title") == {1: ["docs/README.md"], 3: ["tools/README.md"]}    # two files, two members
    assert named("E   lib/b.txt is missing", "E   xb.txt", "E   the cli is wrong") == {}    # another folder, another name, no file name
    assert named("tests/test_ok.py .... cards/b.txt") == {}              # not a line where a failed test speaks
    assert named("FAILED tests/test_scan.py::test_x - boom", skip={"tests/test_scan.py"}) == {}
    assert batch.find_culprit(SCAN_LOG, files, tests_of_=lambda pr: set())["pr"] == 2
    two = batch.find_culprit(["E   README.md has no title", "FAILED tests/t.py::t"], files, tests_of_=lambda pr: set())
    assert two["state"] == "candidates"                                  # two named: searched as before


def _git_in(repo, *a):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                          check=True, capture_output=True, text=True).stdout


def test_the_member_that_brings_a_gap_is_left_out_with_its_gap_list(tmp_path):
    up = tmp_path / "up"
    up.mkdir()
    _git_in(up, "init", "-q", "-b", "main")
    (up / "a.txt").write_text("a\n", encoding="utf-8")
    _git_in(up, "add", "-A")
    _git_in(up, "commit", "-qm", "base")
    for name in ("good", "bad", "also"):
        _git_in(up, "checkout", "-q", "-b", name, "main")
        (up / f"{name}.txt").write_text(name, encoding="utf-8")
        _git_in(up, "add", "-A")
        _git_in(up, "commit", "-qm", name)
    _git_in(up, "checkout", "-q", "main")
    work = tmp_path / "work"
    subprocess.run(["git", "clone", "-q", str(up), str(work)], check=True)
    members = [{"pr": i, "branch": n} for i, n in enumerate(("good", "bad", "also"), 1)]
    r = batch.build(work, members, pol={"generated": [], "after_merge": []}, name="night/x", work=work, publish=False,
                    gaps=lambda w, base: ["GAP tool:x [2-skill]"] if (work / "bad.txt").exists() else [])
    assert [m["pr"] for m in r["members"]] == [1, 3]
    assert r["left"][0]["pr"] == 2 and r["left"][0]["gaps"] == ["GAP tool:x [2-skill]"]
    assert not (work / "bad.txt").exists()


def test_the_predictor_treats_the_plan_and_generated_files_as_mergeable():
    gen = {g["path"] for g in batch.policy()["generated"]}
    assert {"docs/P53-ACTION-PLAN.md", "fieldkit/desk/aliases.yaml", "fieldkit/desk/aliases_generated.yaml",
            "fieldkit/core/cmdtree.json", "fieldkit/desk/man.yaml"} <= gen


def test_a_failed_test_name_is_read_only_from_a_line_that_starts_with_failed():
    """G18.117: batch PR 2777 read `tests/t.py::t"]),` from a printed source line; it blames and clears nobody."""
    from fieldkit.method import strikes
    log = ['E   assert "FAILED tests/t.py::t"]),', 'shard 4\t2026-12-23T16:20:11Z FAILED tests/a.py::test_x[1] - boom',
           "FAILED tests/b.py::test_y"]
    assert strikes.failed_tests(log) == {"tests/a.py::test_x[1]", "tests/b.py::test_y"}


def test_a_rebuilt_batch_takes_the_prs_that_turned_green_meanwhile(world, monkeypatch):
    """2026-12-24: a red batch was rebuilt with 2 members while 18 green PRs waited for the run after it."""
    w, gh, inner = world, world["gh"], red_waiter(world)
    make_red_world(w, 3, 3)
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    tmap = {i: {"tests/test_bad.py"} if i == 3 else {f"tests/test_ok{i}.py"} for i in range(1, 9)}

    def wait(n):
        if 7 not in gh.prs_:                       # both turn green while the first round is on CI
            w["pr"](7, "feat/late", card="late.txt", test=OK("ok7"))
            w["pr"](8, "feat/refused", card="refused.txt", test=OK("ok8"))
            batch.journal(w["repo"], "dropped", pr=8, head=gh.head("feat/refused"))     # it failed at this head before
        return inner(n)
    r = batch.run(w["repo"], gh, pol=POL, push=w["push"], waiter=wait, finder=finder_with(tmap))
    merged = [sorted(x["members"]) for x in batch.read_journal(w["repo"]) if x["kind"] == "merged"]
    assert merged == [[1, 2, 7]] and [d["pr"] for d in r["dropped"]] == [3], json.dumps(r, default=str)


def test_a_member_merged_by_somebody_else_is_not_built_again():
    class GH:
        def pr(self, n):
            return {"state": {1: "MERGED", 2: "OPEN", 3: "CLOSED"}[n]}
    m = {n: {"pr": n} for n in (1, 2, 3)}
    queue = [([m[1], m[2]], 0), ([m[3]], 1)]
    assert batch.still_open(GH(), queue, 1) == [([m[2]], 0)]
    assert batch.still_open(None, queue, 0) == queue               # just collected: GitHub is not asked again


def test_the_next_round_leaves_out_a_member_merged_during_the_last_one(world):
    w, gh, inner = world, world["gh"], red_waiter(world)
    make_red_world(w, 3, 3)
    tmap = {i: {"tests/test_bad.py"} if i == 3 else {f"tests/test_ok{i}.py"} for i in range(1, 4)}

    def wait(n):
        gh.prs_[2]["state"] = "MERGED"
        return inner(n)
    batch.run(w["repo"], gh, pol=POL, push=w["push"], waiter=wait, finder=finder_with(tmap))
    assert [x["members"] for x in batch.read_journal(w["repo"]) if x["kind"] == "merged"] == [[1]]


def test_collect_leaves_a_pr_whose_job_was_sent_back_whatever_its_label_says(world):
    """G19.156: the batch took a green declared PR while its reviewer's verdict stood at send_back."""
    w, gh = world, world["gh"]
    w["pr"](1, "feat/p1", card="p1.txt")
    w["pr"](2, "feat/p2", card="p2.txt")
    c = batch.collect(gh, POL, parked=no_parked, sent_back=lambda slug, heads=None: {2: "half done"})
    assert [m["pr"] for m in c["take"]] == [1]
    assert [(x["pr"], x["why"]) for x in c["left"]] == [(2, "its job was sent back by the reviewer: half done")]


def _job(verdict, at, repo="o/r", n=5, **kw):
    return {"pr": f"https://github.com/{repo}/pull/{n}", "verdict": verdict, "verdict_why": f"{verdict} at {at}",
            "reported": f"2026-12-25 {at}:00", **kw}


@pytest.mark.parametrize("jobs, held", [
    ([_job("send_back", "10:00"), _job("pass", "12:00")], {}),                                # the second round passed
    ([_job("pass", "12:00"), _job("send_back", "10:00")], {}),                                # the order in the file is no order
    ([_job("pass", "10:00"), _job("send_back", "12:00")], {5: "send_back at 12:00"}),
    ([_job("send_back", "10:00"), _job("", "12:00", status="started")], {5: "send_back at 10:00"}),   # not judged yet
    ([_job("fix_itself", "10:00")], {5: "fix_itself at 10:00"}),
    ([_job("not_finished", "10:00", failures=1)], {5: "not_finished at 10:00"}),              # sent back before, not judged since
    ([_job("not_finished", "10:00", failures=0)], {}),
    ([_job("send_back", "10:00", repo="o/OTHER")], {}),                                       # the same number elsewhere
    ([_job("send_back", "10:00", repo="O/R"), _job("pass", "12:00", repo="o/OTHER")], {5: "send_back at 10:00"}),
])
def test_the_newest_verdict_of_a_pull_request_decides(monkeypatch, jobs, held):
    from fieldkit.lifecycle import tasks
    monkeypatch.setattr(tasks, "ledger", lambda: {f"T-{i}": t for i, t in enumerate(jobs)})
    assert batch.sent_back_prs("o/r") == held


def test_a_repaired_pull_request_is_taken_and_a_sent_back_one_is_left(world, monkeypatch):
    from fieldkit.lifecycle import tasks
    w, gh = world, world["gh"]
    w["pr"](1, "feat/p1", card="p1.txt")
    w["pr"](2, "feat/p2", card="p2.txt")
    monkeypatch.setattr(tasks, "ledger", lambda: {
        "T-1": _job("send_back", "10:00", n=1), "T-2": _job("pass", "12:00", n=1),
        "T-3": _job("pass", "10:00", n=2), "T-4": _job("send_back", "12:00", n=2)})
    c = batch.collect(gh, POL, parked=no_parked)
    assert [m["pr"] for m in c["take"]] == [1]
    assert [(x["pr"], x["why"]) for x in c["left"]] == [(2, "its job was sent back by the reviewer: send_back at 12:00")]


def test_build_merges_the_head_of_the_moment_not_the_one_collect_read(world):
    """G19.160 (2026-12-25, PR 3343): a commit pushed after collect was left out and the PR closed as merged."""
    w, gh = world, world["gh"]
    w["pr"](1, "feat/a", card="a.txt")
    old = gh.head("feat/a")
    d = w["tmp"] / "s1"
    (d / "late.txt").write_text("late\n", encoding="utf-8")
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "late")
    git(d, "push", "-q", "origin", "feat/a")
    new = git(d, "rev-parse", "HEAD")
    r = batch.build(str(w["repo"]), [{"pr": 1, "branch": "feat/a", "head": old}], pol=POL, push=w["push"])
    assert r["ok"] and r["members"][0]["head"] == new and r["members"][0]["collected_head"] == old
    assert "late.txt" in git(w["bare"], "ls-tree", "--name-only", r["head"])


def test_a_member_whose_head_moved_after_the_merge_stays_open_with_a_comment():
    class G:
        def __init__(self):
            self.said, self.closed = [], []

        def pr(self, n):
            return {"state": "MERGED" if n == 9 else "OPEN", "headRefOid": "b" * 40}

        def comment(self, n, body):
            self.said.append((n, body))

        def close(self, n, c):
            self.closed.append(n)
    g = G()
    assert batch._land(g, 9, "h", [{"pr": 1, "head": "a" * 40}, {"pr": 2, "head": "b" * 40}]) == ""
    assert g.closed == [2] and [n for n, _ in g.said] == [1] and "bbbbbbbbb" in g.said[0][1]


def test_g19_341_a_member_with_a_newer_head_is_not_merged_at_the_old_one():
    """G19.341: the batch merged at the build-time head; a member that got a commit later is never closed as merged."""
    said, closed = [], []

    class G:
        def pr(self, n):
            return {"state": "MERGED" if n == 9 else "OPEN", "headRefOid": "n" * 40}

        def comment(self, n, body):
            said.append(n)

        def close(self, n, c):
            closed.append(n)
    assert batch._land(G(), 9, "h", [{"pr": 3548, "head": "o" * 40}]) == ""
    assert said == [3548] and closed == []


class ClosedGH:
    """GitHub's list of closed, unmerged pull requests, as (number, head); `asked` counts the questions."""
    CLOSED_PAGE = 200

    def __init__(self, rows):
        self.rows, self.asked = rows, 0

    def closed_unmerged(self, day=None):
        self.asked += 1
        return [{"number": n, "headRefOid": head, "headRefName": (r[2] if len(r) > 2 else f"fix/x{n}"),
                 "title": (r[3] if len(r) > 3 else f"x{n}")}
                for r in self.rows for n, head in [r[:2]]]

    def batch_prs(self):
        return []

    def prs_now(self, numbers):
        self.asked += 1
        return {n: {"state": self.states.get(n, "CLOSED")} for n in numbers}

    states = {}


def _closed_heads(bare, n):
    """`n` commits that main lacks, each only under GitHub's own name refs/pull/N/head: [(N, head)]."""
    rows = []
    for i in range(1, n + 1):
        head = git(bare, "commit-tree", "main^{tree}", "-p", "main", "-m", f"closed {i}")
        git(bare, "update-ref", f"refs/pull/{i}/head", head)
        rows.append((i, head))
    return rows


def _found(repo, gh):
    return [x for x in batch.status_lines(batch.status(repo, gh)) if x.startswith(("LOST", "NOT CHECKED"))]


def test_status_names_a_closed_pr_whose_head_is_not_in_main(world):
    [(n, head)] = _closed_heads(world["bare"], 1)
    assert mp._git(world["repo"], "cat-file", "-e", head, check=False).returncode, "this clone does not hold it yet"
    assert _found(world["repo"], ClosedGH([(n, head), (6, world["gh"].head("main"))])) == [
        f"LOST #1: closed, head {head[:9]} has 1 commit(s) main lacks "
        f"(see them: fieldkit ship batch status --lost {n})"]


def test_status_asks_the_same_number_of_questions_for_a_long_list(world, monkeypatch):
    """2026-12-25: one GitHub question for each closed pull request, about 160 s for 200 of them."""
    rows, calls, real = _closed_heads(world["bare"], 12), [], mp._git
    monkeypatch.setattr(mp, "_git", lambda *a, **k: calls.append(a) or real(*a, **k))

    def cost(some):
        calls.clear()
        gh = ClosedGH(some)
        assert len(batch.lost_heads(gh, world["repo"])["lost"]) == len(some)
        return gh.asked, len(calls)
    # G19.467: one extra git read for each pull request that still looks lost (is its content already on main?)
    assert cost(rows[:1]) == (1, 5 + 1) and cost(rows[1:]) == (1, 5 + len(rows) - 1)


def test_status_says_when_the_closed_list_was_cut(world):
    head = world["gh"].head("main")
    gh = ClosedGH([(1, head), (2, head)])
    assert _found(world["repo"], gh) == []
    gh.CLOSED_PAGE = 2
    assert _found(world["repo"], gh) == [
        "NOT CHECKED: the list was cut at 2 closed pull requests; the rest were not looked at"]


def test_a_head_nobody_can_read_is_not_checked_and_never_lost(world):
    d = batch.status(world["repo"], ClosedGH([(7, "e" * 40), (8, world["gh"].head("main"))]))
    assert d["lost"] == [] and d["ok"] is False
    assert [x for x in batch.status_lines(d) if x.startswith(("LOST", "NOT"))] == [
        "NOT CHECKED #7: its head eeeeeeeee is not in this clone and could not be fetched"]


def test_status_keeps_the_local_lines_when_github_does_not_answer(world, monkeypatch, capsys):
    class Down(ClosedGH):
        def closed_unmerged(self, day=None):
            raise RuntimeError("gh pr list -R: no network")
    batch.journal(world["repo"], "merged", pr=9, members=[1])
    monkeypatch.setattr(batch, "_status_gh", lambda repo: Down([]))
    assert batch.main(["status", "--repo", str(world["repo"])]) == 3
    out = capsys.readouterr().out
    assert out.startswith("merged {") and "\nNOT CHECKED: gh pr list -R: no network\n" in out and "LOST" not in out


def test_status_of_a_repository_without_a_remote_asks_nobody(tmp_path, capsys):
    git(tmp_path, "init", "-q")
    assert batch.main(["status", "--repo", str(tmp_path)]) == 0
    assert "NOT CHECKED" not in capsys.readouterr().out


def test_a_member_the_push_gates_dropped_is_asked_again_when_the_gate_list_changed():
    """G19.162 part 3: a drop for a gate waits for a new gate list; a drop for a red test waits for a new commit."""
    rows = [{"kind": "dropped", "pr": 1, "head": "a", "how": batch.GATE_DROP, "gates": "old"},
            {"kind": "dropped", "pr": 2, "head": "b", "how": batch.GATE_DROP},                    # an old row: no signature
            {"kind": "dropped", "pr": 3, "head": "c", "how": "bisect", "gates": "old"},
            {"kind": "dropped", "pr": 4, "head": "d", "how": batch.GATE_DROP, "gates": "now"}]
    assert batch._dropped_heads(rows, "now") == {(3, "c"), (4, "d")}
    assert batch._dropped_heads(rows) == {(1, "a"), (2, "b"), (3, "c"), (4, "d")}


def _gate_dropped_repo(tmp_path):
    """A repo with a gate list, one member dropped by the push gates through drop_member; -> (repo, member, gate list)."""
    git(tmp_path, "init", "-q")
    gates = tmp_path / "fieldkit" / "method" / "preflight.yaml"
    gates.parent.mkdir(parents=True)
    gates.write_text("gates: [a]\n", encoding="utf-8")

    class GH:
        def comment(self, n, text):
            pass
    member = {"pr": 7, "head": "h7", "branch": "b7"}
    batch.drop_member(str(tmp_path), GH(), {"dropped": []}, member, None, {"how": batch.GATE_DROP, "runs": 0}, ["x"])
    return str(tmp_path), member, gates


def test_drop_member_writes_the_gate_signature_and_both_callers_ask_again_when_it_changes(tmp_path, monkeypatch):
    """G19.162 part 3: through drop_member and both callers (run, newly_green), not on hand-made rows."""
    repo, member, gates = _gate_dropped_repo(tmp_path)
    assert batch.read_journal(repo)[-1]["gates"] == batch.gates_sig(repo) != ""
    member = dict(member, auto=True)
    monkeypatch.setattr(batch, "collect", lambda *a, **k: {"take": [member], "left": []})
    monkeypatch.setattr(batch, "_open_batch", lambda *a, **k: "")

    class GH:
        def batch_prs(self):
            return [{"number": 7}]

    def asked():                                      # each caller answers alone: joined, one could hide the other
        run_left = batch.run(repo, GH(), pol={"max": 5}, max_n=5)["left"]
        new = batch.newly_green(repo, GH(), {"max": 5}, 5, None, {"collected": [], "left": []}, [])
        return [x["pr"] for x in run_left], [m["pr"] for m in new]

    assert asked() == ([7], [])                       # same gate list: both callers wait for a new commit
    gates.write_text("gates: [a, b]\n", encoding="utf-8")
    assert asked() == ([], [7])                       # gate list changed: both callers ask again


@pytest.mark.parametrize("head, now, held", [
    ("aaa", "aaa", True),     # no commit since the verdict: held
    ("aaa", "bbb", False),    # a commit came after the verdict: the way out
    ("", "bbb", True),        # the judged commit was not read: held until a new verdict
])
def test_a_commit_after_the_verdict_frees_a_sent_back_pr(monkeypatch, head, now, held):
    """G19.161: a change sent back once waited for ever, also after a repair by hand."""
    from fieldkit.lifecycle import tasks
    monkeypatch.setattr(tasks, "ledger", lambda: {"T-1": _job("send_back", "10:00", verdict_head=head)})
    assert bool(batch.sent_back_prs("o/r", {5: now})) is held
    assert bool(batch.sent_back_prs("o/r")) is True       # no heads read: the old, safe answer


def test_a_closed_batch_branch_with_every_member_merged_is_not_lost_but_a_real_one_is(world):
    """G19.224: the train's own closed branches are not listed; a closed change nobody carries still is, first."""
    bare = world["bare"]
    main = git(bare, "rev-parse", "main")

    def commit(i, msg):
        head = git(bare, "commit-tree", "main^{tree}", "-p", main, "-m", msg)
        git(bare, "update-ref", f"refs/pull/{i}/head", head)
        return head
    batch_ok, batch_open, real = commit(1, "Merge PR #50 (a) into the batch"), commit(2, "Merge PR #51 (b) into the batch"), commit(3, "work")
    gh = ClosedGH([(1, batch_ok, "night/batch-1"), (2, batch_open, "night/batch-2"), (3, real, "night/batch-3")])
    gh.states = {50: "MERGED", 51: "CLOSED"}
    assert [x.split(":")[0] for x in _found(world["repo"], gh)] == ["LOST #2", "LOST #3"]
    gh.states = {50: "MERGED", 51: "OPEN"}
    found = _found(world["repo"], gh)
    assert [x.split(":")[0] for x in found] == ["LOST #3"] and "status --lost 3" in found[0]


def test_status_says_how_old_the_run_words_are_and_the_minutes_left_now(monkeypatch, tmp_path):
    """G19.450: the run log's lines carry their age; a waiting PR's minutes are counted now, and looking writes no row."""
    import time as _t
    monkeypatch.setattr(batchwatch, "_dir", lambda: tmp_path)
    (tmp_path / "batch-inflight.json").write_text('{"pid": 5}')
    (tmp_path / batchwatch.RUN_LOG).write_bytes(b"x" * 3000 + b"\nwhole line\n")
    run = batchwatch.last_run(alive=lambda p: False)
    assert run["tail"] == ["whole line"], "the cut first piece of the seek is dropped"
    assert _t.time() - run["wrote"] < 60
    monkeypatch.setattr(batch, "read_journal", lambda repo, last=0, kinds=(): [
        {"kind": "company-wait", "pr": 7, "seen": 1000.0}, {"kind": "company-wait", "pr": 8, "seen": 1000.0},
        {"kind": "merged", "pr": 8}])
    assert batch.company_left(".", now=1000.0 + 240) == {7: 6}
    out = batch.status_lines({"last": [], "run": {**run, "wrote": _t.time() - 300}, "company_left": {7: 6}})
    assert any("last written 5 min ago" in x for x in out) and "#7 waits 6 min more for company" in " ".join(out)


def test_g19_459_a_closed_batch_of_real_merges_is_not_lost_while_its_members_are_open_or_merged(world):
    """2026-12-27 18:36: batch #3648 was closed after one member was dropped; its ten other members were open and merged
    20 minutes later in the next batch. The daily rule called it lost ("lacks 39 commits") and wrote a repair row. The
    test before this one built a batch of one plain commit; a real one merges each member's own commits in."""
    bare = world["bare"]
    main = git(bare, "rev-parse", "main")

    def tree(parents, msg):
        return git(bare, "commit-tree", "main^{tree}", *[x for p in parents for x in ("-p", p)], "-m", msg)
    tip = main
    for n in (50, 51):
        work = tree([tree([main], f"work of {n}, first commit")], f"work of {n}, second commit")
        tip = tree([tip, work], f"Merge PR #{n} (a-{n}) into the batch")
    git(bare, "update-ref", "refs/pull/1/head", tip)
    gh = ClosedGH([(1, tip, "night/batch-1")])
    gh.states = {50: "MERGED", 51: "OPEN"}
    assert _found(world["repo"], gh) == []
    gh.states = {50: "MERGED", 51: "CLOSED"}                      # a member nobody carries: the loss is still named
    assert [x.split(":")[0] for x in _found(world["repo"], gh)] == ["LOST #1"]


def test_g19_298_members_of_a_stuck_or_infra_red_batch_get_a_row_and_go_on(world):
    repo, gh = world["repo"], world["gh"]
    batch.release_members(repo, gh, [{"pr": 7, "head": "h7"}, {"pr": 8, "head": "h8"}], 99, "ci-runner-dns")
    rows = [r for r in batch.read_journal(repo) if r["kind"] == "released"]
    assert [(r["pr"], r["batch"]) for r in rows] == [(7, 99), (8, 99)]          # each member has its own row
    assert sorted(n for n, _ in gh.comments) == [7, 8]
    assert not batch._dropped_heads(batch.read_journal(repo), batch.gates_sig(repo))   # released is not dropped


def test_a_batch_merged_by_github_gets_its_merged_row(world):
    """G19.294: auto-merge merged batch #7 after its run ended; no row said so, and an open one stays unwritten."""
    repo = world["repo"]
    batch.journal(repo, "built", branch="night/batch-a", head="h", members=[1, 2], left=[])
    batch.journal(repo, "ci", pr=7, branch="night/batch-a", state="green")
    batch.journal(repo, "built", branch="night/batch-b", head="h", members=[3], left=[])
    batch.journal(repo, "ci", pr=8, branch="night/batch-b", state="green")

    class GH:
        def pr(self, n):
            return {"state": "MERGED" if n == 7 else "OPEN"}

    assert batch.note_merged(repo, GH()) == [7]
    rows = [r for r in batch.read_journal(repo) if r["kind"] == "merged"]
    assert [(r["pr"], r["members"]) for r in rows] == [(7, [1, 2])]
    assert batch.note_merged(repo, GH()) == []          # written once


def test_a_closed_revert_and_a_pr_whose_files_are_equal_on_main_are_not_lost(world):
    """G19.467: #3470 (a revert closed as not needed) and #3370 (its work reached main another way)."""
    bare = world["bare"]
    [(n, head)] = _closed_heads(bare, 1)
    assert _found(world["repo"], ClosedGH([(n, head, f"fix/x{n}", "Revert #5: it turned main red")])) == []
    base = git(bare, "rev-parse", "main")
    listing = git(bare, "ls-tree", "main")
    blob = subprocess.run(["git", "-C", str(bare), "hash-object", "-w", "--stdin"], input="the work\n",
                          capture_output=True, text=True, check=True).stdout.strip()
    tree = subprocess.run(["git", "-C", str(bare), "mktree"], input=listing + f"\n100644 blob {blob}\tg19467.txt\n",
                          capture_output=True, text=True, check=True).stdout.strip()
    same = git(bare, "commit-tree", tree, "-p", base, "-m", "a file that main gets by another pull request")
    git(bare, "update-ref", "refs/heads/main", git(bare, "commit-tree", tree, "-p", base, "-m", "the same file, another pull request"))
    git(bare, "update-ref", "refs/pull/2/head", same)
    assert _found(world["repo"], ClosedGH([(2, same)])) == [], "no changed file differs from main: nothing is lost"


def test_g19_301_a_not_collected_row_is_written_once_per_reason(world, monkeypatch):
    repo = world["repo"]
    left = [{"pr": 5, "why": "its own CI is red"}]
    for _ in range(3):                                           # three passes, the same reason
        batch.journal_left(repo, batch.read_journal(repo), left)
    assert [r["pr"] for r in batch.read_journal(repo) if r["kind"] == "not-collected"] == [5]
    batch.journal_left(repo, batch.read_journal(repo), [{"pr": 5, "why": "draft"}])      # a changed reason is written
    assert len([r for r in batch.read_journal(repo) if r["kind"] == "not-collected"]) == 2
    # the company wait finds a first sight that lies beyond the tail by reading the whole journal
    monkeypatch.setattr(batch, "TAIL_ROWS", 2)
    batch.company_wait(repo, 9, {"company_min": 10}, now=1000.0)
    for i in range(5):
        batch.journal(repo, "x", i=i)
    assert batch.company_wait(repo, 9, {"company_min": 10}, now=1000.0 + 300) == 5          # 10 min wait, 5 min gone


def _halves_world(w, monkeypatch, n, bad):
    make_red_world(w, n, bad)
    monkeypatch.setattr(batch, "collect", lambda g, p=None, m=None, only=None: _collect(g))
    seen, red = [], red_waiter(w)

    def wait(pr):
        seen.append((pr, sorted(k for k, p in w["gh"].prs_.items() if k >= 100 and p["state"] == "OPEN")))
        return red(pr)
    tmap = {i: {"tests/test_bad.py"} for i in range(1, n + 1)}
    r = batch.run(w["repo"], w["gh"], pol=POL, push=w["push"], waiter=wait, finder=finder_with(tmap))
    return r, seen, [x for x in batch.read_journal(w["repo"]) if x["kind"] in ("half-ahead", "half-in-turn")]


def test_both_halves_of_a_red_batch_are_open_at_once_and_the_green_half_merges_first(world, monkeypatch):
    """G19.507 (2026-12-28): a red batch was searched one small round after the other, 20 minutes each, while the half
    that was green all along waited behind the search and every job place stood."""
    r, seen, rows = _halves_world(world, monkeypatch, 4, 1)
    assert r["ok"] and sorted(r["merged"]) == [2, 3, 4] and [d["pr"] for d in r["dropped"]] == [1], json.dumps(r, default=str)
    first_half, open_then = seen[1]
    assert len(open_then) == 2, seen                               # the other half has its pull request before the wait
    other = [n for n in open_then if n != first_half][0]
    assert rows[0]["kind"] == "half-ahead" and rows[0]["pr"] == other and rows[0]["members"] == [3, 4]
    assert seen[2][0] == other, seen                               # tested already and green: it goes before the search
    assert r["merged"][:2] == [3, 4] and world["gh"].merged[0] == other
    assert not [c for n, c in world["gh"].closed if n == other]    # the batch built ahead is the one that merged


def test_a_batch_built_ahead_is_built_again_when_main_moved_under_it(world, monkeypatch):
    w, gh = world, world["gh"]
    made = []
    hit = {"ahead_pr": 7, "base_was": "old", "members": [{"pr": 3}]}
    gh.prs_[7] = {"number": 7, "headRefName": "main", "state": "OPEN"}
    got = batch.built_ahead(gh, {(3,): hit}, [{"pr": 3}], lambda g: made.append(g) or {"new": True})
    assert got == {"new": True} and made and gh.closed[0][0] == 7 and "main moved" in gh.closed[0][1]
    same = dict(hit, base_was=gh.base_head("main"))
    assert batch.built_ahead(gh, {(3,): same}, [{"pr": 3}], lambda g: pytest.fail("built again")) is same
    assert batch.after_ahead({(3,): same}, [([{"pr": 3}], 1)]) == 1 and batch.after_ahead({(3,): None}, [([{"pr": 3}], 1)]) == 0


def test_a_batch_built_ahead_is_built_again_when_a_member_was_pushed_again(world):
    gh = world["gh"]
    gh.pr = lambda n: {"number": n, "headRefOid": "new", "state": "OPEN"}
    gh.prs_[7] = {"number": 7, "headRefName": "main", "state": "OPEN"}
    gh.ci_state = lambda sha: ("red", "")
    hit = {"ahead_pr": 7, "base_was": gh.base_head("main"), "head": "abc", "members": [{"pr": 3, "head": "old"}]}
    got = batch.built_ahead(gh, {(3,): hit}, [{"pr": 3}], lambda g: {"new": True})
    assert got == {"new": True} and gh.closed[0][0] == 7 and "pushed again" in gh.closed[0][1]


def test_a_red_batch_built_ahead_keeps_its_verdict_when_main_moved(world):
    gh = world["gh"]
    gh.ci_state = lambda sha: ("red", "")
    hit = {"ahead_pr": 7, "base_was": "old", "head": "abc", "members": [{"pr": 3}]}
    assert gh.base_head("main") != "old"                       # the case is there: main moved
    assert batch.built_ahead(gh, {(3,): hit}, [{"pr": 3}], lambda g: pytest.fail("built again")) is hit
    assert not gh.closed


# -- G19.520 steps 3 and 4 (2026-12-28, batch PR 4077: a proof list of PR 4008 made the red "unproven") -------------
PROOF_RED_LOG = [
    "FAILED tests/test_ci_proofs.py::test_every_plan_of_this_repository_names_a_test_that_exists - AssertionError",
    "E   AssertionError: tests/ship_refs_whole_list_mutations.yaml has no command line",
]


def test_g19_520_a_red_that_reads_a_new_proof_list_names_the_member_that_added_it_and_no_halves():
    """Step 3: the file the failed test prints is one member's own; that member is the culprit with no bisect run."""
    files = {4008: ["tests/ship_refs_whole_list_mutations.yaml", "fieldkit/x.py"], 4001: ["fieldkit/y.py"]}
    assert batch.named_members(PROOF_RED_LOG, files, {"tests/test_ci_proofs.py"}) == \
        {4008: ["tests/ship_refs_whole_list_mutations.yaml"]}
    found = batch.find_culprit(PROOF_RED_LOG, files, tests_of_=lambda pr: set())
    assert found["state"] == "culprit" and found["pr"] == 4008 and found["runs"] == 0


def test_g19_520_a_head_of_an_unfinished_red_search_is_not_built_into_the_next_batch(tmp_path, monkeypatch):
    """Step 4: the member of a red batch with no known culprit is held at its head until its search ends."""
    git(tmp_path, "init", "-q")
    repo = str(tmp_path)
    member = {"pr": 4008, "branch": "fix/x", "head": "h1", "auto": True}
    monkeypatch.setattr(batch, "collect", lambda *a, **k: {"take": [member], "left": []})

    class GH:
        def batch_prs(self):
            return []

    def new_now():
        return [m["pr"] for m in batch.newly_green(repo, GH(), {"max": 5}, 5, None, {"collected": [], "left": []}, [])]

    assert new_now() == [4008]                                  # no search open: the member may join
    batch.journal(repo, "searching", pr=4001, members=[4001, 4008], heads=[[4001, "h0"], [4008, "h1"]], state="unproven")
    assert new_now() == []                                      # same head, search open: held
    member["head"] = "h2"
    assert new_now() == [4008]                                  # a new commit joins again
    member["head"] = "h1"
    batch.journal(repo, "merged", pr=4001, members=[4001, 4008])
    assert new_now() == [4008]                                  # the search ended with a merge: released
    batch.journal(repo, "searching", pr=4009, members=[4008], heads=[[4008, "h1"]], state="candidates")
    batch.journal(repo, "dropped", pr=4008, head="h1", batch=1, how="bisect", runs=2)
    assert new_now() == []                                      # dropped at this head: waits for a new commit

