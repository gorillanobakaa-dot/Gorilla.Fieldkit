"""An update builds the new copy beside the old one and changes places by renaming: the command is never gone
(2026-12-24 19:48: "fieldkit: command not found" for about 20 seconds at each update)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from fieldkit.core import editable, wheelswap


def _copy(root, version, words, scripts=("fk.exe", "fieldkit.exe")):
    site = root / "Lib" / "site-packages"
    info = site / f"fieldkit-{version}.dist-info"
    for d in (site / "fieldkit", info, root / "Scripts"):
        d.mkdir(parents=True)
    (site / "fieldkit" / "cli.py").write_text(words, encoding="utf-8")
    (info / "RECORD").write_text("".join(f"../../Scripts/{n},,\n" for n in scripts) + "fieldkit/cli.py,,\n", encoding="utf-8")
    for n in scripts:
        (root / "Scripts" / n).write_text(words, encoding="utf-8")
    return site


def _run(site, build=0, starts=0, make=None):
    def run(argv, **kw):
        assert (site / "fieldkit" / "cli.py").read_text(encoding="utf-8") == "old", "the old copy works meanwhile"
        assert (site.parents[1] / "Scripts" / "fk.exe").read_text(encoding="utf-8") == "old"
        if "pip" in argv:
            assert "--ignore-installed" in argv, "else pip removes the old copy first"
            if not build:
                (make or (lambda p: _copy(p, "2", "new")))(Path(argv[argv.index("--prefix") + 1]))
            return subprocess.CompletedProcess(argv, build, "", "")
        return subprocess.CompletedProcess(argv, starts, "", "")
    return run


@pytest.mark.parametrize("commit, starts, force, built", [
    ("abc", 0, False, 0), ("abc", 0, True, 1), ("old", 0, False, 1), ("abc", 1, False, 1)])
def test_one_update_is_installed_once(tmp_path, monkeypatch, commit, starts, force, built):
    """A session that waited its turn, or a step after the update, finds the copy level and leaves it alone."""
    stamp, puts = tmp_path / "s.json", []
    stamp.write_text(json.dumps({"source": str(tmp_path), "commit": commit, "python": sys.executable}), encoding="utf-8")
    monkeypatch.setattr(editable, "_commit", lambda *a: "abc")
    monkeypatch.setattr(editable, "_put", lambda *a: puts.append(1) or subprocess.CompletedProcess([], 0, "", ""))
    run = lambda argv, **k: subprocess.CompletedProcess(argv, starts, "x/site-packages/fieldkit/__init__.py", "")
    assert editable.wheel(tmp_path, run=run, stamp=stamp, scripts=tmp_path, force=force) == 0
    assert len(puts) == built and json.loads(stamp.read_text(encoding="utf-8"))["commit"] == "abc"


def _words(site):
    root = site.parents[1]
    return [(site / "fieldkit" / "cli.py").read_text(encoding="utf-8"),
            *((root / "Scripts" / n).read_text(encoding="utf-8") for n in ("fk.exe", "fieldkit.exe")),
            *(d.name for d in site.glob("*.dist-info"))]


OLD, NEW = ["old"] * 3 + ["fieldkit-1.dist-info"], ["new"] * 3 + ["fieldkit-2.dist-info"]


def test_the_new_copy_takes_the_place_and_nothing_is_left_over(tmp_path):
    site = _copy(tmp_path, "1", "old")
    assert wheelswap.install("src", site=site, run=_run(site)) == ""
    assert _words(site) == NEW and [p.name for p in site.parent.iterdir()] == ["site-packages"]


def test_the_same_version_is_replaced_too(tmp_path):
    site = _copy(tmp_path, "2", "old")
    assert wheelswap.install("src", site=site, run=_run(site)) == "" and _words(site) == NEW


def test_a_launcher_the_new_version_dropped_goes(tmp_path):
    site = _copy(tmp_path, "1", "old", scripts=("fk.exe", "fieldkit.exe", "gone.exe"))
    assert wheelswap.install("src", site=site, run=_run(site)) == ""
    assert not (tmp_path / "Scripts" / "gone.exe").exists()


def test_a_new_record_without_launchers_leaves_every_launcher_in_place(tmp_path):
    site = _copy(tmp_path, "1", "old", scripts=("fk.exe", "fieldkit.exe", "pfind.exe"))
    (tmp_path / "stage").mkdir()
    rows = wheelswap._pairs(site, [site / "fieldkit-1.dist-info"], _copy(tmp_path / "n", "2", "new", scripts=()).parent / "site-packages" / "fieldkit-2.dist-info", tmp_path / "stage")
    named = {r[0].name for r in rows}
    assert not named & {"fk.exe", "fieldkit.exe", "pfind.exe"}


@pytest.mark.parametrize("how,word", [({"build": 1}, "could not build"), ({"starts": 1}, "does not start"),
                                      ({"make": lambda p: _copy(p, "2", "new", scripts=())}, "elsewhere")])
def test_a_new_copy_that_is_no_good_leaves_the_old_one(tmp_path, how, word):
    site = _copy(tmp_path, "1", "old")
    assert word in wheelswap.install("src", site=site, run=_run(site, **how))
    assert _words(site) == OLD


def test_a_step_that_fails_puts_everything_back(tmp_path, monkeypatch):
    site, real = _copy(tmp_path, "1", "old"), wheelswap.os.rename

    def held(a, b):
        if Path(b).name == "fieldkit.exe" and "fieldkit-next" in str(a) and Path(a).parent.name != "old":
            raise PermissionError("held by a scanner")
        real(a, b)
    monkeypatch.setattr(wheelswap.os, "rename", held)
    monkeypatch.setattr(wheelswap, "PAUSE_S", 0)
    assert "held by a scanner" in wheelswap.install("src", site=site, run=_run(site))
    assert _words(site) == OLD


def test_one_file_that_will_not_go_back_does_not_keep_the_others_away(tmp_path, monkeypatch):
    names, real = "abc", wheelswap.os.rename
    for n in names:
        (tmp_path / n).write_text("old", encoding="utf-8")
        (tmp_path / f"new-{n}").write_text("new", encoding="utf-8")

    def stuck(a, b):
        if Path(a).name == "new-c" or (Path(a).name, Path(b).name) == ("aside-b", "b"):
            raise PermissionError("held")
        real(a, b)
    monkeypatch.setattr(wheelswap.os, "rename", stuck)
    monkeypatch.setattr(wheelswap, "PAUSE_S", 0)
    with pytest.raises(PermissionError):
        wheelswap.swap([(tmp_path / n, tmp_path / f"new-{n}", tmp_path / f"aside-{n}") for n in names])
    assert [(tmp_path / n).is_file() and (tmp_path / n).read_text(encoding="utf-8") for n in names] == ["old", False, "old"]


def test_a_file_held_for_a_moment_is_tried_again(tmp_path, monkeypatch):
    site, real, tries = _copy(tmp_path, "1", "old"), wheelswap.os.rename, []

    def held(a, b):
        tries.append(b)
        if len(tries) < 3:
            raise PermissionError("held for a moment")
        real(a, b)
    monkeypatch.setattr(wheelswap.os, "rename", held)
    monkeypatch.setattr(wheelswap, "PAUSE_S", 0)
    assert wheelswap.install("src", site=site, run=_run(site)) == "" and _words(site) == NEW


def test_no_wheel_yet_is_said(tmp_path):
    assert "no wheel" in wheelswap.install("src", site=tmp_path, run=None)


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to delete a running .exe")
def test_an_old_launcher_still_running_from_the_update_before_does_not_stop_this_one(tmp_path):
    site, held = _copy(tmp_path, "1", "old"), tmp_path / "Scripts" / "fk.exe.held"
    held.write_text("still running", encoding="utf-8")
    with held.open("rb"):                              # an open handle refuses the delete, as a running program does
        assert wheelswap.install("src", site=site, run=_run(site)) == ""
    assert _words(site) == NEW and (tmp_path / "Scripts" / "fk.exe.held2").exists()


def test_the_rebuild_takes_the_swap_and_says_when_it_could_not(tmp_path, monkeypatch, capsys):
    ran = []
    monkeypatch.setattr(editable.fkproc, "run", lambda argv, **kw: ran.append(argv) or subprocess.CompletedProcess(argv, 0, "abc\n", ""))
    monkeypatch.setattr(editable, "_park_launchers", lambda scripts=None: [])
    for why in ("", "the new copy does not start"):
        ran.clear()
        monkeypatch.setattr(editable.wheelswap, "install", lambda src, w=why: w)
        assert editable.wheel(tmp_path, run=editable.fkproc.run, stamp=tmp_path / "s.json") == 0
        assert any("pip" in a for a in ran) == bool(why)
        assert (why or "never") in capsys.readouterr().out or not why


def test_a_missing_launcher_with_a_held_copy_beside_it_is_put_back(tmp_path):
    """G19.238: fk gone while fk.exe.held is there is copied back under its own name; a present one is not touched."""
    scripts = tmp_path / "Scripts"
    scripts.mkdir()
    (scripts / "fk.exe.held").write_bytes(b"fk")
    (scripts / "fieldkit.exe").write_bytes(b"live")
    assert wheelswap.restore_launchers(scripts, names=("fk.exe", "fieldkit.exe")) == ["fk.exe"]
    assert (scripts / "fk.exe").read_bytes() == b"fk"
    assert (scripts / "fieldkit.exe").read_bytes() == b"live"
    assert (scripts / "fk.exe.held").exists()


def test_a_launcher_with_no_held_copy_is_not_invented(tmp_path):
    assert wheelswap.restore_launchers(tmp_path, names=("pfind.exe",)) == []
    assert not (tmp_path / "pfind.exe").exists()
