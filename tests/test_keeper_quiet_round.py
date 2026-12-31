"""G19.132: a keeper round in which nothing changed starts at most 25 programs. The whole round runs here: `keeper.tick`
with the real `Ports`, the real rules and the shipped rule table. Only the lowest door is a stand-in, `subprocess.Popen`,
below `fieldkit.proc.run`, so a program started any other way is counted too. Counted on fakes, not on the laptop."""
import json
import subprocess
import time
from pathlib import Path

import pytest

from fieldkit import proc as fkproc
from fieldkit.core import installed, settings, sync
from fieldkit.hog import registry
from fieldkit.lifecycle import keeper, slotfill
from fieldkit.zero import anchor

pytestmark = pytest.mark.usefixtures("loop_parts_empty")

SHA, MOVED = "a" * 40, "b" * 40
BUDGET = 25
ROW = "---\nstate: OPEN\nplan: a row\n---\nText.\n"
TIDY_STARTS = ["git worktree list", "git -C TREE", "git for-each-ref --format=%(refname) %(objectname) %(symref)", "git worktree list",
               "git describe --tags", "git rev-list --left-right", "gh repo view", "gh release view",
               "gh api repos/o/r/commits/refs/tags/v1", "git ls-remote --heads", "gh pr list",
               "gh api repos/o/r/rules/branches/main", "gh api repos/o/r/branches/main/protection/required_status_checks"]
CHECKS = [{"name": f"test ({x}-latest)", "status": "COMPLETED", "conclusion": "SUCCESS"} for x in ("ubuntu", "windows")]


def test_a_whole_quiet_round_starts_at_most_25_programs(world):
    now = time.time()
    _warm(world, now)
    r = _tick(world, now + 480)
    assert [a for a in r["actions"] if a["rule"] != "timer"] == [], f"the round is not quiet: {r['actions']}"
    table = {part: len(started) for part, started in world.table().items()}
    assert len(world.starts) <= BUDGET, f"{len(world.starts)} programs, per part {table}: {json.dumps(world.table())}"
    asked = [tuple(s) for s in world.starts if s[0] == "gh" or "ls-remote" in s]
    assert len(set(asked)) == len(asked), f"the same question to GitHub twice in a quiet round: {world.table()}"
    assert len(world.asked("pr", "list", "open")) == 1 and len(world.asked("ls-remote")) == 1, world.table()
    assert not world.asked("get-url") and not world.asked("fetch"), world.table()
    assert not world.asked("rev-parse", "origin/main") and not world.asked("--show-toplevel"), world.table()
    assert len(world.asked("run", "list", "main")) <= 1, f"the runs of main are one list: {world.table()}"


@pytest.mark.parametrize("slow", ["plan_flip", "installed_sync"])
def test_a_quiet_round_with_one_look_between_the_rules_stays_in_the_budget(world, monkeypatch, slow):
    """A rule of over a minute is followed by a look, and main is fetched again. After `plan_flip`, early in the pass, every
    later part could ask again what the look forgot; `installed_sync` is the slowest rule on the laptop."""
    now = time.time()
    _warm(world, now)
    real_rule, real_look, looks = keeper.RULES[slow], keeper.between_rules, []

    def a_minute_passes(p, rc, st, ctx):
        monkeypatch.setattr(keeper, "REFILL_EVERY_S", 0)
        p._fetched_at -= 61
        return real_rule(p, rc, st, ctx)

    def look(*a):
        monkeypatch.setattr(keeper, "REFILL_EVERY_S", 60)
        looks.append(slow)
        return real_look(*a)
    monkeypatch.setitem(keeper.RULES, slow, a_minute_passes)
    monkeypatch.setattr(keeper, "between_rules", look)
    r = _tick(world, now + 480)
    assert [a for a in r["actions"] if a["rule"] != "timer"] == [], f"the round is not quiet: {r['actions']}"
    table = world.table()
    assert looks == [slow] and table.get("look_between"), f"exactly one look, and it is counted: {table}"
    assert len(world.starts) <= BUDGET, f"{len(world.starts)} programs: {json.dumps(table)}"
    assert len(world.asked("pr", "list", "open")) == 2, f"the list of the pass and the list of the look: {table}"
    rest = [tuple(s) for part, s in zip(world.parts, world.starts) if part != "look_between" and (s[0] == "gh" or "ls-remote" in s)]
    assert len(set(rest)) == len(rest), f"a part after the look asked GitHub again: {table}"


def _do_nothing(p, rc, st, ctx):
    return []


@pytest.mark.parametrize("how", ["reports", "breaks", "starter", "between", "nothing"])
def test_after_any_change_in_the_round_github_is_asked_again(world, monkeypatch, how):
    """`stale_checkout` asks where main is; then something changes it; `installed_sync` comes after."""
    def change(p, rc, st, ctx):
        if world.remote == MOVED or not world.asked("ls-remote"):
            return []
        world.remote = MOVED
        if how == "breaks":
            raise RuntimeError("merged, then broke")
        return [keeper._act("x", "x", "merged")]
    mine = {"reports": "middle", "breaks": "middle", "starter": "queue_start", "between": "batch_join"}.get(how)
    rules = {"stale_checkout": keeper.RULES["stale_checkout"], "middle": _do_nothing,
             "installed_sync": keeper.RULES["installed_sync"], "queue_start": _do_nothing, "batch_join": _do_nothing}
    rules.update({mine: change} if mine else {})
    monkeypatch.setattr(keeper, "RULES", rules)
    monkeypatch.setattr(keeper, "REFILL_EVERY_S", 0)     # a look after every rule, as in a slow pass
    monkeypatch.setattr(keeper.Ports, "free_slots", lambda self, led: 1)
    monkeypatch.setattr(installed, "sync", lambda tree, fetch: {"verdict": "OK", "ok": True, "why": ""})
    _tick(world, time.time(), cfg={"hours": 24, "rules": {n: {"enabled": True} for n in rules}})
    assert len(world.asked("ls-remote")) == (1 if how == "nothing" else 2), world.table()
    assert bool(world.asked("--quiet", "fetch")) is (how != "nothing"), "a moved main was answered from a kept answer"


def test_the_open_list_is_shared_until_something_changes_and_a_start_asks_now(world):
    p, rows = keeper.Ports(repo=str(world.tree)), [{"row": "G1.1"}, {"row": "G1.2"}]

    def lists():
        return len(world.asked("pr", "list", "open"))
    slotfill.round_begin()
    try:
        p.prs()
        assert slotfill.not_in_a_request(p, rows, {}) == [rows[1]] and lists() == 1, "read from the list of the pass"
        world.requests = []
        assert slotfill.not_in_a_request(p, rows, {}, again=True) == rows and lists() == 2, "a start asks now"
        slotfill.round_changed([{"what": "merged"}])
        assert slotfill.not_in_a_request(p, rows, {}) == rows and lists() == 3, "a list from before the change"
        world.requests = [_request(3)]
        p.prs()
        assert slotfill.not_in_a_request(p, rows, {}) == [rows[1]] and lists() == 4, "the newer list of a look counts"
    finally:
        slotfill.round_end()


def test_a_list_with_files_that_github_refuses_is_read_as_before(world):
    world.refuse = "statusCheckRollup,files"
    p = keeper.Ports(repo=str(world.tree))
    slotfill.round_begin()
    try:
        assert len(p.prs()) == len(world.requests)
        assert p.row_requests_listed() == p.row_requests() != {}, "no list was kept: the rows are asked alone"
    finally:
        slotfill.round_end()


@pytest.mark.parametrize("remote,head", [("", "main"), (SHA, "feature")])
def test_a_failed_read_or_a_feature_branch_does_the_full_work(world, remote, head):
    world.remote = remote
    (world.tree / ".git" / "HEAD").write_text(f"ref: refs/heads/{head}\n")
    (world.tree / ".git" / "refs" / "heads" / head).write_text(SHA + "\n")
    keeper.Ports(repo=str(world.tree)).checkout_rows()
    assert world.asked("fetch"), "an unreadable remote is not proof of anything"


def test_main_is_fetched_only_when_github_has_something_new(world):
    """2026-12-30: each round fetched main, 3.2 of its 17 processor seconds, and mostly nothing had arrived."""
    def fetches(remote, head="main"):
        world.remote = remote
        world.starts.clear()
        (world.tree / ".git" / "HEAD").write_text(f"ref: refs/heads/{head}\n")
        keeper.Ports(repo=str(world.tree)).fetch_main()
        return len(world.asked("fetch"))
    (world.tree / ".git" / "refs" / "heads" / "feature").write_text(MOVED + "\n")
    assert fetches(SHA) == 0 and fetches(SHA, "feature") == 0, "what the folder stands on is no reason to fetch"
    assert fetches(MOVED) == 1 and fetches("") == 1, "something new, or no answer: fetch as before"


@pytest.mark.parametrize("head,remote,fetched", [("main", SHA, 0), ("main", MOVED, 1), ("main", "", 1), ("feature", SHA, 1)])
def test_a_folder_that_waits_behind_main_is_not_fetched_for_again(world, head, remote, fetched):
    """2026-12-31: while main's tests ran, the folder one commit behind was fetched for in every round, for nothing."""
    world.remote = remote
    (world.tree / ".git" / "HEAD").write_text(f"ref: refs/heads/{head}\n")
    (world.tree / ".git" / "refs" / "heads" / head).write_text(MOVED + "\n")
    keeper.Ports(repo=str(world.tree)).checkout_rows(apply=False)
    assert len(world.asked("fetch")) == fetched, world.starts


def test_a_folder_level_with_main_costs_the_one_question(world):
    rows = keeper.Ports(repo=str(world.tree)).checkout_rows()
    assert [r["verdict"] for r in rows] == ["IN-SYNC"] and len(world.starts) == 1, world.starts


def test_a_branch_no_fetch_can_give_an_upstream_is_not_fetched(world):
    """gorilla-patchset fetches only `master` and stands on a repair branch: one fetch in every round, for nothing."""
    (world.tree / ".git" / "HEAD").write_text("ref: refs/heads/feature\n")
    world.untracked = "refs/heads/feature"
    rows = keeper.Ports(repo=str(world.tree)).checkout_rows()
    assert [r["verdict"] for r in rows] == ["NO-UPSTREAM"] and len(world.starts) == 1, world.starts
    assert world.asked("for-each-ref"), "the one program is a local question"


def test_what_tidy_starts_when_its_two_hours_are_over(world):
    """The list the plan row names. Between two looks tidy starts nothing: the whole quiet round above counts it."""
    now = time.time()
    _tick(world, now)
    keeper.save_state({**keeper.load_state(), "done": {**keeper.load_state()["done"], "tidy_status_at": now - 7201}})
    _tick(world, now + 240)
    started = [" ".join(s[:3]).replace(str(world.tree), "TREE") for part, s in zip(world.parts, world.starts) if part == "tidy"]
    assert started == TIDY_STARTS, world.table().get("tidy")


def test_the_question_to_the_network_ends_when_nothing_arrives(world):
    assert installed.level_with_remote(world.tree)
    for setting in ("http.lowSpeedLimit=1", "http.lowSpeedTime=120"):
        assert setting in world.asked("ls-remote")[0] and setting in installed.FETCH


def test_a_request_proven_clear_is_asked_about_again_only_when_main_moved(world):
    st, ctx = {"done": {}}, {"prs": world.requests, "ci": lambda sha: ("green", ""), "stamp": "t"}

    def compares():
        world.starts.clear()
        assert keeper.rule_combo_guard(keeper.Ports(repo=str(world.tree)), {}, st, ctx) == []
        return len([s for s in world.starts if "compare" in " ".join(s)])
    world.refuse = "compare"
    assert compares() == 8 and compares() == 8, "GitHub did not say: nothing is proven"
    world.refuse = ""
    assert compares() == 8 and compares() == 0
    world.main = MOVED
    assert compares() == 8


def test_the_record_of_a_round_names_what_each_part_started(world, tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_HOG_DIR", str(tmp_path / "hog"))
    registry.mark("before")
    fkproc.run(["git", "status"])
    registry.mark("look")
    registry.mark("idle")
    registry.note_loop("keeper tick")
    parts = registry.loops()[-1]["starts_parts"]
    assert parts["look"] == 1 and "idle" not in parts


def _request(n, **more):
    """An open pull request with green CI that waits for the merge train; it changes the file of row G1.1."""
    return {"number": n, "title": "t", "state": "OPEN", "url": f"https://github.com/o/r/pull/{n}", "headRefName": f"fix/b{n}",
            "headRefOid": str(n) * 40, "isDraft": False, "mergeStateStatus": "CLEAN", "mergeable": "MERGEABLE", "labels": [],
            "autoMergeRequest": {"enabledAt": "t"}, "statusCheckRollup": CHECKS,
            "files": [{"path": "docs/plan/rows/G1.1.md"}], **more}


class _World:
    """GitHub, git and every other program: what they answer, and who started them."""

    def __init__(self, tree):
        self.tree, self.remote, self.main, self.refuse, self.starts, self.parts = tree, SHA, SHA, "", [], []
        self.untracked = ""                              # a branch the repository's fetch rule leaves out
        self.requests = [_request(n) for n in range(1, 9)] + [_request(9, isDraft=True, autoMergeRequest=None)]

    def answer(self, argv):
        """-> (exit code, bytes)."""
        a = argv[3:] if argv[1:2] == ["-C"] else argv[1:]
        if argv[0] == "schtasks" and "/TN" not in a:     # the one listing of Task Scheduler: all five timers are installed
            from fieldkit.capture.switch import CAPTURE_JOB
            from fieldkit.lifecycle.scorecard import JOB as card
            from fieldkit.thermal import keeper as thermal
            from fieldkit.zero import schedule
            return 0, "".join(f'"\\{t}","N/A","Ready"\n' for t in (schedule.TASK, card["task"], CAPTURE_JOB["task"], thermal.TASK)).encode()
        if argv[0] == "gh":
            if self.refuse and self.refuse in " ".join(a):
                return 1, b""
            if "--jq" in a and a[1:2] == ["view"]:       # tidy: the repository name, the newest release
                return 0, b"o/r" if a[0] == "repo" else b"v1"
            if ".sha" in a or ".merge_base_commit.sha" in a:      # every request already holds the newest main
                return 0, self.main.encode()
            return 0, json.dumps(self.github(a)).encode()
        if a[:1] == ["for-each-ref"] and self.untracked in a and self.untracked:
            return 0, f"{self.untracked} \n".encode()
        if a[:2] == ["worktree", "list"] and "-z" in a:
            return 0, f"worktree {self.tree}\0HEAD {SHA}\0branch refs/heads/main\0\0".encode()
        if "ls-remote" in a:
            return (0, f"{self.remote}\trefs/heads/main\n".encode()) if self.remote else (128, b"")
        if a[:2] == ["remote", "get-url"]:
            return 0, b"https://github.com/o/r.git\n"
        if a[:2] == ["ls-tree", "origin/main"]:
            return 0, f"100644 blob {SHA}\tdocs/plan/rows/G1.1.md\n".encode()
        if a[:2] == ["cat-file", "--batch"]:
            return 0, f"{SHA} blob {len(ROW)}\n{ROW}\n".encode()
        if "rev-list" in a:
            return 0, b"0\t0\n"
        if "rev-parse" in a:
            return 0, SHA.encode()
        if "fieldkit.lifecycle.permscan" in argv:
            Path(argv[-1]).write_text('{"findings": []}')
        if "find_spec" in " ".join(argv):
            return 0, str(self.tree / "fieldkit" / "__init__.py").encode()
        return 0, b""

    def github(self, a):
        if a[:2] == ["pr", "list"]:
            return self.requests
        if a[:2] == ["run", "list"]:
            return [{"databaseId": 1, "status": "completed", "conclusion": "success", "headSha": SHA, "event": "push",
                     "createdAt": "2026-01-01T00:00:00Z", "url": "u", "attempt": 1}] if "main" in a else []
        if a[:1] == ["api"]:
            return {"check_runs": [], "workflow_runs": [], "total_count": 0, "sha": SHA,
                    "commit": {"committer": {"date": "2026-01-01T00:00:00Z"}}}
        return {}

    def asked(self, *words):
        return [s for s in self.starts if all(w in s for w in words)]

    def table(self):
        out = {}
        for part, argv in zip(self.parts, self.starts):
            out.setdefault(part, []).append(" ".join(argv).replace(str(self.tree), "TREE")[:150])
        return out


def _popen(world):
    class Popen:
        """Stands in for a program: it writes down that it was started and answers at once."""
        pid, returncode, stdin, stdout, stderr = 99999999, 0, None, None, None

        def __init__(self, args, **kw):
            self.args = args
            argv = [str(x) for x in args] if isinstance(args, (list, tuple)) else [str(args)]
            self.text = kw.get("text") or kw.get("encoding") or kw.get("universal_newlines")
            self.returncode, self.out = world.answer(argv)
            if argv[0] != "cmd.exe":                     # the one hidden console a process without a screen shares
                world.starts.append(argv)

        def communicate(self, *a, **k):
            return (self.out.decode(), "") if self.text else (self.out, b"")

        def poll(self):
            return self.returncode

        def wait(self, *a, **k):
            return self.returncode

        kill = terminate = __exit__ = lambda self, *a: None

        def __enter__(self):
            return self
    return Popen


@pytest.fixture
def world(tmp_path, monkeypatch):
    tree = tmp_path / "Fieldkit-installed"
    gd = tree / ".git"
    for ref in ("refs/heads/main", "refs/remotes/origin/main"):
        (gd / ref).parent.mkdir(parents=True, exist_ok=True)
        (gd / ref).write_text(SHA + "\n")
    (gd / "HEAD").write_text("ref: refs/heads/main\n")
    (gd / "config").write_text('[remote "origin"]\n\turl = https://github.com/o/r.git\n')
    (tree / "fieldkit").mkdir()
    plan = tmp_path / "PLAN.md"                          # the plan table lies outside the repository, as on the laptop
    plan.write_text("| Row | State |\n")
    monkeypatch.setenv("FIELDKIT_ZERO_DIR", str(tmp_path / "zero"))
    anchor.save({**anchor.load(), "plan": [str(plan)]})
    w = _World(tree)
    monkeypatch.setattr(settings, "state_root", lambda root=None: tree)
    monkeypatch.setattr(sync, "repos", lambda *a, **k: [tree])
    monkeypatch.setattr(keeper.Ports, "wake_zero", lambda self, text: None)      # a Zero is on the net and hears it
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "keeper"))
    monkeypatch.setenv("FIELDKIT_KEEPER_NO_SCHEDULE", "1")
    real = registry.mark

    def mark(part, value=None):
        w.parts += [part] * (len(w.starts) - len(w.parts))
        return real(part, value)
    monkeypatch.setattr(registry, "mark", mark)
    monkeypatch.setattr(subprocess, "Popen", _popen(w))
    return w


def _warm(world, now):
    """The rounds that do the work that is due and read its results: one chore a round (keeper.own_turn)."""
    for minute in range(7):
        _tick(world, now + 60 * minute)


def _tick(world, now, **kw):
    if not keeper.load_state()["done"]:                  # no day-old timer is due: the price table is another test's work
        keeper.save_state({**keeper.load_state(), "place_day_at": now, "lost_day_at": now, "done": {"price_check_at": now, "tidy_status_at": now}})   # the day-old place count is another test's work
    world.starts.clear()
    world.parts.clear()
    r = keeper.tick(keeper.Ports(repo=str(world.tree)), now=now, **kw)
    registry.mark("end")
    return r
