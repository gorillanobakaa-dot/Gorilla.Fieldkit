"""CI hangs (fieldkit/method/cihang.py, CI-SPEED-PLAN C6): a bounded timeout, one re-run, then quarantine."""
import importlib.util
import os
from pathlib import Path

import pytest

from fieldkit.method import cihang, ciplan

import pytest as _pytest_lp  # noqa: E402
pytestmark = _pytest_lp.mark.usefixtures("loop_parts_empty")

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ci_tests", ROOT / ".github" / "ci_tests.py")
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)

HUNG = """tests/test_a.py::test_ok PASSED
tests/test_b.py::test_slow
+++++++++++++++++++++++++++++++++++ Timeout ++++++++++++++++++++++++++++++++++++
"""
CLEAN = "tests/test_a.py::test_ok PASSED\ntests/test_b.py::test_fast PASSED\n"


def test_timeout_follows_p90_and_is_clamped():
    assert cihang.timeout_for({}) == 900                                        # no durations: the cap, not 300 s
    assert cihang.timeout_for({"a": 1, "b": 2}) == 120                          # 10 x p90 = 20, floor 120
    assert cihang.timeout_for({"a": 30}) == 300                                 # 10 x 30
    assert cihang.timeout_for({"a": 600}) == 900                                # cap
    assert cihang.timeout_for({"a": 30}, {"factor": 2, "floor": 10, "idle": 10}) == 60     # config wins


def test_hung_node_is_the_last_test_that_never_finished():
    assert cihang.hung_node(HUNG) == "tests/test_b.py::test_slow"
    assert cihang.hung_node(CLEAN) is None
    assert cihang.hung_node("tests/test_b.py::test_x FAILED\n") is None          # a plain failure is not a hang
    finished = "tests/test_a.py::test_ok PASSED\n+++++++++++ Timeout ++++++++++++\n"
    assert cihang.hung_node(finished) is None                                     # a test that finished is not the hung one
    assert cihang.hung_node(HUNG.replace("tests\\", "tests/")) == "tests/test_b.py::test_slow"


def test_other_failures_are_not_hidden_by_a_rerun():
    assert cihang.other_failures("tests/test_a.py::test_x FAILED\n" + HUNG)
    assert not cihang.other_failures(HUNG)


def test_quarantine_loads_deselects_and_blocks_release(tmp_path, capsys):
    f = tmp_path / "q.yaml"
    assert cihang.load_quarantine(f) == {}
    assert cihang.main(["--check", "--file", str(f)]) == 0
    f.write_text('tests:\n  "tests/test_b.py::test_slow": "hung twice"\n', encoding="utf-8")
    q = cihang.load_quarantine(f)
    assert cihang.deselect_args(q, ["tests/test_b.py"]) == ["--deselect", "tests/test_b.py::test_slow"]
    assert cihang.deselect_args(q, ["tests/test_a.py"]) == []
    assert cihang.main(["--file", str(f)]) == 0 and cihang.main(["--check", "--file", str(f)]) == 3
    assert "release is blocked" in capsys.readouterr().out
    f.write_text("tests:\n  x.py::t: ''\n", encoding="utf-8")                  # no reason given: fails loud
    assert cihang.main(["--check", "--file", str(f)]) == 3
    assert ciplan.main(["quarantine", "--check", "--file", str(f)]) == 3        # reachable as `fieldkit ci quarantine`


def test_the_repo_quarantine_file_parses_and_ci_config_has_hang():
    assert cihang.load_quarantine(ROOT / ".github" / "quarantine.yaml") is not None
    assert set(ciplan.load_config(ROOT / ".github" / "ci.yaml")["hang"]) == {"factor", "floor", "cap", "default", "idle",
                                                                           "test_minutes"}


@pytest.fixture
def actions(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    return ci.shard_log("1/2")


def _runner(log, outcomes):
    seen = iter(outcomes)

    def run(cmd, tests, shard):
        rc, text = next(seen)
        log.write_text(text, encoding="utf-8")
        return rc
    return run


def test_a_hang_gets_one_rerun_and_a_pass_is_green(actions, monkeypatch, capsys):
    monkeypatch.setattr(ci, "run_tests", _runner(actions, [(1, HUNG), (0, CLEAN)]))
    assert ci.run_checked(["pytest"], [], "1/2") == 0
    assert "HANG-FLAKE tests/test_b.py::test_slow" in capsys.readouterr().out


def test_the_same_hang_twice_is_red_and_names_the_quarantine_line(actions, monkeypatch, capsys):
    monkeypatch.setattr(ci, "run_tests", _runner(actions, [(1, HUNG), (1, HUNG)]))
    assert ci.run_checked(["pytest"], [], "1/2") == 1
    out = capsys.readouterr().out
    assert "HANG-QUARANTINE tests/test_b.py::test_slow" in out and ".github/quarantine.yaml" in out


def test_a_real_failure_is_never_rerun(actions, monkeypatch):
    calls = []
    monkeypatch.setattr(ci, "run_tests", lambda *a: (calls.append(1), actions.write_text("tests/test_a.py::t FAILED\n"), 1)[2])
    assert ci.run_checked(["pytest"], [], "1/2") == 1 and len(calls) == 1


def test_a_real_failure_beside_a_hang_is_not_rerun_away(actions, monkeypatch):
    calls = []
    log = "tests/test_a.py::test_x FAILED\n" + HUNG
    monkeypatch.setattr(ci, "run_tests", lambda *a: (calls.append(1), actions.write_text(log), 1)[2])
    assert ci.run_checked(["pytest"], [], "1/2") == 1 and len(calls) == 1


def test_xdist_worker_crash_names_the_hung_test():
    log = ("+++++++++++++++++++++++++++++++++++ Timeout ++++++++++++++++++++++++++++++++++++\n"
           "[gw2] node down: Not properly terminated\n"
           "worker 'gw2' crashed while running 'tests/test_b.py::test_slow'\n")
    assert cihang.hung_node(log) == "tests/test_b.py::test_slow"


# W3: the stall watchdog ends a test that shows no progress, never one that is slow but working.
from fieldkit import proc as _sp
import sys as _sys
import types as _types
import textwrap as _tw


def _run_pytest(tmp_path, body, idle="3", *more):
    import os
    import pathlib
    (tmp_path / "test_x.py").write_text(_tw.dedent(body), encoding="utf-8")
    env = {**os.environ, "FIELDKIT_STALL_POLL": "0.5", "FIELDKIT_STALL_GRACE": "2",
           "PYTHONPATH": str(pathlib.Path(__file__).resolve().parents[1])}
    r = _sp.run([_sys.executable, "-m", "pytest", "-p", "fieldkit.method.cistall", f"--stall-idle={idle}", "-p", "no:cacheprovider",
                 "-vv", "-s", *more, "test_x.py"], cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
    return r.returncode, r.stdout + r.stderr


def test_slow_test_that_uses_cpu_is_not_killed(tmp_path):
    rc, out = _run_pytest(tmp_path, """
        import time
        def test_busy():
            end = time.time() + 8          # longer than the 3 s idle window, but always computing
            while time.time() < end:
                sum(i * i for i in range(20000))
        """)
    assert rc == 0 and "Timeout" not in out, out


def test_sleeping_deadlocked_test_is_killed_and_stack_dumped(tmp_path):
    rc, out = _run_pytest(tmp_path, """
        import threading
        def test_deadlock():
            threading.Event().wait()
        """)
    assert rc != 0 and "Timeout" in out and "showed no progress" in out, out
    assert "most recent call first" in out.lower(), out                               # faulthandler stack dump
    assert cihang.hung_node(out) == "test_x.py::test_deadlock"                       # the re-run logic can name it


def test_watchdog_core_resets_on_cpu_and_kills_on_silence():
    from fieldkit.method import cistall
    t, used, killed = [0.0], [0.0], []
    d = cistall.Watchdog(10, clock=lambda: t[0], cpu=lambda: used[0], kill=lambda n, s: killed.append(n))
    d.start_test("n")
    t[0], used[0] = 9, 5.0
    assert not d.tick()                         # CPU moved: progress, window restarts
    t[0] = 18
    assert not d.tick() and not killed          # only 9 s of silence
    t[0] = 19.5
    assert d.tick() and killed == ["n"]         # 10.5 s of silence


def test_a_test_that_runs_many_short_programs_is_progress():
    """PR 2259, 2026-12-22: the CPU total falls when a child ends, so a test that ran every fk name in turn stayed under
    its first peak and was killed while it worked."""
    from fieldkit.method import cistall
    t, used, killed = [0.0], [0.0], []
    d = cistall.Watchdog(10, clock=lambda: t[0], cpu=lambda: used[0], kill=lambda n, s: killed.append(n))
    d.start_test("n")
    for i in range(1, 12):                      # 55 s: a child's CPU appears, the child ends, the next one starts
        t[0], used[0] = i * 5.0, 0.6 if i % 2 else 0.0
        d.tick()
    assert not killed
    t[0] += 10.5                                # and real silence still ends it
    d.tick()
    assert killed == ["n"]


def test_the_watchdog_never_counts_its_own_reading_as_progress():
    """2026-12-22: reading the process tree used 0.004 s of CPU each time; after 13 reads a sleeping test looked busy."""
    from fieldkit.method import cistall
    t, spent, killed = [0.0], [0.0], []

    def cpu():
        spent[0] += 0.004
        return spent[0]
    d = cistall.Watchdog(120, clock=lambda: t[0], cpu=cpu, kill=lambda n, s: killed.append(n), own=lambda: spent[0])
    d.start_test("sleeper")
    for i in range(1, 25):
        t[0] = i * 5.0
        d.tick()
    assert killed == ["sleeper"]


def test_the_container_counts_short_programs_as_progress_too(monkeypatch):
    from fieldkit.core import contain
    now, cpu = [0.0], [0.0]
    monkeypatch.setattr(contain.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(contain._Progress, "_cpu", lambda self: cpu[0])
    p = contain._Progress(_types.SimpleNamespace(beacon=None, sid=None), [], 10)
    for i in range(1, 12):
        now[0], cpu[0] = i * 5.0, 2 * contain.IDLE_CPU_S if i % 2 else 0.0
        assert not p.stalled()
    now[0] += 10.5
    assert p.stalled()


def test_every_shard_job_uploads_its_log_even_when_cancelled(monkeypatch, tmp_path):
    """G10.4 (d): a frozen or cancelled runner leaves no run log, so the file ci_tests.py writes is an artifact."""
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    text = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    step = text.split("keep the shard log", 1)[1].split("\n      - ", 1)[0]
    assert "if: always()" in step
    assert "upload-artifact" in step
    assert "fieldkit-pytest-*.log" in step
    assert ci.shard_log("3/16").name == "fieldkit-pytest-3.log"                # the name the glob matches


def test_in_a_windows_worker_the_dump_follows_the_stream_the_worker_kept(tmp_path):
    """PR 3342, run 51857043536: execnet points fd 2 of a Windows xdist worker at NUL and keeps the real stream as
    sys.stderr; a copy of fd 2 wrote the TEST-LIMIT line nowhere, so the waiting test was not named on Windows."""
    from fieldkit.method import cistall
    with open(tmp_path / "kept", "w+", encoding="utf-8") as kept:
        out = cistall.real_stderr(stream=kept, name="nt")
        assert out.fileno() not in (2, kept.fileno())
        out.write(cistall.limit_line("tests/test_x.py::test_y", 7) + "\n")
        out.close()
        kept.seek(0)
        assert "TEST-LIMIT: tests/test_x.py::test_y ran 7s" in kept.read()
    class NoHandle:
        def fileno(self):
            raise ValueError("no handle")
    for name, stream in (("posix", open(tmp_path / "other", "w")), ("nt", NoHandle())):
        out = cistall.real_stderr(stream=stream, name=name)
        try:
            assert os.path.sameopenfile(out.fileno(), 2)        # elsewhere, and with no handle to follow: fd 2
        finally:
            out.close()
            getattr(stream, "close", lambda: None)()


def test_the_stall_dump_goes_to_the_real_stderr_not_the_captured_one(tmp_path, capfd):
    """main, 2026-12-23: pytest captured the watchdog's stacks and os._exit lost them; three workers died unexplained."""
    from fieldkit.method import cistall
    assert cistall.REAL_STDERR.fileno() != 2
    left = []
    with open(tmp_path / "err", "w+", encoding="utf-8") as out:
        cistall._kill("tests/test_x.py::test_y", 5.0, out=out, leave=left.append)
        out.seek(0)
        said = out.read()
    assert left == [70] and "tests/test_x.py::test_y showed no progress" in said and "most recent call first" in said
    assert cistall._kill.__defaults__ == (None, os._exit)
    assert "showed no progress" not in capfd.readouterr().err


def test_a_stalled_test_names_the_program_it_waits_for(tmp_path):
    """Batch 2885, 2026-12-23: four tests waited 120 s for the commit hook; the dump showed only `communicate`."""
    from fieldkit.method import cistall
    import subprocess
    p = subprocess.Popen([_sys.executable, "-c", "import sys; sys.stdin.read()", "the-one-that-waits"], stdin=subprocess.PIPE)
    try:
        with open(tmp_path / "err", "w+", encoding="utf-8") as out:
            cistall._kill("tests/test_x.py::test_y", 5.0, out=out, leave=lambda rc: None)
            out.seek(0)
            said = [line for line in out if line.startswith("still waiting for program ")]
    finally:
        p.stdin.close()
        p.wait()
    assert any(f"program {p.pid} " in line and "the-one-that-waits" in line for line in said), said

def test_one_limit_per_test_in_minutes_from_one_place():
    assert cihang.test_limit_seconds() == 1200
    assert cihang.test_limit_seconds({"test_minutes": 2}) == 120
    assert "test_minutes" in (ROOT / ".github" / "ci.yaml").read_text(encoding="utf-8")


def _limited(t, over, ended, **kw):
    from fieldkit.method import cistall
    return cistall.Watchdog(10_000, clock=lambda: t[0], cpu=lambda: t[0], own=lambda: 0.0, limit=60, grace=30,
                            over=lambda n, s: over.append((n, int(s))), end=lambda n, s: ended.append((n, int(s))), **kw)


def test_a_test_over_its_wall_limit_is_named_once_then_its_worker_is_ended():
    t, over, ended = [0.0], [], []
    d = _limited(t, over, ended)
    d.start_test("t.py::waits")
    t[0] = 59
    assert not d.tick() and not over                    # still under the limit
    t[0] = 61
    assert not d.tick() and over == [("t.py::waits", 61)] and not ended
    t[0] = 90
    assert not d.tick() and len(over) == 1 and not ended  # inside the grace: it may return by itself
    t[0] = 91
    assert d.tick() and ended == [("t.py::waits", 91)] and len(over) == 1


def test_a_test_that_returns_in_the_grace_keeps_its_worker():
    t, over, ended = [0.0], [], []
    d = _limited(t, over, ended)
    d.start_test("t.py::waits")
    t[0] = 61
    d.tick()
    d.end_test()
    t[0] = 200
    assert not d.tick()
    d.start_test("t.py::next")
    t[0] = 230
    assert not d.tick() and len(over) == 1 and not ended


BLOCKED = """
import os, sys, threading, time
from fieldkit.method import cistall
d = cistall.Watchdog(1000, limit=1, grace=1)
d.start_test("t.py::waits")
def loop():
    while True:
        time.sleep(0.2)
        d.tick()
threading.Thread(target=loop, daemon=True).start()
open("CONIN$").readline() if sys.argv[1] == "console" else sys.stdin.readline()
print("RETURNED")
"""


@pytest.mark.parametrize("wait", ["stdin", pytest.param("console", marks=[pytest.mark.needs_console, pytest.mark.skipif(
    _sys.platform != "win32", reason="CONIN$ is the Windows console")])])
def test_a_process_that_waits_at_its_own_keyboard_is_named_and_ended(tmp_path, wait):
    """PR 3324, 2026-12-25: the test itself stood at the keyboard, with no program below it that could be ended."""
    import subprocess
    with open(tmp_path / "out", "w+", encoding="utf-8") as out:
        p = subprocess.Popen([_sys.executable, "-c", BLOCKED, wait], stdin=subprocess.PIPE, stdout=out, stderr=out,
                             cwd=ROOT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            rc = p.wait(timeout=60)
        finally:
            p.kill()
            p.stdin.close()
            p.wait()
        out.seek(0)
        said = out.read()
    assert rc == 70 and "TEST-LIMIT: t.py::waits ran" in said and "its worker is ended" in said, said
    assert "RETURNED" not in said and "most recent call first" in said, said
    assert cihang.hung_node(said) is None               # no re-run of the whole shard for it


def test_only_the_waiting_test_fails_and_the_others_still_run(tmp_path):
    """The whole path with real xdist workers: the limit lives in the worker, so the controller and the rest go on."""
    pytest.importorskip("xdist")
    rc, out = _run_pytest(tmp_path, """
        import os
        def test_waits():
            os.read(os.pipe()[0], 1)
        def test_two():
            pass
        def test_three():
            pass
        """, "1000", "--stall-max=2", "-n", "1")
    assert rc == 1 and "TEST-LIMIT: test_x.py::test_waits ran" in out, out
    assert "crashed while running 'test_x.py::test_waits'" in out and "1 failed, 2 passed" in out, out


def test_a_test_that_returns_after_its_limit_has_failed(tmp_path):
    rc, out = _run_pytest(tmp_path, """
        import subprocess, sys, pytest
        def test_tolerates_the_end_of_its_program():
            subprocess.run([sys.executable, "-c", "import time; time.sleep(60)"])
        @pytest.mark.xfail
        def test_expected_to_fail():
            subprocess.run([sys.executable, "-c", "import time; time.sleep(60)"])
            assert False
        def test_next():
            pass
        """, "1000", "--stall-max=2")
    assert rc == 1 and "2 failed, 1 passed" in out, out
    assert "TEST-LIMIT: test_x.py::test_tolerates_the_end_of_its_program ran" in out, out


@pytest.mark.parametrize("worker, options, controller", [
    (False, {"numprocesses": 4, "tx": ["popen"] * 4}, True), (False, {"tx": ["popen"]}, True),
    (True, {"numprocesses": 4}, False), (False, {"numprocesses": 0, "tx": []}, False), (False, {}, False)])
def test_the_wall_limit_is_never_armed_in_the_controller(monkeypatch, worker, options, controller):
    """The children of the controller are the workers: a limit there would end every other test."""
    from fieldkit.method import cistall
    options = {"--stall-idle": 100, "--stall-max": 60, **options}
    config = _types.SimpleNamespace(getoption=lambda name, default=None: options.get(name, default))
    if worker:
        config.workerinput = {}
    monkeypatch.setattr(cistall, "_dog", None)
    monkeypatch.setattr(cistall.threading, "Thread", lambda **kw: _types.SimpleNamespace(start=lambda: None))
    cistall.pytest_configure(config)
    assert cistall.is_controller(config) is controller
    assert cistall._dog.limit == (0 if controller else 60)


def test_the_window_guards_own_cpu_is_no_progress(monkeypatch):
    """Why the idle watch slept for 89 minutes: the guard of tests/conftest.py used CPU while the test waited."""
    import threading
    from fieldkit.hog import flash
    from fieldkit.method import cistall
    stop = threading.Event()

    def busy(*a, **k):
        while not stop.is_set():
            sum(range(1000))
    guard = flash.Guard(os.getpid(), lambda pid: None, watcher=busy).__enter__()
    try:
        name = guard._thread.name
        times = [_types.SimpleNamespace(id=guard._thread.native_id, user_time=3.0, system_time=1.0),
                 _types.SimpleNamespace(id=-1, user_time=50.0, system_time=0.0)]
        monkeypatch.setattr(cistall.psutil, "Process", lambda *a: _types.SimpleNamespace(threads=lambda: times))
        monkeypatch.setattr(cistall, "cpu_seconds", lambda: 54.0)
        assert name == cistall.WINDOW_GUARD and cistall.work_seconds() == 50.0
    finally:
        stop.set()
        guard.__exit__()
    assert cistall.guard_seconds() == 0.0               # no guard, nothing to leave out


def test_over_limit_line_names_the_test():
    import io
    from fieldkit.method import cistall
    out = io.StringIO()
    cistall._over_limit("t.py::waits", 75, out=out, programs_of=lambda: [])
    assert "TEST-LIMIT: t.py::waits ran 75s, over its limit" in out.getvalue()


def test_the_signature_names_a_test_over_its_limit():
    from fieldkit.core.settings import load_yaml
    import re
    sigs = load_yaml((ROOT / "fieldkit" / "build" / "signatures" / "ci-gates.yaml").read_text(encoding="utf-8"))
    sig = next(s for s in sigs["signatures"] if s["id"] == "ci-test-over-its-own-limit")
    assert re.search(sig["pattern"], "TEST-LIMIT: tests/a.py::t ran 1200s, over its limit: its programs are ended")
    assert re.search(sig["pattern"], "ci-tests: shard 2/4 ended with no test report (timed out or killed); last: x")


def test_ci_tests_writes_no_receipt_without_a_report(tmp_path, monkeypatch, capsys):
    """The run was stopped at the wall: tests had passed, but no report was written (FileNotFoundError, PR 3324)."""
    import json
    monkeypatch.syspath_prepend(str(ROOT / ".github"))
    import ci_file_proof
    proof, picked = tmp_path / "proof" / "receipt.json", ["tests/test_cihang.py"]
    for name in ("GITHUB_ACTIONS", "FIELDKIT_REUSE_CI", "GITHUB_STEP_SUMMARY", "FIELDKIT_SKIP_NODES"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("FIELDKIT_TEST_EVIDENCE", str(proof))
    monkeypatch.setenv("FIELDKIT_NODES_OUT", "")        # _main sets it: monkeypatch puts the old value back
    monkeypatch.setattr(ci_file_proof, "context", lambda: {"tree": "t"})
    monkeypatch.setattr(ci, "selection", lambda *a, **k: (picked, "one file"))
    rc = [124]

    def stopped(cmd, tests, shard):
        (tmp_path / "fieldkit-nodes.json").write_text(json.dumps(
            {"passed": ["tests/test_cihang.py::test_x"], "failed": [], "planned": 2, "not_run": []}), encoding="utf-8")
        return rc[0]
    monkeypatch.setattr(ci, "run_checked", stopped)
    assert ci._main(["ci_tests.py", "BASE"]) == 124
    said = capsys.readouterr().out
    assert said.count("ended with no test report (timed out or killed)") == 1 and "Traceback" not in said, said
    assert not proof.exists()
    rc[0] = 0                                           # even a green exit code proves nothing without a report
    assert ci._main(["ci_tests.py", "BASE"]) != 0 and not proof.exists()


def test_the_stall_watch_goes_on_after_one_sample_raised():
    """G19.218: a sample that raised ended the watch thread for good, so a hung test was never named."""
    import io
    from fieldkit.method import cistall

    calls = []

    class Dog:
        def tick(self):
            calls.append(1)
            if len(calls) == 1:
                raise OSError("a process read failed")

    out = io.StringIO()
    cistall.watch(Dog(), 0, sleep=lambda s: None, rounds=3, out=out)
    assert len(calls) == 3
    assert out.getvalue().count("goes on") == 1
