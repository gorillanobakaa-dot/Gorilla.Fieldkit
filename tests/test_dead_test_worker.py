"""A test worker that died is seen and named, never waited for (2026-12-27, run 52077295182: a fake `ctypes` reached
the window watch thread, the worker overflowed its stack at 07:53, the last test ended at 08:06 and the test part sat
until its 89-minute wall at 09:20, printing "active" each minute)."""
import importlib.util
import inspect
import sys
import time
from contextlib import nullcontext
from pathlib import Path
from unittest import mock

import pytest

from fieldkit.core import contain, liveness
from fieldkit.hog import flash

spec = importlib.util.spec_from_file_location("ci_tests_dead", Path(__file__).resolve().parents[1] / ".github" / "ci_tests.py")
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)

LOG = """4 workers [5 items]
[gw1] [ 20%] PASSED tests/test_a.py::test_one
tests/test_a.py::test_two Windows fatal exception: stack overflow
[gw0] [ 40%] PASSED tests/test_a.py::test_three
"""
CMD = ["python", "-m", "pytest", "--stall-max=1200"]


def test_no_test_ended_for_longer_than_one_test_may_run_is_the_proof():
    assert ci.quiet_proof(1200 + ci.QUIET_GRACE_S, CMD, LOG) == "", "inside the limit of one test: it may still run"
    assert ci.quiet_proof(99999, ["python", "-m", "pytest"], LOG) == "", "no test limit known: never time alone"
    why = ci.quiet_proof(1200 + ci.QUIET_GRACE_S + 1, CMD, LOG)
    assert "one test may run 1200 s at most" in why and "a worker is gone" in why
    assert "2 of 5 tests ended" in why and "Windows fatal exception: stack overflow" in why
    assert "no crash line in the log" in ci.quiet_proof(5000, CMD, "4 workers [5 items]\n")


def test_the_test_part_says_no_new_line_and_asks_to_be_stopped_with_the_proof(monkeypatch, tmp_path, capsys):
    for name, value in (("GITHUB_ACTIONS", "true"), ("GITHUB_EVENT_NAME", "pull_request"),
                        ("RUNNER_TEMP", str(tmp_path)), ("RUNNER_OS", "fixture")):
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("FIELDKIT_STEP_BUDGET_S", raising=False)
    monkeypatch.setattr(liveness, "beacon", lambda *args: nullcontext(None))
    now, asked = [0.0], []

    def run(cmd, **kwargs):
        kwargs["stdout_path"].write_text(LOG, encoding="utf-8")
        kwargs["on_tick"]()                                  # the log grew: active
        asked.append(kwargs["stop"]())
        now[0] = 1200 + ci.QUIET_GRACE_S                     # as long as one test may run: still no proof
        asked.append(kwargs["stop"]())
        now[0] += 1
        kwargs["on_tick"]()
        asked.append(kwargs["stop"]())
        return contain.Outcome("stalled", 124, seconds=now[0], why=asked[-1])

    monkeypatch.setattr(contain, "run", run)
    assert ci.run_tests(CMD, ["tests/test_a.py"], "6/8", clock=lambda: now[0]) == 124
    out = capsys.readouterr().out
    assert asked[:2] == ["", ""] and "a worker is gone" in asked[2]
    assert "shard 6/8 active 0s" in out and "shard 6/8 NO NEW LINE for 1321s" in out
    assert "::error title=test part 6/8 held::NO TEST ENDED for 1321 s" in out


def test_a_container_run_is_stopped_on_the_callers_proof_and_says_it():
    started = time.monotonic()
    # the child ends by itself after 20 s: with the proof ignored (the proof row) this test fails in 20 s, not at a
    # 120 s deadline beside the proof runner's own limit (2026-12-27, proofs run 52096267314: the row was REFUSED)
    r = contain.run([sys.executable, "-c", "import time; time.sleep(20)"], deadline_s=60, stop=lambda: "the proof")
    assert (r.status, r.rc) == ("stalled", 124) and r.why.startswith("the proof: the container was stopped")
    assert time.monotonic() - started < 15
    assert contain.run([sys.executable, "-c", "print(1)"], deadline_s=120, stop=lambda: "").status == "ok"


def test_the_window_watch_never_meets_a_fake_ctypes(monkeypatch):
    assert "import ctypes" not in inspect.getsource(flash.visible), "looked up each call: a test's fake gets in"
    if sys.platform != "win32":
        pytest.skip("the window watch reads Windows only; the source line above is checked everywhere")
    import ctypes
    assert flash._user32()[2] is ctypes
    fake = mock.MagicMock()
    monkeypatch.setitem(sys.modules, "ctypes", fake)
    assert isinstance(flash.visible(), dict) and not fake.mock_calls
