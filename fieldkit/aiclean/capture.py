"""Fresh start before a capture.

Before Fieldkit records a long job, the old noise of every AI tool (chats, scratch, tool output, logs, caches)
is MOVED into one plain folder on the Desktop, where the person can look at it and decide. Nothing is deleted.
Nothing goes to the Recycle Bin either: it holds only a few percent of the drive and silently drops the oldest
items for good when it is full.

The folder keeps the original path structure under files/, a MANIFEST.tsv (one line per moved place: size,
where it was, where it is now) and a put-back script: one double-click moves everything back where it was,
never over something new.

This file runs on its own too (it is copied into every archive as put_back.py):
    python put_back.py ARCHIVE-FOLDER
"""
import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import sys
import time

FRESH = 15 * 60                    # changed in the last 15 minutes: being written right now, never moved
FOLDER = "AI history before capture %s"
FILES = "files"
MANIFEST = "MANIFEST.tsv"
MARKER = "CAPTURE-START.txt"
WORDS = "put-back-words.json"
COLUMNS = ("status", "bytes", "source", "archived_as", "when")
WIN = os.name == "nt"


# ---------------------------------------------------------------- paths
def ext(path):
    """Windows: the \\\\?\\ form, so paths over 260 characters can be moved too."""
    if not WIN or path.startswith("\\\\?\\"):
        return path
    p = os.path.abspath(path)
    return "\\\\?\\UNC\\" + p[2:] if p.startswith("\\\\") else "\\\\?\\" + p


def desktop(home):
    """The person's real Desktop folder (where they look), or the home folder when there is none."""
    if WIN:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                p = os.path.expandvars(winreg.QueryValueEx(k, "Desktop")[0])
            if os.path.isdir(p):
                return p
        except OSError:
            pass
    else:
        try:
            with open(os.path.join(home, ".config", "user-dirs.dirs"), encoding="utf-8") as fh:
                for line in fh:
                    m = re.match(r'\s*XDG_DESKTOP_DIR="(.*)"', line)
                    if m:
                        p = m.group(1).replace("$HOME", home)
                        if os.path.isdir(p):
                            return p
        except OSError:
            pass
    p = os.path.join(home, "Desktop")
    return p if os.path.isdir(p) else home


def new_root(base, now=None):
    """A new, empty archive folder named after the minute it starts: never mixed with an earlier one."""
    stamp = _dt.datetime.fromtimestamp(now or time.time()).strftime("%Y-%m-%d %H-%M")
    root = os.path.join(base, FOLDER % stamp)
    n = 2
    while os.path.lexists(root):
        root = os.path.join(base, FOLDER % stamp + " (%d)" % n)
        n += 1
    return root


def target_for(root, src):
    """A path on a drive or under the Linux home folder keeps its whole shape inside ROOT/files, one folder per part."""
    p = os.path.abspath(src)
    drive, rest = os.path.splitdrive(p)
    if drive.startswith("\\\\"):
        head = ["UNC"] + [x for x in re.split(r"[\\/]+", drive) if x]
    elif drive:
        head = [drive.rstrip(":")]
    else:
        head = []
    parts = [x for x in re.split(r"[\\/]+", rest) if x]
    return os.path.join(root, FILES, *(head + parts))


def newest(path, stop_after=None):
    """(bytes, newest change time) of a file or folder, in one walk. Links are counted, never followed."""
    try:
        st = os.lstat(ext(path))
    except OSError:
        return 0, 0
    if not os.path.isdir(ext(path)) or os.path.islink(path):
        return st.st_size, st.st_mtime
    size, new = 0, st.st_mtime
    todo = [ext(path)]
    while todo:
        d = todo.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        s = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    new = max(new, s.st_mtime)
                    if e.is_dir(follow_symlinks=False):
                        todo.append(e.path)
                    else:
                        size += s.st_size
        except OSError:
            continue
        if stop_after and new > stop_after:
            break
    return size, new


def is_fresh(path, now=None):
    """Something inside changed in the last 15 minutes."""
    cut = (now or time.time()) - FRESH
    return newest(path, stop_after=cut)[1] > cut


# ---------------------------------------------------------------- the move and the way back
def _row(fh, status, size, src, dst):
    fh.write("\t".join([status, str(int(size or 0)), src, dst, _dt.datetime.now().isoformat(timespec="seconds")]) + "\n")
    fh.flush()                     # written after every place: a stop half way still leaves an exact list


def _move_one(src, dst, size, fh, left, depth=0):
    """Rename (same drive: instant, nothing is copied). A folder with one open file inside is split: everything
    else still moves, only the open piece stays. Returns bytes moved."""
    if os.path.lexists(ext(dst)):
        left.append((src, "something is already in the archive at that place"))
        return 0
    try:
        os.makedirs(ext(os.path.dirname(dst)), exist_ok=True)
        os.rename(ext(src), ext(dst))
    except OSError as ex:
        cross = getattr(ex, "winerror", None) == 17 or getattr(ex, "errno", None) == 18
        if cross:
            left.append((src, "on another drive: it would have to be copied, so it stays"))
            return 0
        if depth < 8 and os.path.isdir(ext(src)) and not os.path.islink(src):
            got = 0
            try:
                names = os.listdir(ext(src))
            except OSError:
                names = []
            if not names:
                left.append((src, "could not be moved (%s)" % ex.__class__.__name__))
                return 0
            for n in names:
                s = os.path.join(src, n)
                got += _move_one(s, os.path.join(dst, n), newest(s)[0], fh, left, depth + 1)
            return got
        left.append((src, "in use or not allowed (%s)" % ex.__class__.__name__))
        return 0
    _row(fh, "MOVED", size, src, dst)
    return size or 0


def move_all(items, root, tick=None):
    """items: dicts with path and bytes. -> (moved bytes, moved count, left [(path, why)])."""
    os.makedirs(ext(os.path.join(root, FILES)), exist_ok=True)
    man = os.path.join(root, MANIFEST)
    new = not os.path.exists(man)
    moved, count, left = 0, 0, []
    with open(man, "a", encoding="utf-8") as fh:
        if new:
            fh.write("\t".join(COLUMNS) + "\n")
        for n, i in enumerate(sorted(items, key=lambda x: len(x["path"])), 1):
            if tick:
                tick(i["path"], n)
            if not os.path.lexists(ext(i["path"])):
                continue                    # already inside a place moved before
            before = len(left)
            got = _move_one(i["path"], target_for(root, i["path"]), i.get("bytes") or 0, fh, left)
            moved += got
            count += 1 if len(left) == before else 0
    return moved, count, left


def read_manifest(root):
    rows = []
    try:
        with open(os.path.join(root, MANIFEST), encoding="utf-8") as fh:
            head = fh.readline().rstrip("\n").split("\t")
            for line in fh:
                vals = line.rstrip("\n").split("\t")
                if len(vals) == len(head):
                    rows.append(dict(zip(head, vals)))
    except OSError:
        return None
    return rows


def put_back(root):
    """Everything in the manifest goes back where it was; something new in its place is never overwritten.
    -> (back count, back bytes, stayed [(path, why)], log path) or None when there is no manifest."""
    rows = read_manifest(root)
    if rows is None:
        return None
    back, size, stayed = 0, 0, []
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    log = os.path.join(root, "PUT-BACK-LOG-%s.tsv" % stamp)
    with open(log, "w", encoding="utf-8") as fh:
        fh.write("\t".join(COLUMNS) + "\n")
        for r in reversed([r for r in rows if r.get("status") == "MOVED"]):
            src, dst = r["source"], r["archived_as"]
            if not os.path.lexists(ext(dst)):
                continue                    # already put back (or taken out by hand)
            if os.path.lexists(ext(src)):
                stayed.append((dst, "something new is at %s now: left in the archive" % src))
                _row(fh, "STAYED", r["bytes"], src, dst)
                continue
            try:
                os.makedirs(ext(os.path.dirname(src)), exist_ok=True)
                os.rename(ext(dst), ext(src))
            except OSError as ex:
                stayed.append((dst, "could not be moved back (%s)" % ex.__class__.__name__))
                _row(fh, "STAYED", r["bytes"], src, dst)
                continue
            back += 1
            size += int(r["bytes"] or 0)
            _row(fh, "BACK", r["bytes"], src, dst)
    return back, size, stayed, log


def write_put_back(root, words):
    """put_back.py (this very file) and a double-click script beside it, so the way back works even when the
    cleaner's own folder is gone. words: the finished sentences in the person's language."""
    shutil.copyfile(os.path.abspath(__file__), os.path.join(root, "put_back.py"))
    with open(os.path.join(root, WORDS), "w", encoding="utf-8") as fh:
        json.dump(words, fh, ensure_ascii=False, indent=1)
    py = sys.executable or "python"
    if WIN:
        path = os.path.join(root, words["script"] + ".bat")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write('@echo off\r\nchcp 65001 >nul\r\ncd /d "%%~dp0"\r\n'
                     'if exist "%s" ("%s" put_back.py "%%~dp0.") else (py -3 put_back.py "%%~dp0.")\r\npause\r\n'
                     % (py, py))
    else:
        path = os.path.join(root, words["script"] + ".sh")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write('#!/bin/sh\ncd "$(dirname "$0")"\nexec python3 put_back.py "$(pwd)"\n')
        os.chmod(path, 0o755)
    return path


def write_marker(where, now, count, size_text, root):
    """CAPTURE-START.txt: the moment the capture starts, in the archive and in the cleaner's map folder."""
    t = _dt.datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds")
    text = ("CAPTURE START\ntime: %s\nepoch: %d\nmoved before it: %d places, %s\narchive: %s\n"
            % (t, int(now), count, size_text, root))
    out = []
    for d in where:
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, MARKER)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)
        out.append(p)
    return out


# ---------------------------------------------------------------- Claude app sessions
def open_sessions_by_app(roots):
    """{app folder: sessions that app still lists (not archived)}. An unreadable record counts as open."""
    out = {}
    for root in roots:
        n = 0
        for dirpath, _dirs, files in os.walk(os.path.join(root, "claude-code-sessions")):
            for f in files:
                if f.startswith("local_") and f.endswith(".json"):
                    try:
                        with open(os.path.join(dirpath, f), encoding="utf-8") as fh:
                            n += json.load(fh).get("isArchived") is not True
                    except (OSError, ValueError):
                        n += 1
        if n:
            out[root] = n
    return out


class KeepIds(set):
    """The kept session ids. `unreadable` is True when Fieldkit is installed but who Zero is could not be read:
    the list is then missing Zero, so nothing is offered (G19.314)."""
    unreadable = False


def live_keep_ids(extra=(), fieldkit=None):
    """Session ids the person keeps running (Zero and those named with --keep-session): listed, never offered.
    Zero is asked from Fieldkit itself (read only) when Fieldkit is installed."""
    from fieldkit import proc as fkproc
    ids = KeepIds(x.strip().lower() for x in extra if x and x.strip())
    if fieldkit:
        try:
            r = fkproc.run([fieldkit, "zero", "--json"], capture_output=True, text=True, timeout=30, moving=True)
            station = ((json.loads(r.stdout or "{}").get("net") or {}).get("zero") or {}).get("station") or ""
            m = re.match(r"\w+:([0-9a-f]{6,})@", station)
            if m:
                ids.add(m.group(1))
        except (OSError, ValueError, subprocess.SubprocessError):
            ids.unreadable = True
    return ids


def keep_hit(path, ids):
    """A part of the path starts with a kept session id (session folders and transcripts carry the id)."""
    if not ids:
        return False
    for x in re.split(r"[\\/]+", path.lower()):
        x = x[6:] if x.startswith("local_") else x
        if any(x.startswith(i) for i in ids):
            return True
    return False


# ---------------------------------------------------------------- Fieldkit's own stores
# Data, not code: which entries of a Fieldkit store are raw events (they move) and which are distilled knowledge
# (they stay). Anything not named here is shown locked: "check by hand".
FK_RAW_DIRS = {"agent-runs", "ci-waits", "dumps", "eta", "ghnow", "liveness", "pytest-tmp", "roundup", "telemetry",
               "tmp-align-tree", "terminal", "rotate", "trim", "gh-cache", "cache", "hook-events", "events"}
FK_RAW_FILES = (r".*\.log", r".*\.log\..*", r".*\.err", r"hook-bytes\.jsonl", r"hook-held\.txt",
                r"fieldkit-find-.*\.(tsv|idx)", r".*\.tsv\..*\.idx")
FK_KEEP_DIRS = {"coordination", "ideas", "keep", "owner", "rules-store", "briefs", "handover", "journal", "undo",
                "plans", "mandate", "mandate-prereqs", "mandate-renewal", "machines", "zero", "queue", "capture",
                "lifecycle", "sessions", "evidence", "bin", "goals", "reports", "cards", "signatures", "registry",
                "tools", "rules", "recipes", "skills", "lessons", "archive", "link", "admission"}
FK_KEEP_FILES = (r".*\.md", r".*\.ya?ml", r".*\.json", r".*\.lock", r"rules-.*", r".*\.patch", r".*\.py")


def fk_kind(name, is_dir):
    """raw | keep | check"""
    low = name.lower()
    if is_dir:
        if low in FK_RAW_DIRS:
            return "raw"
        if low in FK_KEEP_DIRS or low.startswith("rules-backup"):
            return "keep"
        return "check"
    if any(re.fullmatch(p, low) for p in FK_RAW_FILES):
        return "raw"
    if any(re.fullmatch(p, low) for p in FK_KEEP_FILES):
        return "keep"
    return "check"


def fieldkit_stores(home, local=None):
    """[(store folder, inside a git checkout?)] on this computer."""
    out = []
    for p in (os.path.join(home, ".fieldkit"), os.path.join(home, ".local", "state", "fieldkit"),
              os.path.join(home, ".local", "share", "fieldkit")):
        out.append((p, False))
    if local:
        out += [(os.path.join(local, "fieldkit"), False), (os.path.join(local, "gorilla"), False)]
    scripts = os.path.join(home, "Documents", "Scripts")
    try:
        names = sorted(os.listdir(scripts))
    except OSError:
        names = []
    for n in names:
        repo = os.path.join(scripts, n)
        if os.path.isdir(os.path.join(repo, "fieldkit")) and os.path.isdir(os.path.join(repo, "state")):
            out.append((os.path.join(repo, "state"), True))
    return [(p, g) for p, g in out if os.path.isdir(p)]


def git_ignored(path):
    """git itself says the path is ignored (never part of the project). No git or no answer: not ignored."""
    from fieldkit import proc as fkproc
    git = shutil.which("git")
    if not git:
        return False
    try:
        r = fkproc.run([git, "-C", os.path.dirname(path), "check-ignore", "-q", path],
                           capture_output=True, timeout=30, moving=True)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def fieldkit_plan(stores, now=None, ignored=git_ignored):
    """-> (items, kept [(pid, why: path)]): old raw events move; distilled knowledge stays; the rest is locked."""
    now = now or time.time()
    cut = now - FRESH
    items, kept = [], []

    def raw(path, depth=0):
        size, new = newest(path)
        if new <= cut:
            items.append({"pid": "fieldkit", "path": path, "portable": path, "role": "L", "bytes": size,
                          "status": "PRESENT", "what": None})
            return
        if depth == 0 and os.path.isdir(path) and not os.path.islink(path):
            try:
                with os.scandir(path) as it:
                    kids = sorted(e.path for e in it)
            except OSError:
                kids = []
            for k in kids:
                raw(k, 1)
            return
        kept.append(("fieldkit", "changed recently: " + path))

    for store, in_git in stores:
        try:
            with os.scandir(store) as it:
                entries = sorted(((e.name, e.path, e.is_dir(follow_symlinks=False), e.is_symlink()) for e in it))
        except OSError:
            continue
        for name, path, is_dir, link in entries:
            kind = "check" if link else fk_kind(name, is_dir)
            if kind == "raw" and in_git and not ignored(path):
                kind = "check"                     # part of a git project: never touched
            if kind == "keep":
                kept.append(("fieldkit", "Fieldkit's distilled knowledge (tools, cards, signatures, registry), kept: "
                             + path))
            elif kind == "check":
                kept.append(("fieldkit", "not sure what it is - check by hand: " + path))
            else:
                raw(path)
    return items, kept


# ---------------------------------------------------------------- standalone: put everything back
def main(argv):
    root = os.path.abspath(argv[0] if argv else os.path.dirname(os.path.abspath(__file__)))
    words = {}
    try:
        with open(os.path.join(root, WORDS), encoding="utf-8") as fh:
            words = json.load(fh)
    except (OSError, ValueError):
        pass
    res = put_back(root)
    if res is None:
        print(words.get("none", "No MANIFEST.tsv in {f}").format(f=root))
        return 1
    back, _size, stayed, log = res
    print(words.get("done", "Put back {n} places. {s} stayed in the archive: {f}").format(n=back, s=len(stayed), f=log))
    for path, why in stayed[:20]:
        print("   " + path + "  -  " + why)
    return 3 if stayed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
