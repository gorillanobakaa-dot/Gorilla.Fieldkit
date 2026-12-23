"""The owner's STOP file is never the real one in a test, and a test that leaves one behind is named (2026-12-23)."""
import os
import subprocess
import sys
from pathlib import Path


def test_the_stop_file_of_a_test_run_is_not_the_persons_own():
    # asked of a new process: what a test (or a program it starts) gets with nothing replaced by hand
    r = subprocess.run([sys.executable, "-c", "from fieldkit.autopilot import hardlines; print(hardlines.STOP_FILE)"],
                       capture_output=True, text=True, check=True)
    stop = Path(r.stdout.strip()).resolve()
    assert stop.parent == Path(os.environ["FIELDKIT_AUTOPILOT_STATE"]).resolve()
    assert stop != (Path.home() / ".fieldkit" / "autopilot" / "STOP").resolve(), f"{stop} is the person's own STOP file"


def test_a_stop_file_left_behind_is_seen_once_and_goes():
    import conftest
    assert conftest._stop_file_left() is False
    Path(conftest._STOP_LEFT).write_text("left", encoding="utf-8")
    assert conftest._stop_file_left() is True, "the test that left it is the one that fails"
    assert not os.path.exists(conftest._STOP_LEFT) and conftest._stop_file_left() is False
