"""G11.18: fk never vanishes during a sync, update or runtime repair."""
import os
import subprocess
import threading
import time

import pytest

from fieldkit.core import editable, launcher_guard as lg


def test_second_repair_waits_and_says_so(tmp_path):
    lock = tmp_path / "l"
    said, order = [], []
    with lg.repair_lock(lock, say=said.append):
        def second():
            with lg.repair_lock(lock, say=said.append, poll=0.01):
                order.append("second")
        t = threading.Thread(target=second)
        t.start()
        time.sleep(0.2)
        order.append("first-done")
    t.join(5)
    assert order == ["first-done", "second"] and len(said) == 1 and "waiting" in said[0]


def test_launcher_exists_at_every_step_and_after_a_stop(tmp_path):
    exe = tmp_path / lg.LAUNCHERS[0]
    exe.write_text("old")
    with pytest.raises(RuntimeError):
        with lg.keep_launchers(tmp_path):
            assert exe.read_text() == "old"          # a copy holds the name
            exe.unlink()                             # pip's uninstall step
            raise RuntimeError("stopped halfway")
    assert exe.read_text() == "old"                  # the old launcher is back and works


def test_g19_238_a_launcher_that_cannot_come_back_is_named(tmp_path, monkeypatch, capsys):
    exe = tmp_path / lg.LAUNCHERS[0]
    exe.write_text("old")
    real_replace = os.replace

    def replace(src, dst):
        if str(dst) == str(exe) and str(src).endswith(".held"):
            raise PermissionError("locked")       # the put-back fails
        return real_replace(src, dst)
    monkeypatch.setattr(lg.os, "replace", replace)
    with lg.keep_launchers(tmp_path):
        exe.unlink()
    err = capsys.readouterr().err
    assert exe.name in err and "copy" in err      # the missing launcher is named with the copy to restore it


def test_wheel_keeps_fk_while_pip_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_REPAIR_LOCK", str(tmp_path / "lock"))
    exe = tmp_path / "fk.exe"
    exe.write_text("old")
    seen = []

    def run(cmd, **kw):
        if "pip" in cmd:                      # only pip rewrites the launcher; git's questions leave it alone
            seen.append(exe.exists())
            exe.unlink()
            exe.write_text("new")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    editable.wheel(src=tmp_path, run=run, stamp=tmp_path / "s.json", scripts=tmp_path)
    assert seen == [True] and exe.read_text() == "new"


def test_doctor_fails_when_launcher_folder_missing_from_path(tmp_path):
    bad = lg.path_problem(tmp_path, read_path=lambda: "/usr/bin", platform="linux")
    assert "not found on the PATH" in bad and "Fix:" in bad
    assert lg.path_problem(tmp_path, read_path=lambda: f"/usr/bin{os.pathsep}{tmp_path}", platform="linux") == ""
