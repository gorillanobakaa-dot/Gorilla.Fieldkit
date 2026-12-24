"""2026-12-22: Windows lists an ended process while any program holds a handle to it, so a dead lock holder looked alive."""
import subprocess
import sys

from fieldkit.core import proc


def test_an_ended_process_has_no_birth_time_even_while_its_handle_is_held():
    child = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
    assert proc.create_time(child.pid)
    child.communicate(b"")                                  # the Popen object keeps the Windows handle open
    assert proc.create_time(child.pid) is None


def test_an_ended_process_has_no_creation_time(monkeypatch):
    import os
    import pytest
    from fieldkit.core import proc
    pytest.importorskip("psutil")
    monkeypatch.setattr(proc, "exited", lambda pid: False)
    assert proc._ct_psutil(os.getpid()) > 0
    monkeypatch.setattr(proc, "exited", lambda pid: True)
    assert proc._ct_psutil(os.getpid()) is None
