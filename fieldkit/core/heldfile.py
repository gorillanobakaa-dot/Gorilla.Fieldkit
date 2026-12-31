# Version: 1.1.0 · updated 26-12-22
"""A file somebody left open never stops the work (plan row G17.51, eyes: G14.7 `fieldkit observe open-file`).

    from fieldkit.core import heldfile
    heldfile.replace(tmp, target)          # in place of os.replace(tmp, target) for any file a PERSON may have open

    fieldkit free PATH [--reopen]          make PATH replaceable now (same ladder), leave the desk as it was with --reopen
    fieldkit free list                     what was closed, reopened or parked
    fieldkit free PATH --force             a person at a terminal only: kill the holder after it says what may be lost

The ladder, stop at the first step that works:
 1. os.replace, five times in half a second (Linux and macOS allow it while a program has the file open; nothing is
    closed there).
 2. write over the file in place (the reader stays open).
 3. close ONLY the window that shows this file (title holds the file name), politely: Windows WM_CLOSE, macOS osascript
    `close` of the document, Linux wmctrl -c. The program asks about unsaved text itself.
 4. window still there = unsaved work, never forced: copy the file as it is to NAME.bak-STAMP, write the new text to
    NAME.new, say ONE line, go on. The next replace() or `fieldkit free PATH` puts NAME.new in place when it is free.
 5. after a close, the same file is opened again in the same program (reopen) so the person finds the desk as left.
Never closed: agents and their terminals, any terminal, browsers, IDEs, Explorer/Finder, system programs, another
user's programs; only a window, never the process. Covered holders: readers/editors with a window, a program holding
the file with no window (parked), a running exe on Linux (ETXTBSY, parked). NOT covered: an Office ~$ lock file is
named but not closed, a folder that is some terminal's current folder, a removable drive that cannot be ejected.
"""
import errno
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

from .. import proc as fkproc

NEVER = {n.lower() for n in """
claude codex gemini opencode kiro node python pythonw py cmd powershell pwsh bash sh zsh fish wt windowsterminal conhost
openconsole terminal iterm2 alacritty kitty wezterm gnome-terminal-server konsole xterm tmux
firefox chrome msedge brave opera safari vivaldi chromium code cursor devenv idea64 pycharm64 clion64 webstorm64
studio64 sublime_text xcode explorer finder dock system svchost csrss winlogon services lsass dwm taskmgr
systemd gnome-shell kwin_x11 plasmashell launchd loginwindow windowserver
""".split()}
BUSY = {errno.EACCES, errno.EPERM, errno.EBUSY, getattr(errno, "ETXTBSY", -1)}
WAIT_S = 8.0


def _log_path():
    return Path(os.environ.get("FIELDKIT_HELD_LOG") or Path.home() / ".fieldkit" / "heldfile.jsonl")


def _note(event, path, **kw):
    try:
        p = _log_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "event": event, "path": str(path), **kw},
                               ensure_ascii=False) + "\n")
    except OSError:
        pass


def _is_busy(e):
    return isinstance(e, PermissionError) or isinstance(e, OSError) and (
        getattr(e, "winerror", None) in (5, 32, 33) or e.errno in BUSY)


def _try_replace(tmp, target, tries=1):
    """os.replace, False when somebody holds the file. `tries`: a program that only reads it for a moment (another
    Fieldkit command, a virus scanner) is gone after a few tenths of a second; then nothing is written in place."""
    for left in range(tries - 1, -1, -1):
        try:
            os.replace(tmp, target)
            return True
        except OSError as e:
            if not _is_busy(e):
                raise
        if left:
            time.sleep(0.1)
    return False


def in_place(tmp, target):
    """Step 2: write TMP's bytes over TARGET; the reader keeps its handle. False when refused. Windows lets nobody
    make a held file shorter (measured 2026-12-22 with BigText: replace and truncate are both refused), so a shorter
    text is filled up with empty lines when the truncate is refused."""
    data = Path(tmp).read_bytes()
    try:
        with open(target, "r+b") as f:
            size = os.fstat(f.fileno()).st_size
            f.write(data.ljust(size, b"\n"))
            f.flush()
            if size > len(data):
                try:
                    f.truncate(len(data))
                except OSError:
                    pass
    except OSError as e:
        if _is_busy(e):
            return False
        raise
    Path(tmp).unlink(missing_ok=True)
    return True


# ---- windows of the holders ----------------------------------------------------------------------------------------
def _holders(target):
    """[(pid, name, exe)] of the other programs holding TARGET, from the one finder (fieldkit observe open-file)."""
    from .. import observe
    try:
        rows = observe.ask("open-file", str(target)) or []
    except Exception:
        return []
    if isinstance(rows, dict):
        rows = rows.get("holders") or rows.get("rows") or []
    out = []
    for r in rows:
        if not isinstance(r, dict) or not r.get("pid") or r["pid"] == os.getpid():
            continue
        exe = ""
        try:
            import psutil
            p = psutil.Process(int(r["pid"]))
            exe = p.exe()
            if p.username() != psutil.Process().username():
                continue                                  # another user's program
        except Exception:
            continue                                      # whose program it is cannot be read: never touched
        name = (r.get("name") or Path(exe).name).lower()
        allow = set(os.environ.get("FIELDKIT_HELD_ALLOW", "").lower().split(","))   # tests start their own python holder
        if (name.rsplit(".", 1)[0] in NEVER or Path(exe).stem.lower() in NEVER) and Path(exe).stem.lower() not in allow:
            continue
        out.append((int(r["pid"]), name, exe))
    return out


def _win_windows(pids, needle):
    import ctypes
    from ctypes import wintypes
    u = ctypes.WinDLL("user32", use_last_error=True)
    found = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(h, _):
        if u.IsWindowVisible(h):
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value in pids:
                buf = ctypes.create_unicode_buffer(512)
                u.GetWindowTextW(h, buf, 512)
                if needle in buf.value.lower():
                    found.append(h)
        return True
    u.EnumWindows(proc(cb), 0)
    return found


def _x_windows(listing, pids, needle):
    """`wmctrl -lp` lines (number, desktop, PID, computer, title) -> the numbers of the windows that belong to one of
    PIDS and show NEEDLE in the title. `wmctrl -c NAME` alone closed the FIRST window with the name in its title, whose
    ever it was: a terminal, a browser tab on the same file name."""
    out = []
    for line in listing.splitlines():
        r = line.split(None, 4)
        if len(r) == 5 and r[2].isdigit() and int(r[2]) in pids and needle in r[4].lower():
            out.append(r[0])
    return out


def _close_windows(target, holders, platform=None, run=None, which=shutil.which):
    """Politely ask the windows that show TARGET to close. Returns a function: True while any is still open."""
    needle = Path(target).name.lower()
    pids = {h[0] for h in holders}
    platform, run = platform or sys.platform, run or fkproc.run
    if platform == "win32":
        import ctypes
        u = ctypes.WinDLL("user32")
        wins = _win_windows(pids, needle)
        for h in wins:
            u.PostMessageW(h, 0x0010, 0, 0)               # WM_CLOSE
        return lambda: any(u.IsWindow(h) for h in wins), bool(wins)
    if platform == "darwin":
        apps = sorted({Path(e).parent.parent.parent.stem for _, _, e in holders if ".app/" in e})
        doc = str(Path(target).resolve()).replace("\\", "\\\\").replace('"', '\\"')   # a quote in the name ends no script text
        script = "\n".join(f'tell application "{a}" to close (every document whose path is "{doc}")' for a in apps)
        if apps:
            run(["osascript", "-e", script], capture_output=True)
        return lambda: bool(_holders(target)), bool(apps)
    if which("wmctrl"):
        r = run(["wmctrl", "-lp"], capture_output=True, text=True, errors="replace")
        wins = _x_windows(r.stdout or "", pids, needle) if r.returncode == 0 else []
        for w in wins:
            run(["wmctrl", "-i", "-c", w], capture_output=True)
        return lambda: bool(_holders(target)), bool(wins)
    return (lambda: False), False


def _reopen(exe, target):
    try:
        if sys.platform == "darwin" and ".app/" in exe:
            fkproc.Popen(["open", "-a", exe.split(".app/")[0] + ".app", str(target)])
        elif exe:
            fkproc.Popen([exe, str(target)], close_fds=True)
        else:
            return False
        return True
    except OSError:
        return False


def _say(line):
    print(line, file=sys.stderr, flush=True)


def _office_lock(target):
    t = Path(target)
    return (t.parent / ("~$" + t.name)).exists() or (t.parent / ("~$" + t.name[2:])).exists()


# ---- the ladder ----------------------------------------------------------------------------------------------------
def _backup(target):
    """One copy of TARGET as it is now -> NAME.bak-STAMP, or None. The same text is never copied twice: a file left open
    for a month was copied again at every run (copy2 keeps the time, so an older copy of this very text is known)."""
    import glob
    try:
        st = target.stat()
        for old in target.parent.glob(glob.escape(target.name) + ".bak-*"):
            o = old.stat()
            if o.st_size == st.st_size and abs(o.st_mtime - st.st_mtime) < 2:
                return old
        base, n = f"{target.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}", 1
        new = target.with_name(base)
        while new.exists():                               # a second text in the same second never overwrites the first
            n += 1
            new = target.with_name(f"{base}-{n}")
        shutil.copy2(target, new)
        return new
    except OSError:
        return None


def settle(target):
    """Put a waiting NAME.new in place when TARGET is free now. True when there was one and it went in."""
    new = Path(str(target) + ".new")
    if not new.exists():
        return False
    if _try_replace(new, target):
        _note("settled", target)
        return True
    return False


def replace(tmp, target, reopen=True, wait_s=WAIT_S):
    """Like os.replace(tmp, target), but a file somebody has open never stops it. Returns 'replaced', 'in-place',
    'closed' (a window was closed, the file replaced and, with reopen, opened again) or 'parked' (unsaved work in the
    reader: backup + TARGET.new, tried again at the next call). Never raises for a held file."""
    tmp, target = Path(tmp), Path(target)
    if _try_replace(tmp, target, tries=5):
        Path(str(target) + ".new").unlink(missing_ok=True)   # fresh text supersedes a parked one
        return "replaced"
    if in_place(tmp, target):
        Path(str(target) + ".new").unlink(missing_ok=True)
        return "in-place"
    holders = _holders(target)
    still, closed = _close_windows(target, holders) if holders else ((lambda: False), False)
    if closed:
        end = time.time() + wait_s
        while still() and time.time() < end:
            time.sleep(0.25)
        if not still():
            time.sleep(0.2)
            if _try_replace(tmp, target) or in_place(tmp, target):
                Path(str(target) + ".new").unlink(missing_ok=True)
                exe = next((h[2] for h in holders if h[2]), "")
                _note("closed", target, program=[h[1] for h in holders])
                if reopen and _reopen(exe, target):
                    _note("reopened", target, program=Path(exe).name)
                return "closed"
    return _park(tmp, target, holders)


def replace_quiet(tmp, target):
    """G18.10/L69: like replace() for a path a session hook reaches. Steps 1, 2 and 4 only: replace, write in place,
    else park. It never looks for a window, closes one or starts a program (the churn gate sees no program start
    behind it, so it needs no allow row; the no-new-os.replace gate is met too). -> 'replaced', 'in-place' or 'parked'."""
    tmp, target = Path(tmp), Path(target)
    if _try_replace(tmp, target, tries=5):
        Path(str(target) + ".new").unlink(missing_ok=True)
        return "replaced"
    if in_place(tmp, target):
        Path(str(target) + ".new").unlink(missing_ok=True)
        return "in-place"
    return _park(tmp, target, [])


PARKED_TAIL = 256 * 1024     # the journal is read from its end: only the newest parked paths matter


def settle_parked():
    """The next run (keeper, once a day): every NAME.new the journal says was parked goes in place when its holder has
    gone, and the journal says so ("settled"). A held file is never overwritten (_try_replace). -> number put in place."""
    try:
        with open(_log_path(), "rb") as f:
            f.seek(0, os.SEEK_END)
            start = max(0, f.tell() - PARKED_TAIL)
            f.seek(start)
            lines = f.read().decode("utf-8", "replace").splitlines()[bool(start):]     # a cut first line is dropped
    except OSError:
        return 0
    seen, n = set(), 0
    for line in reversed(lines):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("event") == "parked" and e.get("path") not in seen:
            seen.add(e["path"])
            n += bool(settle(Path(e["path"])))
    return n


HALF_WRITTEN = re.compile(r"\.(\d+)(?:\.\d+)?\.tmp$")     # NAME.PID.tmp and NAME.PID.THREAD.tmp: how every tool names them
HALF_OLD_S = 3600
HALF_DEPTH = 3            # folders below a root that are looked into: the 90,000 files deeper take 72 s to walk


def _writer_lives(born, written):
    """The program with this number was there when the file was written; a later one only got the number again."""
    return born is not None and born <= written


def _half_written(root, now=None):
    """-> [(path, the PID in its name)] of the temporary files below `root`, from the walk both daily looks share."""
    from ..lifecycle import onewalk
    found = ((n, HALF_WRITTEN.search(n)) for depth, n in onewalk.names(root, now) if depth <= HALF_DEPTH)
    return [(Path(root, n), int(m[1])) for n, m in found if m]


def sweep_half_written(roots, now=None, born=None):
    """Take away the temporary files of programs that died between writing and renaming. -> (files, bytes) taken away.
    Only a name that carries a PID counts, and only when that program is gone, or its number belongs to a program born
    after the file was written; the file it was for is whole and stays. 2026-12-24: 93 copies of one list, 1.7 GB."""
    from . import contain
    now, born = time.time() if now is None else now, born or contain.ctime
    n = size = 0
    for root in roots:
        for p, pid in _half_written(root, now):
            try:
                st = p.stat()
                if now - st.st_mtime < HALF_OLD_S or _writer_lives(born(pid), st.st_mtime):
                    continue
                p.unlink()
                n, size = n + 1, size + st.st_size
            except OSError:
                continue                           # in use or already gone: the next day looks again
    return n, size


def _park(tmp, target, holders):
    """Step 4: unsaved work (or no window to ask): back up, write beside, go on."""
    if not holders and target.exists() and not os.access(target, os.W_OK):
        # nobody holds it: the file itself may not be written (read-only). The true reason, never "open in a program"
        raise PermissionError(errno.EACCES, "the file is read-only and no program holds it", str(target))
    waited = Path(str(target) + ".new").exists()           # parked before: said and logged then, once
    backup = _backup(target)
    os.replace(tmp, str(target) + ".new")
    if not waited:
        who = ", ".join(sorted({h[1] for h in holders})) or "a program"
        extra = " (an Office lock file ~$ is beside it)" if _office_lock(target) else ""
        _say(f"{target.name} is open in {who}{extra}: the new text waits in {target.name}.new; save and close it there, "
             f"it is put in place by itself at the next run.")
        _note("parked", target, program=who, backup=str(backup) if backup else "")
    return "parked"


def free(path, reopen=False, force=False):
    """Make PATH replaceable now: the same ladder with PATH's own text. Returns the replace() verdict."""
    path = Path(path)
    if settle(path):
        return "settled"
    tmp = path.with_name(path.name + ".free-tmp")
    shutil.copyfile(path, tmp)
    out = replace(tmp, path, reopen=reopen)
    if out == "parked":
        Path(str(path) + ".new").unlink(missing_ok=True)       # nothing new to wait for: only the question was asked
        if force:
            import psutil
            for pid, name, _ in _holders(path):
                _say(f"killing {name} (pid {pid}): its unsaved text is lost")
                psutil.Process(pid).kill()
                _note("killed", path, pid=pid, program=name)
            out = "killed"
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit free", description=__doc__.split("\n\n")[0])
    ap.add_argument("path", help="a file, or the word 'list'")
    ap.add_argument("--reopen", action="store_true", help="open it again in the same program after a close")
    ap.add_argument("--force", action="store_true", help="kill the holder (person at a terminal only)")
    ns = ap.parse_args(argv)
    if ns.path == "list":
        p = _log_path()
        for line in (p.read_text(encoding="utf-8").splitlines()[-50:] if p.exists() else []):
            print(line)
        print("VERDICT: list shown\nNEXT: none")
        return 0
    if not Path(ns.path).is_file():
        print(f"ERROR: no such file {ns.path}\nNEXT: check the path")
        return 1
    if ns.force:
        if not sys.stdin.isatty():
            print("ERROR: --force needs a person at a terminal\nNEXT: run it by hand, or leave it parked")
            return 2
        from fieldkit import asking                       # lazy: an allowed tool call must not load it
        if not asking.yes("This closes the holder without saving; its unsaved text is lost. Type yes: ", exact=True):
            return 2
    out = free(ns.path, ns.reopen, ns.force)
    print(f"VERDICT: {out}\nNEXT: " + ("a copy is in NAME.new; save and close the other program" if out == "parked"
                                       else "none"))
    return 0 if out != "parked" else 3


def write_text(path, text, newline=None):
    """Write TEXT to PATH through replace(): a file a person has open never stops the writer."""
    p = Path(path)
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8", newline=newline)
    return replace(tmp, p)
