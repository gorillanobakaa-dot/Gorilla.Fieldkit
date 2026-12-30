# Version: 1.2.0 · updated 26-12-11-15-50
"""Does the `fk` / `fieldkit` command import the code of this checkout? (`fieldkit doctor`, `doctor --install`).

2026-12-01: after `git switch` in the main checkout, `fk.exe man push` said "no short name 'man'" while
`python -m fieldkit.aliases man push` worked, until `pip install -e . --no-deps` was run again. `python -m` and
`python -c` import from the current folder, so they never show which folder the installed command imports: only the
editable finder in site-packages decides that. So a fresh Python is asked from an empty folder.

Stale = it imports from a folder other than the main checkout, whose commit is neither the main checkout's nor
origin/main's (a separate installed copy that is level, `fieldkit installed`, is fine).

2026-12-10 (inbox 415, G10.2): an agent in a sandbox (the Antigravity Windows sandbox) got WinError 5 because the
editable install sends every `import fieldkit` to the checkout folder, which the sandbox may not read. The fix keeps
the sandbox whole and widens no permission: Fieldkit installed as a wheel (a copy in site-packages, read with Python
itself). `sandboxed` names that cause in `fieldkit doctor`; `fieldkit doctor --wheel` installs the wheel (install.ps1
-Wheel, install.sh --wheel); a wheel is judged level by the commit stamped at install time. Windows and Linux alike.
2026-12-11 (owner approved): both installers put Fieldkit in through `install` below, which takes the wheel without
a question where Antigravity is.
"""
import contextlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

from fieldkit import proc as fkproc
from fieldkit.core import nowindow, wheelfiles, wheelswap

ROOT = Path(__file__).resolve().parents[2]


def main_checkout(root=ROOT):
    """-> the repository's main checkout for `root` (itself, or the owner of a linked worktree); None without git."""
    git = Path(root) / ".git"
    if git.is_dir():
        return Path(root)
    if not git.is_file():
        return None
    gitdir = Path(git.read_text(encoding="utf-8").partition("gitdir:")[2].strip())    # MAIN/.git/worktrees/NAME
    return gitdir.parents[2] if gitdir.parent.name == "worktrees" else None


_FRESH = {}


def fresh_import(run=fkproc.run):
    """-> the finished `import fieldkit` of a fresh Python in an empty folder (no PYTHONPATH). One per process for the
    real runner: `stale` and `sandboxed` both read it, so `fieldkit doctor` starts one Python, not two (G10.2)."""
    if run is fkproc.run and sys.executable in _FRESH:
        return _FRESH[sys.executable]
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    with tempfile.TemporaryDirectory() as empty:
        r = run([sys.executable, "-P", "-c", "import fieldkit; print(fieldkit.__file__)"], cwd=empty, env=env,
                capture_output=True, text=True, timeout=60)
    if run is fkproc.run:
        _FRESH[sys.executable] = r
    return r


def imported_from(run=fkproc.run):
    """-> the folder an installed command imports `fieldkit` from, or None when it is not installed."""
    r = fresh_import(run)
    out = (r.stdout or "").strip()
    return Path(out).parents[1] if r.returncode == 0 and out else None


def _commit(folder, ref, run):
    if not (Path(folder) / ".git").exists():
        return None
    r = run(["git", "-C", str(folder), "rev-parse", "--verify", "--quiet", ref], capture_output=True, text=True,
            timeout=60)
    return (r.stdout or "").strip() or None


def stale(root=ROOT, found=None, run=fkproc.run, mode=None, stamp=None):
    """-> a doctor row when the installed command runs other, different code; None when it is fine or unknowable."""
    main = main_checkout(root)
    if main is None:
        return _lost_checkout(found, mode, stamp)
    kind = (mode or ((None, None) if found else install_mode()))[0]
    if kind == "wheel":                       # a copy in site-packages: level when it was built from a level commit
        built = (stamp if stamp is not None else read_stamp()).get("commit")
        if built and built in (_commit(main, "HEAD", run), _commit(main, "refs/remotes/origin/main", run)):
            return None
        return _other_wheel(built, main, stamp)
    used = found or imported_from(run)
    if used is None or os.path.samefile(used, main):
        return None
    theirs = _commit(used, "HEAD", run)
    if theirs and theirs in (_commit(main, "HEAD", run), _commit(main, "refs/remotes/origin/main", run)):
        return None
    return {"kind": "install", "name": "fk-command", "ok": False,
            "detail": f"fk and fieldkit run old or other code from {used}, not {main}",
            "install": f'"{sys.executable}" -m pip install --no-deps -e "{main}"'}


def _other_wheel(built, main, stamp=None):
    """The doctor's row for a wheel built from another commit than `main`'s; it also says when the stamp's folder is gone."""
    gone = stamp_gone(stamp)
    return {"kind": "install", "name": "fk-command", "ok": False,
            "detail": f"fk and fieldkit run a wheel built from {built or 'an unknown commit'}, not {main}'s"
                      + (f"; its stamp names a folder that is gone ({gone})" if gone else ""),
            "install": wheel_command(main), "mode": "wheel"}


def _lost_checkout(found=None, mode=None, stamp=None):
    """Asked by the wheel itself (no checkout beside the code): the doctor's row when its stamp names a folder that is
    gone. 2026-12-27: nothing said so; three `fieldkit rules` commands crashed and the cause was found by hand.
    `found` (a caller that names the code's folder itself) is not this computer's install: no row."""
    gone = None if found else (stamp_gone(stamp) if (mode or install_mode())[0] == "wheel" else None)
    if not gone:
        return None
    from .rulesroot import has_rules, rules_root
    src = rules_root(stamp={})
    return {"kind": "install", "name": "fk-command", "ok": False,
            "detail": f"the install stamp names a folder that is gone ({gone}): this copy no longer knows the folder "
                      "it was built from, and an update does not rebuild it",
            "install": wheel_command(src) if has_rules(src) else "run the installer again (install.ps1 or install.sh)",
            "mode": "wheel"}


def _behind(folder, want, run):
    """-> how many commits of `want` the folder's HEAD lacks; None when it carries work `want` has not (a job's
    branch is never a source) or git cannot say."""
    if not (Path(folder) / ".git").exists():
        return None
    try:
        lacks, own = (int((run(["git", "-C", str(folder), "rev-list", "--count", span], capture_output=True,
                               text=True).stdout or "").strip()) for span in (f"HEAD..{want}", f"{want}..HEAD"))
    except ValueError:
        return None
    return lacks if own == 0 else None


def level_source(main, run=fkproc.run, others=None):
    """-> the folder a wheel is built from: the main checkout when its HEAD is origin/main, else the tree that is,
    else the tree that lacks the FEWEST commits of origin/main.
    2026-12-20: `stale` accepted a wheel of origin/main, then this repair rebuilt it from a main checkout 67 commits
    behind, and `fk relapse` in the owner's terminal ran old code after `installed sync` said PASS (four times).
    2026-12-22: "no tree is level" fell back to the main checkout. The installed tree shares its git folder, so any
    session's `git fetch` moves origin/main past it; in that window the copy `fk` runs was rebuilt from 15:03 code,
    and its waits started duplicate reviewer sessions (a repair merged at 17:10 was not in it)."""
    want = _commit(main, "refs/remotes/origin/main", run)
    if not want or _commit(main, "HEAD", run) == want:
        return main
    if others is None:
        from . import installed
        others = [t for t in (installed._sibling_installed(os.environ),) if t]
    best, least = main, _behind(main, want, run)
    for t in others:
        if _commit(t, "HEAD", run) == want:
            return t
        n = _behind(t, want, run)
        if n is not None and (least is None or n < least):
            best, least = t, n
    return best


def repair(row=None, main=None, run=fkproc.run):
    """Point the editable install back at the main checkout. -> exit code; one line, and the command when it fails."""
    row = row or stale(run=run)
    if row is None:
        return 0
    main = main or main_checkout()
    if row.get("mode") == "wheel":            # a wheel stays a wheel: a sandboxed agent still needs it (G10.2)
        return wheel(level_source(main, run=run), run=run)
    from . import launcher_guard as lg
    with lg.repair_lock(), (lg.keep_launchers() if run is fkproc.run else contextlib.nullcontext()):
        r = run(nowindow.pip("install", "--no-deps", "-q", "-e", str(main)), capture_output=True,
                text=True, timeout=600)
    if r.returncode:
        print(f"fk command: repair FAILED. Copy this:\n  {row['install']}")
        return 1
    print(f"fk command: repaired, it now runs {main}")
    return 0


# -- sandboxed agents: a wheel instead of an editable install (G10.2) -------------------------------------------
DENIED = ("WinError 5", "Access is denied", "PermissionError", "Permission denied", "[Errno 13]")


def _url_path(url):
    from urllib.parse import unquote, urlparse
    from urllib.request import url2pathname
    u = urlparse(url or "")
    return Path(url2pathname(unquote(u.path))) if u.scheme == "file" and u.path else None


def install_mode(dist="fieldkit", read=None):
    """-> ("editable" | "wheel", source folder or None); (None, None) when this Python has no Fieldkit installed.
    PEP 610: pip writes direct_url.json, with dir_info.editable for `pip install -e`."""
    if read is None:
        from importlib import metadata
        try:
            d = metadata.distribution(dist)
        except metadata.PackageNotFoundError:
            return None, None
        read = lambda: d.read_text("direct_url.json")   # noqa: E731
    try:
        info = json.loads(read() or "{}")
    except ValueError:
        info = {}
    editable = bool((info.get("dir_info") or {}).get("editable"))
    return ("editable" if editable else "wheel"), _url_path(info.get("url"))


def denied(src):
    """-> the error text when THIS process may not read the editable source `src`, else None (missing is not ours)."""
    try:
        with os.scandir(src) as it:
            next(it, None)
        with open(Path(src) / "fieldkit" / "__init__.py", "rb") as f:
            f.read(1)
    except PermissionError as e:
        return str(e)
    except OSError:
        return None
    return None


def import_denied(run=fkproc.run):
    """-> the last error line when a fresh Python, away from any checkout, cannot import fieldkit for lack of
    permission (the sandboxed agent's own view), else None."""
    try:
        r = fresh_import(run)
    except PermissionError as e:
        return str(e)
    err = (r.stderr or "").strip()
    if r.returncode and any(t in err for t in DENIED):
        return err.splitlines()[-1]
    return None


def wheel_command(src):
    return f'"{sys.executable}" -m pip install --no-deps --no-cache-dir --force-reinstall "{src}"'


def sandboxed(mode=None, probe=None, imp=None):
    """-> doctor's row when Fieldkit is installed editable and a sandbox stops this process reading its source
    (WinError 5 on Windows, EACCES on Linux); None when fine or not editable. The fix offered is a wheel: the sandbox
    is never widened."""
    kind, src = mode or install_mode()
    if kind != "editable" or src is None:
        return None
    why = (probe or denied)(src) or (imp or import_denied)()
    if not why:
        return None
    return {"kind": "install", "name": "fk-sandbox", "ok": False, "mode": "wheel",
            "detail": (f"editable install read from a sandbox: {src} is outside what this agent may read "
                       f"({why[:160]}). Install Fieldkit as a wheel (fieldkit doctor --wheel); the sandbox stays "
                       "whole, no permission is widened"),
            "install": wheel_command(src)}


def stamp_path():
    """The wheel's stamp: in this Python's environment folder, written only by `wheel` (never inside site-packages).
    FIELDKIT_WHEEL_STAMP names another file: tests/conftest.py gives the tests one of their own (2026-12-27)."""
    return Path(os.environ.get("FIELDKIT_WHEEL_STAMP") or Path(sys.prefix) / "fieldkit-wheel.json")


def read_stamp(path=None):
    try:
        return json.loads(Path(path or stamp_path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def stamp_gone(stamp=None):
    """-> the folder the stamp says the wheel was built from, when no such folder exists (a moved checkout, or a stamp
    a test wrote); None when the stamp names none or the folder is there. `stamp`: the stamp as read, else it is read."""
    src = (stamp if stamp is not None else read_stamp()).get("source")
    return src if src and not Path(src).is_dir() else None


LAUNCHERS = ("fk.exe", "fieldkit.exe", "pfind.exe")


def _park_launchers(scripts=None):
    """Windows cannot overwrite a running .exe, but it can rename one. 2026-12-15: `fieldkit sync --apply` rebuilt the
    wheel from inside fieldkit.exe, pip could not replace that running launcher, and the install FAILED twice in a row
    (the second try right away met the same held file); a plain `python -c` install a minute later passed. Each launcher
    is renamed to NAME.held first (a previous .held is replaced), so pip writes a fresh one. -> [(launcher, held)]

    2026-12-19 (owner: "why does it vanish again?"): the rename left NO fk.exe for the whole install, so `fk` was
    "command not found" for minutes after every update. A copy of the held launcher is put back at once: the copy is
    not the running file, so pip can still replace it, and fk keeps starting during the install."""
    if scripts is None:
        if sys.platform != "win32":
            return []
        scripts = Path(sys.executable).parent / "Scripts"
    moved = []
    for name in LAUNCHERS:
        exe = Path(scripts) / name
        held = exe.with_name(name + ".held")
        try:
            if exe.is_file():
                os.replace(exe, held)
                moved.append((exe, held))
                shutil.copy2(held, exe)                # never a moment with no fk: a copy pip may overwrite
        except OSError:
            pass                                       # pip says what it could not write
    return moved


def _unpark(moved):
    """A failed install put back every launcher pip did not write again: fk must keep starting."""
    for exe, held in moved:
        try:
            if not exe.exists() and held.exists():
                os.replace(held, exe)
        except OSError:
            pass


def _pip_reason(stderr):
    """pip's real error, not its closing '[notice] A new release of pip' line (2026-12-15: that was all sync showed)."""
    lines = [x.strip() for x in (stderr or "").splitlines() if x.strip() and not x.strip().startswith("[notice]")]
    errs = [x for x in lines if x.startswith("ERROR")]
    return ((errs or lines or [""])[-1])[:200]


def _put(argv, src, run, scripts, have=None):
    """Write the changed files alone (`have`: the stamp of the copy in use; None asks for a whole build), else change
    places in one step, else let pip replace the copy in place. -> an object with returncode and stderr."""
    if run is not fkproc.run:                          # a test's run: no real copy to change places with
        return _pip_in_place(argv, run, _park_launchers(scripts) if scripts is not None else [])
    why = wheelfiles.update(src, have) if have else "a whole build was asked for"
    if why:
        print(f"fk wheel: the whole copy is built again ({why})")
        why = wheelswap.install(src)
    if not why:
        return SimpleNamespace(returncode=0, stderr="")
    print(f"fk wheel: the new copy was not built beside the old one ({why}); pip replaces it in place")
    return _pip_in_place(argv, run, _park_launchers(scripts))


def _pip_in_place(argv, run, moved):
    """The way without a swap (first wheel here, or a file that stayed held): pip removes the old copy, then writes."""
    try:
        for exe, held in moved:                        # a copy keeps the name: fk exists while pip works
            with contextlib.suppress(OSError):
                shutil.copy2(held, exe)
        r = run(argv, capture_output=True, text=True, timeout=900)  # waiter: pip's own install
        if r.returncode:
            # 2026-12-15: a force-reinstall that failed half-way had already removed the old package; the same
            # install a second time succeeds once the file is free, so it is tried once more before anyone is told.
            r = run(argv, capture_output=True, text=True, timeout=900)  # waiter: pip's own install, once more
        return r
    finally:
        _unpark(moved)                                 # any launcher pip did not write again is put back, pass or fail


#: what a wheel is made of, and the scripts the generated command tree is made from
WHEEL_INPUTS = ("fieldkit", "kits", "pyproject.toml", "LICENSE", "setup.py", "setup.cfg", "MANIFEST.in")


def _untouched(src, run):
    """True when nothing a wheel is made of is changed or new in `src` beside its commit; False when git cannot say."""
    r = run(["git", "-C", str(src), "status", "--porcelain", "--", *WHEEL_INPUTS], capture_output=True, text=True)
    return r.returncode == 0 and not (r.stdout or "").strip()


def _same_inputs(src, have, run):
    """The wheel in use came from a clean `src`, `src` is clean now, and no commit since changed what a wheel is made of.
    G19.132: a keeper round with a rebuild cost 107 CPU-seconds in this part, a round with an update and no rebuild 11;
    29 of the last 150 updates of the owner's laptop brought only plan rows, tests or documents."""
    if have.get("clean") is not True or not _untouched(src, run):
        return False
    return run(["git", "-C", str(src), "diff", "--quiet", have["commit"], "HEAD", "--", *WHEEL_INPUTS],
               capture_output=True, text=True).returncode == 0


def _runs_already(src, stamp, run):
    """The copy in use was built from what `src` holds now, by this Python, and it starts."""
    have = read_stamp(stamp)
    if have.get("source") != str(src) or not wheelfiles.same_python(have.get("python"), sys.executable) \
            or not have.get("commit"):
        return False
    if have["commit"] != _commit(src, "HEAD", run) and not _same_inputs(src, have, run):
        return False
    r = run([sys.executable, "-I", "-c", "import fieldkit.cli; print(fieldkit.__file__)"], capture_output=True, text=True)
    return r.returncode == 0 and "-packages" in (r.stdout or "")


def _stamped_source(stamp):
    """-> the folder in the stamp when it is still there, else the folder that has the rules. 2026-12-27: the stamp
    named a folder that was gone; the repair would have sent pip there and failed."""
    st = read_stamp(stamp)
    if st.get("source") and not stamp_gone(st):
        return st["source"]
    from .rulesroot import rules_root
    return rules_root(stamp={})


def wheel(src=None, run=fkproc.run, stamp=None, scripts=None, force=False):
    """Install Fieldkit as a wheel (not editable) from `src` and stamp the commit it was built from. With no `src`:
    the tree level with origin/main (level_source), else the folder in the stamp, else this folder. A copy that is
    already that commit and starts is left alone, unless a person asks (`force`).
    -> exit code; one line, and the command when it fails."""
    # from a wheel, ROOT is site-packages: the stamp remembers the folder it was built from
    if src is None:
        # 2026-12-22 19:05: `fieldkit doctor --wheel` took the main checkout, 148 merges behind, and replaced a newer
        # running copy with older code. The repair already asked level_source (2026-12-20); this door did not.
        main = main_checkout()
        src = level_source(main, run=run) if main else None
    src = Path(src if src is not None else _stamped_source(stamp))
    argv = nowindow.pip("install", "--no-deps", "--no-cache-dir", "--force-reinstall", "--disable-pip-version-check", "-q", str(src))
    # only the real pip run touches the real launchers: a test's fake run writes none (2026-12-15: a sanity call of the
    # old test renamed the live fk.exe away and fk was gone for 3 minutes)
    from . import launcher_guard as lg
    with lg.repair_lock():                             # one sync/update/repair at a time
        # asked here and not before the wait: 2026-12-24 21:16 one merge was installed three times in 80 seconds, by a
        # session that had waited its turn and by the voice step of every update; `fk` was gone each time
        if not force and _runs_already(src, stamp, run):
            if read_stamp(stamp).get("commit") != _commit(src, "HEAD", run):
                _write_stamp(src, stamp, run)          # the same files under a newer commit: only the note moves
            return 0
        r = _put(argv, src, run, scripts, None if force else read_stamp(stamp))
    if r.returncode:
        last = _pip_reason(r.stderr)
        print(f"fk wheel: install FAILED ({last or 'pip gave no reason'}); fk may be unusable until it is installed. "
              f"Copy this:\n  {wheel_command(src)}")
        return 1
    return _stamp(src, stamp, run)


def _write_stamp(src, stamp, run):
    """-> what was written: folder, commit, Python, and whether the folder was clean (else the next update rebuilds)."""
    data = {"source": str(src), "commit": _commit(src, "HEAD", run), "python": sys.executable, "clean": _untouched(src, run)}
    with contextlib.suppress(OSError, ValueError):     # no answer, no key: the next update then builds the whole copy
        data["loose"] = wheelfiles.loose(src, run)
    try:
        Path(stamp or stamp_path()).write_text(json.dumps(data, indent=1), encoding="utf-8")
    except OSError as e:
        print(f"fk wheel: installed, but the stamp was not written ({e}); doctor will call its commit unknown")
    return data


def _stamp(src, stamp, run):
    """Write down what the copy just installed was built from. -> 0"""
    if stamp is None and run is not fkproc.run:
        # 2026-12-27 05:59: a test with a made-up pip (tests/test_sync_update.py, through sync.reinstall) wrote this
        # computer's real stamp: source = a pytest folder deleted minutes later, commit null. From then on the wheel
        # had no pointer to its checkout: `fieldkit rules lint|check|hooks` crashed (no rules/ beside the code) and an
        # update no longer rebuilt the wheel (installed._wheel_level compares the stamp's folder). A run that
        # installed nothing writes nothing down; a test of the stamp names its own file.
        return 0
    data = _write_stamp(src, stamp, run)
    print(f"fk wheel: installed from {src} at {data['commit'] or 'no git commit'}; a sandboxed agent can import it. "
          "After an update run `fieldkit doctor --wheel` again")
    return 0


def antigravity_here(which=shutil.which, home=None, env=None):
    """-> True when an Antigravity agent (agy) is on this computer: on PATH or where its installers put it."""
    if which("agy"):
        return True
    env = os.environ if env is None else env
    home = Path(home or Path.home())
    places = [home / ".local" / "bin" / "agy", home / ".local" / "bin" / "agy.exe"]
    if env.get("LOCALAPPDATA"):
        places.append(Path(env["LOCALAPPDATA"]) / "agy" / "bin" / "agy.exe")
    return any(p.is_file() for p in places)


def install(src, forced=False, agy=None, run=fkproc.run, stamp=None):
    """How install.ps1 and install.sh put Fieldkit itself in: a wheel where Antigravity is (or when asked), else
    editable. -> exit code; the last line printed is `mode: wheel` or `mode: editable`."""
    if forced or (antigravity_here() if agy is None else agy):
        mode, code = "wheel", wheel(src, run=run, stamp=stamp, force=True)
    else:
        mode = "editable"
        r = run(nowindow.pip("install", "--no-deps", "--no-cache-dir", "-q", "-e", str(src)),
                capture_output=True, text=True, timeout=900)
        code = 1 if r.returncode else 0
        if code:
            print((r.stderr or r.stdout or "").strip()[-600:])
    if not code:
        print(f"mode: {mode}")
    return code


if __name__ == "__main__":
    sys.exit(install(sys.argv[1], forced="--wheel" in sys.argv[2:]))
