"""G19.235 (2026-12-27): main was shown red at 995bd3e6 (run 52087875470) and no test had failed. One job was cancelled
at "Set up job", the two jobs that only add up the results failed on "abandoned", and a run at the next head of main was
already queued. A cancelled job plus a newer run on a newer head is "replaced": the newer run decides. A failed test
stays red, and a cancel with no newer run is not replaced. The data below is what GitHub recorded, trimmed."""
import datetime
import json

import pytest

from fieldkit.github import ghspeed, kpi, replaced
from fieldkit.method import ciwatch, mainred

OLD = "995bd3e6bf74aa0049da9f286d5273e64cf72958"
NEW = "de9879497a6eadda41ca0f0752aa8dbed658a58b"
OLD_RUN, NEW_RUN = 52087875470, 52089086983
E2E = "e2e / e2e-cookbook-load-linux"
SUMS = ["test (ubuntu-latest)", "test (windows-latest)"]


def step(name, conclusion):
    return {"name": name, "conclusion": conclusion, "status": "completed"}


def job(name, conclusion, started, completed, steps=()):
    return {"name": name, "status": "completed", "conclusion": conclusion, "startedAt": started,
            "completedAt": completed, "steps": [step(*s) for s in steps]}


def recorded_jobs():
    sums = [("Set up job", "success"), ("every shard of this OS passed", "failure"), ("Complete job", "success")]
    return [job("coverage", "success", "2026-12-27T09:25:53Z", "2026-12-27T09:27:07Z", [("Set up job", "success")]),
            job("shard (ubuntu-latest, ${{ matrix.shard }})", "skipped", "2026-12-27T09:26:27Z", "2026-12-27T09:26:27Z"),
            job(E2E, "cancelled", "2026-12-27T09:27:22Z", "2026-12-27T09:38:03Z", [("Set up job", "failure")]),
            job(SUMS[1], "failure", "2026-12-27T09:38:11Z", "2026-12-27T09:38:13Z", sums),
            job(SUMS[0], "failure", "2026-12-27T09:38:10Z", "2026-12-27T09:38:13Z", sums)]


def row(run_id, sha, status, conclusion, created):
    return {"databaseId": run_id, "headSha": sha, "status": status, "conclusion": conclusion, "event": "push",
            "workflowName": "tests", "createdAt": created, "attempt": 1, "url": f"u/actions/runs/{run_id}"}


RED_ROW = row(OLD_RUN, OLD, "completed", "failure", "2026-12-27T09:25:47Z")
NEWER_QUEUED = row(NEW_RUN, NEW, "queued", "", "2026-12-27T09:36:31Z")
NEWER_GREEN = row(NEW_RUN, NEW, "completed", "success", "2026-12-27T09:36:31Z")
GREEN_BEFORE = row(1, "a" * 40, "completed", "success", "2026-12-27T08:00:00Z")


class GH:
    """What fieldkit.method.train.GH answers, from the recorded data. No network."""
    slug = "o/r"

    def __init__(self, runs, jobs=None):
        self.runs, self.jobs = runs, recorded_jobs() if jobs is None else jobs

    def _json(self, *a):
        if a[:2] == ("run", "list"):
            return [dict(r) for r in self.runs]
        if a[:2] == ("run", "view"):
            return {"jobs": self.jobs if a[2] == str(OLD_RUN) else []}
        if a[0] == "api" and f"actions/runs/{OLD_RUN}/jobs" in a[1]:
            return {"jobs": self.jobs}
        if a[0] == "api":
            return {"commits": [], "files": []}
        return None


@pytest.fixture(autouse=True)
def _own_state(tmp_path, monkeypatch):
    """No file of the real computer is read or written: kept jobs, recorded failures, the commit file cache."""
    monkeypatch.setenv("FIELDKIT_GHNOW_DIR", str(tmp_path / "ghnow"))
    monkeypatch.setattr(mainred, "_failed_path", lambda: tmp_path / "failed.json")
    monkeypatch.setattr(mainred, "_files_cache_path", lambda: tmp_path / "files.json")


def test_the_recorded_jobs_answer_replaced():
    assert replaced.replaced(RED_ROW, [NEWER_QUEUED, RED_ROW], recorded_jobs()) is True
    marked = replaced.mark([NEWER_QUEUED, RED_ROW], lambda run: recorded_jobs())
    assert [r["conclusion"] for r in marked] == ["", "replaced"]
    assert RED_ROW["conclusion"] == "failure"                               # the input is not changed


def test_no_newer_run_or_the_same_head_is_not_replaced():
    assert replaced.replaced(RED_ROW, [RED_ROW, GREEN_BEFORE], recorded_jobs()) is False
    assert replaced.replaced(RED_ROW, [dict(NEWER_QUEUED, headSha=OLD), RED_ROW], recorded_jobs()) is False


@pytest.mark.parametrize("jobs", [
    None, [],                                                               # not read: nothing is proven
    recorded_jobs()[-2:],                                                   # the sum jobs fail and nothing was cancelled
    recorded_jobs() + [job("shard 2", "failure", "", "", [("tests", "failure")])],
    recorded_jobs() + [job("shard 2", "failure", "", "")],                  # a failure with no step named
    recorded_jobs() + [job("shard 2", "cancelled", "", "", [("Set up job", "success"), ("tests", "failure")])],
    recorded_jobs() + [job("shard 2", "timed_out", "", "")],
])
def test_only_a_cancel_with_no_failed_test_counts(jobs):
    assert replaced.replaced(RED_ROW, [NEWER_QUEUED, RED_ROW], jobs) is False


def test_the_recorded_run_with_a_newer_run_is_not_red():
    assert mainred.read(GH([NEWER_QUEUED, RED_ROW, GREEN_BEFORE]))["state"] != "red"


def test_the_recorded_run_with_no_newer_run_stays_red():
    assert mainred.read(GH([RED_ROW, GREEN_BEFORE]))["state"] == "red"


def test_a_newer_run_of_the_same_head_does_not_replace_it():
    again = dict(NEWER_QUEUED, headSha=OLD)
    assert mainred.read(GH([again, RED_ROW, GREEN_BEFORE]))["state"] == "red"


def test_a_failed_test_stays_red_beside_a_cancel_and_a_newer_run():
    bad = recorded_jobs() + [job("shard (ubuntu-latest, 2)", "failure", "2026-12-27T09:27:00Z",
                                 "2026-12-27T09:37:00Z", [("Set up job", "success"), ("tests", "failure")])]
    assert mainred.read(GH([NEWER_QUEUED, RED_ROW, GREEN_BEFORE], bad))["state"] == "red"


# ---- the red minutes of the board ----------------------------------------------------------------------------------
def at(text):
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def speed_row(run_id, sha, status, conclusion, created, updated):
    """A run as fieldkit.github.ghhist.list_runs gives it."""
    return {"repo": "o/r", "id": run_id, "workflow": "tests", "branch": "main", "sha": sha, "event": "push",
            "status": status, "conclusion": conclusion, "attempt": 1, "created": at(created), "started": at(created),
            "updated": at(updated)}


SPEED_RED = speed_row(OLD_RUN, OLD, "completed", "failure", "2026-12-27T09:25:47Z", "2026-12-27T09:38:14Z")
SPEED_NEWER = speed_row(NEW_RUN, NEW, "queued", None, "2026-12-27T09:36:31Z", "2026-12-27T09:36:31Z")
NOW = at("2026-12-27T10:38:14Z")


class Reader:
    """What a ghcore reader answers for the jobs of a run: the recorded jobs for the red one."""

    def json(self, *args):
        if f"actions/runs/{OLD_RUN}/jobs" in " ".join(args):
            return {"jobs": recorded_jobs()}, ""
        return {"jobs": []}, ""


def listed(monkeypatch, rows):
    monkeypatch.setattr(ghspeed, "read_runs", lambda gh, repo, days: ([dict(r) for r in rows], 0))
    monkeypatch.setattr(ghspeed, "read_merged", lambda gh, repo, since, now: ([], 0))
    monkeypatch.setattr(ghspeed, "default_branch", lambda gh, repo: "main")


def test_red_minutes_leave_a_replaced_run_out(monkeypatch):
    listed(monkeypatch, [SPEED_NEWER, SPEED_RED])
    assert kpi.read_main_red(Reader(), ["o/r"], NOW) == 0


def test_red_minutes_count_a_red_run_with_no_newer_run(monkeypatch):
    listed(monkeypatch, [SPEED_RED])
    assert kpi.read_main_red(Reader(), ["o/r"], NOW) == 60


def test_the_speed_report_reads_runs_already_marked(monkeypatch):
    listed(monkeypatch, [SPEED_NEWER, SPEED_RED])
    repo = {"nameWithOwner": "o/r", "pushedAt": "2026-12-27T09:40:00Z"}
    data, _runs, _merged = ghspeed.read_repos(Reader(), [repo], ghspeed.windows(NOW - ghspeed.DAY, NOW),
                                              NOW - ghspeed.DAY, NOW, True)
    assert ghspeed.red_main(data["o/r"][0], "main") == []


# ---- the push gate, called as `fieldkit ship preflight` calls it ---------------------------------------------------
def push_gate(monkeypatch, tmp_path, capsys, rows):
    """main_red_gate(root) with nothing handed in; only what reaches GitHub, git or Zero is replaced."""
    listing = [{k: r[k] for k in ("headSha", "status", "conclusion", "workflowName", "event", "databaseId")}
               for r in rows]

    def gh(*args):
        if args[0] == "api":
            return [j["name"] for j in recorded_jobs() if j["conclusion"] in ("failure", "cancelled")]
        return json.loads(json.dumps(listing))

    monkeypatch.setattr(ciwatch, "_branch", lambda root: "feat/x")
    monkeypatch.setattr(ciwatch, "_slug", lambda root: "o/r")
    monkeypatch.setattr(ciwatch, "_file", lambda slug: tmp_path / "board.json")
    monkeypatch.setattr(ciwatch, "_gh_json", lambda run: gh)
    monkeypatch.setattr(ciwatch, "main_runs_cached", lambda slug, *a, **k: None)
    monkeypatch.setattr(ciwatch, "_tell_zero", lambda *a: True)
    monkeypatch.setattr(ciwatch, "main_only_jobs", lambda: set())
    assert ciwatch.main_red_gate(str(tmp_path)) is None
    return capsys.readouterr().err


def test_the_push_gate_says_nothing_while_the_newer_run_decides(monkeypatch, tmp_path, capsys):
    assert push_gate(monkeypatch, tmp_path, capsys, [NEWER_QUEUED, RED_ROW]) == ""


def test_the_push_gate_still_warns_when_no_newer_run_exists(monkeypatch, tmp_path, capsys):
    assert "main is RED" in push_gate(monkeypatch, tmp_path, capsys, [RED_ROW])
