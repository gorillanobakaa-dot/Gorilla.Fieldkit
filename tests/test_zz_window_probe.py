import importlib.util
import os
import threading
from pathlib import Path

import pytest


@pytest.mark.opens_window("probe")
def test_probe(windows_opened, monkeypatch):
    spec = importlib.util.spec_from_file_location("window_probe", Path(__file__).resolve().parents[1] / ".github" / "e2e" / "window_probe.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    print("me", os.getpid(), [t.name for t in threading.enumerate()])
    m.look("as the tests run", dict(os.environ))
    print("  guard events", windows_opened())
    real = "C:/Users/" + os.environ["USERNAME"]
    m.look("with the real home folder", dict(os.environ, USERPROFILE=real, HOME=real))
    print("  guard events", windows_opened())
