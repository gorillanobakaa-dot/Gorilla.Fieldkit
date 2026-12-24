"""The leak guard (fieldkit/method/leakguard.py, hooked in tests/conftest.py) names a timer, a child process, an env
var, the folder or a signal handler a test leaves behind, and says nothing about a test that cleans up."""
import os
import signal
import subprocess
import sys
import time
import threading

import pytest

from fieldkit.method import leakguard


def test_a_clean_test_leaks_nothing():
    b = leakguard.snapshot()
    assert leakguard.leaks(b, grace_s=0) == []


def test_a_timer_a_child_and_an_env_var_left_behind_are_named(tmp_path, monkeypatch):
    b = leakguard.snapshot()
    t = threading.Timer(60, lambda: None)
    t.daemon = True
    t.start()
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    os.environ["FK_LEAK_PROBE"] = "1"
    monkeypatch.chdir(tmp_path)
    try:
        found = " | ".join(leakguard.leaks(b, grace_s=0))
    finally:
        t.cancel()
        p.kill()
        p.wait()
        os.environ.pop("FK_LEAK_PROBE", None)
    assert "timer" in found and "child process" in found
    assert "added environment variable FK_LEAK_PROBE" in found
    assert "current folder" in found


def test_a_changed_signal_handler_is_named():
    if threading.current_thread() is not threading.main_thread():
        pytest.skip("handlers are read on the main thread only")
    b = leakguard.snapshot()
    old = signal.signal(signal.SIGINT, lambda *a: None)
    try:
        assert any("SIGINT" in x for x in leakguard.leaks(b, grace_s=0))
    finally:
        signal.signal(signal.SIGINT, old)


def test_the_hook_is_wired_in_conftest():
    src = (__import__("pathlib").Path(__file__).parent / "conftest.py").read_text(encoding="utf-8")
    assert "def pytest_runtest_teardown" in src and "leakguard.leaks" in src


def test_the_watchdog_leaks_nothing_once_cancelled():
    from fieldkit import proc
    from fieldkit.method import dispatch
    b = leakguard.snapshot()
    dog = dispatch.arm_watchdog("leakguard-test", 300, die=lambda c: None)
    dog.cancel()
    proc.set_deadline(None)                                  # as dispatch.main does after cancel()
    assert leakguard.leaks(b, grace_s=1) == []


def test_a_time_limit_left_on_every_program_is_named_and_taken_off():
    """2026-12-24: the test above left 300 s behind. Five minutes later two tests of a batch of 17 merges went red, a
    different one each time: "timed out after 0 seconds"."""
    from fieldkit import proc
    b = leakguard.snapshot()
    proc.set_deadline(time.monotonic() + 300)
    try:
        assert any("time limit on every program" in x for x in leakguard.leaks(b, grace_s=0))
        assert proc._deadline is None, "the tests after it do not pay"
        assert leakguard.leaks(b, grace_s=0) == []
    finally:
        proc.set_deadline(None)


def test_pythons_own_multiprocessing_helpers_are_not_a_tests_child():
    from fieldkit.method import leakguard
    assert leakguard._HELPER.search("python -c from multiprocessing.resource_tracker import main;main(5)")
    assert leakguard._HELPER.search("python -c from multiprocessing.forkserver import main; main([], 1)")
    assert not leakguard._HELPER.search("python -c import time; time.sleep(30)")


def test_fieldkits_own_console_holder_is_not_a_tests_child_but_any_other_child_is(monkeypatch):
    # main went red on test_ghpr, then test_pycache (2026-12-21): the first test in a console-less worker that starts a
    # program makes fieldkit.proc's one hidden console, kept on purpose for the life of the process
    from fieldkit import proc
    b = leakguard.snapshot()
    import psutil
    # the holder starts a child of its own, as Windows starts conhost.exe under the hidden cmd.exe
    held = subprocess.Popen([sys.executable, "-c", "import subprocess, sys, time; "
                             "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); time.sleep(60)"])
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(61)"])
    monkeypatch.setattr(proc, "_holder", held)
    under = []
    try:
        for _ in range(100):
            under = psutil.Process(held.pid).children()
            if under:
                break
            time.sleep(0.05)
        found = " | ".join(leakguard.leaks(b, grace_s=0))
    finally:
        for k in under:
            try:
                k.kill()
            except psutil.Error:
                pass
        for p in (held, other):
            p.kill()
            p.wait()
    assert under, "the holder's child did not start"
    assert f"pid {held.pid} " not in found and f"pid {other.pid} " in found, found
    assert f"pid {under[0].pid} " not in found, found
