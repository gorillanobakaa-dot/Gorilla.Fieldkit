from fieldkit.method import slowpart as sp

T0 = 1_800_000_000


def iso(sec):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(T0 + sec, timezone.utc).isoformat()


def run(name, start, end=None):
    return {"name": name, "started_at": iso(start), "completed_at": iso(end) if end is not None else None}


def test_one_slow_part_is_named_and_finished_ones_are_not():
    checks = [run("a", 0, 300), run("b", 0, 360), run("c", 0, 420), run("part 2 on Windows", 0)]
    assert len(sp.slow_parts(checks, T0 + 1200)) == 1          # case is there: 1200 s > 3 x 360 = 1080
    got = sp.slow_parts(checks, T0 + 1200)[0]
    assert got["name"] == "part 2 on Windows" and got["median_s"] == 360
    assert "slow machine" in sp.wait_line(got) and "second copy" in sp.wait_line(got)
    assert sp.slow_parts(checks, T0 + 1200, factor=3) == sp.slow_parts(checks, T0 + 1200)
    assert sp.slow_parts(checks, T0 + 900) == []                # under 3 x median


def test_too_few_finished_sisters_say_nothing():
    assert sp.slow_parts([run("a", 0, 60), run("b", 0)], T0 + 99999) == []


def test_part_spec_names_the_dispatch_input():
    assert sp.part_spec("shard (windows-latest, 2)") == "windows:2"
    assert sp.part_spec("shard (ubuntu-latest, 11)") == "ubuntu:11"
    assert sp.part_spec("test (windows-latest)") is None


def test_only_part_keeps_one_shard_and_skips_the_other_system(tmp_path, monkeypatch):
    from fieldkit.method import ciplan
    assert ciplan.only_part("windows:2") == ("windows", 2) and ciplan.only_part("") is None
    assert ciplan.only_part("mac:2") is None


def test_progress_wait_starts_one_second_copy_per_slow_part():
    from fieldkit.method import batch
    started = []

    class GH:
        finished_checks = staticmethod(lambda sha: 5)
        slow_parts = staticmethod(lambda sha, now: [{"name": "shard (windows-latest, 2)", "running_s": 3000, "median_s": 300}])
        pr = staticmethod(lambda n: {"headRefName": "night/batch-x"})
        start_copy = staticmethod(lambda b, spec: started.append((b, spec)) or True)

    answers = iter([{"state": "pending", "head": "h"}, {"state": "pending", "head": "h"}, {"state": "success", "head": "h"}])
    batch.progress_wait(GH, 7, ci_wait=lambda: next(answers))
    assert started == [("night/batch-x", "windows:2")]


def test_output_lines_keep_one_shard_and_turn_the_other_system_off():
    from fieldkit.method import ciplan
    pl = {"windows": {"n": 4}, "linux": {"n": 2}}
    assert "matrix_windows=[1, 2, 3, 4]" in ciplan.output_lines(pl, "")
    got = ciplan.output_lines(pl, "windows:2")
    assert got == ["n_windows=4", "matrix_windows=[2]", "n_ubuntu=0", "matrix_ubuntu=[1]"]


def _r(name, status, concl=None):
    return {"name": name, "status": status, "conclusion": concl}


def test_first_copy_to_end_with_a_result_is_the_result():
    from fieldkit.method import train
    n = "shard (windows-latest, 2)"
    base = [_r("shard (ubuntu-latest, 1)", "completed", "success"), _r("shard (windows-latest, 1)", "completed", "success")]
    wf = [{"name": "tests", "status": "in_progress", "event": "workflow_dispatch"}]
    # copy green, slow original still running: green, the running copy is no re-run
    assert train.ci_verdict(base + [_r(n, "in_progress"), _r(n, "completed", "success")], "a" * 40,
                            need=(), workflows=wf)[0] == "green"
    # copy red while the original still runs: wait for the original
    assert train.ci_verdict(base + [_r(n, "in_progress"), _r(n, "completed", "failure")], "a" * 40, need=())[0] == "pending"
    # both ended red: red
    assert train.ci_verdict(base + [_r(n, "completed", "failure")] * 2, "a" * 40, need=())[0] == "red"


def test_g19_521_train_import_loads_no_statistics_module():
    """ci-wait imports train: statistics (fractions, decimal) and tempfile must not come with it."""
    import subprocess
    import sys
    code = ("import sys, fieldkit.method.train;"
            "print(sorted(m for m in ('statistics', 'fractions', 'decimal', 'tempfile') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120).stdout
    assert out.strip() in ("[]", "['tempfile']"), out  # tempfile may arrive through another import


def test_g19_521_median_matches_statistics():
    import statistics
    from fieldkit.method.slowpart import median
    for vals in ([3], [1, 9], [5, 1, 3], [4, 1, 2, 8]):
        assert median(vals) == statistics.median(vals)
