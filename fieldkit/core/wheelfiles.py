# Version: 1.0.0 · 2026-12-30
"""Bring the installed copy level by writing only the files that changed (`editable.wheel` calls this first).

2026-12-30: after every merge pip built and compiled all 2,289 files of the copy again: 90 of the 127 CPU-seconds of a
keeper round, up to 29 times a day, on an old disk minutes each time. A merge changes 5 to 40 files. Git names them; they
are written beside the copy and change places by renaming (wheelswap.swap: all of them or none), the copy must start, and
the record pip keeps of it is brought level too. Anything this way cannot judge (packaging files changed, an unknown
commit, a held file) is said in one line and pip does the whole job as before.
"""
import base64
import csv
import hashlib
import importlib.util
import io
import py_compile
import shutil
import sys
from pathlib import Path

from fieldkit import proc as fkproc

from . import wheelswap

STAGE = "fieldkit-files"
PACKAGING = ("pyproject.toml", "setup.py", "setup.cfg", "MANIFEST.in", "LICENSE")


def _git(src, *args, run):
    r = run(["git", "-C", str(src), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise ValueError(f"git {args[0]} gave no answer")
    return [x for x in r.stdout.split("\0") if x]


def loose(src, run=fkproc.run):
    """-> the files under fieldkit/ that are not as the commit `src` stands on has them, the ones git ignores too (the
    command tree is one): the stamp keeps the names, so the next update knows that the copy may hold them."""
    names = {*_git(src, "diff", "--name-only", "--no-renames", "-z", "HEAD", "--", "fieldkit", run=run),
             *_git(src, "ls-files", "-o", "-z", "--", "fieldkit", run=run)}
    return sorted(n for n in names if not _is_code_cache(n))


def same_python(a, b):
    """pythonw.exe is python.exe without a window: the keeper runs under one, a person under the other."""
    return bool(a and b) and Path(a).with_name(Path(a).name.replace("pythonw", "python")) == \
        Path(b).with_name(Path(b).name.replace("pythonw", "python"))


def _asked(src, have, run):
    """-> the names that may differ from the copy; ValueError when only a whole build is right."""
    if not have.get("commit") or not isinstance(have.get("loose"), list):
        raise ValueError("the stamp does not say what the copy holds")
    if have.get("source") != str(src) or not same_python(have.get("python"), sys.executable):
        raise ValueError("the copy was made from another folder or by another Python")
    if _git(src, "diff", "--name-only", "-z", have["commit"], "--", *PACKAGING, run=run):
        raise ValueError("a packaging file changed")
    since = _git(src, "diff", "--name-only", "--no-renames", "-z", have["commit"], "--", "fieldkit", run=run)
    return {*since, *have["loose"], *loose(src, run)}


def _record(info):
    with open(info / "RECORD", encoding="utf-8", newline="") as f:
        return {row[0]: row for row in csv.reader(f) if row}


def _line(rel, data):
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    return [rel, "sha256=" + digest, str(len(data))]


def _is_code_cache(rel):
    return "__pycache__/" in rel or rel.endswith(".pyc")


def _origin(rel):
    """The file a recorded name stands for: compiled code goes when its source goes."""
    return importlib.util.source_from_cache(rel) if _is_code_cache(rel) and "__pycache__/" in rel else rel


def _changes(src, site, names, record):
    """-> ({name: new bytes}, [names that go])."""
    gone = sorted(n for n in record if n.startswith("fieldkit/") and not (src / _origin(n)).is_file())
    new = {}
    for rel in sorted(n for n in names if not _is_code_cache(n) and (src / n).is_file()):
        data = (src / rel).read_bytes()
        if not (site / rel).is_file() or (site / rel).read_bytes() != data:
            new[rel] = data
    return new, gone


def _staged(src, site, info, stage, new, gone, record):
    """Write the new files and the new record into `stage`. -> the rows for wheelswap.swap."""
    for rel in gone:
        record.pop(rel, None)
    record.update({rel: _line(rel, data) for rel, data in new.items()})
    text = io.StringIO()
    csv.writer(text, lineterminator="\n").writerows(record.values())
    files = {**new, f"{info.name}/RECORD": text.getvalue().encode("utf-8")}
    rows = []
    for n, rel in enumerate([*files, *gone]):
        if rel in files:
            (stage / f"new{n}").write_bytes(files[rel])
            if rel in new:
                shutil.copymode(src / rel, stage / f"new{n}")
            (site / rel).parent.mkdir(parents=True, exist_ok=True)
        rows.append((site / rel, stage / f"new{n}" if rel in files else None, stage / f"old{n}"))
    return rows


def _undo(rows):
    """The copy as it was: every row the other way round."""
    for used, new, aside in reversed(rows):
        if new is not None:
            wheelswap._move(used, new)
        if aside.exists():
            wheelswap._move(aside, used)


def _starts(root, run):
    return run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); import fieldkit.cli", str(root)],
               capture_output=True, text=True).returncode == 0


def _site():
    from fieldkit.core import installed
    return next((c.parent for c in installed._site_copies() if c.name == "fieldkit"), None)


def _apply(src, have, site, stage, run):
    info = sorted(site.glob("fieldkit-*.dist-info"))
    if len(info) != 1:
        raise ValueError("there is not exactly one record of the copy")
    names, record = _asked(src, have, run), _record(info[0])
    new, gone = _changes(src, site, names, record)
    if new or gone:
        if not _starts(src, run):
            raise ValueError("the new files do not start")
        stage.mkdir()
        rows = _staged(src, site, info[0], stage, new, gone, record)
        wheelswap.swap(rows)
        if not _starts(site, run):
            _undo(rows)
            raise ValueError("the copy did not start with the new files; the old ones are back")
        for rel in (r for r in new if r.endswith(".py")):
            py_compile.compile(str(site / rel), doraise=False, quiet=2)
    return len(new), len(gone)


def update(src, have, site=None, run=fkproc.run):
    """`have`: the stamp of the copy. -> "" when the copy is level with the files of `src`, else why pip must do it."""
    site = Path(site or _site() or "")
    if not (site / "fieldkit").is_dir():
        return "no wheel is installed yet"
    stage = site.parent / STAGE                        # the same disk: a rename, never a copy
    shutil.rmtree(stage, ignore_errors=True)           # what an update stopped halfway left
    try:
        new, gone = _apply(Path(src), have, site, stage, run)
    except (OSError, ValueError, csv.Error) as e:
        return str(e)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    print(f"fk wheel: {new} file(s) written, {gone} taken out; the rest was level")
    return ""
