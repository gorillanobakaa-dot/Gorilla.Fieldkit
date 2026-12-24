"""Job A (G11.41): a flaky test never reds a batch twice, and a stalled merge queue rings once.
Each rule can fail: tests/flaky_auto_mutations.yaml."""
import importlib.util
import subprocess
from pathlib import Path

import pytest

from fieldkit.lifecycle import keeper
from fieldkit.method import dispatch, flaky, throughput

ROOT = Path(__file__).resolve().parents[1]
SLUG = "o/repo"
NODE = "tests/test_x.py::test_y"
URL = "https://github.com/o/repo/actions/runs/77/job/1"


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_DISPATCH_DIR", str(tmp_path / "dispatch"))
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "keeper"))
    return tmp_path


class GH:
    slug = SLUG

    def __init__(self, refuse=False):
        self.reruns, self.refuse = [], refuse

    def log(self, job):
        return [f"FAILED {NODE} - boom"]

    def rerun_failed(self, run):
        self.reruns.append(run)
        return (1, "", "no") if self.refuse else (0, "", "")


def check(i, conclusion, status="completed"):
    return {"id": i, "name": "shard (ubuntu-latest, 1)", "status": status, "conclusion": conclusion, "details_url": URL}


def judge(gh, b, runs, v, now):
    return flaky.judge(".", gh, b, runs, v, now, {"notes": []})


def test_a_first_red_reruns_once_then_green_lists_the_test():
    gh, b = GH(), {"pr": 9, "members": [1, 2]}
    assert judge(gh, b, [check(1, "failure")], "red", 1000) == "pending" and gh.reruns == ["77"]
    assert judge(gh, b, [check(1, "failure")], "red", 1060) == "pending"      # GitHub still shows the old run
    assert not flaky.pending(SLUG)
    assert judge(gh, b, [check(2, "success")], "green", 1300) == "green"
    assert judge(gh, b, [check(2, "success")], "green", 1600) == "green"
    got = flaky.pending(SLUG)[NODE]
    assert got["count"] == 1 and got["run"] == "https://github.com/o/repo/actions/runs/77"
    assert gh.reruns == ["77"]


def test_red_again_is_red_and_lists_nothing():
    gh, b = GH(), {"pr": 9, "members": [1]}
    judge(gh, b, [check(1, "failure")], "red", 1000)
    assert judge(gh, b, [check(2, "failure")], "red", 1100) == "red"
    assert gh.reruns == ["77"] and not flaky.pending(SLUG)


def test_the_rerun_waits_for_every_job_and_a_refused_rerun_stays_red():
    gh, b = GH(), {"pr": 9, "members": [1]}
    running = [check(1, "failure"), check(2, None, "in_progress")]
    assert judge(gh, b, running, "red", 1000) == "pending" and not gh.reruns
    assert judge(gh, b, running, "red", 1000 + 10 ** 7) == "pending" and not gh.reruns      # no clock turns it red
    assert judge(GH(refuse=True), {"pr": 8, "members": []}, [check(1, "failure")], "red", 1) == "red"


def test_the_dispatcher_reruns_before_it_blames(monkeypatch):
    class Full(GH):
        budget = None

        def open_prs(self):
            return []

        def required(self):
            return ("test",)

        def check_runs(self, sha):
            return [check(1, "failure")]

        def close(self, *a):
            raise AssertionError("the batch was closed before its re-run")

    st = {"stack": [{"pr": 9, "head": "h", "branch": "night/dispatch-x", "members": [1], "ci": "pending"}],
          "held": {}, "files": {}}
    dispatch._write(dispatch.home(SLUG) / "state.json", st)
    gh = Full()
    dispatch.tick(gh=gh, now=1000)
    assert gh.reruns == ["77"] and dispatch._read(dispatch.home(SLUG) / "state.json", {})["stack"][0]["ci"] == "pending"


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=nobody", *args],
                          check=True, capture_output=True, text=True).stdout


def test_the_record_travels_with_the_next_batch_and_a_dropped_test_stays_dropped(home):
    work = home / "work"
    (work / "fieldkit" / "desk").mkdir(parents=True)
    git(work.parent, "init", "-q", str(work))
    (work / flaky.LIST).write_text("tests: {}\n", encoding="utf-8")
    git(work, "add", "-A")
    git(work, "commit", "-qm", "base")
    flaky.record(SLUG, [NODE], "run", now=0)
    who = ("-c", "user.name=t", "-c", "user.email=nobody")
    assert flaky.carry(work, SLUG, who) == [NODE]
    assert flaky.load_list(work / flaky.LIST)[NODE]["count"] == 1 and not git(work, "status", "--porcelain")
    git(work, "update-ref", "refs/remotes/origin/main", "HEAD")      # the batch merged
    (work / flaky.LIST).write_text("tests: {}\n", encoding="utf-8")   # then somebody fixed the test and dropped it
    assert flaky.carry(work, SLUG, who) == [] and flaky.pending(SLUG) == {}
    again = flaky.record(SLUG, [NODE], "run2", now=86400, main={NODE: {"count": 4, "first": "1970-01-01"}})
    assert again[NODE]["count"] == 5


def ci_tests():
    spec = importlib.util.spec_from_file_location("ci_tests_flaky", ROOT / ".github" / "ci_tests.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_only_batch_ci_skips_a_listed_test_and_says_quarantined(home, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    path = home / "flaky.yaml"
    path.write_text(flaky.dump_list({NODE: {"count": 2, "last": "d", "run": "r"}}), encoding="utf-8")
    ci = ci_tests()
    assert ci.flaky_skips(["tests/test_x.py"], "night/dispatch-1", path) == ["--deselect", NODE]
    assert "quarantined " + NODE in capsys.readouterr().out
    assert ci.flaky_skips(["tests/test_x.py"], "feat/mine", path) == []
    assert ci.flaky_skips(["tests/test_other.py"], "night/dispatch-1", path) == []
    path.write_text("tests: [oops]\n", encoding="utf-8")
    with pytest.raises(ValueError):
        flaky.load_list(path)


def test_quarantine_shows_age_expiry_row_and_expired_is_red(home, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    path = home / "flaky.yaml"
    ci = ci_tests()
    path.write_text(flaky.dump_list({NODE: {"count": 2, "first": "2026-12-10", "last": "2026-12-12", "run": "r"}}), encoding="utf-8")
    st = flaky.status(flaky.load_list(path)[NODE], "2026-12-15")
    assert st == {"age": 5, "expires": "2026-12-24", "expired": False, "row": flaky.REPAIR_ROW}
    import datetime
    fresh = datetime.date.today().isoformat()
    path.write_text(flaky.dump_list({NODE: {"count": 2, "first": fresh, "last": fresh, "run": "r"}}), encoding="utf-8")
    ci.flaky_skips(["tests/test_x.py"], "night/dispatch-1", path)
    out = capsys.readouterr().out
    assert "age 0 d" in out and "expires " in out and "repair row " + flaky.REPAIR_ROW in out
    path.write_text(flaky.dump_list({NODE: {"count": 2, "first": "2020-01-01", "last": "2020-01-02", "run": "r"}}), encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        ci.flaky_skips(["tests/test_x.py"], "night/dispatch-1", path)
    assert e.value.code == 3 and "EXPIRED" in capsys.readouterr().out
    assert ci.flaky_skips(["tests/test_x.py"], "feat/mine", path) == []     # a pull request's own CI is untouched


class Ports:
    def __init__(self):
        self.started, self.filed = [], []

    def throughput(self, now, after_min):
        return throughput.stall(SLUG, now, after_min)

    def stall_brief(self, found, plan, title):
        return throughput.brief(SLUG, found, plan, title)

    def stall_inbox(self, title, why):
        self.filed.append(title)

    def start(self, brief, **kw):
        self.started.append(Path(brief).read_text(encoding="utf-8"))
        return {"id": f"T-{len(self.started)}", "status": "started"}


def run_rule(p, st, now):
    return keeper.rule_throughput(p, {"after_min": 45, "plan": "G11"}, st, {"now": now, "own": {}, "retry": []})


def test_a_stall_rings_once_and_again_only_after_main_moved():
    t0 = 1_800_000_000
    p, st = Ports(), {}
    assert run_rule(p, st, t0) == []                                    # empty queue: never an alarm
    dispatch.enqueue(SLUG, [7], now=t0)
    assert run_rule(p, st, t0 + 44 * 60) == []
    acts = run_rule(p, st, t0 + 46 * 60)
    assert [a["rule"] for a in acts] == ["throughput", "throughput"] and "no merge for 46 min" in acts[0]["what"]
    assert run_rule(p, st, t0 + 90 * 60) == [] and len(p.filed) == 1 and len(p.started) == 1
    assert "- #7" in p.started[0] and "PLAN ITEM: G11" in p.started[0] and "Last 3 batch results" in p.started[0]
    assert keeper.OWN_TITLE in p.started[0]
    throughput.note_merge(SLUG, "2027-01-15T10:00:00Z")
    moved = throughput.last_merge(SLUG)
    assert run_rule(p, st, moved + 10 * 60) == []
    assert run_rule(p, st, moved + 50 * 60) and len(p.filed) == 2


def test_status_says_when_main_last_moved():
    assert dispatch.status(SLUG) == {}                                  # the e2e's contract for an empty board
    assert "last merge not seen yet" in "\n".join(dispatch.lines(dispatch.status(SLUG)))
    dispatch.journal(SLUG, "merged", pr=1, members=[1])
    assert "last merge 0 min ago" in "\n".join(dispatch.lines(dispatch.status(SLUG)))


def test_fresh_install_has_an_empty_list_and_a_rule_that_is_on(capsys):
    assert flaky.load_list() == {} or all("::" in n for n in flaky.load_list())
    assert flaky.main(["list"]) == 0 and "FLAKY LIST:" in capsys.readouterr().out
    cfg = keeper.load()["rules"]["throughput"]
    assert cfg["enabled"] and cfg["after_min"] == 45 and "throughput" in keeper.RULES and "throughput" in keeper.UNASKED
    assert throughput.stall(SLUG, 10**9) is None and throughput.merge_age_min(SLUG) is None
