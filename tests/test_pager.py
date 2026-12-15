"""The pager never waits for a key that nobody can press (2026-12-15: the merge train stopped for 3 h)."""
import os

from fieldkit import pager
from fieldkit.method import batchwatch


def test_the_null_device_is_not_a_person_s_screen():
    """Windows says NUL isatty(); a detached `ship batch run` waited at --More-- and no PR merged by the train."""
    with open(os.devnull, "w") as nul:
        assert pager.is_terminal(nul) is False


def test_a_detached_batch_run_never_pages(monkeypatch, tmp_path):
    seen = {}

    class P:
        pid = 1

    monkeypatch.setattr(batchwatch.fkproc, "Popen", lambda argv, **kw: seen.update(kw) or P())
    monkeypatch.setattr(batchwatch, "_dir", lambda: tmp_path)
    assert batchwatch.start(str(tmp_path))["ok"]
    assert seen["env"]["FIELDKIT_BUDGET"] == "off"
