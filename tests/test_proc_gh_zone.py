"""A `gh` child on Windows is told its time zone, so it does not start `tzutil` to ask (measured 2026-12-25: 19 extra
programs for 5 reads, none with TZ set). Other programs and other systems are left as they are."""
import os

from fieldkit import proc as fkproc

GH = (["gh", "pr", "list"],)


def test_a_gh_child_on_windows_is_told_the_time_zone(monkeypatch):
    monkeypatch.delenv("TZ", raising=False)
    kw = fkproc._zoned({"capture_output": True}, GH, platform="win32")
    assert kw["env"]["TZ"] == fkproc.GH_ZONE == "UTC" and kw["capture_output"] is True
    assert kw["env"]["PATH"] == os.environ["PATH"], "the rest of the environment is handed on"
    mine = fkproc._zoned({"env": {"A": "1"}}, GH, platform="win32")["env"]
    assert mine == {"A": "1", "TZ": "UTC"}, "the caller's own environment is kept, with the zone added"


def test_a_zone_somebody_chose_is_kept(monkeypatch):
    monkeypatch.delenv("TZ", raising=False)
    kw = {"env": {"TZ": "Europe/Bucharest"}}
    assert fkproc._zoned(kw, GH, platform="win32") is kw
    monkeypatch.setenv("TZ", "Europe/London")
    assert fkproc._zoned({}, GH, platform="win32") == {}, "the person's own TZ is inherited, not replaced"


def test_other_programs_and_other_systems_are_left_alone(monkeypatch):
    monkeypatch.delenv("TZ", raising=False)
    assert fkproc._zoned({}, (["git", "status"],), platform="win32") == {}
    assert fkproc._zoned({}, GH, platform="linux") == {}
    assert fkproc._zoned({}, (), platform="win32") == {}


def test_every_start_passes_the_zone_step(monkeypatch):
    seen = []
    monkeypatch.setattr(fkproc, "_zoned", lambda kw, args=(): seen.append(args) or {**kw, "marked": 1})
    kw = fkproc._prepare({"creationflags": fkproc.CREATE_NEW_CONSOLE}, GH)
    assert seen == [GH] and kw["marked"] == 1
