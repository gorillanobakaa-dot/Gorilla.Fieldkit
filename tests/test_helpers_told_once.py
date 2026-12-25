"""G19.135: `fieldkit hog check` says once which helper programs are missing; the list of tools names the new ones."""

import sys

import pytest

from fieldkit import hog
from fieldkit.who import answers


@pytest.fixture(autouse=True)
def _state(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_HOG_DIR", str(tmp_path / "hog"))
    monkeypatch.setattr(sys, "platform", "win32")


def _tools(*gone):
    return lambda cfg=None: {"tools": [{"tool": t, "state": "missing"} for t in gone], "next": ["fieldkit who tools install"]}


def test_missing_helpers_are_told_once(monkeypatch):
    monkeypatch.setattr(answers, "tools", _tools("rammap", "vmmap"))
    first = hog.helpers_missing_once()
    assert first and "rammap, vmmap" in first[0]["line"] and first[0]["severity"] == "ok"
    assert hog.helpers_missing_once() == []                       # the second run is silent
    monkeypatch.setattr(answers, "tools", _tools("rammap"))
    assert hog.helpers_missing_once()                             # a changed list is told again


def test_nothing_missing_says_nothing(monkeypatch):
    monkeypatch.setattr(answers, "tools", _tools())
    assert hog.helpers_missing_once() == []


def test_the_tool_list_names_the_five_new_programs():
    cfg = answers.config()
    for name in ("pslist", "rammap", "vmmap", "coreinfo", "procmon"):
        assert cfg["tools"][name]["exe"] and cfg["tools"][name]["answers"]
