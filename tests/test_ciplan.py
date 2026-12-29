"""CI durations (fieldkit/method/ciplan.py, CI-SPEED-PLAN C1): merge, fail-closed block, workflow wiring."""
import datetime
import importlib.util
import json
from pathlib import Path

import yaml

from fieldkit.method import ciplan

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime.datetime(2026, 11, 22, 12, 0, tzinfo=datetime.timezone.utc)
spec = importlib.util.spec_from_file_location("ci_tests", ROOT / ".github" / "ci_tests.py")
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)


def _complete(files, updated=NOW):
    d = ciplan.empty()
    d["complete"], d["run"], d["updated"] = True, "42", updated.isoformat()
    d["tests"] = {o: {f"{f}::t": s for f, s in files.items()} for o in ciplan.OSES}
    return d


def _junit(tmp_path, cases):
    x = tmp_path / "j.xml"
    body = "".join(f'<testcase classname="{c}" name="{n}" file="{f}" time="{t}"/>' for c, n, f, t in cases)
    x.write_text(f"<testsuites><testsuite>{body}</testsuite></testsuites>", encoding="utf-8")
    return x


def test_junit_node_ids_keep_the_class_and_skip_skipped(tmp_path):
    x = tmp_path / "j.xml"
    x.write_text('<testsuites><testsuite>'
                 '<testcase classname="tests.test_a" name="t1" file="tests/test_a.py" time="1.5"/>'
                 '<testcase classname="tests.test_a.TestK" name="t2" file="tests/test_a.py" time="0.5"/>'
                 '<testcase classname="tests.test_a" name="s" file="tests/test_a.py" time="9"><skipped/></testcase>'
                 '</testsuite></testsuites>', encoding="utf-8")
    assert ciplan.from_junit(x) == {"tests/test_a.py::t1": 1.5, "tests/test_a.py::TestK::t2": 0.5}


def test_a_complete_run_replaces_an_os_and_a_partial_run_only_updates():
    prev = ciplan.merge(None, "linux", {"a::x": 1, "b::y": 2}, "1", True, NOW)
    part = ciplan.merge(prev, "linux", {"a::x": 5}, "2", False, NOW)
    assert part["tests"]["linux"] == {"a::x": 5, "b::y": 2} and part["complete"] is True
    full = ciplan.merge(part, "linux", {"a::x": 3}, "3", True, NOW)
    assert full["tests"]["linux"] == {"a::x": 3}                    # a deleted test drops out


def test_no_artifact_or_no_whole_run_is_degraded_loudly_not_a_failure():
    for d in (None, {**ciplan.empty(), "run": "9"}):
        b, err = ciplan.block(d, ["tests/a.py"], now=NOW)
        assert err is None and b["degraded"] and b["weights"] == {}
        assert "DEGRADED" in ciplan.explain(b)


def test_stale_durations_fail_closed():
    old = _complete({"tests/a.py": 1.0}, NOW - datetime.timedelta(days=8))
    b, err = ciplan.block(old, ["tests/a.py"], now=NOW)
    assert b is None and "8.0 days old" in err and "tests.yml" in err
    assert ciplan.block(_complete({"tests/a.py": 1.0}, NOW - datetime.timedelta(days=6)), ["tests/a.py"], now=NOW)[1] is None


def test_low_coverage_is_estimated_and_said_but_files_the_pr_adds_do_not_count():
    d = _complete({f"tests/t{i}.py": 1.0 for i in range(8)})
    selected = [f"tests/t{i}.py" for i in range(8)] + ["tests/new1.py", "tests/new2.py"]
    b, err = ciplan.block(d, selected, now=NOW)
    assert err is None and "80%" in b["estimated"] and "tests/new1.py" in b["estimated"]
    assert set(b["weights"]["linux"]) == set(selected) and "ESTIMATED" in ciplan.explain(b)
    b, err = ciplan.block(d, selected, new_files=["tests/new1.py", "tests/new2.py"], now=NOW)
    assert err is None and b["coverage"]["linux"] == 1.0 and "estimated" not in b
    assert "coverage 100%" in ciplan.explain(b)


def test_an_unknown_file_weighs_the_median_of_the_recorded_ones():
    d = _complete({f"tests/t{i}.py": float(i + 1) for i in range(10)})
    b, _ = ciplan.block(d, ["tests/t0.py", "tests/brand_new.py"], new_files=["tests/brand_new.py"], now=NOW)
    assert b["weights"]["linux"]["tests/brand_new.py"] == 5.5


def test_records_are_never_dropped_for_file_count_while_any_exist():
    low = _complete({"tests/a.py": 7.0, "tests/c.py": 3.0})
    stale = _complete({"tests/a.py": 7.0}, NOW - datetime.timedelta(days=8))
    partial = {**low, "complete": False}
    for d, selected, why in ((low, ["tests/a.py", "tests/b.py"], "cover 50%"), (stale, ["tests/a.py"], "days old"),
                             (partial, ["tests/a.py", "tests/b.py"], "cover 50%")):
        for full in (False, True):
            b, err = ciplan.block(d, selected, now=NOW, full=full)
            if d is stale and not full:
                assert b is None and why in err
                continue
            assert err is None and "degraded" not in b and why in b["estimated"]
            assert b["weights"]["linux"]["tests/a.py"] == 7.0 and "ESTIMATED" in ciplan.explain(b)
    b, _ = ciplan.block(low, ["tests/a.py", "tests/b.py"], now=NOW, full=True)
    assert b["weights"]["linux"]["tests/b.py"] == 5.0                # median of 7 and 3
    b, _ = ciplan.block(empty_doc(), ["tests/a.py"], now=NOW)
    assert "degraded" in b


def empty_doc():
    return ciplan.empty()


def test_combine_takes_the_newest_record_per_test_across_runs():
    new = {"tests": {"linux": {"a::x": 2.0}, "windows": {}}, "run": "9", "updated": "2026-12-13T00:00:00+00:00", "complete": False}
    old = {"tests": {"linux": {"a::x": 9.0, "b::y": 4.0}, "windows": {"b::y": 5.0}}, "run": "3", "updated": "2026-12-01T00:00:00+00:00", "complete": True}
    d = ciplan.combine([new, old])
    assert d["tests"]["linux"] == {"a::x": 2.0, "b::y": 4.0} and d["tests"]["windows"] == {"b::y": 5.0}
    assert d["run"] == "9" and d["complete"] is True


def test_plan_shows_the_spread_and_warns_above_the_limit():
    cfg = ciplan.load_config(str(ROOT / ".github/ci.yaml"))
    files = [f"tests/f{i}.py" for i in range(6)]
    w = {f: (100.0 if i < 2 else 10.0) for i, f in enumerate(files)}
    blk = {"weights": {o: w for o in ciplan.OSES}}
    pl = ciplan.plan(files, blk, {**cfg, "target_seconds": 90, "setup_seconds": {"windows": 0, "linux": 0}, "budget": {"windows": 3, "linux": 3}})
    text = ciplan.describe(pl, cfg)
    assert "spread=" in text and "median=" in text
    pl["linux"].update(heaviest=140.0, median=100.0, single=False, n=3)
    assert "WARN linux" in ciplan.describe(pl, cfg)
    pl["linux"].update(heaviest=120.0)
    assert "WARN linux" not in ciplan.describe(pl, cfg)


def test_a_corrupt_or_foreign_durations_file_is_an_error_not_silence(tmp_path):
    import pytest
    p = tmp_path / "d.json"
    assert ciplan.read(p) is None
    p.write_text("{nope", encoding="utf-8")
    with pytest.raises(ValueError):
        ciplan.read(p)
    p.write_text(json.dumps({"schema": 9, "tests": {}}), encoding="utf-8")
    with pytest.raises(ValueError):
        ciplan.read(p)


def test_only_base_full_uses_stale_numbers_a_pull_request_base_still_refuses(tmp_path, monkeypatch):
    path = tmp_path / "d.json"
    path.write_text(json.dumps(_complete({"tests/other.py": 1.0}, datetime.datetime.now(datetime.timezone.utc))),
                    encoding="utf-8")
    monkeypatch.chdir(ROOT)
    b, err = ci.durations_block(str(path), ["tests/test_ciplan.py"], "HEAD")
    assert err is None and "cover 0%" in b["estimated"]
    b, err = ci.durations_block(str(path), None, "full")
    assert err is None and "cover" in b["estimated"] and "degraded" not in b
    path.write_text(json.dumps(_complete({"tests/test_ciplan.py": 1.0}, NOW - datetime.timedelta(days=30))), encoding="utf-8")
    b, err = ci.durations_block(str(path), None, "full")           # a whole-suite run degrades on old numbers, never fails
    assert err is None and "days old" in b["estimated"]


def test_the_selection_carries_the_block_and_refuses_when_stale(tmp_path, monkeypatch):
    old = _complete({"tests/test_ciplan.py": 1.0}, NOW - datetime.timedelta(days=30))
    path = tmp_path / "d.json"
    path.write_text(json.dumps(old), encoding="utf-8")
    monkeypatch.chdir(ROOT)
    b, err = ci.durations_block(str(path), ["tests/test_ciplan.py"], "HEAD")
    assert b is None and "days old" in err
    path.write_text(json.dumps(_complete({"tests/test_ciplan.py": 1.0}, datetime.datetime.now(datetime.timezone.utc))),
                    encoding="utf-8")
    b, err = ci.durations_block(str(path), ["tests/test_ciplan.py"], "full")
    assert err is None and b["weights"]["windows"] == {"tests/test_ciplan.py": 1.0}


def test_plan_explain_prints_the_durations_line(tmp_path, capsys):
    sel = tmp_path / "s.json"
    b, _ = ciplan.block(_complete({"tests/a.py": 1.0}, datetime.datetime.now(datetime.timezone.utc)), ["tests/a.py"])
    sel.write_text(json.dumps({"durations": b}), encoding="utf-8")
    assert ciplan.main(["plan", "--explain", "--selection", str(sel)]) == 0
    assert "ci: durations: run 42, coverage 100%" in capsys.readouterr().out


def test_cli_merge_writes_the_file(tmp_path, capsys):
    x = _junit(tmp_path, [("tests.test_a", "t", "tests/test_a.py", 2)])
    out = tmp_path / "d.json"
    assert ciplan.main(["durations", "merge", "--os", "linux", "--run", "7", "--complete", "--out", str(out), str(x)]) == 0
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["tests"]["linux"] == {"tests/test_a.py::t": 2.0} and d["complete"] and d["run"] == "7"


def test_the_workflow_feeds_and_reads_the_durations_artifact():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
    assert wf[True]["schedule"], "a weekly whole-suite run keeps the durations complete and fresh"
    sel = json.dumps(wf["jobs"]["selection"])
    assert "durations fetch" in sel and "--durations" in sel
    job = wf["jobs"]["durations"]
    assert "pull_request" not in job["if"] and "always()" in job["if"]    # P59: PR runs record seconds too
    text = json.dumps(job)
    assert "durations merge" in text and '"ci-durations"' in text and "retention-days" in text
    for osn in ("windows-latest", "ubuntu-latest"):
        assert "junit-" in json.dumps(wf["jobs"][f"shard-{osn}"])


def _blk(files, weight):
    return {"run": "1", "coverage": {o: 1.0 for o in ciplan.OSES}, "weights": {o: {f: weight(f) for f in files} for o in ciplan.OSES}}


def test_a_five_file_pr_starts_at_most_two_runners_per_os():
    cfg = ciplan.load_config(str(ROOT / ".github" / "ci.yaml"))
    files = [f"tests/test_{i}.py" for i in range(5)]
    pl = ciplan.plan(files, _blk(files, lambda f: 30.0), cfg)
    assert all(1 <= p["n"] <= 2 for p in pl.values()), ciplan.describe(pl)
    assert ciplan.check(files, pl, cfg) == []


def test_a_255_file_pr_fills_the_budget_with_a_spread_within_limit():
    cfg = ciplan.load_config(str(ROOT / ".github" / "ci.yaml"))
    files = [f"tests/test_{i}.py" for i in range(255)]
    pl = ciplan.plan(files, _blk(files, lambda f: 60.0 + (int(f[11:-3]) * 7) % 40), cfg)
    for o, p in pl.items():
        assert p["n"] == cfg["budget"][o], ciplan.describe(pl)
        assert p["heaviest"] / p["lightest"] <= 1.25
    assert ciplan.check(files, pl, cfg) == []


def test_nothing_selected_means_no_runner_and_the_check_catches_a_dropped_file():
    cfg = ciplan.load_config(str(ROOT / ".github" / "ci.yaml"))
    assert all(p["n"] == 0 for p in ciplan.plan([], None, cfg).values())
    files = [f"tests/test_{i}.py" for i in range(4)]
    pl = ciplan.plan(files, _blk(files, lambda f: 30.0), cfg)
    pl["linux"]["shards"][0] = pl["linux"]["shards"][0][1:]          # drop one file from a shard
    assert any("do not cover" in x for x in ciplan.check(files, pl, cfg))


def test_the_workflow_sizes_its_shard_matrix_from_the_plan():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
    for key, osn in (("windows", "windows-latest"), ("ubuntu", "ubuntu-latest")):
        job = wf["jobs"][f"shard-{osn}"]
        assert f"matrix_{key}" in job["strategy"]["matrix"]["shard"] and "fromJSON" in job["strategy"]["matrix"]["shard"]
        assert f"n_{key} != '0'" in job["if"]
        assert f"outputs.n_{key}" in "".join(s.get("run", "") for s in job["steps"])
    assert any("ci plan" in s.get("run", "") and "--check" in s.get("run", "") for s in wf["jobs"]["selection"]["steps"])


def test_a_gap_within_one_files_weight_is_not_a_lopsided_split():
    cfg = ciplan.load_config(str(ROOT / ".github" / "ci.yaml"))
    files = [f"tests/test_{i}.py" for i in range(5)]
    pl = {"linux": {"n": 2, "heaviest": 90.0, "lightest": 60.0, "single": False, "granule": 30.0,
                    "shards": [files[:3], files[3:]]}}
    assert ciplan.check(files, pl, cfg) == []                                   # 3 vs 2 equal files: unavoidable
    pl["linux"]["granule"] = 10.0
    assert "1.50x" in ciplan.check(files, pl, cfg)[0]                           # a real imbalance still fails


def test_ci_main_routes_to_mainred(monkeypatch):
    """`fk ci main` failed with 'invalid int value'; it is the main-red report."""
    from fieldkit.method import mainred
    seen = []
    monkeypatch.setattr(mainred, "main", lambda a: seen.append(a) or 0)
    assert ciplan.main(["main", "--json"]) == 0
    assert seen == [["--json"]]
