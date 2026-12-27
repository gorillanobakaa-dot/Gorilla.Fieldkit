"""G14.69: a TUI stopped by PID leaves mouse/focus reporting on; the stop path writes the modes-off sequence."""
import io
import os
import sys

import pytest

from fieldkit.core import termreset


def test_reset_turns_off_every_reporting_mode():
    for m in (1000, 1003, 1004, 1006, 1015, 2004):
        assert f"\x1b[?{m}l" in termreset.RESET
    assert "h\x1b" not in termreset.RESET.replace("\x1b[?25h", "")


class _Ctx:
    buf = None

    def __init__(self, *_a, **_k):
        _Ctx.buf = io.StringIO()

    def __enter__(self):
        return _Ctx.buf

    def __exit__(self, *a):
        return False


def test_restore_writes_reset_to_recorded_tty():
    assert termreset.restore({"tty": "/dev/pts/9"}, opener=_Ctx) is True
    assert _Ctx.buf.getvalue() == termreset.RESET


def test_restore_nothing_recorded_is_false():
    assert termreset.restore({}) is False


def test_restore_unreachable_is_false_not_raise():
    def bad(*_a, **_k):
        raise OSError("gone")
    assert termreset.restore({"tty": "/dev/pts/9"}, opener=bad) is False


@pytest.mark.skipif(sys.platform == "win32", reason="symlinked /proc layout")
def test_tty_of_reads_fd_link(tmp_path):
    fd = tmp_path / "42" / "fd"
    fd.mkdir(parents=True)
    os.symlink("/dev/pts/3", fd / "1")
    assert termreset.linux_tty_of(42, proc=str(tmp_path)) == "/dev/pts/3"
    assert termreset.capture(42, proc=str(tmp_path)) == {"tty": "/dev/pts/3"}


def test_liveness_stop_pid_calls_restore(monkeypatch):
    from fieldkit.core import liveness
    calls = []
    monkeypatch.setattr(termreset, "capture", lambda pid: {"tty": "/dev/pts/1"})
    monkeypatch.setattr(termreset, "restore", lambda w, survivors=(): calls.append(w) or True)

    class P:
        def children(self, recursive=True):
            return []

        def ppid(self):
            return 1

        def kill(self):
            pass

    monkeypatch.setattr(liveness, "_foreign", lambda p: False)
    monkeypatch.setattr(liveness.contain.psutil, "Process", lambda pid: P())
    from fieldkit import proc
    monkeypatch.setattr(proc, "tree", lambda pid: [P()])      # the tree reader too (G19.206): never the real program 123
    ok, _ = liveness.stop_pid(123, 1.0, same=lambda *a: True)
    assert ok and calls == [{"tty": "/dev/pts/1"}]
