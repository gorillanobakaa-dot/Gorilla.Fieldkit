"""G17.29 stage C: the one runner (workflows as data, checkpoints, resume, triage first), incremental reading,
the plan fitted to the machine, progress, and the scaling curve. No model, no network."""
import json
from pathlib import Path

import pytest

from fieldkit.flow import bench, incremental, plan, runner

PY = "python"


def wf(steps, fixes=None):
    return {"name": "t", "steps": steps} | ({"fixes": fixes} if fixes else {})


def events(out):
    return [json.loads(x) for x in (Path(out) / "events.jsonl").read_text().splitlines()]


def test_shipped_workflows_load_and_name_every_stage():
    ids = [s["id"] for s in runner.load_workflow("audit-week")["steps"]]
    assert ids == ["discover", "read", "ci", "cost", "mixes", "verify", "report"]
    assert "toy-chain" in runner.workflow_names()


def test_no_repo_or_account_is_named_in_the_runner():
    text = "".join(p.read_text(encoding="utf-8") for p in Path(runner.__file__).parent.rglob("*") if p.suffix in (".py", ".yaml"))
    assert "gorillanobakaa" not in text


def test_a_stopped_run_resumes_at_the_first_unfinished_step(tmp_path):
    calls = []

    def fake(argv, log):
        calls.append(argv[-1])
        Path(log).write_text("x")
        return 1 if argv[-1] == "b" and calls.count("b") == 1 else 0
    steps = [{"id": s, "run": f"{PY} {s}"} for s in "abc"]
    rc, nxt = runner.Run(wf(steps), tmp_path, runner=fake).run()
    assert rc == 3 and "NEXT:" in nxt
    rc, nxt = runner.Run(wf(steps), tmp_path, runner=fake).run()
    assert rc == 0
    assert calls == ["a", "b", "b", "c"]                      # a was not run again
    assert [e["event"] for e in events(tmp_path) if e["step"] == "a"] == ["started", "finished", "skipped"]


def test_again_runs_everything(tmp_path):
    calls = []
    fake = lambda argv, log: (calls.append(1), Path(log).write_text(""), 0)[2]
    s = [{"id": "a", "run": f"{PY} a"}]
    runner.Run(wf(s), tmp_path, runner=fake).run()
    runner.Run(wf(s), tmp_path, runner=fake, again=True).run()
    assert len(calls) == 2


def test_a_known_failure_is_fixed_by_script_without_a_model(tmp_path):
    (tmp_path / "make_generated.py").write_text("open('gen.txt','w').write('ok')")
    (tmp_path / "build.py").write_text(
        "import os,sys\nif not os.path.exists('gen.txt'):\n    print('error: missing generated file gen.txt'); sys.exit(2)\n")
    w = runner.load_workflow("toy-chain")
    w["steps"] = w["steps"][:1]
    rc, nxt = runner.Run(w, tmp_path / "out", project=tmp_path).run()
    assert rc == 0, nxt
    names = [e["event"] for e in events(tmp_path / "out")]
    assert names == ["started", "fixed-attempt", "fixed", "finished"] and "needs-model" not in names


def test_an_unknown_failure_asks_for_a_model_and_stops(tmp_path):
    (tmp_path / "boom.py").write_text("print('error: zxqv exploded in a way nobody has seen'); raise SystemExit(4)")
    rc, nxt = runner.Run(wf([{"id": "boom", "run": f"{PY} boom.py"}]), tmp_path / "o", project=tmp_path).run()
    assert rc == 3 and "NEXT:" in nxt
    ev = [e["event"] for e in events(tmp_path / "o")]
    assert "needs-model" in ev and ev[-1] == "failed"
    assert json.loads((tmp_path / "o" / "checkpoint.json").read_text())["boom"]["status"] == "failed"


def test_an_optional_step_does_not_stop_the_run(tmp_path):
    fake = lambda argv, log: (Path(log).write_text("error: zzz"), 1 if argv[-1] == "a" else 0)[1]
    s = [{"id": "a", "run": f"{PY} a", "optional": True}, {"id": "b", "run": f"{PY} b"}]
    assert runner.Run(wf(s), tmp_path, runner=fake).run()[0] == 0


def test_the_repo_comes_from_the_project_folder(tmp_path):
    (tmp_path / "fieldkit.local.json").write_text(json.dumps({"repo": "someone/else"}))
    assert runner.repo_of(tmp_path) == "someone/else"


def test_progress_is_written_at_most_once_a_second(tmp_path):
    t = [0.0]
    p = runner.Progress(tmp_path / "progress.json", clock=lambda: t[0])
    assert p.update("read", 10, 100)
    t[0] = 0.5
    assert not p.update("read", 20, 100)
    t[0] = 1.2
    assert p.update("read", 60, 100)
    doc = json.loads((tmp_path / "progress.json").read_text())
    assert doc["bytes_left"] == 40 and doc["eta_seconds"] is not None and p.writes == 2


def test_repeat_run_reads_only_appended_bytes(tmp_path):
    f, idx = tmp_path / "a.jsonl", tmp_path / "idx.json"
    f.write_bytes(b"x" * 300000)
    r1 = incremental.scan([f], idx, lambda p, d: None)
    assert r1["bytes_read"] == 300000
    r2 = incremental.scan([f], idx, lambda p, d: None)
    assert r2["bytes_read"] == 0 and r2["bytes_skipped"] == 300000
    with open(f, "ab") as h:
        h.write(b"y" * 1000)
    r3 = incremental.scan([f], idx, lambda p, d: None)
    assert r3["bytes_read"] == 1000 and not r3["again"]


@pytest.mark.parametrize("edit", ["head", "tail", "shrink"])
def test_a_file_changed_before_its_old_end_is_read_again_in_full(tmp_path, edit):
    f, idx = tmp_path / "a.jsonl", tmp_path / "idx.json"
    f.write_bytes(b"a" * 200000)
    incremental.scan([f], idx, lambda p, d: None)
    data = bytearray(f.read_bytes())
    if edit == "head":
        data[0:5] = b"ZZZZZ"
    elif edit == "tail":
        data[-5:] = b"ZZZZZ"
    else:
        data = data[:1000]
    f.write_bytes(bytes(data) + b"new")
    r = incremental.scan([f], idx, lambda p, d: None)
    assert r["bytes_read"] == len(data) + 3 and r["again"] == [str(f)]


def test_plan_hdd_is_one_reader_ssd_is_parallel_and_ram_is_capped():
    hdd = plan.fit({"disks": [{"kind": "hdd"}], "machine": {"ram_gib": 4}}, free_mb=1500, cpus=2)
    assert hdd["readers"] == 1 and hdd["ram_ceiling_mb"] <= 256 and hdd["block_bytes"] >= 4 << 20
    ssd = plan.fit({"disks": [{"kind": "nvme", "best_threads": 6}], "machine": {"ram_gib": 32}}, free_mb=20000, cpus=8)
    assert ssd["readers"] == 6 and ssd["cpu_target_percent"] == 85
    mixed = plan.fit({"disks": [{"kind": "nvme"}, {"kind": "hdd"}]}, free_mb=8000, cpus=8)
    assert mixed["readers"] == 1
    assert plan.fit({}, free_mb=None, cpus=4)["readers"] == 1       # no profile: the safe plan


def test_pcie_width_comes_from_measured_speed():
    assert "x1 Gen3" in plan.pcie_from_mbs(500)
    assert "x4 Gen3" in plan.pcie_from_mbs(3000)


def test_scaling_curve_is_linear_with_flat_ram(tmp_path):
    rows = bench.curve([4, 8, 16], tmp_path)
    assert rows[1]["hits"] == pytest.approx(2 * rows[0]["hits"], rel=0.02)
    assert bench.is_flat_and_linear(rows)
    assert not bench.is_flat_and_linear([{"mb": 4, "hits": 10, "peak_mb": 1}, {"mb": 8, "hits": 10, "peak_mb": 1}])
    assert not bench.is_flat_and_linear([{"mb": 4, "hits": 10, "peak_mb": 1}, {"mb": 8, "hits": 20, "peak_mb": 90}])


def test_bench_reports_the_largest_size_that_fits(tmp_path):
    fit, room = bench.largest_that_fits(tmp_path, 10 ** 12)
    assert 0 < fit <= room < 10 ** 12


def test_cli_runs_a_workflow_file_and_prints_next(tmp_path, capsys):
    from fieldkit.flow import cli
    f = tmp_path / "w.yaml"
    f.write_text("name: w\nsteps:\n  - id: one\n    run: python -c \"print(1)\"\n")
    assert cli.main(["run", str(f), "--out", str(tmp_path / "o"), "--project", str(tmp_path)]) == 0
    assert "NEXT:" in capsys.readouterr().out
    assert cli.main(["report", "--out", str(tmp_path / "o")]) == 0
    assert (tmp_path / "o" / "report.csv").is_file()
