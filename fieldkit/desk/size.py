# Version: 1.0.0 · updated 26-10-16-12-10
"""fieldkit size - Gorilla Size Calculation (gorilla-size) inside the harness.

How big folders are, where the space went, what can go: every core, read-only, no network. The program is the
standalone gorilla-size (Rust, AGPL, its own repository) and comes ready with Fieldkit (readybin.py). Who wants to
build it gathers its source into toolbox/gorilla-size; that build is offline, from the crates vendored in it.

    fieldkit size [ARGS ...]          run gorilla-size (fieldkit size --help for its options)
    fieldkit size doctor [--install]  is the program here and working? --install fetches it, or builds it from source
    fieldkit size where               the binary that would run
    fieldkit size integrate            install both built programs for the current user

Born 2026-10-16: a model measured four Firefox trees with `du` (stopped after 25 minutes on one folder of 480,000
files), then with a hand-typed robocopy line, because the harness had no tool for "how big are these folders".
Use this, never an improvised one-liner.
"""
import os
import re
import shutil
import subprocess
from fieldkit import proc as fkproc
import sys
from collections import deque
from pathlib import Path

from ..core import settings

EXE = "gorilla-size.exe" if os.name == "nt" else "gorilla-size"


def source_dir():
    """The gathered source (toolbox/gorilla-size), or FIELDKIT_GORILLA_SIZE_SRC."""
    env = os.environ.get("FIELDKIT_GORILLA_SIZE_SRC")
    return Path(env) if env else settings.ROOT / "toolbox" / "gorilla-size"


def bin_dir():
    return settings.state_root() / "state" / "bin"


def locate():
    """The binary that runs: FIELDKIT_GORILLA_SIZE, the one doctor --install built, the source's own build, the ready one
    that came with Fieldkit, PATH."""
    env = os.environ.get("FIELDKIT_GORILLA_SIZE")
    cands = [Path(env)] if env else []
    cands += [bin_dir() / EXE, source_dir() / "target" / "release" / EXE]
    for c in cands:
        if c.is_file():
            return c
    w = ready() or shutil.which("gorilla-size")
    return Path(w) if w else None


def ready():
    """The program that came with Fieldkit (readybin.py), or None."""
    from .readybin import program
    return program("gorilla-size")


def _still_to_build(asked, out=print):
    """doctor --install on a computer without the program (a copy made with git) takes the ready one from the newest
    release first. -> True when it must still be built here."""
    from ..core import relupdate
    from . import readybin
    if not asked or locate():
        return asked
    try:
        readybin.bring(say=out)
    except (relupdate.Refused, OSError) as e:
        out(f"        the ready program could not be fetched: {str(e)[:150]}")
    return not ready()


def programs_dir():
    """The folder both programs are installed from: this computer's own build, else the ready ones."""
    built = source_dir() / "target" / "release"
    here = None if (built / EXE).is_file() else ready()
    return here.parent if here else built


def version(exe):
    try:
        r = fkproc.run([str(exe), "--version"], capture_output=True, text=True, timeout=30)
    except OSError as e:
        return None, str(e)
    out = (r.stdout or "").strip()
    return (out if r.returncode == 0 and out.startswith("gorilla-size ") else None), (r.stderr or out).strip()


def source_commit():
    """The commit the source is at: the gathered source's PROVENANCE.json, else (a local checkout named by
    FIELDKIT_GORILLA_SIZE_SRC) its git HEAD, short like PROVENANCE's, with "-dirty" when tracked files have changes so
    that it never matches a stamp. None when neither can be read.
    2026-10-18: a local checkout has no PROVENANCE.json, so doctor called a 0.2 binary OK against 0.3.0 source."""
    import json
    try:
        return json.loads((source_dir() / "PROVENANCE.json").read_text(encoding="utf-8")).get("commit")
    except (OSError, ValueError):
        pass
    if not (source_dir() / ".git").exists():
        return None
    try:
        head = fkproc.run(["git", "-C", str(source_dir()), "rev-parse", "--short=7", "HEAD"], capture_output=True,
                              text=True, timeout=30)
        dirty = fkproc.run(["git", "-C", str(source_dir()), "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if head.returncode != 0 or not head.stdout.strip():
        return None
    return head.stdout.strip() + ("-dirty" if dirty.stdout.strip() else "")


def stamp():
    return bin_dir() / "gorilla-size.source"


def doctor(install=False, out=print):
    """-> 0 when the program runs and was built from the gathered source; 1 when it is missing, broken or STALE
    (built from an older source: 2026-10-16 the first doctor called an old binary OK after the source changed)."""
    exe = locate()
    want = source_commit()
    if exe:
        v, err = version(exe)
        built_from = stamp().read_text(encoding="utf-8").strip() if exe == bin_dir() / EXE and stamp().is_file() else None
        if v and (want is None or exe != bin_dir() / EXE or built_from == want):
            out(f"OK      {v} at {exe}" + (f" (source {want})" if want and built_from == want else ""))
            return 0
        if v:
            out(f"STALE   {v} at {exe} was built from source {built_from or 'unknown'}; the gathered source is {want}")
        else:
            out(f"BROKEN  {exe} does not answer --version: {err}")
    else:
        out("MISSING gorilla-size is not on this computer")
    src = source_dir()
    if not (src / "Cargo.toml").is_file():
        out(f"        no source at {src}: run `fieldkit gather --only gorilla-size` first")
        return 1
    cargo = shutil.which("cargo")
    if not cargo:
        out("        no cargo (Rust) on this machine: install Rust (rustup), then `fieldkit size doctor --install`")
        return 1
    if not install:
        out("        FIX: fieldkit size doctor --install   (builds it from the gathered source, offline, --locked)")
        return 1
    out(f"        building in {src} (offline, --locked: only the vendored crates are used)")
    r = fkproc.run([cargo, "build", "--release", "--offline", "--locked"], cwd=src)
    built = src / "target" / "release" / EXE
    if r.returncode != 0 or not built.is_file():
        out("FAILED  the build did not produce the program (see the cargo output above)")
        return 1
    bin_dir().mkdir(parents=True, exist_ok=True)
    shutil.copy2(built, bin_dir() / EXE)
    v, err = version(bin_dir() / EXE)
    if not v:
        out(f"FAILED  built, but it does not run: {err}")
        return 1
    if want:
        stamp().write_text(want, encoding="utf-8")
    out(f"OK      {v} installed at {bin_dir() / EXE}" + (f" (source {want})" if want else ""))
    return 0


def read_files(argv):
    """`find [--head N | --tail N | --lines A:B] [--max-bytes N] FILE ...` where every path is a file: gorilla-size
    walks folders and prints nothing for a file named by itself, so the lines are shown here (bounded, read-only).
    -> the exit code, or None when this is not such a call (the program then handles it)."""
    if argv[:1] != ["find"]:
        return None
    opts, paths, rest = {}, [], iter(argv[1:])
    for a in rest:
        if a in ("--head", "--tail", "--lines", "--max-bytes"):
            opts[a] = next(rest, "")
        elif a == "--paths":
            continue
        elif a.startswith("-"):
            return None
        else:
            paths.append(a)
    if not paths or not any(k != "--max-bytes" for k in opts) or not all(os.path.isfile(p) for p in paths):
        return None
    try:
        cap = int(opts.get("--max-bytes", 16384))
        first, last = 1, None
        if "--head" in opts:
            last = int(opts["--head"])
        if "--lines" in opts:
            a, _, b = opts["--lines"].partition(":")
            first, last = int(a or 1), int(b) if b else None
        tail = int(opts["--tail"]) if "--tail" in opts else None
    except ValueError:
        return None                                   # the program names the bad value
    for path in paths:
        print(f"file  {os.path.abspath(path)}")
        _show(path, first, last, tail, cap)
    return 0


def _show(path, first, last, tail, cap):
    with open(path, "rb") as f:
        if b"\0" in f.read(4096):
            print(f"  binary file, {os.path.getsize(path)} bytes: not shown")
            return
        f.seek(0)
        lines = ((n, raw) for n, raw in enumerate(iter(lambda: f.readline(cap + 1), b""), 1))
        if tail is not None:
            lines = deque(lines, maxlen=max(tail, 0))
        shown = 0
        for n, raw in lines:
            if last is not None and n > last:
                return
            if n < first:
                continue
            shown += len(raw)
            if shown > cap:
                print(f"  truncated at {cap} bytes (--max-bytes N shows more)")
                return
            text = raw.decode("utf-8", "replace").rstrip("\r\n")
            enc = sys.stdout.encoding or "utf-8"
            print(f"{n:>10}| " + text.encode(enc, "replace").decode(enc))


def list_shallow(argv):
    """`find ... --max-depth N ...`: bounded listing of one or more folders up to depth N
    (1 = immediate children only). Handled here so agents can list a single folder without
    walking a whole tree, and `gorilla-size` does not need a separate flag. Q16: `--depth` and `--maxdepth`
    (what small models type, after `size --depth` and find's `-maxdepth`) mean `--max-depth`."""
    argv = [re.sub(r"^--(?:max)?depth(?==|$)", "--max-depth", a) for a in argv]
    if argv[:1] != ["find"] or not any(a == "--max-depth" or a.startswith("--max-depth=") for a in argv[1:]):
        return None
    import fnmatch
    depth, paths, name_pat, kind, limit = None, [], None, None, None
    rest = iter(argv[1:])
    for a in rest:
        if a == "--max-depth":
            try:
                depth = int(next(rest, ""))
            except ValueError:
                print("invalid --max-depth value", file=sys.stderr)
                return 2
        elif a.startswith("--max-depth="):
            try:
                depth = int(a.split("=", 1)[1])
            except ValueError:
                print("invalid --max-depth value", file=sys.stderr)
                return 2
        elif a == "--paths":
            continue
        elif a == "--name":
            name_pat = next(rest, "*")
        elif a.startswith("--name="):
            name_pat = a.split("=", 1)[1]
        elif a in ("--files", "-f"):
            kind = "file"
        elif a in ("--dirs", "-d"):
            kind = "dir"
        elif a == "--limit":
            try:
                limit = int(next(rest, ""))
            except ValueError:
                return 2
        elif a.startswith("-"):
            return None
        else:
            paths.append(a)
    if depth is None or depth < 0:
        print("invalid --max-depth value", file=sys.stderr)
        return 2
    if not paths:
        paths = ["."]

    emitted = 0
    for root in paths:
        root_abs = os.path.abspath(root)
        if not os.path.exists(root_abs):
            print(f"not found: {root}", file=sys.stderr)
            return 1
        if depth == 0 or os.path.isfile(root_abs):
            print(root_abs)
            emitted += 1
            continue
        stack = [(root_abs, 1)]
        while stack:
            cur, cur_depth = stack.pop(0)
            try:
                entries = sorted(os.scandir(cur), key=lambda e: e.name.lower())
            except OSError:
                continue
            for entry in entries:
                is_dir = entry.is_dir(follow_symlinks=False)
                if kind == "file" and is_dir:
                    if cur_depth < depth:
                        stack.append((entry.path, cur_depth + 1))
                    continue
                if kind == "dir" and not is_dir:
                    continue
                if name_pat is None or fnmatch.fnmatch(entry.name.lower(), name_pat.lower()):
                    print(entry.path)
                    emitted += 1
                    if limit is not None and emitted >= limit:
                        return 0
                if is_dir and cur_depth < depth:
                    stack.append((entry.path, cur_depth + 1))
    return 0


def main(argv, prog="fieldkit size"):
    done = read_files(argv)
    if done is not None:
        return done
    done = list_shallow(argv)
    if done is not None:
        return done
    if argv[:1] == ["screen"]:
        from .size_screen import main as screen
        return screen(argv[1:])
    if argv[:1] == ["integrate"]:
        from .size_install import command as integrate
        return integrate(argv[1:], programs_dir())
    if argv[:1] == ["doctor"]:
        return doctor(install=_still_to_build("--install" in argv[1:]))
    if argv[:1] == ["where"]:
        exe = locate()
        print(exe if exe else "not here: fieldkit size doctor --install")
        return 0 if exe else 1
    if argv[:1] == ["record-help"]:
        return record_help()
    code = 0
    if argv[:1] == ["recycle"]:
        from . import saferemove                       # a worktree that is safe on GitHub is deleted, not binned (W3)
        argv, code = saferemove.recycle(argv)
        if argv is None:
            return code
    exe = locate()
    if not exe:
        if "--help" in argv or "-h" in argv:
            # a fresh download has no binary yet, but its options are still known (2026-10-19: every size card failed
            # the card check on GitHub CI and for a stranger, because --help needed the program)
            sub = next((a for a in argv if not a.startswith("-")), "")
            h = HELP_DIR / f"{sub or '_main'}.txt"
            if h.is_file():
                print(h.read_text(encoding="utf-8").rstrip())
                print(f"\n(gorilla-size is not built here yet: fieldkit size doctor --install. This help was recorded "
                      f"from the built program.)")
                return 0
        print(f"{prog}: gorilla-size is not here yet. Run: fieldkit size doctor --install", file=sys.stderr)
        return 2
    # pass the streams explicitly: a console-less parent (a tool's pipe) starts the child with CREATE_NO_WINDOW and, with no
    # handle named, the child's output went nowhere (2026-10-30: `fieldkit size --help` printed nothing there)
    sys.stdout.flush()
    if argv[:1] in (["recycle"], ["apply"], ["move"]) and not {"--help", "-h"} & set(argv):   # to the bin: one at a time
        from . import saferemove
        with saferemove.one_at_a_time(" ".join(a for a in argv[1:] if not a.startswith("-"))):
            return _run_renamed(exe, argv) or code
    if any(a in PLAN_SUBS for a in argv[:1]):
        return _run_renamed(exe, argv)
    if argv[:1] and argv[0] in SCAN_SUBS:
        return _run_scan(exe, argv)
    return fkproc.run([str(exe), *argv], stdout=sys.stdout, stderr=sys.stderr).returncode


#: the subcommands whose last lines tell the reader which command to run next
PLAN_SUBS = ("recycle", "apply", "undo", "move", "copy", "trash")


def rename_next(text):
    """gorilla-size is not on PATH in Git Bash or PowerShell; `fieldkit size` is. Every command the program tells the
    reader to run next ("gorilla-size apply PLAN", "gorilla-size undo JOURNAL") names the one that runs (2026-11-02, row 54)."""
    return re.sub(r"\bgorilla-size (apply|undo|recycle|move|copy|trash)\b", r"fieldkit size \1", text)


#: the subcommands that read a whole folder or drive: they pause while the computer is too hot (core/lowprio.py)
SCAN_SUBS = ("dupes", "find", "hash", "types", "newest", "empty", "reparse", "compare")


def _run_scan(exe, argv):
    """A long scan: below-normal priority (inherited from this process), paused while the heat budget says WAIT, and
    ended with Ctrl+C or when this window closes. Output goes straight to the person's console as before."""
    from fieldkit.core import lowprio
    p = fkproc.Popen([str(exe), *argv], stdout=sys.stdout, stderr=sys.stderr)
    stop, thread = lowprio.watch_child(p.pid, "size " + argv[0])
    try:
        return p.wait()
    except KeyboardInterrupt:
        fkproc.kill_tree(p.pid)
        return 130
    finally:
        stop.set()
        thread.join(timeout=2)


def _run_renamed(exe, argv):
    """Run the program with both streams read here, line by line (still live), and print them renamed."""
    import threading
    p = fkproc.Popen([str(exe), *argv], stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    from . import saferemove
    advice = []

    def pump(src, dst):
        for raw in iter(src.readline, b""):
            line = rename_next(raw.decode("utf-8", "replace"))
            advice.append(saferemove.no_room_advice(line))
            dst.write(line)
            dst.flush()
    seen = []
    t = threading.Thread(target=pump, args=(p.stderr, sys.stderr))
    t.start()
    pump(p.stdout, type("Tee", (), {"write": lambda self, s: (seen.append(s), sys.stdout.write(s))[1],
                                    "flush": lambda self: sys.stdout.flush()})())
    t.join()
    rc = p.wait()
    for tip in dict.fromkeys(a for a in advice if a):
        print(tip, file=sys.stderr)
    if rc == 0:
        note_undo(argv, "".join(seen))
    return rc


UNDO_LINE = re.compile(r"fieldkit size undo (\S+)")


def note_undo(argv, text):
    """A recycle, move or copy that was applied names its journal ("fieldkit size undo JOURNAL"): that is its own undo,
    so it goes into the action journal (`fk undo`). A plan names no journal. Never breaks the command."""
    try:
        m = UNDO_LINE.search(text)
        if argv[:1] not in (["recycle"], ["move"], ["copy"]) or not m or "--plan" in argv:
            return None
        from fieldkit.method import undo
        what = ", ".join(Path(a).name or a for a in argv[1:] if not a.startswith("-"))[:80]
        verb, words = ("recycle", f"you recycled {what}") if argv[0] == "recycle" else (
            "tool-run", f"you {'moved' if argv[0] == 'move' else 'copied'} {what}")
        return undo.record_command(verb, words, [sys.executable, "-m", "fieldkit", "size", "undo", m.group(1)])
    except Exception:  # noqa: BLE001
        return None


HELP_DIR = Path(__file__).resolve().parent / "size_help"
#: the subcommands whose --help is recorded ("" is the program itself)
HELP_SUBS = ("", "find", "types", "newest", "watch", "free", "compare", "hash", "dupes", "empty", "reparse", "copy",
             "move", "recycle", "undo", "trash", "apply", "bench", "profile")


def record_help():
    """Write each subcommand's --help from the built program into size_help/ (run after a gorilla-size upgrade; the
    drift test in tests/ fails when a recorded help no longer matches the program)."""
    exe = locate()
    if not exe:
        print("record-help needs the built program: fieldkit size doctor --install", file=sys.stderr)
        return 2
    HELP_DIR.mkdir(exist_ok=True)
    for sub in HELP_SUBS:
        r = fkproc.run([str(exe), *([sub] if sub else []), "--help"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        (HELP_DIR / f"{sub or '_main'}.txt").write_bytes(r.stdout.replace("\r\n", "\n").encode("utf-8"))
    print(f"recorded {len(HELP_SUBS)} help text(s) in {HELP_DIR}")
    return 0
