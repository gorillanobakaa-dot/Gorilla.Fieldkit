"""What every command pays before it does anything: the system's name (core/host.py, 2026-12-30)."""
import platform
import sys
from types import SimpleNamespace

import pytest

from fieldkit.core import host


@pytest.fixture(autouse=True)
def fresh():
    host.host.cache_clear()
    yield
    host.host.cache_clear()


def _windows(monkeypatch, build=26200, product_type=1, major=10):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "getwindowsversion", lambda: SimpleNamespace(major=major, build=build, product_type=product_type), raising=False)
    monkeypatch.setenv("PROCESSOR_ARCHITECTURE", "AMD64")
    monkeypatch.delenv("PROCESSOR_ARCHITEW6432", raising=False)


def test_the_name_of_a_home_windows_starts_no_heavy_service(monkeypatch):
    """`platform.system()` asks WMI: 3.5 MB and 40 ms at the start of every fieldkit command, for what Python knows."""
    def asked():
        raise AssertionError("the WMI service was asked")
    _windows(monkeypatch)
    for name in ("system", "release", "machine"):
        monkeypatch.setattr(platform, name, asked)
    h = host.host()
    assert (h["system"], h["release"], h["machine"], h["is_windows"]) == ("Windows", "11", "AMD64", True)
    host.host.cache_clear()
    _windows(monkeypatch, build=19045)
    assert host.host()["release"] == "10"


@pytest.mark.parametrize("other", [{"product_type": 3}, {"major": 6}])
def test_a_server_or_an_older_windows_is_asked_as_before(monkeypatch, other):
    _windows(monkeypatch, **other)
    monkeypatch.setattr(platform, "release", lambda: "its own name")
    monkeypatch.setattr(platform, "machine", lambda: "AMD64")
    assert host.host()["release"] == "its own name"


def test_the_answers_are_the_ones_the_long_way_gives():
    h = host.host()
    assert (h["system"], h["release"], h["machine"]) == (platform.system(), platform.release(), platform.machine())
