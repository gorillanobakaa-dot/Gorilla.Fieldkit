"""The leak guard (fieldkit/method/leakguard.py, hooked in tests/conftest.py) names a timer, a child process, an env
var, the folder or a signal handler a test leaves behind, and says nothing about a test that cleans up."""
import os
import signal
import subprocess
import sys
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
    from fieldkit.method import dispatch
    b = leakguard.snapshot()
    dog = dispatch.arm_watchdog("leakguard-test", 300, die=lambda c: None)
    dog.cancel()
    assert leakguard.leaks(b, grace_s=1) == []


def test_pythons_own_multiprocessing_helpers_are_not_a_tests_child():
    from fieldkit.method import leakguard
    assert leakguard._HELPER.search("python -c from multiprocessing.resource_tracker import main;main(5)")
    assert leakguard._HELPER.search("python -c from multiprocessing.forkserver import main; main([], 1)")
    assert not leakguard._HELPER.search("python -c import time; time.sleep(30)")
