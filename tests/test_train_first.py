"""G18.83: in a train repository `ship ci-wait N --merge` leaves a labelled green PR to the merge train."""
import pytest

from fieldkit.method import batch, ci_wake, train   # batch first: it builds BatchGH on train.GH when it loads

SLUG = "o/r"
POL = {"train": {"label": "train", "repos": [SLUG], "direct_after_min": 45}}
NOW = 1_800_000_000.0                      # 2027-01-15T08:00:00Z


@pytest.fixture(autouse=True)
def train_is_on(monkeypatch):
    """tests/conftest.py switches the train off for every test; these are the tests of the train being on."""
    monkeypatch.delenv("FIELDKIT_TRAIN", raising=False)


def _ago(minutes):
    import datetime
    return datetime.datetime.fromtimestamp(NOW - minutes * 60, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Gh:
    slug = SLUG

    def __init__(self, labels=("train",), branch="fix/a-change", ends=(10, 12)):
        self.p = {"number": 7, "headRefName": branch, "headRefOid": "a" * 40, "state": "OPEN",
                  "labels": [{"name": x} for x in labels]}
        self.runs = [{"name": f"c{i}", "completed_at": _ago(m) if m is not None else None} for i, m in enumerate(ends)]

    def pr(self, n):
        return self.p

    def check_runs(self, sha):
        assert sha == "a" * 40
        return self.runs

    changed, said = ("fieldkit/cli.py",), ""

    def files(self, n):
        return list(self.changed)

    def messages(self, n):
        return self.said


def test_a_labelled_green_pr_is_left_to_the_train():
    t = train.train_takes(Gh(), 7, now=NOW, pol=POL)
    assert t and t["waited_min"] == 10 and t["limit_min"] == 45 and "merge train merges #7" in t["next"]


def test_a_check_still_running_has_not_waited_yet():
    assert train.train_takes(Gh(ends=(90, None)), 7, now=NOW, pol=POL)["waited_min"] == 0
    assert train.train_takes(Gh(ends=()), 7, now=NOW, pol=POL)["waited_min"] == 0


@pytest.mark.parametrize("name,gh,pol", [
    ("waited the limit: the waiter gives up", Gh(ends=(45, 50)), POL),
    ("no label", Gh(labels=("other",)), POL),
    ("main's repair never waits", Gh(branch="fix/main-red-test"), POL),
    ("another repository", Gh(), {"train": {"label": "train", "repos": ["x/y"], "direct_after_min": 45}}),
    ("no key: as before", Gh(), {"train": {"label": "train", "repos": [SLUG]}}),
    ("a switch is not a number", Gh(), {"train": {"label": "train", "repos": [SLUG], "direct_after_min": True}}),
])
def test_merged_here_as_before(name, gh, pol):
    assert train.train_takes(gh, 7, now=NOW, pol=pol) is None, name


def test_the_shipped_policy_has_the_limit_and_the_off_switch_works(monkeypatch):
    assert isinstance(batch.train_cfg().get("direct_after_min"), int)
    monkeypatch.setenv("FIELDKIT_TRAIN", "off")
    assert train.train_takes(Gh(), 7, now=NOW, pol=POL) is None


class _Prs:
    """The open pull requests as the batch reader lists them: (number, branch, title, mergeable, files)."""
    slug = "gorillanobakaa-dot/Gorilla.Fieldkit"

    def __init__(self, rows):
        self.rows = {r[0]: r for r in rows}

    def batch_prs(self):
        return [{"number": n, "headRefName": b, "title": t, "mergeable": m} for n, b, t, m, _ in self.rows.values()]

    def files(self, n):
        return self.rows[n][4]


MINE = (7, "fix/a-change", "a change", "MERGEABLE", ["a.py", "dont.yaml"])
BATCH = (9, "night/batch-1", "batch 1: 4 PRs", "MERGEABLE", ["dont.yaml", "z.py"])


def test_a_direct_merge_never_goes_under_a_batch_with_the_same_file(monkeypatch):
    """2026-12-24, batch 3212: green, then refused by GitHub for a file a direct merge had changed meanwhile.
    G19.178: the direct merge now waits for the batch, shared file or not. A batch that outlasts the wait: the waiter
    gives up, merges nothing, cancels nothing and names the batch. The wait runs on a made-up clock: with the real
    one this test slept in CI until the stall watch stopped it (2026-12-26, 291 s without progress)."""
    seen = _cli(monkeypatch, None, ["--merge", "--direct"], under=_Prs([MINE, BATCH]))
    assert seen["merge"] is False and seen["r"]["train"]["batch"] == 9 and seen["naps"] >= 1
    assert "batch #9 is in its tests" in seen["r"]["next"] and "stays open" in seen["r"]["next"]


@pytest.mark.parametrize("name,rows", [
    ("no file in common", [MINE, (*BATCH[:4], ["z.py"])]),
    ("the batch is lost already", [MINE, (*BATCH[:3], "CONFLICTING", BATCH[4])]),
    ("an ordinary pull request is no batch", [MINE, (9, "fix/other", "other", "MERGEABLE", ["dont.yaml"])]),
    ("the batch itself", [(7, *BATCH[1:])]),
    ("main's repair never waits", [(7, "fix/main-red", "repair", "MERGEABLE", MINE[4]), BATCH]),
])
def test_a_direct_merge_that_breaks_no_batch_goes(name, rows):
    assert train.batch_under(_Prs(rows), 7) is None, name


def test_a_direct_merge_waits_for_a_batch_with_other_files_then_merges(monkeypatch):
    """G19.178: batch 3409 went CONFLICTING when a direct merge moved main under it, files apart."""
    other = (*BATCH[:4], ["z.py"])
    assert train.batch_under(_Prs([MINE, other]), 7, any_file=True)["batch"] == 9
    gh, ticks, seen = _Prs([MINE, other]), [], []

    class A:
        pr, repo, max_wait = 7, "x/y", 5

    def waited(g, n, w, merge=False):
        seen.append(merge)
        return {"ok": True, "state": "green"}

    def nap(s):
        ticks.append(s)
        gh.rows.pop(9, None)                       # the batch ends

    monkeypatch.setattr(train, "ci_wait", waited)
    monkeypatch.setattr(batch, "BatchGH", lambda repo: gh)
    train._direct_merge(object(), A, sleep=nap, clock=iter(range(0, 1000)).__next__)
    assert len(ticks) == 1 and seen == [False, True]


def test_a_repository_without_the_train_is_never_listed(monkeypatch):
    gh = _Prs([MINE, BATCH])
    gh.slug = "x/y"
    assert train.batch_under(gh, 7) is None


def _cli(monkeypatch, takes, argv, state="green", under=None):
    seen = {}
    monkeypatch.setattr(train, "GH", lambda repo: Gh())
    monkeypatch.setattr(train, "newest_pr_number", lambda gh: 0)
    monkeypatch.setattr(train, "train_takes", lambda gh, n: seen.setdefault("asked", True) and takes)
    monkeypatch.setattr(train, "_reuse_line", lambda gh, r: "")
    monkeypatch.setattr(ci_wake, "begin", lambda *a, **k: None)      # train imports ci_wake inside ci-wait: the
    monkeypatch.setattr(ci_wake, "end", lambda *a, **k: None)        # module is patched, never a name on train

    def waited(gh, n, max_wait_s, merge=False):
        seen["merge"] = merge
        return {"pr": n, "branch": "fix/a-change", "head": "a" * 40, "ok": True, "state": "merged" if merge else state,
                "next": "old next"}

    real, ticks = train._direct_merge, iter(range(0, 10 ** 9, 60))

    def direct(gh, a):                              # the wait for a batch: a made-up clock, never a real sleep
        return real(gh, a, sleep=lambda s: seen.update(naps=seen.get("naps", 0) + 1), clock=ticks.__next__)

    monkeypatch.setattr(train, "_direct_merge", direct)
    monkeypatch.setattr(train, "ci_wait", waited)
    monkeypatch.setattr(batch, "BatchGH", lambda repo: under or _Prs([]))
    monkeypatch.setattr(train, "emit", lambda r, as_json, lines: seen.update(r=r))
    assert train.main(["ci-wait", "7", *argv]) == 0
    return seen


def test_ci_wait_merge_does_not_merge_what_the_train_takes(monkeypatch):
    takes = {"waited_min": 3, "limit_min": 45, "next": "the merge train merges #7"}
    seen = _cli(monkeypatch, takes, ["--merge"])
    assert seen["merge"] is False and seen["r"]["train"] == takes and seen["r"]["next"] == "the merge train merges #7"


def test_ci_wait_merge_merges_here_when_the_train_does_not_take_it(monkeypatch):
    seen = _cli(monkeypatch, None, ["--merge"])
    assert seen["merge"] is True and "train" not in seen["r"] and seen["r"]["next"] == "old next"


def test_direct_merges_here_and_never_asks_and_a_plain_wait_never_asks(monkeypatch):
    seen = _cli(monkeypatch, {"next": "x"}, ["--merge", "--direct"])
    assert seen["merge"] is True and "asked" not in seen
    seen = _cli(monkeypatch, {"next": "x"}, [])
    assert seen["merge"] is False and "asked" not in seen and seen["r"]["next"] == "old next"


def test_the_one_at_a_time_train_leaves_what_the_merge_train_takes(monkeypatch):
    """train.json 2026-12-23: 32 merges one at a time after 70 branch updates, batch members among them."""
    started = []
    monkeypatch.setattr(train, "train_takes", lambda gh, n: {"next": f"the merge train merges #{n}"} if n == 7 else None)
    monkeypatch.setattr(train, "save_state", lambda repo, st: None)
    monkeypatch.setattr(train, "_one", lambda repo, gh, row, *a, **k: (started.append(row["pr"]),
                                                                        {"pr": row["pr"], "merged": True})[1])
    rows = [{"pr": n, "branch": f"fix/b{n}", "ready": True, "after": [], "why": ""} for n in (7, 8)]
    r = train._train_run(".", object(), "main", rows, {}, 60, None, None, None, None, None, None)
    assert started == [8] and [x["pr"] for x in r["merged"]] == [8]
    assert r["left"] == [{"pr": 7, "why": "the merge train merges #7"}] and r["state"] == "left"


# -- the keeper's own merges (the command session's condition, 2026-12-23 12:45) -----------------------------------------
class _Ports:
    def __init__(self):
        self.merged = []

    def merge_start(self, n):
        self.merged.append(n)
        return {"ok": True, "pid": 1}


def _open_pr(labels):
    return {"number": 7, "headRefOid": "h1", "mergeStateStatus": "CLEAN", "autoMergeRequest": {"x": 1},
            "labels": [{"name": x} for x in labels]}


def _keeper_ctx(pr, now):
    return {"prs": [pr], "now": now, "stamp": "s", "ci": lambda sha: ("green", "")}


def test_the_keeper_merges_a_train_pr_alone_only_after_the_trains_limit(monkeypatch):
    from fieldkit.lifecycle import keeper
    from fieldkit.method import batch
    monkeypatch.delenv("FIELDKIT_TRAIN", raising=False)
    limit = batch.train_cfg()["direct_after_min"]
    assert keeper.train_wait_s(_open_pr(["train"])) == limit * 60 and keeper.train_wait_s(_open_pr(["other"])) == 0
    p, st, pr = _Ports(), {"done": {}}, _open_pr(["train"])
    assert keeper.rule_clean_merge(p, {"after_min": 10}, st, _keeper_ctx(pr, 0.0)) == []          # first seen
    assert keeper.rule_clean_merge(p, {"after_min": 10}, st, _keeper_ctx(pr, 11 * 60.0)) == [] and p.merged == []
    got = keeper.rule_clean_merge(p, {"after_min": 10}, st, _keeper_ctx(pr, limit * 60.0))
    assert p.merged == [7] and got[0]["ok"]                                         # the door at the limit has a caller
    q, st2, plain = _Ports(), {"done": {}}, _open_pr(["other"])
    keeper.rule_clean_merge(q, {"after_min": 10}, st2, _keeper_ctx(plain, 0.0))
    keeper.rule_clean_merge(q, {"after_min": 10}, st2, _keeper_ctx(plain, 11 * 60.0))
    assert q.merged == [7]                                                          # no label: 10 minutes, as before
    monkeypatch.setenv("FIELDKIT_TRAIN", "off")
    assert keeper.train_wait_s(_open_pr(["train"])) == 0


def test_nothing_goes_in_alone_under_a_batch_in_its_tests(monkeypatch):
    from fieldkit.lifecycle import keeper
    from fieldkit.method import batchwatch
    monkeypatch.delenv("FIELDKIT_TRAIN", raising=False)
    running = {"number": 9, "headRefName": "night/batch-20261224-0200", "headRefOid": "b1", "mergeable": "MERGEABLE",
               "title": "batch 20261224-0200", "labels": [], "body": "<!-- fieldkit-batch {} -->"}
    pr, st, p = _open_pr(["train"]), {"done": {}}, _Ports()

    def tick(now, red=()):
        ctx = dict(_keeper_ctx(pr, now), prs=[pr, running], ci=lambda sha: ("red" if sha in red else "green", ""))
        return keeper.rule_clean_merge(p, {"after_min": 10}, st, ctx)
    assert tick(0.0) == [] and tick(9 * 3600.0) == [] and p.merged == []
    assert tick(9 * 3600.0 + 1, red=("b1",))[0]["ok"] and p.merged == [7]          # a red batch holds nobody
    monkeypatch.setattr(batchwatch, "inflight", lambda prs, **k: "batch run pid 5")
    assert train.train_takes(Gh(ends=(90, 95)), 7, now=NOW, pol=POL)["waited_min"] == 90


def test_the_keepers_merge_command_is_the_direct_one(monkeypatch):
    from fieldkit.lifecycle import keeper
    seen = []
    monkeypatch.setattr(keeper.fkproc, "Popen", lambda argv, **kw: (seen.append(argv), type("X", (), {"pid": 5})())[1])
    ports = keeper.Ports.__new__(keeper.Ports)
    ports.repo = "."
    monkeypatch.setattr(keeper, "updated_folder", lambda repo: repo)
    assert ports.merge_start(7) == {"ok": True, "pid": 5}
    assert seen[0][-4:] == ["ci-wait", "7", "--merge", "--direct"]


def test_job_truth_leaves_a_train_pr_to_the_trains(monkeypatch):
    from fieldkit.lifecycle import keeper
    monkeypatch.delenv("FIELDKIT_TRAIN", raising=False)
    p, st = _Ports(), {"done": {}}
    p.truth_lookup = lambda t: [{"state": "OPEN", "number": 7, "url": "u/7", "head": "h1"}]
    led = {"o": {"id": "o", "status": "done", "reported": "2026-12-20 01:00:00", "at": "2026-12-20 00:30:00",
                 "branch": "fix/o", "brief": "b.md"}}
    c = dict(_keeper_ctx(_open_pr(["train"]), 1_797_750_000.0), led=led, retry=[], own=None)
    assert keeper.rule_job_truth(p, {"after_min": 60}, st, c) == [] and p.merged == [] and st["done"] == {}
    c["prs"] = [_open_pr(["other"])]
    keeper.rule_job_truth(p, {"after_min": 60}, st, c)
    assert p.merged == [7]                                                          # no label: merged as before


class Run:
    """gh as the real reader calls it: an answer holds only the fields the call asks for (G18.100: the fake above
    handed `completed_at` to a function whose real reader never asked GitHub for it, so the door never opened)."""

    def __init__(self, ended_min):
        self.api = [{"id": i, "name": f"c{i}", "status": "completed", "conclusion": "success",
                     "started_at": _ago(m + 9), "completed_at": _ago(m)} for i, m in enumerate(ended_min)]

    def __call__(self, argv, **kw):
        import json
        import re
        import types
        if argv[1] == "api":
            keep = re.search(r"\{([\w,]+)\}", argv[argv.index("--jq") + 1]).group(1).split(",")
            out = "\n".join(json.dumps({k: c.get(k) for k in keep}) for c in self.api)
        else:
            out = json.dumps({"number": 7, "headRefName": "fix/a-change", "headRefOid": "a" * 40, "state": "OPEN",
                              "labels": [{"name": "train"}]})
        return types.SimpleNamespace(returncode=0, stdout=out, stderr="")


def _real_gh(run, monkeypatch):
    monkeypatch.setattr(train, "_snapshot_read", lambda args: None)
    monkeypatch.setattr(train, "_snapshot_write", lambda args, out: None)
    gh = object.__new__(train.GH)
    gh.repo, gh.run, gh.slug = ".", run, SLUG
    return gh


def test_the_real_reader_brings_the_end_time_so_the_waiter_gives_up(monkeypatch):
    assert train.train_takes(_real_gh(Run((50, 47)), monkeypatch), 7, now=NOW, pol=POL) is None
    assert train.train_takes(_real_gh(Run((10, 12)), monkeypatch), 7, now=NOW, pol=POL)["waited_min"] == 10



def test_a_test_red_on_two_systems_is_named_and_one_system_is_not():
    """Both shapes of a failed log: `gh run view --log-failed` (job name, tab) and one job's own log under its head."""
    red = "FAILED tests/t.py::t - x"
    assert train.on_two_systems([f"shard (ubuntu-latest, 8)\tstep\t{red}", f"shard (windows-latest, 5)\tstep\t{red}"]) == ["tests/t.py::t"]
    assert train.on_two_systems([f"shard (ubuntu-latest, 8)\tstep\t{red}", f"shard (ubuntu-latest, 5)\tstep\t{red}"]) == []
    head = [train.JOB_HEAD + "shard (ubuntu-latest, 8)", red, train.JOB_HEAD + "shard (windows-latest, 5)", red]
    assert train.on_two_systems(head) == ["tests/t.py::t"]
    assert train.on_two_systems([head[0], red, train.JOB_HEAD + "lint", red]) == [] == train.on_two_systems(None)


def test_the_failed_log_says_which_tests_were_red_on_two_systems():
    logs = {"11": "FAILED tests/t.py::t - x", "12": "FAILED tests/t.py::t - x"}

    def gh(*a, **k):
        if a[0] == "run":
            return 1, "", "stream error"
        if a[1] == "--allow-escape-sequences":
            return 0, logs[a[2].split("/")[-2]], ""
        if a[1] == "--paginate":
            return 0, '[[11, "shard (ubuntu-latest, 1)"], [12, "shard (windows-latest, 1)"]]', ""
        return 0, '[{"id": 7, "workflow_id": 1, "run_number": 1, "conclusion": "failure"}]', ""
    g = object.__new__(train.GH)
    g.slug, g._gh = "o/r", gh
    assert train.TWO_SYSTEMS + "tests/t.py::t" in g.failed_log("abc")


def test_the_failed_log_keeps_what_the_failed_tests_said_once_each():
    """The tail of a failed log (30 lines) holds the names; the reason lines stand far above it."""
    log = ["job\tstep\t2026-12-23T16:20:11Z E   AssertionError: not a list of rows that loads: ['x_mutations.yaml']",
           "job2\tstep\t2026-12-23T16:21:40Z E   AssertionError: not a list of rows that loads: ['x_mutations.yaml']",
           "E       +  where 1 = len([])", "SOME   words", "E   " + "y" * 400]
    got = train.reasons(log)
    assert got[0] == "E   AssertionError: not a list of rows that loads: ['x_mutations.yaml']" and len(got) == 2
    assert len(got[1]) == 304 and train.reasons(log, most=1) == got[:1] and train.reasons(None) == []

    def gh(*a, **k):
        runs = '[{"id": 7, "workflow_id": 1, "run_number": 1, "conclusion": "failure"}]'
        return (0, runs, "") if a[0] == "api" else (0, "\n".join(log[:2] + ["pad"] * 40 + ["FAILED tests/t.py::t"]), "")
    g = object.__new__(train.GH)
    g.slug, g._gh = "o/r", gh
    kept = g.failed_log("abc")
    assert got[0] in kept and "FAILED tests/t.py::t" in kept and kept.count(got[0]) == 1


def test_a_head_with_one_check_still_running_has_waited_no_minutes():
    from fieldkit.method import train
    done = {"completed_at": "2026-12-24T01:00:00Z"}
    assert train.green_minutes([done, {"completed_at": ""}], now=1_800_000_000) == 0.0
    assert train.green_minutes([done], now=1_800_000_000) > 0


def test_a_reason_indented_under_its_assert_is_read_and_a_test_name_is_not():
    """2026-12-24, batch PR 3123: the only reason kept came from the NAME of a test that passed."""
    at = "shard (windows-latest, 3)\tthe tests\t2026-12-24T08:10:54.0070442Z "
    log = [at + "[gw0] [ 44%] PASSED tests/t.py::test_x[rules-E   AssertionError: other.yaml has 4 sentences]",
           at + "E       AssertionError: [('proofs.yml', 'prove')]",
           at + "E        +  where [('proofs.yml', 'prove')] = unknown([('budget.yml', 'budget')])"]
    assert train.reasons(log) == ["E   AssertionError: [('proofs.yml', 'prove')]"]



GUARD = "fieldkit/autopilot/hardlines.py"


def _guard_change(monkeypatch, said):
    """A green PR that changes a guard file; the owner approved inbox item 691, which names that file."""
    from fieldkit.method import ownerfiles
    monkeypatch.setattr(ownerfiles.inbox, "items", lambda root: [
        {"n": 691, "approved": True, "why": f"change {GUARD}"}, {"n": 5, "approved": True, "why": "another file"},
        {"n": 6, "approved": None, "why": f"change {GUARD}, still waiting"}])
    gh = Gh(ends=(1, 2))                                   # green for two minutes: far inside the train's window
    gh.changed, gh.said = (GUARD, "tests/test_x.py"), said
    return gh


def test_an_owner_approved_guard_change_merges_here_and_never_waits_for_the_train(monkeypatch):
    """2026-12-26: the owner approved inbox 691 at 08:37. The change was green at 09:32; the train left it out four
    times, and the waiter answered "the merge train merges it" each time."""
    gh = _guard_change(monkeypatch, "fix\n\nOwner-approved: inbox 691\n")
    assert train.owner_door(gh, 7) == "" and train.train_takes(gh, 7, now=NOW, pol=POL) is None


@pytest.mark.parametrize("said", ["fix, no yes cited", "fix\n\nOwner-approved: inbox 5\n",
                                  "fix\n\nOwner-approved: inbox 6\n"])
def test_a_guard_change_without_the_owners_yes_merges_nowhere_and_says_why(monkeypatch, said):
    gh = _guard_change(monkeypatch, said)
    gh.runs = Gh(ends=(90, 95)).runs                       # green past the limit: before, the waiter merged it here
    t = train.train_takes(gh, 7, now=NOW, pol=POL)
    assert t and f"#7 merges nowhere: only the owner changes {GUARD}" in t["next"]


def test_a_change_of_ordinary_files_asks_for_no_commit_messages():
    gh = Gh()
    gh.messages = lambda n: pytest.fail("asked GitHub for the messages of an ordinary change")
    assert train.owner_door(gh, 7) is None and train.train_takes(gh, 7, now=NOW, pol=POL)


def test_the_train_says_what_merges_a_guard_change_it_leaves_out(monkeypatch):
    monkeypatch.setattr(batch.mp, "_git", lambda *a: GUARD + "\n")
    why = batch._refused_here("w", "before", [], lambda *a: [], "main")["why"]
    assert GUARD in why and "ci-wait PR --merge" in why and "approved inbox item" in why


def test_g19_528_a_guard_change_with_the_owner_yes_rides_the_train(monkeypatch):
    said = {7: f"Let the refusal name the way back. File: {GUARD}"}
    text_of = lambda numbers: "\n".join(said[n] for n in numbers if n in said)      # noqa: E731
    assert batch.owner_yes([GUARD], "A change\n\nOwner-approved: inbox 7\n", text_of) is True
    assert batch.owner_yes([GUARD], "A change with no cited yes\n", text_of) is False
    assert batch.owner_yes([GUARD], "A change\n\nOwner-approved: inbox 8\n", text_of) is False, "an item that is not approved"
    assert batch.owner_yes([GUARD, "fieldkit/autopilot/other.py"], "x\n\nOwner-approved: inbox 7\n", text_of) is False, \
        "every guarded file must be named by the yes"
    assert batch.owner_yes([], "x\n\nOwner-approved: inbox 7\n", text_of) is False
    monkeypatch.setattr(batch.mp, "_git", lambda work, verb, *a: GUARD + "\n" if verb == "diff" else "x\n\nOwner-approved: inbox 7\n")
    monkeypatch.setattr(batch, "owner_yes", lambda owners, messages, text_of=None: "inbox 7" in messages)
    assert batch._refused_here("w", "before", [], lambda *a: [], "main") == {}, "the approved change rides"
