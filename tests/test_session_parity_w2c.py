"""G17.29 wave 2c: the reading half of `fk metrics`, `fk refusals` and `fk kpi` runs from the Rust program (gorilla-audit,
src/counters_w2c.rs) with the same answers as the old Python readers (fieldkit/metrics.py, refusals.py, github/kpi.py), field
by field, on fixture logs (tests/fixtures/counters_w2c, no owner data). The old readers stay; nothing here shrinks them.

Known, written differences: Rust never calls GitHub (--offline is its only mode); the net log, task ledger, money and GitHub
parts of metrics, the writers of refusals (record, close, sync) and the GitHub readers of kpi stay in Python; a time with no
zone is read in the zone given by --tz-minutes (the tests pass this computer's offset); a whole float prints without ".0"."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "counters_w2c"
CRATE = ROOT / "rust" / "gorilla-audit"
POLICY = ROOT / "fieldkit" / "refusals_policy.yaml"
KPI_YAML = ROOT / "fieldkit" / "github" / "kpi.yaml"
SINCE, UNTIL = "2026-12-09", "2026-12-21"


def _exe():
    spec = importlib.util.spec_from_file_location("parity_check", CRATE / "parity_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    cands = [mod.binary()]
    try:
        from fieldkit.desk import audit
        cands += list(audit.binaries())
    except Exception:
        pass
    for c in cands:
        if c and subprocess.run([str(c), "help", "metrics"], capture_output=True, text=True).stdout.count("metrics transcripts DIR"):
            return Path(c)
    return None


EXE = _exe()
pytestmark = pytest.mark.skipif(EXE is None, reason="the built gorilla-audit with the wave-2c verbs is not here (fieldkit emerge run gorilla-audit)")


def rust(*args):
    r = subprocess.run([str(EXE), *map(str, args)], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout.replace("\r\n", "\n"), r.stderr


def tz(day="2026-12-10"):
    """This computer's offset from UTC in minutes on that day: what Python's astimezone() applies to a stamp with no zone."""
    return int(datetime.fromisoformat(day).astimezone().utcoffset().total_seconds() // 60)


def py(fn, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = fn(*args)
    return code, out.getvalue()


# ------------------------------------------------------------------------------------------------ metrics

def _py_transcripts(since, until):
    from fieldkit import metrics
    return metrics.transcripts(FIX / "projects", metrics._dt(since), metrics._dt(until))


@pytest.mark.parametrize("since,until", [(SINCE, UNTIL), ("2026-12-11", UNTIL), (SINCE, "2026-12-12"), ("2026-12-10T08:00:07Z", "2026-12-10T08:00:09Z"),
                                          ("2025-01-01", "2030-01-01")])
def test_transcripts_are_counted_the_same_field_by_field(since, until):
    want = _py_transcripts(since, until)
    code, out, err = rust("metrics", "transcripts", FIX / "projects", "--since", since, "--until", until, "--tz-minutes", tz(), "--json")
    assert code == 0, err
    got = json.loads(out)["transcripts"]
    assert got == want
    assert want["executed"] > 0 or since.startswith("2026-12-10T")


def test_the_fixture_has_every_branch_to_compare():
    w = _py_transcripts(SINCE, UNTIL)
    assert w["sessions"] == 2 and w["subagents"] == 1
    assert w["refused"] == 1 and w["declined"] == 2 and w["errors"] == 1 and w["repeated"] == 1
    assert w["api_calls"] == 6  # m1 twice is one call; the line with no stamp is a call too


def test_rotations_count_the_same(tmp_path):
    from fieldkit import metrics
    h = FIX / "handovers.jsonl"
    for since, until in ((SINCE, UNTIL), ("2026-12-10", "2026-12-11"), ("2026-12-12", "2026-12-30")):
        want = metrics.rotations(metrics._dt(since), metrics._dt(until), h)
        code, out, err = rust("metrics", "rotations", h, "--since", since, "--until", until, "--tz-minutes", tz(), "--json")
        assert code == 0, err
        assert json.loads(out) == want
    assert rust("metrics", "rotations", tmp_path / "none.jsonl", "--json")[1].strip() == "null"
    assert metrics.rotations(metrics._dt(SINCE), metrics._dt(UNTIL), tmp_path / "none.jsonl") is None


def test_the_report_lines_are_the_same_text():
    from fieldkit import metrics
    since, until = metrics._dt(SINCE), metrics._dt(UNTIL)
    tr = metrics.transcripts(FIX / "projects", since, until)
    r = {"since": SINCE, "until": UNTIL, "days_running": 1, "active_days": tr["active_days"], "rotations": metrics.rotations(since, until, FIX / "handovers.jsonl"),
         "net": {"epoch_now": 1, "zero_now": None, "zero_changes": [], "stations": 0, "machines": []}, "transcripts": tr,
         "tasks": {"total": 0, "by_device": {}, "by_status": {}}, "money": None, "github": None,
         "failures": {"tasks_died": 0, "tasks_failed": 0, "tasks_blocked": 0, "ci_failed": None, "tool_errors": 0, "tool_refusals": 0}, "unmeasured": []}
    want = {ln[:12]: ln for ln in metrics.lines(r) if ln.startswith(("  sessions", "  tokens", "  tool calls", "  rotations"))}
    code, out, err = rust("metrics", "report", "--transcripts", FIX / "projects", "--handovers", FIX / "handovers.jsonl", "--since", SINCE, "--until", UNTIL,
                          "--tz-minutes", tz())
    assert code == 0, err
    got = {ln[:12]: ln for ln in out.splitlines() if ln.startswith("  ")}
    assert len(want) == 4 and got == want


def test_a_bad_window_is_refused_the_same_way():
    assert rust("metrics", "transcripts", FIX / "projects", "--since", "nonsense")[0] == 2
    assert rust("metrics", "transcripts", FIX / "projects", "--since", UNTIL, "--until", SINCE)[0] == 2
    assert rust("metrics", "transcripts", FIX / "projects", "--offline", "--since", SINCE)[0] == 0


def test_every_date_shape_python_reads_is_read_alike(tmp_path):
    from fieldkit import metrics
    samples = ["2026-12-10", "2026-12-10T08:00:00Z", "2026-12-10 08:00", "2026-12-10T08:00:00.123456+02:00",
               "2026-02-30", "2026-12-10T25:00", "garbage"]
    for s in samples:
        want = metrics._dt(s)
        # a one-line transcript with this stamp, read through the whole window: counted only when the stamp is read
        d = tmp_path
        (d / "p").mkdir(parents=True, exist_ok=True)
        (d / "p" / "x.jsonl").write_text(json.dumps({"type": "assistant", "timestamp": s, "message": {"id": "i", "usage": {"output_tokens": 1}, "content": []}}) + "\n", encoding="utf-8")
        code, out, err = rust("metrics", "transcripts", d, "--since", "2020-01-01", "--until", "2030-01-01", "--tz-minutes", tz(), "--json")
        got = json.loads(out)["transcripts"]
        assert (got["api_calls"] == 1) == (want is not None), s
        assert got == metrics.transcripts(d, metrics._dt("2020-01-01"), metrics._dt("2030-01-01")), s


# ------------------------------------------------------------------------------------------------ refusals

@pytest.fixture
def ledger(monkeypatch):
    monkeypatch.setenv("FIELDKIT_REFUSALS_DIR", str(FIX / "ledger"))
    from fieldkit import refusals
    return refusals


def test_the_refusals_list_is_the_same_text(ledger):
    code, want = py(ledger.main, ["list"])
    rc, got, err = rust("refusals", "list", "--state", FIX / "ledger", "--policy", POLICY)
    assert rc == 0, err
    assert got == want
    assert "OPEN" in want and "[test tests/test_a.py::test_b]" in want


def test_the_refusals_list_is_the_same_json_byte_for_byte(ledger):
    code, want = py(ledger.main, ["--json", "list"])
    rc, got, err = rust("refusals", "list", "--state", FIX / "ledger", "--policy", POLICY, "--json")
    assert got == want
    rows = json.loads(want)
    assert {r["key"] for r in rows} >= {"ship: head moved (abc -> def)", "goal: real"}


def test_fixture_rows_and_bursts_are_dropped_the_same(ledger):
    keys = {e["key"] for e in ledger.summary()}
    assert "task: tests/test_x.py::test_y failed" not in keys and "goal: ci red: (b)" not in keys and "goal: p" not in keys
    assert "goal: fan" not in keys and "goal: lnx" not in keys and "task: tests/a.py::t1" not in keys and "goal: M2" not in keys and "goal: m1" not in keys
    real = next(e for e in ledger.summary() if e["key"] == "goal: real")
    assert real["count"] == 2                      # 09:20:00 and 09:20:30 are one burst
    rc, got, err = rust("refusals", "list", "--state", FIX / "ledger", "--policy", POLICY, "--json")
    assert {e["key"]: e["count"] for e in json.loads(got)} == {e["key"]: e["count"] for e in ledger.summary()}


def test_the_room_hook_line_is_the_same(ledger, tmp_path):
    want = ledger.hook_text()
    rc, got, err = rust("refusals", "hook", "--state", FIX / "ledger", "--policy", POLICY)
    assert rc == 0 and got.strip() == want == "1 repeated refusals open - fieldkit refusals list"
    empty = tmp_path / "s"
    empty.mkdir()
    os.environ["FIELDKIT_REFUSALS_DIR"] = str(empty)
    assert ledger.hook_text() == "" and rust("refusals", "hook", "--state", empty, "--policy", POLICY)[1] == ""
    assert rust("refusals", "list", "--state", empty)[1].startswith("no refusals recorded\nNEXT: nothing open")
    assert py(ledger.main, ["list"])[1] == rust("refusals", "list", "--state", empty, "--policy", POLICY)[1]


def test_every_fixture_pattern_of_the_policy_is_understood_by_the_rust_matcher():
    pats = yaml.safe_load(POLICY.read_text(encoding="utf-8"))["fixtures"]
    assert len(pats) >= 8
    # the fixture ledger holds one row per pattern; both readers drop them all (test_fixture_rows_and_bursts_are_dropped_the_same)
    rc, got, err = rust("refusals", "list", "--state", FIX / "ledger", "--policy", POLICY, "--json")
    assert "goal: lnx" not in got and "goal: fan" not in got


def test_the_writers_are_refused_by_the_rust_reader():
    assert rust("refusals", "record", "t", "x")[0] == 2
    assert rust("refusals", "list", "--command", "x")[0] == 2


# ------------------------------------------------------------------------------------------------ kpi

@pytest.fixture
def kpi_mod(monkeypatch):
    monkeypatch.setenv("FIELDKIT_KPI_DIR", str(FIX / "kpi"))
    from fieldkit.github import kpi
    return kpi


def test_the_kpi_table_the_line_and_the_json_are_the_same(kpi_mod):
    off = tz("2026-12-21")
    code, want = py(kpi_mod.main, [])
    rc, got, err = rust("kpi", "--state", FIX / "kpi", "--tz-minutes", int(datetime.fromtimestamp(1766318400.5).astimezone().utcoffset().total_seconds() // 60))
    assert (rc, got) == (code, want) == (3, want)
    code, want = py(kpi_mod.main, ["--line"])
    assert rust("kpi", "--line", "--state", FIX / "kpi")[1:2] == (want,) and code == 3
    code, want = py(kpi_mod.main, ["--json"])
    rc, got, err = rust("kpi", "--json", "--state", FIX / "kpi")
    assert rc == code == 3 and json.loads(got) == json.loads(want)
    assert off is not None


def test_a_green_pass_exits_zero_and_no_pass_says_so(kpi_mod, tmp_path):
    res = json.loads((FIX / "kpi" / "kpi.json").read_text(encoding="utf-8"))
    res["kpis"] = [r for r in res["kpis"] if r["status"] != "alarm"]
    (tmp_path / "kpi.json").write_text(json.dumps(res), encoding="utf-8")
    os.environ["FIELDKIT_KPI_DIR"] = str(tmp_path)
    try:
        code, want = py(kpi_mod.main, ["--json"])
        rc, got, err = rust("kpi", "--json", "--state", tmp_path)
        assert rc == code == 0 and json.loads(got) == json.loads(want)
        assert py(kpi_mod.main, ["--line"])[1] == rust("kpi", "--line", "--state", tmp_path)[1]
    finally:
        os.environ["FIELDKIT_KPI_DIR"] = str(FIX / "kpi")
    rc, out, err = rust("kpi", "--state", tmp_path / "nothing")
    assert rc == 1 and "no saved pass" in err


FACTS_OK = {
    "speed": {"today": "2026-12-21", "merged_today": 812, "repos": [
        {"repo": "a/b", "per_day": {"2026-12-17": 400, "2026-12-18": 300, "2026-12-19": 200, "2026-12-20": 100, "2026-12-21": 812},
         "events": {"pull_request": {"runs": 40, "causes": {"test_failure": 3, "timeout": 2, "none_here": 0}}}, "green_to_merge_median_s": 1800, "green_known": 5},
        {"repo": "c/d", "per_day": {"2026-12-20": 50}, "events": {"pull_request": {"runs": 10, "causes": {"test_failure": 1}}}, "green_to_merge_median_s": 90, "green_known": 2}]},
    "live": {"busy": 20, "waiting": 5, "prs_waiting": 2, "red_main": ["a/b"], "owner": "me", "held_by_our_cap": 1, "pending_runs": 1},
    "batches": 3, "main_red": 45, "blocked": ["a/b#1", "a/b#2", "a/b#3", "a/b#4", "a/b#5", "a/b#6"], "free_slots": 4, "idle": 12,
    "model_budget": 0.05, "findings": ["R-1", "R-2"],
}
FACTS_ERR = {"speed": {"error": "rate limit"}, "live": {"error": "signed out"}, "batches": 0, "main_red": {"error": "x"}, "blocked": None,
             "free_slots": 0, "idle": 0, "model_budget": 0.9, "findings": []}
FACTS_CAUSES = [
    {"speed": {}, "live": {"busy": 10, "waiting": 3, "prs_waiting": 0, "held_by_our_cap": 3, "pending_runs": 0}, "batches": 0, "main_red": 0, "blocked": [], "free_slots": 0,
     "idle": 0, "model_budget": 0.5, "findings": []},
    {"speed": {}, "live": {"busy": 10, "waiting": 0, "prs_waiting": 2, "held_by_our_cap": 0, "pending_runs": 0}, "batches": 4, "main_red": 3, "blocked": [], "free_slots": 0,
     "idle": 0, "model_budget": 0.5, "findings": []},
    {"speed": {}, "live": {"busy": 10, "waiting": 7, "prs_waiting": 0, "held_by_our_cap": 2, "pending_runs": 0}, "batches": 0, "main_red": 0, "blocked": [], "free_slots": 0,
     "idle": 0, "model_budget": 0.5, "findings": []},
    {"speed": {}, "live": {"busy": 34, "waiting": 0, "prs_waiting": 0}, "main_red": 0, "blocked": [], "free_slots": 0, "idle": 0, "model_budget": 0.5, "findings": []},
]


FACTS_LONG = json.loads(json.dumps(FACTS_OK))       # G18.120: the slow tail and the green PR still open, said the same
FACTS_LONG["speed"]["repos"][0].update({"green_to_merge_median_s": 60, "green_to_merge_p90_s": 6900})
FACTS_LONG["live"]["oldest_green"] = {"pr": "a/b#7", "min": 185}
FACTS_LATE = json.loads(json.dumps(FACTS_CAUSES[0]))     # no speed data, and a green PR open past the limit
FACTS_LATE["live"]["oldest_green"] = {"pr": "a/b#9", "min": 61}


@pytest.mark.parametrize("facts,state", [
    (FACTS_OK, {}),
    (FACTS_LONG, {}),
    (FACTS_LATE, {}),
    (FACTS_OK, {"free_slots": {"since": 1000.0}, "idle": {"since": 1.0, "sent": 5}, "slots": {"since": 5.0}, "full_since": 1.0}),
    (FACTS_ERR, {"merges": {"since": 3.0}, "full_since": 7.0}),
    *[(f, {"full_since": 100.0}) for f in FACTS_CAUSES],
])
def test_the_nine_kpis_are_judged_the_same(kpi_mod, monkeypatch, tmp_path, facts, state):
    cfg = yaml.safe_load(KPI_YAML.read_text(encoding="utf-8"))
    monkeypatch.setattr(kpi_mod, "limit", lambda c: (40, 34))
    now = 1_766_318_400.0
    want_res, want_state = kpi_mod.judge(json.loads(json.dumps(facts)), cfg, dict(state), now)
    (tmp_path / "facts.json").write_text(json.dumps(facts), encoding="utf-8")
    (tmp_path / "state.json").write_text(json.dumps(state), encoding="utf-8")
    rc, out, err = rust("kpi", "judge", "--facts", tmp_path / "facts.json", "--config", KPI_YAML, "--state", tmp_path / "state.json", "--now", now,
                        "--absolute", 40, "--working", 34)
    assert rc == 0, err
    got = json.loads(out)
    assert got["result"] == json.loads(json.dumps(want_res, default=str))
    assert got["state"] == json.loads(json.dumps(want_state, default=str))


def test_the_judging_reaches_every_status_and_every_cause(kpi_mod, monkeypatch):
    cfg = yaml.safe_load(KPI_YAML.read_text(encoding="utf-8"))
    monkeypatch.setattr(kpi_mod, "limit", lambda c: (40, 34))
    res, _ = kpi_mod.judge(json.loads(json.dumps(FACTS_OK)), cfg, {"free_slots": {"since": 1000.0}, "idle": {"since": 1.0}}, 1_766_318_400.0)
    assert {r["status"] for r in res["kpis"]} >= {"alarm", "watch", "green"}
    texts = [kpi_mod.judge(json.loads(json.dumps(f)), cfg, {}, 1.0)[0]["kpis"] for f in FACTS_CAUSES[:3]]
    joined = " ".join(r["text"] for t in texts for r in t)
    assert "our concurrency" in joined and "our budget" in joined and "stall at GitHub" in joined


# ------------------------------------------------------------------------------------------------ the rows of parity.yaml

def test_every_rust_row_of_these_three_commands_names_a_test_that_exists():
    data = yaml.safe_load((CRATE / "parity.yaml").read_text(encoding="utf-8"))
    n = 0
    for name in ("metrics", "refusals", "kpi"):
        for e in data["commands"][name]["entries"]:
            if e["status"] == "rust":
                n += 1
                f, _, t = e["proven_by"].partition("::")
                # a later wave (w2d) proves the rest of metrics: the row names the file that holds the proof
                assert f in ("tests/test_session_parity_w2c.py", "tests/test_session_parity_w2d.py"), e["id"]
                assert f"def {t}(" in (ROOT / f).read_text(encoding="utf-8"), e["id"]
                assert e["proof"] == e["proven_by"] or (t in e["proof"] and f in e["proof"]), e["id"]   # w2d writes the proof as a sentence naming both
            if e["status"] == "keep-python":
                assert len(e["why"]) > 20, e["id"]
    assert n >= 30


def _lost_ledger(d):
    rows = [{"key": "ci: a", "tool": "ci", "t": "2026-12-10T08:00:00", "machine": "L15", "text": "x", "lost_min": 7.5},
            {"key": "ci: a", "tool": "ci", "t": "2026-12-10T09:00:00", "machine": "VAIO", "text": "x"},
            {"key": "ship: b", "tool": "ship", "t": "2026-12-10T09:00:00", "machine": "L15", "text": "y"},
            {"key": "odd: c", "tool": "nothing", "t": "2026-12-10T09:00:00", "machine": "", "text": "z"},
            {"key": "odd: c", "tool": None, "t": "2026-12-10T09:01:00", "machine": "L15", "text": "z"}]
    (d / "refusals.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n", encoding="utf-8")
    (d / "refusal-defects.json").write_text(json.dumps({"ci: a": {"status": "open"}, "ship: b": {"status": "closed"}}), encoding="utf-8")


def test_the_lost_minutes_are_the_same_json_byte_for_byte(ledger, tmp_path, monkeypatch):
    """G17.29 wave 2 rest: `ga refusals lost` = refusals.lost() (every row counted, minutes by tool from the policy,
    a row's own lost_min wins, an unknown tool gets the default, the defect status joins by key)."""
    monkeypatch.setenv("FIELDKIT_REFUSALS_DIR", str(tmp_path))
    _lost_ledger(tmp_path)
    want = json.dumps(ledger.lost(), indent=1)
    rc, got, err = rust("refusals", "lost", "--state", tmp_path, "--policy", POLICY)
    assert rc == 0, err
    assert got.rstrip("\n") == want
    assert len(json.loads(want)) == 3 and '"minutes": 32.5' in want and '"machines": [\n   "?"' in want


def test_lost_minutes_of_an_empty_ledger(ledger, tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_REFUSALS_DIR", str(tmp_path))
    assert rust("refusals", "lost", "--state", tmp_path, "--policy", POLICY)[1].strip() == json.dumps(ledger.lost()) == "[]"
