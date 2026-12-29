"""The merge train (fieldkit ship ready / train / update / proof): a local bare repository plays GitHub.

The reproduction of 2026-10-26: PR A merges, PR B becomes conflicting ONLY in a generated file, the train merges main
into B here, regenerates the file, the pre-commit hook proves it is only a merge (no full suite), and B merges; a PR
whose session announced a pending commit is never merged.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit.method import mergeproof as mp
from fieldkit.method import ship, train


@pytest.fixture(autouse=True)
def _no_real_back_off(monkeypatch):
    """No test waits out a GitHub error for real (30 s, then 90 s): a test that means to wait gives its own sleep.
    2026-12-27: with the rate-limit condition broken, the audit's test run slept until its bound and proved nothing."""
    def refuse(seconds):
        raise AssertionError("a test waited %s s for GitHub for real: only a rate-limit answer is waited out" % seconds)
    monkeypatch.setattr(train.GH, "sleep", staticmethod(refuse))

ROOT = Path(__file__).resolve().parents[1]
GEN = """import hashlib, json, pathlib
cards = sorted(p.name for p in pathlib.Path("cards").glob("*.txt"))
print(json.dumps({"cards": cards, "digest": hashlib.sha256("".join(cards).encode()).hexdigest()[:12]}, indent=1))
"""
GEN_YAML = "generated:\n  index.json: ['{python}', gen.py]\n"
HOOK = """#!/bin/sh
if [ -f "$(git rev-parse --git-dir)/MERGE_HEAD" ]; then
  if "$FK_PY" -m fieldkit.method.mergeproof hook --key "$(git write-tree)" >/dev/null 2>>"$FK_HOOKLOG.why"; then
    echo proof >> "$FK_HOOKLOG"
  else
    echo full >> "$FK_HOOKLOG"
  fi
fi
exit 0
"""


def git(repo, *a, check=True):
    r = subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True)
    if check and r.returncode:
        raise AssertionError(f"git {' '.join(a)}: {r.stderr}")
    return r.stdout.strip()


def regen(repo):
    out = subprocess.run([sys.executable, "gen.py"], cwd=repo, capture_output=True, text=True, check=True).stdout
    Path(repo, "index.json").write_text(out, encoding="utf-8", newline="\n")


def add_card(repo, name, msg=None):
    Path(repo, "cards", name).write_text(name + "\n", encoding="utf-8")
    regen(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg or f"card {name}")
    return git(repo, "rev-parse", "HEAD")


class FakeGH:
    """GitHub as far as the train uses it, on a bare repository: PRs, comments, labels, update-branch, checks, merge."""

    def __init__(self, bare, srv):
        self.bare, self.srv = bare, srv
        subprocess.run(["git", "clone", "-q", str(bare), str(srv)], check=True)
        self._prs, self.comments, self.ci, self.merges, self.updates = {}, {}, {}, [], []
        self.crash_on_ci = set()
        self.lag, self.pending = 0, {}
        self.required, self.register_after, self.polls = set(), 0, {}   # R17: GitHub registers checks late
        self.merge_refusals, self.early, self.during_ci = 0, 0, []
        git(self.srv, "config", "user.name", "github")
        git(self.srv, "config", "user.email", "github-fixture")

    def head(self, branch):
        out = git(self.bare, "rev-parse", f"refs/heads/{branch}", check=False)
        return out or None

    def add(self, n, branch, base="main", updated="2026-10-26T18:00:00Z"):
        self._prs[n] = {"number": n, "title": branch, "headRefName": branch, "baseRefName": base, "labels": set(),
                        "isDraft": False, "updatedAt": updated, "state": "OPEN"}
        self.comments[n] = []

    def pr(self, n):
        if n in self.pending:
            self.pending[n] -= 1
            if not self.pending[n]:
                del self.pending[n]
                self._srv_merge(self._prs[n]["headRefName"], "main")
        d = dict(self._prs[n])
        d["headRefOid"] = self.head(d["headRefName"])
        d["labels"] = [{"name": x} for x in sorted(d["labels"])]
        return d

    def prs(self):
        return [self.pr(n) for n in sorted(self._prs) if self._prs[n]["state"] == "OPEN"]

    def markers(self, n):
        return train.parse_markers(self.comments[n])

    def comment(self, n, body):
        self.comments[n].append(body)
        return True, ""

    def label(self, n, add=True, name=None):
        (self._prs[n]["labels"].add if add else self._prs[n]["labels"].discard)(name or train.LABEL)
        return True, ""

    def leave(self, n):
        self._prs[n]["labels"] -= {train.LABEL, "train"}
        self._prs[n]["autoMergeRequest"] = None
        return True, ""

    def undraft(self, n):
        self._prs[n]["isDraft"] = False
        return True, ""

    def _srv_merge(self, into, other):
        git(self.srv, "fetch", "-q", "origin")
        git(self.srv, "checkout", "-q", "-B", into, f"origin/{into}")
        r = subprocess.run(["git", "-C", str(self.srv), "merge", "--no-ff", "--no-edit", f"origin/{other}"],
                           capture_output=True, text=True)
        if r.returncode:
            git(self.srv, "merge", "--abort", check=False)
            return False
        git(self.srv, "push", "-q", "origin", into)
        return True

    def update_branch(self, n, head):
        br = self._prs[n]["headRefName"]
        if self.head(br) != head:
            return False, "expected_head_sha does not match"
        self.updates.append(n)
        if self.lag:                                  # GitHub answers 202 and merges a few reads later
            self.pending[n] = self.lag
            return True, "Updating pull request branch."
        return (True, "updated") if self._srv_merge(br, "main") else (False, "merge conflict")

    def ci_state(self, sha):
        if sha in self.crash_on_ci:
            self.crash_on_ci.discard(sha)
            raise KeyboardInterrupt("the train crashed while waiting for CI")
        if self.during_ci:
            self.during_ci.pop(0)()
        return self.ci.get(sha, "green"), f"fake CI {self.ci.get(sha, 'green')} for {sha[:10]}"

    def wait_checks(self, n, timeout):
        pass

    def required_checks(self, base="main"):
        return set(self.required)

    def check_runs(self, sha):
        self.polls[sha] = self.polls.get(sha, 0) + 1
        if self.polls[sha] <= self.register_after:
            return []
        return [{"name": k, "status": "completed", "conclusion": "success"} for k in sorted(self.required)]

    def behind(self, n):
        r = subprocess.run(["git", "-C", str(self.bare), "merge-base", "--is-ancestor", "refs/heads/main",
                            f"refs/heads/{self._prs[n]['headRefName']}"], capture_output=True)
        return r.returncode != 0

    def merge(self, n, head):
        br = self._prs[n]["headRefName"]
        if self.head(br) != head:
            return False, "Head branch was modified. Review and try the merge again."
        if self.merge_refusals:
            self.merge_refusals -= 1
            return False, "Repository rule violations found - 2 of 2 required status checks are expected."
        if self.required and self.polls.get(head, 0) <= self.register_after:
            self.early += 1
            return False, "Repository rule violations found - 2 of 2 required status checks are expected."
        if not self._srv_merge("main", br):
            return False, "conflict"
        self._prs[n]["state"] = "MERGED"
        self.merges.append(n)
        return True, "merged"

    def files(self, n):
        git(self.srv, "fetch", "-q", "origin")
        return git(self.srv, "diff", "--name-only", f"origin/main...origin/{self._prs[n]['headRefName']}").split()

    def retarget(self, n, base):
        self._prs[n]["baseRefName"] = base
        return True, ""


@pytest.fixture
def world(tmp_path, monkeypatch):
    for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "fieldkit-test", "GIT_COMMITTER_NAME": "t",
                 "GIT_COMMITTER_EMAIL": "fieldkit-test", "FIELDKIT_TESTCOST_DIR": str(tmp_path / "testcost"),
                 "FK_PY": sys.executable, "FK_HOOKLOG": str(tmp_path / "hook.log"),
                 "PYTHONPATH": str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "clone", "-q", str(bare), str(seed)], check=True, capture_output=True)
    git(seed, "checkout", "-q", "-b", "main")
    (seed / "cards").mkdir()
    for c in ("a.txt", "m.txt"):
        (seed / "cards" / c).write_text(c + "\n", encoding="utf-8")
    (seed / "gen.py").write_text(GEN, encoding="utf-8")
    (seed / "fieldkit" / "method").mkdir(parents=True)
    (seed / "fieldkit" / "method" / "generated.yaml").write_text(GEN_YAML, encoding="utf-8")
    (seed / "hooks").mkdir()
    (seed / "hooks" / "pre-commit").write_text(HOOK, encoding="utf-8", newline="\n")
    os.chmod(seed / "hooks" / "pre-commit", 0o755)
    regen(seed)
    git(seed, "add", "-A")
    git(seed, "update-index", "--chmod=+x", "hooks/pre-commit")
    git(seed, "commit", "-q", "-m", "seed")
    git(seed, "push", "-q", "-u", "origin", "main")

    def clone(name):
        d = tmp_path / name
        subprocess.run(["git", "clone", "-q", str(bare), str(d)], check=True)
        git(d, "config", "core.hooksPath", "hooks")
        return d

    gh = FakeGH(bare, tmp_path / "github")
    return {"tmp": tmp_path, "bare": bare, "clone": clone, "gh": gh, "log": tmp_path / "hook.log"}


def session_pr(w, n, branch, card, base="main"):
    d = w["clone"](f"s{n}")
    git(d, "checkout", "-q", "-b", branch, f"origin/{base}")
    add_card(d, card)
    git(d, "push", "-q", "-u", "origin", branch)
    w["gh"].add(n, branch, base)
    return d


def run_train(w, zero, **kw):
    def push(work, base):
        return ship.push(work, base, mandate=lambda *a, **k: ("ask", "test", None))
    kw.setdefault("ci", lambda repo, sha: (True, "fake green"))
    return train.train(zero, gh=w["gh"], mandate=lambda *a, **k: ("allow", "test mandate", None),
                       may_update=lambda repo, branch: (True, "test"), push=push, stations=[], sleep=lambda s: None,
                       **kw)


# -- the reproduction --------------------------------------------------------------------------------------------------
def test_reproduction_generated_conflict_merged_without_full_suite(world):
    w, gh = world, world["gh"]
    a = session_pr(w, 1, "feat/a", "b.txt")
    b = session_pr(w, 2, "feat/b", "y.txt")
    c = session_pr(w, 3, "feat/c", "q.txt")
    for n, d in ((1, a), (2, b), (3, c)):
        assert train.ready(d, n, gh)["state"] == "declared"
    gh._prs[3]["labels"].add("train")                    # `ship push --auto` put it on the train
    gh._prs[3]["autoMergeRequest"] = {"enabledAt": "x"}
    assert train.ready(c, 3, gh, pending="one more commit: a test-isolation guard")["state"] == "not-final"
    from fieldkit.method import batch, batchwatch
    assert not batch.in_train(gh.pr(3)) and batchwatch.waiting_of([gh.pr(3)]) == [], "a batch would still merge it"
    zero = w["clone"]("zero")
    r = run_train(w, zero)
    assert gh.merges == [1, 2], r
    assert [x["pr"] for x in r["left"]] == [3] and "pending" in r["left"][0]["why"]
    # B conflicted only in the generated index: merged here, regenerated, pushed, then merged on green
    log = [x for x in train.load_state(zero)["log"] if x["pr"] == 2]
    assert any(x["what"] == "update-local" and x["state"] == "merged" for x in log), log
    assert w["log"].read_text().split() == ["proof"], Path(str(w["log"]) + ".why").read_text()
    git(zero, "fetch", "-q", "origin")
    git(zero, "checkout", "-q", "--detach", "origin/main")
    idx = json.loads((zero / "index.json").read_text())
    assert idx["cards"] == ["a.txt", "b.txt", "m.txt", "y.txt"]
    assert mp.gen_matches(zero, "index.json", [sys.executable, "gen.py"])[0]


def test_github_shows_the_conflict_the_train_resolves(world):
    w, gh = world, world["gh"]
    session_pr(w, 1, "feat/a", "b.txt")
    session_pr(w, 2, "feat/b", "y.txt")
    srv = w["tmp"] / "github"
    gh._srv_merge("main", "feat/a")
    head = gh.head("feat/b")
    assert gh.update_branch(2, head) == (False, "merge conflict")      # what GitHub said about #124
    zero = w["clone"]("zero")
    git(zero, "fetch", "-q", "origin")
    assert train.predict(zero, head) == ("update-local", ["index.json"])
    assert srv.is_dir()


def test_session_update_hook_skips_only_a_proven_merge(world):
    w = world
    a = session_pr(w, 1, "feat/a", "b.txt")
    b = session_pr(w, 2, "feat/b", "y.txt")
    w["gh"]._srv_merge("main", "feat/a")
    r = mp.update(b, ci=lambda repo, sha: (True, "fake green"))
    assert r["state"] == "merged" and r["regenerated"] == ["index.json"], r
    assert "1 generated" in r["proof"] and r["skip_ok"]
    assert w["log"].read_text().split() == ["proof"]
    # the same merge with a hand edit is NOT only a merge: the hook asks for the full suite
    git(b, "reset", "-q", "--hard", "HEAD~1")
    git(b, "merge", "-q", "--no-commit", "origin/main", check=False)
    regen(b)
    Path(b, "cards", "a.txt").write_text("edited by hand\n", encoding="utf-8")
    git(b, "add", "-A")
    skip, why, _ = mp.hook_decide(b, key=git(b, "write-tree"))
    assert not skip and "cards/a.txt (hand-edit)" in why
    assert a.is_dir()


def test_hook_full_suite_without_ci_record_for_main(world):
    w = world
    session_pr(w, 1, "feat/a", "b.txt")
    b = session_pr(w, 2, "feat/b", "y.txt")
    w["gh"]._srv_merge("main", "feat/a")
    ours = git(b, "rev-parse", "HEAD")
    r = mp.update(b, ci=lambda repo, sha: (sha == ours, "only our side is green"))
    assert r["state"] == "merged"
    assert w["log"].read_text().split() == ["full"]
    assert "no CI record" in Path(str(w["log"]) + ".why").read_text()


def test_hook_full_suite_when_a_generated_file_drifts(world):
    w = world
    session_pr(w, 1, "feat/a", "b.txt")
    b = session_pr(w, 2, "feat/b", "y.txt")
    w["gh"]._srv_merge("main", "feat/a")
    git(b, "fetch", "-q", "origin")
    for sha in (git(b, "rev-parse", "HEAD"), git(b, "rev-parse", "origin/main")):
        mp.ci_record(b, sha, lambda repo, s: (True, "fake green"))
    git(b, "merge", "-q", "--no-commit", "origin/main", check=False)
    git(b, "checkout", "--ours", "--", "index.json")            # the stale index kept by hand: not its generator
    git(b, "add", "-A")
    skip, why, _ = mp.hook_decide(b, key=git(b, "write-tree"))
    assert not skip and "index.json (generated-drift)" in why


# -- the declaration ---------------------------------------------------------------------------------------------------
def test_ready_refused_while_a_commit_is_in_the_hook(world):
    w, gh = world, world["gh"]
    d = session_pr(w, 1, "feat/a", "b.txt")
    marker = mp.common_dir(d) / "pre-commit.running.4242"
    marker.write_text("2026-10-26 18:50:00 " + git(d, "rev-parse", "--show-toplevel"))
    r = train.ready(d, 1, gh)
    assert r["state"] == "not-final" and "pre-commit hook" in r["error"]
    marker.write_text("2026-10-26 18:50:00 C:/another/worktree")     # another worktree's hook does not count
    assert train.hook_running(d) == []
    marker.unlink()
    add_card(d, "z.txt")                                    # committed but not pushed
    r = train.ready(d, 1, gh)
    assert r["state"] == "not-final" and "push first" in r["error"]
    assert gh.comments[1] == []


def test_head_moved_after_ready_is_never_merged(world):
    w, gh = world, world["gh"]
    d = session_pr(w, 1, "feat/a", "b.txt")
    train.ready(d, 1, gh)
    add_card(d, "late.txt")
    git(d, "push", "-q", "origin", "feat/a")
    zero = w["clone"]("zero")
    r = run_train(w, zero)
    assert gh.merges == [] and "head moved after the declaration" in r["left"][0]["why"]
    ok, _, why = train.readiness(gh.pr(1), gh.markers(1))
    assert not ok and "declares again" in why


def test_an_asynchronous_update_branch_is_the_trains_own_head_and_merges(world):
    w, gh = world, world["gh"]
    d = session_pr(w, 1, "feat/a", "b.txt")
    train.ready(d, 1, gh)
    other = w["clone"]("other")                        # main moves without touching the PR's files
    (other / "notes.txt").write_text("n\n", encoding="utf-8")
    git(other, "add", "notes.txt")
    git(other, "commit", "-q", "--no-verify", "-m", "notes")
    git(other, "push", "-q", "origin", "main")
    gh.lag = 3                                         # GitHub merges after the 202, a few reads later
    zero = w["clone"]("zero")
    train.save_state(zero, dict(train.load_state(zero), noskip={"1": "x"}))   # the update path under test (an independent PR would skip it, G12.2)
    r = run_train(w, zero)
    assert gh.updates == [1] and gh.merges == [1] and not gh.pending, r
    assert train.load_state(zero)["made"]["1"], "the updated head was not recorded as the train's own"


def test_update_branch_lag_above_the_poll_budget_is_refused_not_tested_on_the_old_head(world):
    w, gh = world, world["gh"]
    d = session_pr(w, 1, "feat/a", "b.txt")
    train.ready(d, 1, gh)
    other = w["clone"]("other")
    (other / "notes.txt").write_text("n\n", encoding="utf-8")
    git(other, "add", "notes.txt")
    git(other, "commit", "-q", "--no-verify", "-m", "notes")
    git(other, "push", "-q", "origin", "main")
    gh.lag = train.UPDATE_POLLS + 50                   # GitHub merges long after the train stops polling
    zero = w["clone"]("zero")
    train.save_state(zero, dict(train.load_state(zero), noskip={"1": "x"}))   # the update path under test (an independent PR would skip it, G12.2)
    r = run_train(w, zero)
    assert gh.merges == [], r
    assert "did not move" in str(r), r


def test_fake_gh_refuses_a_head_mismatch(world):
    w, gh = world, world["gh"]
    session_pr(w, 1, "feat/a", "b.txt")
    assert gh.merge(1, "0" * 40)[0] is False


def test_never_merged_red(world):
    w, gh = world, world["gh"]
    d = session_pr(w, 1, "feat/a", "b.txt")
    train.ready(d, 1, gh)
    gh.ci[gh.head("feat/a")] = "red"
    r = run_train(w, w["clone"]("zero"))
    assert gh.merges == [] and "never merged red" in r["left"][0]["why"]


# -- order and resume --------------------------------------------------------------------------------------------------
def test_dependencies_first(world):
    w, gh = world, world["gh"]
    d1 = session_pr(w, 7, "feat/zero-net", "n.txt")
    d2 = w["clone"]("s5")
    git(d2, "checkout", "-q", "-b", "feat/zero-set2", "origin/feat/zero-net")
    add_card(d2, "s2.txt")
    git(d2, "push", "-q", "-u", "origin", "feat/zero-set2")
    gh.add(5, "feat/zero-set2", base="feat/zero-net")
    zero = w["clone"]("zero")
    rows = train.plan(zero, gh, stations=[])
    assert [r["pr"] for r in rows] == [7, 5] and rows[1]["after"] == [7]
    for n, d in ((7, d1), (5, d2)):
        train.ready(d, n, gh)
    r = run_train(w, zero)
    assert gh.merges == [7, 5], r
    assert gh._prs[5]["baseRefName"] == "main"


def test_resume_after_a_crash(world):
    w, gh = world, world["gh"]
    a = session_pr(w, 1, "feat/a", "b.txt")
    b = session_pr(w, 2, "feat/b", "y.txt")
    train.ready(a, 1, gh)
    train.ready(b, 2, gh)
    zero = w["clone"]("zero")
    real = gh.ci_state
    calls = {"n": 0}
    before = gh.head("feat/b")                       # G17.110: the head is read once before the update (red or not)

    def crash_on_b(sha):
        if sha not in (gh.head("feat/a"), before) and calls["n"] == 0:
            calls["n"] += 1
            raise KeyboardInterrupt("power cut while waiting for #2's CI")
        return real(sha)
    gh.ci_state = crash_on_b
    with pytest.raises(KeyboardInterrupt):
        run_train(w, zero)
    st = train.load_state(zero)
    assert st["merged"] == [1] and st["made"]["2"], st
    r = run_train(w, zero)                                   # the same command again picks up where it stopped
    assert gh.merges == [1, 2] and r["state"] == "done", r


# -- the other failure modes -------------------------------------------------------------------------------------------
def test_overlap_and_stale_and_orphan(world):
    w, gh = world, world["gh"]
    session_pr(w, 1, "feat/a", "b.txt")
    me = session_pr(w, 2, "feat/b", "b.txt")             # the same card file in parallel
    hits = train.overlap(me, gh, stations=[("gemini:main", {"shared": "cards/b.txt", "branch": "feat/x"})])
    assert {h["who"] for h in hits} == {"PR #1 (feat/a)", "station gemini:main"}
    pr = gh.pr(1)
    flags = train.survey_flags(pr, False, [("claude:x", {"branch": "feat/other"})],
                               now=train.time.mktime(train.time.strptime("2026-10-28", "%Y-%m-%d")))
    assert any(f.startswith("stale") for f in flags) and any(f.startswith("orphan") for f in flags)
    assert train.survey_flags(pr, True, [], now=0) == []


def test_frozen_checkout_gets_ff_pending_then_baseline(world):
    w, gh = world, world["gh"]
    d = session_pr(w, 1, "feat/a", "b.txt")
    train.ready(d, 1, gh)
    zero = w["clone"]("zero")
    main_co = w["clone"]("main-checkout")
    train.freeze(zero, "elevated goal windows-capabilities", checkout=main_co)
    r = run_train(w, zero)
    assert r["ff_pending"] and r["ff_pending"][0]["checkout"] == str(main_co)
    ran = []
    u = train.unfreeze(zero, checkout=main_co,
                       run=lambda cmd, **k: ran.append(cmd) or subprocess.CompletedProcess(cmd, 0, "baseline set", ""))
    assert u["state"] == "unfrozen" and ran and ran[0][-3:] == ["parity", "baseline", "--set"]
    assert git(main_co, "rev-parse", "HEAD") == git(w["bare"], "rev-parse", "main")
    assert train.load_state(zero)["ff_pending"] == []


def test_ci_verdict_never_green_while_a_rerun_runs():
    ok = [{"name": "test (windows-latest)", "status": "completed", "conclusion": "success"},
          {"name": "test (ubuntu-latest)", "status": "completed", "conclusion": "success"}]
    sha = "a" * 40
    assert train.ci_verdict(ok, sha)[0] == "green"
    assert train.ci_verdict(ok, sha, workflows=[{"name": "CI", "status": "in_progress"}])[0] == "pending"
    assert train.ci_verdict(ok[:1], sha)[0] == "pending"                     # no ubuntu job yet
    assert train.ci_verdict([dict(ok[0], conclusion="failure"), ok[1]], sha)[0] == "red"
    assert train.ci_verdict([], sha)[0] == "none"


def test_ci_verdict_reads_a_repositorys_own_job_names_as_data():
    # P14 (I-11): Gorilla.Opencode's jobs are build-test (Linux) and build-test-windows; ci-wait printed TIMEOUT
    # "has no ubuntu job yet" on green PRs 48/49
    sha = "d" * 40
    oc = [{"name": n, "status": "completed", "conclusion": "success"}
          for n in ("build", "build-test", "build-test-windows", "toolbox-windows")]
    slug = "gorillanobakaa-dot/Gorilla.Opencode"
    assert train.ci_verdict(oc, sha, slug=slug)[0] == "green"
    assert train.ci_verdict(oc, sha)[0] == "pending"                        # no map: no ubuntu job
    no_linux = [x for x in oc if x["name"] != "build-test"]
    v, why = train.ci_verdict(no_linux, sha, slug=slug)
    assert v == "pending" and "ubuntu" in why                               # build/toolbox jobs never stand in


def test_failure_modes_are_named_and_each_has_a_check():
    names = [m["name"] for m in train.FAILURE_MODES]
    assert len(names) == len(set(names)) >= 9
    for m in train.FAILURE_MODES:
        assert m["check"] and m["tool"].startswith(("fieldkit", "hooks/"))


def test_ship_dispatches_the_train_verbs(capsys):
    assert ship.main(["train", "--modes"]) == 0
    assert "merged-before-final" in capsys.readouterr().out


def test_platform_index_on_this_tree_equals_its_generator():
    gens = mp.generators(ROOT)
    path = "fieldkit/desk/platform_index.json"
    ok, why = mp.gen_matches(ROOT, path, gens[path])
    assert ok, why


def test_prove_kinds(world):
    w = world
    d = w["clone"]("p")
    base = git(d, "rev-parse", "HEAD")
    git(d, "checkout", "-q", "-b", "x")
    Path(d, "gen.py").write_text(GEN + "# ours\n", encoding="utf-8")
    git(d, "commit", "-q", "-am", "ours")
    ours = git(d, "rev-parse", "HEAD")
    git(d, "checkout", "-q", "-b", "y", base)
    Path(d, "gen.py").write_text("# theirs\n" + GEN, encoding="utf-8")
    git(d, "commit", "-q", "-am", "theirs")
    theirs = git(d, "rev-parse", "HEAD")
    git(d, "checkout", "-q", "x")
    git(d, "merge", "-q", "--no-edit", "y")
    p = mp.prove(d, ours, theirs, "HEAD", tree_dir=d)
    assert p["merge_clean"] and not p["skip_ok"] and p["rows"][0]["kind"] == "line-merged"
    assert mp.expected3("b", "o", "b") == "o" and mp.expected3("b", "b", "t") == "t"
    assert mp.expected3("b", "o", "t") is mp.CONFLICT


def test_a_file_main_deleted_and_the_branch_never_touched_is_only_a_merge(world):
    """2026-12-22: main deleted seven files; `ship update` then refused every open branch ("not-only-a-merge") and
    three were merged by hand. A path that is gone is an answer of the three-way merge, not a conflict."""
    d = world["clone"]("gone")
    for name in ("old.txt", "kept.txt", "mine.txt"):
        Path(d, name).write_text(name + "\n", encoding="utf-8")
    git(d, "add", "-A")
    git(d, "commit", "-q", "-m", "three files")
    base = git(d, "rev-parse", "HEAD")
    git(d, "checkout", "-q", "-b", "x")
    Path(d, "kept.txt").write_text("changed on the branch\n", encoding="utf-8")
    git(d, "rm", "-q", "mine.txt")
    git(d, "commit", "-q", "-am", "ours")
    ours = git(d, "rev-parse", "HEAD")
    git(d, "checkout", "-q", "-b", "y", base)
    git(d, "rm", "-q", "old.txt")
    git(d, "commit", "-q", "-m", "main deletes a file the branch never touched")
    theirs = git(d, "rev-parse", "HEAD")
    git(d, "checkout", "-q", "x")
    git(d, "merge", "-q", "--no-edit", "y")
    p = mp.prove(d, ours, theirs, "HEAD", tree_dir=d)
    kinds = {r["path"]: r["kind"] for r in p["rows"]}
    assert p["merge_clean"] and p["skip_ok"], p["rows"]
    assert kinds["old.txt"] == "from-main" and kinds["mine.txt"] == "ours"
    # main deletes what the branch changed: taking main's side there is a choice a person made, not a merge
    git(d, "checkout", "-q", "-b", "z", base)
    git(d, "rm", "-q", "kept.txt")
    git(d, "commit", "-q", "-m", "main deletes what the branch changed")
    gone = git(d, "rev-parse", "HEAD")
    git(d, "checkout", "-q", "x")
    git(d, "reset", "-q", "--hard", ours)
    git(d, "merge", "-q", "--no-commit", "z", check=False)
    git(d, "rm", "-q", "kept.txt", check=False)
    p = mp.prove(d, ours, gone, git(d, "write-tree"), tree_dir=d)
    assert not p["merge_clean"]
    assert {r["path"]: r["kind"] for r in p["rows"]}["kept.txt"] == "hand-edit"


def test_hook_prints_test_names_with_lf_and_forward_slashes(tmp_path, monkeypatch):
    """2026-11-01: on Windows the CR of CRLF stuck to each name in sh: "file or directory not found: tests\test_x.py"."""
    import io
    monkeypatch.setattr(mp, "hook_decide", lambda *a, **k: (True, "ok", [str(tmp_path / "tests" / "a.py"),
                                                                        str(tmp_path / "tests" / "b.py")]))
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="utf-8")        # text mode as a console pipe: newline becomes os.linesep
    monkeypatch.setattr(sys, "stdout", out)
    assert mp.main(["hook", "--repo", str(tmp_path)]) == 0
    out.flush()
    assert raw.getvalue() == b"tests/a.py\ntests/b.py\n"


# -- R17: the train against GitHub's real behaviour --------------------------------------------------------------------
def _no_identity(monkeypatch, tmp_path):
    """No git identity anywhere: not in env, not in HOME, not in the system config (the CI runner of #304)."""
    for k in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
        monkeypatch.delenv(k, raising=False)
    (tmp_path / "emptyhome").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "emptyhome"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "emptyhome"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)


def test_the_local_update_merge_carries_its_own_identity(world, monkeypatch):
    w, gh = world, world["gh"]
    a = session_pr(w, 1, "feat/a", "b.txt")
    b = session_pr(w, 2, "feat/b", "y.txt")
    for n, d in ((1, a), (2, b)):
        train.ready(d, n, gh)
    zero = w["clone"]("zero")
    _no_identity(monkeypatch, w["tmp"])
    monkeypatch.setattr(mp, "gh_noreply", lambda repo=".": ("octo", "7+octo@users.noreply.github.com"))
    r = run_train(w, zero)
    assert gh.merges == [1, 2], r
    work = train.clone_for(zero)
    assert git(work, "log", "-1", "--format=%ae", "refs/remotes/origin/feat/b") == "7+octo@users.noreply.github.com"


def test_identity_prefers_the_repos_config_then_gh_then_a_fixed_noreply(world, monkeypatch):
    d = world["clone"]("who")
    _no_identity(monkeypatch, world["tmp"])
    monkeypatch.setattr(mp, "gh_noreply", lambda repo=".": None)
    assert "user.email=" + mp.FALLBACK_IDENTITY[1] in mp.identity(d)
    monkeypatch.setattr(mp, "gh_noreply", lambda repo=".": ("octo", "7+octo@users.noreply.github.com"))
    assert "user.email=7+octo@users.noreply.github.com" in mp.identity(d)
    git(d, "config", "user.name", "Me")
    git(d, "config", "user.email", "me-fixture")
    assert mp.identity(d) == ["-c", "user.name=Me", "-c", "user.email=me-fixture"]


def test_the_train_waits_for_the_required_checks_to_register(world):
    w, gh = world, world["gh"]
    d = session_pr(w, 1, "feat/a", "b.txt")
    train.ready(d, 1, gh)
    gh.required, gh.register_after = {"windows", "ubuntu"}, 4        # GitHub registers them 4 reads after the head
    r = run_train(w, w["clone"]("zero"))
    assert gh.merges == [1] and gh.early == 0, r
    assert gh.polls[gh.head("feat/a")] > 4, "the train never read the check runs of the head"


def test_a_required_checks_refusal_is_recorded_and_retried_not_reported(world, monkeypatch):
    w, gh = world, world["gh"]
    d = session_pr(w, 1, "feat/a", "b.txt")
    train.ready(d, 1, gh)
    gh.merge_refusals = 2                                              # the rules could not be read: GitHub refuses twice
    seen = []
    monkeypatch.setattr(train, "_record_refusal", lambda repo, n, msg: seen.append((n, msg)))
    r = run_train(w, w["clone"]("zero"))
    assert gh.merges == [1] and len(seen) == 2 and "required status checks" in seen[0][1], (r, seen)


def test_a_required_check_that_failed_is_never_merged(world):
    w, gh = world, world["gh"]
    d = session_pr(w, 1, "feat/a", "b.txt")
    train.ready(d, 1, gh)
    gh.required = {"windows"}
    gh.check_runs = lambda sha: [{"name": "windows", "status": "completed", "conclusion": "failure"}]
    r = run_train(w, w["clone"]("zero"))
    assert gh.merges == [] and "required checks red" in r["left"][0]["why"], r


def test_required_state_reads_missing_pending_red_ok():
    run = lambda name, st="completed", c="success": {"name": name, "status": st, "conclusion": c}
    assert train.required_state({"a", "b"}, [run("a")]) == ("missing", ["b"])
    assert train.required_state({"a"}, [run("a", "in_progress", None)]) == ("pending", ["a"])
    assert train.required_state({"a"}, [run("a", c="failure")]) == ("red", ["a"])
    assert train.required_state({"a"}, [run("a")]) == ("ok", [])


def test_main_moving_during_ci_means_update_first_not_a_merge_attempt(world):
    w, gh = world, world["gh"]
    d = session_pr(w, 1, "feat/a", "b.txt")
    train.ready(d, 1, gh)
    other = w["clone"]("other")

    def main_moves():                                  # the PR is green, then main moves: BEHIND
        (other / "notes.txt").write_text("n\n", encoding="utf-8")
        git(other, "add", "notes.txt")
        git(other, "commit", "-q", "--no-verify", "-m", "notes")
        git(other, "push", "-q", "origin", "main")
    gh.during_ci = [main_moves]                        # main moves while the first CI read runs
    real_merge = gh.merge

    def merge(n, head):
        assert not gh.behind(n), "a merge was tried while the PR was BEHIND"
        return real_merge(n, head)
    gh.merge = merge
    zero = w["clone"]("zero")
    train.save_state(zero, dict(train.load_state(zero), noskip={"1": "x"}))   # the update-first path under test (G12.2)
    r = run_train(w, zero)
    assert gh.merges == [1], r


def _gh_with(answers):
    """A train.GH whose gh answers come from `answers` in order; records every call and every back-off wait."""
    gh = object.__new__(train.GH)
    gh.repo, gh.slug, gh.calls, gh.waits = ".", "o/r", [], []
    gh.run = lambda cmd, **k: gh.calls.append(cmd) or subprocess.CompletedProcess(cmd, *answers[len(gh.calls) - 1])
    gh.sleep = gh.waits.append
    return gh


def test_a_github_rate_limit_is_waited_out_then_asked_again():
    # main CI 45229122266, 2026-11-23: three e2e jobs at once got this from actions/runs?head_sha=
    limited = (1, "", "gh: You have exceeded a secondary rate limit ... For more on scraping GitHub (HTTP 403)")
    gh = _gh_with([limited, limited, (0, "[]", "")])
    assert gh._gh("api", "repos/o/r/actions/runs?head_sha=abc") == (0, "[]", "")
    assert len(gh.calls) == 3 and gh.waits == list(train.RATE_WAITS)


def test_a_rate_limit_that_never_clears_still_fails_and_other_errors_fail_at_once():
    limited = (1, "", "gh: API rate limit exceeded (HTTP 403)")
    gh = _gh_with([limited] * 5)
    assert gh._gh("api", "x")[0] == 1 and len(gh.calls) == len(train.RATE_WAITS) + 1
    gh = _gh_with([(1, "", "gh: Not Found (HTTP 404)")])
    assert gh._gh("api", "x")[0] == 1 and len(gh.calls) == 1 and gh.waits == []


def test_g19_517_a_dropped_connection_on_a_read_is_asked_again_and_a_write_is_not(capsys):
    dropped = (1, "", 'Post "https://api.github.com/graphql": read tcp: wsarecv: An existing connection was forcibly '
                      'closed by the remote host.')
    gh = _gh_with([dropped, (0, "{}", "")])
    assert gh._gh("pr", "view", "7", "--json", "state") == (0, "{}", "") and gh.waits == [train.RATE_WAITS[0]]
    assert "gh dropped connection: backing off" in capsys.readouterr().err
    for write in (("pr", "merge", "7"), ("pr", "comment", "7", "--body", "x"), ("api", "-X", "POST", "repos/o/r/x")):
        gh = _gh_with([dropped])
        assert gh._gh(*write)[0] == 1 and len(gh.calls) == 1 and gh.waits == [], write   # a write is never repeated blind
    assert train.is_read(("api", "repos/o/r/actions/runs/1")) and not train.is_read(("api", "x", "-f", "a=b"))


def test_after_one_spent_back_off_later_calls_fail_at_once():
    # 2026-12-14: a drained token made every call wait 120 s again; e2e-ship-batch-collect outran its 300 s limit
    limited = (1, "", "gh: API rate limit exceeded (HTTP 403)")
    gh = _gh_with([limited] * 6)
    assert gh._gh("api", "x")[0] == 1 and len(gh.waits) == len(train.RATE_WAITS)
    assert gh._gh("api", "y")[0] == 1 and len(gh.calls) == len(train.RATE_WAITS) + 2
    assert len(gh.waits) == len(train.RATE_WAITS)


# -- P54: push --auto declares final; ready works from any checkout by SHA -----------------------------------------------
class _Draft:
    """One draft PR, as far as a declaration touches it."""

    def __init__(self, refuses=False):
        self.said, self.refuses = [], refuses

    def pr(self, n):
        return {"headRefName": "feat/a", "headRefOid": "a" * 40, "state": "OPEN", "isDraft": True}

    def comment(self, n, body):
        return True, ""

    def label(self, n, add=True):
        self.said.append("label")

    def undraft(self, n):
        self.said.append("undraft")
        return (False, "no permission") if self.refuses else (True, "")


def test_a_draft_that_is_declared_final_stops_being_a_draft():
    """2026-12-22, PR 2368: declared final, green, and GitHub refused it: "Pull Request is still a draft"."""
    a, b = _Draft(), _Draft()
    assert train.declare(None, 1, a, "a" * 40, {})["state"] == "declared" and a.said == ["label", "undraft"]
    assert train.ready(None, 1, b, remote=True)["state"] == "declared" and b.said == ["label", "undraft"]


def test_a_draft_github_will_not_open_is_not_called_declared():
    r = train.declare(None, 1, _Draft(refuses=True), "a" * 40, {})
    assert not r["ok"] and r["state"] == "still-draft" and "gh pr ready 1" in r["next"]


def test_push_auto_declaration_then_train_merges_from_another_checkout(world):
    w, gh = world, world["gh"]
    d = session_pr(w, 1, "feat/a", "b.txt")
    other = w["clone"]("elsewhere")                                    # a checkout of another branch (the job's is gone)
    head = git(d, "rev-parse", "HEAD")
    r = train.ready(other, 1, gh)
    assert r["state"] == "wrong-checkout"                              # nothing recorded: no proof, no declaration
    train.record_pushed(other, "feat/a", head)                         # what `ship push --auto` writes
    r = train.ready(other, 1, gh)
    assert r["state"] == "declared" and gh.comments[1]
    out = run_train(w, w["clone"]("zero"))
    assert [m["pr"] for m in out["merged"]] == [1] and not out["left"]


def test_a_moved_head_is_not_declared_from_another_checkout(world):
    w, gh = world, world["gh"]
    session_pr(w, 1, "feat/a", "b.txt")
    other = w["clone"]("elsewhere")
    train.record_pushed(other, "feat/a", "0" * 40)
    assert train.ready(other, 1, gh)["state"] == "wrong-checkout"


def test_a_pr_left_for_two_passes_is_named_once(world):
    w, gh = world, world["gh"]
    session_pr(w, 1, "feat/a", "b.txt")                                # never declared: always left
    zero = w["clone"]("zero")
    assert run_train(w, zero)["left_long"] == []
    assert run_train(w, zero)["left_long"] == [1]
    assert run_train(w, zero)["left_long"] == []


def test_a_withdrawn_pr_loses_both_labels_and_its_auto_merge_on_github(tmp_path):
    asked = []

    def run(argv, **kw):
        asked.append(" ".join(argv[1:]))
        return subprocess.CompletedProcess(argv, 0, "", "")
    gh = train.GH.__new__(train.GH)
    gh.repo, gh.run, gh.slug = str(tmp_path), run, "o/r"
    assert gh.leave(7) == (True, "")
    assert "pr edit 7 -R o/r --remove-label train" in asked and "pr edit 7 -R o/r --remove-label fieldkit-ready" in asked
    assert "pr merge 7 -R o/r --disable-auto" in asked


@pytest.mark.parametrize("still, ok", [
    ({"labels": [{"name": "bug"}], "autoMergeRequest": None}, True),              # nothing was there to take off
    ({"labels": [{"name": "train"}], "autoMergeRequest": None}, False),
    ({"labels": [], "autoMergeRequest": {"mergeMethod": "MERGE"}}, False),
    (None, False)])                                                               # GitHub does not answer at all
def test_a_refused_withdrawal_is_judged_by_what_the_pr_still_carries(tmp_path, still, ok):
    def run(argv, **kw):
        if "view" in argv and still is not None:
            return subprocess.CompletedProcess(argv, 0, json.dumps(still), "")
        return subprocess.CompletedProcess(argv, 1, "", "refused by GitHub")
    gh = train.GH.__new__(train.GH)
    gh.repo, gh.run, gh.slug = str(tmp_path), run, "o/r"
    slept = []
    gh.sleep = slept.append                                                       # no real back-off, and none may be asked for
    got, why = gh.leave(7)
    assert got is ok and (ok or "refused by GitHub" in why)
    assert slept == [], "a refusal that is no rate-limit answer is never waited out"


def test_a_public_marker_never_names_the_computer(monkeypatch):
    for name in ("COMPUTERNAME", "HOSTNAME"):
        monkeypatch.setenv(name, "PRIVATE-NAME")
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    monkeypatch.delenv("FIELDKIT_STATION", raising=False)
    assert train._who() == "a command line"
    monkeypatch.setenv("FIELDKIT_STATION", "codex:12ab@PRIVATE-NAME")
    assert "PRIVATE-NAME" not in train.marker("ready", sha="a" * 40, by=train._who())


@pytest.mark.parametrize("text, number", [("166", 166), ("#166", 166), ("https://github.com/O/r/pull/2695", 2695),
                                          ("https://github.com/o/R/pull/2695/files#x", 2695)])
def test_a_pull_request_is_named_by_number_or_address(text, number):
    assert train.pr_arg(text, "o/r") == number


@pytest.mark.parametrize("text", ["https://github.com/other/r/pull/7", "https://github.com/o/r/issues/7", "o/r#7", "main"])
def test_a_name_that_is_no_pull_request_of_this_folder_is_an_error(text):
    with pytest.raises(ValueError):
        train.pr_arg(text, "o/r")


def test_a_cancelled_run_is_told_apart_from_a_failed_one():
    def runs(**ends):
        return [{"name": n.replace("_", " "), "status": "completed", "conclusion": c} for n, c in ends.items()]
    top = [{"name": f"test ({o}-latest)", "status": "completed", "conclusion": "failure"} for o in ("ubuntu", "windows")]
    assert train.ci_verdict(runs(shard="cancelled", lint="success") + top, "a" * 40)[1].startswith(train.CUT)
    assert train.ci_verdict(runs(shard="failure", lint="cancelled") + top, "a" * 40)[1].startswith("CI failed")
    assert train.ci_verdict(runs(lint="success") + top, "a" * 40)[1].startswith("CI failed")
    assert train.ci_verdict(runs(shard="cancelled") + top, "a" * 40)[0] == "red", "never green"


def test_one_more_commit_then_final_again_goes_back_on_the_train(world):
    """G19.185 (2026-12-26): `ship ready PR --pending` took the train label off and the next `ship ready PR` put only
    the declaration back, so a green, declared change waited for ever with no line saying why. A change that was on
    the train goes back on it; one that never was, or that was withdrawn, does not."""
    w, gh = world, world["gh"]
    a = session_pr(w, 1, "feat/a", "b.txt")
    b = session_pr(w, 2, "feat/b", "y.txt")
    c = session_pr(w, 3, "feat/c", "q.txt")
    for n, d in ((1, a), (2, b), (3, c)):
        assert train.ready(d, n, gh)["state"] == "declared"
    gh._prs[1]["labels"].add("train")                    # `ship push --auto` put 1 and 3 on the train; 2 never was
    gh._prs[3]["labels"].add("train")
    assert train.ready(a, 1, gh, pending="one more commit")["state"] == "not-final"
    assert train.ready(b, 2, gh, pending="one more commit")["state"] == "not-final"
    assert train.ready(c, 3, gh, withdraw=True)["state"] == "not-final"
    assert not {"train", train.LABEL} & (gh._prs[1]["labels"] | gh._prs[2]["labels"] | gh._prs[3]["labels"])
    for n, d in ((1, a), (2, b), (3, c)):
        assert train.ready(d, n, gh)["state"] == "declared"
    assert gh._prs[1]["labels"] == {"train", train.LABEL}, "it was on the train: final again puts it back"
    assert gh._prs[2]["labels"] == {train.LABEL}, "never on the train: only declared"
    assert gh._prs[3]["labels"] == {train.LABEL}, "withdrawn on purpose: only declared"
    gh.label = lambda n, add=True, name=None: (name is None, "label refused")
    assert train.ready(a, 1, gh, pending="again")["state"] == "not-final"
    got = train.ready(a, 1, gh)
    assert got["state"] == "not-on-train" and not got["ok"] and "label refused" in got["error"]
    gh.markers = lambda n: 1 / 0                         # the comments cannot be read: declared, and said
    got = train.ready(a, 1, gh)
    assert got["state"] == "declared" and "could not be read" in got["next"]


def test_g19_517_a_read_that_runs_out_of_its_time_is_asked_again_and_a_write_is_not(capsys):
    # G19.517 step 4: a read that hit its subprocess limit is asked again after the pause; a write is never asked blind
    gh = object.__new__(train.GH)
    gh.repo, gh.slug, gh.calls, gh.waits = ".", "o/r", [], []
    gh.sleep = gh.waits.append
    answers = [subprocess.TimeoutExpired(cmd="gh", timeout=120), subprocess.CompletedProcess("gh", 0, "{}", "")]

    def run(cmd, **k):
        gh.calls.append(cmd)
        a = answers.pop(0)
        if isinstance(a, BaseException):
            raise a
        return a
    gh.run = run
    assert gh._gh("pr", "view", "7", "--json", "state")[:2] == (0, "{}") and gh.waits == [train.RATE_WAITS[0]]
    assert "read ran out of its time: backing off" in capsys.readouterr().err
    gh.calls.clear(), gh.waits.clear(), answers.append(subprocess.TimeoutExpired(cmd="gh", timeout=120))
    assert gh._gh("pr", "merge", "7")[0] == 1
    assert len(gh.calls) == 1 and gh.waits == [], "a write that timed out is never repeated blind"


def test_g19_517_wait_green_looks_again_when_the_pull_request_read_drops(capsys):
    # G19.517 step 3: the wait for CI reads the pull request through the same look; a dropped read is looked at again
    class Gh:
        reads = 0

        def ci_state(self, head):
            return "green", "all checks passed"

        def pr(self, n):
            self.reads += 1
            if self.reads == 1:
                raise RuntimeError("wsarecv: An existing connection was forcibly closed by the remote host")
            return {"state": "OPEN", "headRefOid": "abc123", "mergeable": "MERGEABLE"}
    t = [0.0]
    gh = Gh()
    out = train.wait_green(gh, 7, "abc123", 600, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
    assert out == ("green", "all checks passed") and gh.reads == 2
    assert "could not be reached" in capsys.readouterr().err


def _g19_530_gh(failed_head, failed_main, base_sha="mainsha", t=None):
    class Gh:
        def wait_checks(self, n, timeout=0):          # the real call waits; the fake only moves the test clock
            t[0] += timeout

        def ci_state(self, head):
            return "pending", "checks running"

        def pr(self, n):
            return {"state": "OPEN", "headRefOid": "abc123", "baseRefName": "main", "headRefName": "fix/x"}

        def required_checks(self, base="main"):
            return ["whole-system"]

        def failed_checks(self, sha):
            return set(failed_head if sha == "abc123" else failed_main)

        def base_head(self, base="main"):
            return base_sha
    return Gh()


def test_g19_530_step3_a_wait_ends_when_main_fails_the_same_check():
    # G19.530 step 3: the batch fails the check main also fails -> the wait ends at once (proof), not after the run
    t = [0.0]
    out = train.wait_green(_g19_530_gh({"whole-system"}, {"whole-system"}, t=t), 7, "abc123", 3600,
                           sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
    assert out[0] == "main-red" and "whole-system" in out[1]
    assert t[0] == 0, "no wait: the shared red is seen on the first look"


def test_g19_530_step3_a_check_only_the_change_fails_keeps_waiting():
    t = [0.0]
    out = train.wait_green(_g19_530_gh({"unit"}, {"whole-system"}, t=t), 7, "abc123", 120,
                           sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
    assert out[0] == "pending" and t[0] >= 120, "a red the change alone has is not main's: the wait goes on to its limit"
