# Version: 1.0.0 · updated 26-12-24-20-05
"""Put a new wheel in the place of the running one in one step (`editable.wheel` calls this first).

2026-12-24 19:48: during the automatic update `fieldkit` was "command not found" for some twenty seconds. pip takes
the old copy out first and only then writes the 3,000 files of the new one; on an old disk that is minutes, and every
hook that starts in between fails. Here pip builds the new copy in a folder beside the old one while the old one goes
on working; the new one must import; then the two change places by renaming.
"""
import contextlib
import os
import shutil
import sys
import time
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.core import nowindow

STAGE = "fieldkit-next"
KEPT = ("fk.exe", "fieldkit.exe", "pfind.exe", "fk", "fieldkit", "pfind")
TRIES, PAUSE_S = 20, 0.1          # a scanner or a starting program holds a file for a moment


def _scripts(info):
    """The launcher files one install wrote, as its RECORD names them (relative to site-packages)."""
    lines = (Path(info) / "RECORD").read_text(encoding="utf-8").splitlines()
    return [x.split(",")[0] for x in lines if x.startswith("../")]


def _move(src, dst):
    for left in range(TRIES, 0, -1):
        try:
            os.rename(src, dst)
            return
        except OSError:
            if left == 1:
                raise
            time.sleep(PAUSE_S)


def _held(launcher, aside):
    """Where the launcher in use goes. Windows lets a running .exe be renamed, never deleted or overwritten, and a long
    wait keeps one running for hours: the first NAME.held, NAME.held2, ... that is free or can be freed."""
    if sys.platform != "win32":
        return aside / launcher.name
    for n in ("", *range(2, 10)):
        p = launcher.with_name(f"{launcher.name}.held{n}")
        with contextlib.suppress(OSError):
            p.unlink(missing_ok=True)
            return p
    raise OSError(f"nine old copies of {launcher.name} are still running")


def _pairs(site, old, new, stage):
    """-> [(in use, new or None, where the used one goes)]: the package, its record, and each launcher."""
    root, aside = new.parent, stage / "old"
    aside.mkdir()
    rows = [(site / "fieldkit", root / "fieldkit", aside / "fieldkit"),
            *((d, None, aside / d.name) for d in old if d.name != new.name),
            (site / new.name, new, aside / new.name)]
    fresh = _scripts(new)
    for s in fresh:
        there = Path(os.path.normpath(site / s))
        rows.append((there, Path(os.path.normpath(root / s)), _held(there, aside)))
    for s in {s for d in old for s in _scripts(d)} - set(fresh):
        if Path(s).name in KEPT:              # G19.238: a record without fk, fieldkit or pfind never takes them away
            continue
        there = Path(os.path.normpath(site / s))
        rows.append((there, None, _held(there, aside)))
    return rows


def swap(rows):
    """All of `rows` change places, or none: a step that fails puts every earlier one back and raises."""
    done = []
    try:
        for used, new, aside in rows:
            if used.exists():
                _move(used, aside)
                done.append((aside, used))
            if new is not None:
                _move(new, used)
                done.append((used, new))
    except OSError:
        for now, before in reversed(done):
            with contextlib.suppress(OSError):        # one that will not go back does not keep the others away;
                _move(now, before)                    # the caller then lets pip write the whole copy again
        raise


def _build(src, stage, old, run):
    """pip writes the new copy into `stage`, and it is started once. -> (its .dist-info, "") or (None, why not)."""
    r = run(nowindow.pip("install", "--no-deps", "--no-cache-dir", "--ignore-installed", "--disable-pip-version-check",
                         "-q", "--prefix", str(stage), str(src)),
            capture_output=True, text=True, timeout=900)  # waiter: pip's own build; the old copy goes on working
    new = next(iter(stage.rglob("fieldkit-*.dist-info")), None)
    if r.returncode or new is None:
        return None, "pip could not build the new copy beside the old one"
    if {s.rpartition("/")[0] for s in _scripts(new)} != {s.rpartition("/")[0] for d in old for s in _scripts(d)}:
        return None, "this Python keeps its commands elsewhere"
    r = run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); import fieldkit.cli",
             str(new.parent)], capture_output=True, text=True, timeout=120)  # waiter: one import, no work of its own
    if r.returncode:
        return None, "the new copy does not start"
    return new, ""


def restore_launchers(scripts, names=KEPT):
    """G19.238: a launcher that is missing while its NAME.held copy lies beside it is copied back under its own name.
    -> the names put back (one line each is printed by the caller). Nothing is deleted."""
    back = []
    for name in dict.fromkeys(names):
        exe, held = Path(scripts) / name, Path(scripts) / (name + ".held")
        if not exe.exists() and held.is_file():
            shutil.copy2(held, exe)
            back.append(name)
    return back


def install(src, site=None, run=fkproc.run):
    """-> "" when the new copy is in place, else why this way was not taken (the caller then lets pip do it in place)."""
    if site is None:
        from fieldkit.core import installed
        site = next((c.parent for c in installed._site_copies() if c.name == "fieldkit"), None)
    old = sorted(Path(site).glob("fieldkit-*.dist-info")) if site else []
    if not old:
        return "no wheel is installed yet"
    site, stage = Path(site), Path(site).parent / STAGE
    shutil.rmtree(stage, ignore_errors=True)           # what an update stopped halfway left
    try:
        new, why = _build(src, stage, old, run)
        if new:
            swap(_pairs(site, old, new, stage))
            back = restore_launchers(site.parent / "Scripts" if sys.platform == "win32" else site.parent / "bin")
            if back:
                print(f"fieldkit: put back {', '.join(back)} from its held copy", file=sys.stderr)
        return why
    except OSError as e:
        return f"{type(e).__name__}: {e}"
    finally:
        shutil.rmtree(stage, ignore_errors=True)
