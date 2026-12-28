"""`fk` must never vanish while Fieldkit updates itself (owner 2026-12-19, G11.18).
2026-12-19 06:20: `fieldkit sync --apply` reinstalled the editable install while the owner's own sync ran; for seconds
every `fk` said "not recognized". Three parts: one repair at a time (a lock; a second caller waits and says so, never
gives up on time alone), the launcher swapped never deleted (a copy stays under the old name while pip works), and a
doctor line when the launcher folder is not on the user PATH of a new shell."""
import contextlib
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

LAUNCHERS = ("fk.exe", "fieldkit.exe", "pfind.exe") if sys.platform == "win32" else ("fk", "fieldkit", "pfind")


def lock_path():
    return Path(os.environ.get("FIELDKIT_REPAIR_LOCK") or Path(tempfile.gettempdir()) / "fieldkit-runtime-repair.lock")


def _try(fh):
    try:
        if sys.platform == "win32":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _release(fh):
    try:
        if sys.platform == "win32":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


@contextlib.contextmanager
def repair_lock(path=None, say=print, poll=0.5):
    """One sync, update or runtime repair at a time. A held lock is waited for (the OS drops it when its owner dies, so a
    crashed repair never blocks the next); the wait is said once."""
    p = Path(path or lock_path())
    p.parent.mkdir(parents=True, exist_ok=True)
    fh = open(p, "a+b")
    try:
        if not fh.tell() and p.stat().st_size == 0:
            fh.write(b"\0")
            fh.flush()
        told = False
        while not _try(fh):
            if not told:
                say("another Fieldkit sync/update is running; waiting for it to finish (nothing is lost)")
                told = True
            time.sleep(poll)
        try:
            yield
        finally:
            _release(fh)
    finally:
        fh.close()


def scripts_dir():
    return Path(sys.executable).parent / "Scripts" if sys.platform == "win32" else Path(sys.executable).parent


@contextlib.contextmanager
def keep_launchers(scripts=None):
    """Keep fk and fieldkit under their own names across an install: the running exe is renamed aside (Windows allows
    that), a COPY takes its name at once, and whatever pip leaves missing is put back. Never delete first."""
    scripts = Path(scripts) if scripts else scripts_dir()
    held = []
    for name in LAUNCHERS:
        exe = scripts / name
        aside = exe.with_name(name + ".held")
        try:
            if exe.is_file():
                os.replace(exe, aside)             # a running .exe may be renamed, not overwritten
                shutil.copy2(aside, exe)           # fk exists at every step
                held.append((exe, aside))
        except OSError:
            if not exe.exists() and aside.exists():
                with contextlib.suppress(OSError):
                    os.replace(aside, exe)
    try:
        yield held
    finally:
        for exe, aside in held:
            try:
                if not exe.exists():
                    os.replace(aside, exe)         # pip stopped halfway: the old launcher still works
            except OSError as e:
                # G19.238 (W76): a launcher that cannot come back is named, with the copy that holds it
                print(f"!! {exe.name} is missing and could not be put back ({e}); "
                      f"copy \"{aside}\" to \"{exe}\" to restore it", file=sys.stderr)


def path_problem(scripts=None, read_path=None, platform=None):
    """-> '' when the launcher folder is on the PATH a NEW shell gets, else one line with the fix command."""
    platform = platform or sys.platform
    scripts = str(scripts or scripts_dir())
    if read_path is None:
        read_path = _user_path_windows if platform == "win32" else _login_path_linux
    entries = [os.path.normcase(os.path.normpath(os.path.expandvars(e))) for e in (read_path() or "").split(os.pathsep) if e]
    if os.path.normcase(os.path.normpath(scripts)) in entries:
        return ""
    if platform == "win32":
        fix = f'setx PATH "%PATH%;{scripts}"'
    else:
        fix = f"echo 'export PATH=\"{scripts}:$PATH\"' >> ~/.profile"
    return f"fk is not found on the PATH of a new shell ({scripts} is missing). Fix: {fix}"


def _user_path_windows():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
        return winreg.QueryValueEx(k, "Path")[0]


def _login_path_linux():
    from fieldkit import proc as fkproc
    sh = os.environ.get("SHELL") or "/bin/sh"
    r = fkproc.run([sh, "-lc", 'printf %s "$PATH"'], capture_output=True, text=True, timeout=20)
    return r.stdout


def held_problems(scripts=None):
    """-> FAIL lines, one per launcher that is missing while NAME.held lies beside it, each with the one fix command."""
    scripts = Path(scripts) if scripts else scripts_dir()
    out = []
    for name in LAUNCHERS:
        exe, aside = scripts / name, scripts / (name + ".held")
        if not exe.exists() and aside.exists():
            cmd = f'copy "{aside}" "{exe}"' if sys.platform == "win32" else f'cp "{aside}" "{exe}"'
            out.append(f"FAIL {name} is missing and {name}.held lies beside it. Fix: {cmd}")
    return out
