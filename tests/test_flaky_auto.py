"""Job A (G11.41): a flaky test never reds a batch twice, and a stalled merge queue rings once.
Each rule can fail: tests/flaky_auto_mutations.yaml."""
import importlib.util
import subprocess
import time
from pathlib import Path

import pytest

from fieldkit.lifecycle import keeper
from fieldkit.method import flaky, throughput

ROOT = Path(__file__).resolve().parents[1]
SLUG = "o/repo"
NODE = "tests/test_x.py::test_y"
URL = "https://github.com/o/repo/actions/runs/77/job/1"


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_DISPATCH_DIR", str(tmp_path / "dispatch"))
    monkeypatch.setenv("FIELDKIT_KEEPER_DIR", str(tmp_path / "keeper"))
    return tmp_path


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
        return throughput.stall(SLUG, now, after_min, ROWS, GREEN)

    def stall_brief(self, found, plan, title):
        return throughput.brief(SLUG, found, plan, title, ROWS)

    def stall_inbox(self, title, why):
        self.filed.append(title)

    def start(self, brief, **kw):
        self.started.append(Path(brief).read_text(encoding="utf-8"))
        return {"id": f"T-{len(self.started)}", "status": "started"}


ROWS, GREEN = [], []


def run_rule(p, st, now):
    return keeper.rule_throughput(p, {"after_min": 45, "plan": "G11"}, st, {"now": now, "own": {}, "retry": [],
                                  "prs": [{"number": 7}], "ci": lambda sha: ("none", "")})


def test_a_stall_rings_on_the_merge_trains_journal_once_and_again_only_after_main_moved():
    t0 = 1_800_000_000
    at = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0))        # the train's own journal clock
    p, st = Ports(), {}
    ROWS[:], GREEN[:] = [], []
    assert run_rule(p, st, t0 + 99 * 60) == []                         # nothing built, nothing green: never an alarm
    ROWS.append({"kind": "built", "at": at, "members": [7, 8]})
    assert run_rule(p, st, t0 + 44 * 60) == []
    acts = run_rule(p, st, t0 + 46 * 60)
    assert [a["rule"] for a in acts] == ["throughput", "throughput"] and "no merge for 46 min" in acts[0]["what"]
    assert run_rule(p, st, t0 + 90 * 60) == [] and len(p.filed) == 1 and len(p.started) == 1
    assert "- #7" in p.started[0] and "PLAN ITEM: G11" in p.started[0] and "Last 3 train results" in p.started[0]
    assert keeper.OWN_TITLE in p.started[0]
    throughput.note_merge(SLUG, "2027-01-15T10:00:00Z")
    moved = throughput.last_merge(SLUG, ROWS)
    assert run_rule(p, st, moved + 10 * 60) == []
    assert run_rule(p, st, moved + 50 * 60) == [] and len(p.filed) == 1   # the built batch is older than the merge
    GREEN.append(9)                                                       # a PR turns green hours after the last merge
    assert run_rule(p, st, moved + 474 * 60) == [] and len(p.filed) == 1  # the empty hours are not its wait
    assert run_rule(p, st, moved + 518 * 60) == []
    acts = run_rule(p, st, moved + 520 * 60)
    assert "no merge for 46 min" in acts[0]["what"] and len(p.filed) == 2


def test_a_merged_row_in_the_train_journal_moves_the_clock():
    t0 = 1_800_000_000
    stamp = lambda s: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(s))
    rows = [{"kind": "built", "at": stamp(t0), "members": [1]}, {"kind": "merged", "at": stamp(t0 + 40 * 60), "pr": 5}]
    assert throughput.stall(SLUG, t0 + 80 * 60, 45, rows, []) is None    # merged 40 min ago, the batch is done
    assert throughput.stall(SLUG, t0 + 100 * 60, 45, rows, [3]) is None  # first seen green now
    found = throughput.stall(SLUG, t0 + 150 * 60, 45, rows, [3])
    assert found["queue"] == [3] and found["min"] == 50
    assert throughput.stall(SLUG, t0 + 151 * 60, 45, rows, []) is None   # gone: forgotten
    assert throughput.stall(SLUG, t0 + 200 * 60, 45, rows, [3]) is None  # green again: a new wait


def test_fresh_install_has_an_empty_list_and_a_rule_that_is_on(capsys):
    assert flaky.load_list() == {} or all("::" in n for n in flaky.load_list())
    assert flaky.main(["list"]) == 0 and "FLAKY LIST:" in capsys.readouterr().out
    cfg = keeper.load()["rules"]["throughput"]
    assert cfg["enabled"] and cfg["after_min"] == 45 and "throughput" in keeper.RULES and "throughput" in keeper.UNASKED
    assert throughput.stall(SLUG, 10**9) is None and throughput.merge_age_min(SLUG) is None


def test_the_keeper_counts_only_green_labelled_open_prs(monkeypatch):
    from fieldkit.method import batch, train
    monkeypatch.setattr(train, "ci_verdict", lambda runs, sha, **kw: ("green" if sha == "a" else "red", ""))
    roll = [{"name": "t", "status": "completed", "conclusion": "success"}]
    lab = [{"name": batch.train_label()}]
    rows = [{"number": 1, "headRefOid": "a", "labels": lab, "statusCheckRollup": roll},
            {"number": 2, "headRefOid": "b", "labels": lab, "statusCheckRollup": roll},       # red
            {"number": 3, "headRefOid": "a", "labels": [], "statusCheckRollup": roll},        # no train label
            {"number": 4, "headRefOid": "a", "labels": lab, "statusCheckRollup": roll, "isDraft": True},
            {"number": 5, "headRefOid": "a", "labels": lab, "statusCheckRollup": []}]         # no run yet
    g = type("G", (), {"slug": SLUG})()
    assert keeper.Ports._train_green(None, g, rows) == [1]


def test_the_budget_line_counts_batches_built_since_the_last_merge(monkeypatch):
    from fieldkit.github import kpi
    from fieldkit.method import batch
    rows = [{"kind": "built"}, {"kind": "merged"}, {"kind": "built"}, {"kind": "gate-refused"}, {"kind": "built"}]
    monkeypatch.setattr(batch, "read_journal", lambda repo, last=0, kinds=(): rows)
    assert kpi.read_batches(".") == 2


def test_a_list_answer_of_100_checks_is_read_whole_and_never_trusted_cut():
    cut = [{"name": f"skipped{i}", "status": "completed", "conclusion": "skipped"} for i in range(100)]
    whole = cut + [{"name": "test (ubuntu-latest)", "status": "completed", "conclusion": "failure"}]
    asked = []

    class G:
        slug = SLUG

        def _json(self, *a):
            asked.append(a[2])
            if a[2] == "7":
                return {"statusCheckRollup": whole}
            raise OSError("down")
    rows = [{"number": 7, "statusCheckRollup": list(cut)}, {"number": 8, "statusCheckRollup": list(cut)},
            {"number": 9, "statusCheckRollup": cut[:5]}]
    assert len(rows[0]["statusCheckRollup"]) == keeper.Ports.CUT        # the case is there
    keeper.Ports._whole_rollups(None, G(), rows)
    assert len(rows[0]["statusCheckRollup"]) == 101 and asked == ["7", "8"]
    assert rows[1]["statusCheckRollup"] == [] and len(rows[2]["statusCheckRollup"]) == 5   # unread: no verdict; short: untouched
