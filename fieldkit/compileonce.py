"""fieldkit compileonce: ahead-of-time Python bytecode pre-compilation (.pyc in __pycache__) for Fieldkit and kits.

Owner order, 2026-11-14:
  "MAKE SURE THE PYTHON CODE COMPILES SO WE DON'T HAVE TO RECOMPILE IT ON THE FLY EVERYTIME THE TOOLS START and make
   us OVERLOAD THE PROCESSOR and LOSE TIME."

Both [L15-WIN] (Windows) and [VAIO-LNX] (Linux) run this deterministically on `fieldkit sync --apply`, on
`fieldkit peers link restart`, and on demand:

    fieldkit compileonce [build] [--root DIR] [--force] [--json]   compile every .py in fieldkit/ and kits/ to .pyc
    fieldkit compileonce check   [--root DIR] [--json]             verify every .py has a current .pyc (exit 3 if stale)
"""
from __future__ import annotations

import importlib.util
import json
import py_compile
import struct
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIRS = ("fieldkit", "kits")
PFIND_FILE = "toolbox/pfind/pfind.py"
DEFAULT_FILES = ("install_skills.py", PFIND_FILE)
SKIP_PARTS = {".git", ".venv", "venv", "__pycache__", "node_modules", "state", ".pytest_cache", ".mypy_cache", ".ruff_cache"}


def iter_py_files(root: Path = ROOT, dirs: tuple[str, ...] = DEFAULT_DIRS) -> list[Path]:
    """Return all tracked/source .py files under root/fieldkit, root/kits, and top-level scripts."""
    root = Path(root).resolve()
    out: list[Path] = []
    for name in DEFAULT_FILES:
        f = root / name
        if f.is_file():
            out.append(f)
    for d in dirs:
        base = root / d
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.py")):
            if any(part in SKIP_PARTS for part in p.parts):
                continue
            if p.is_file():
                out.append(p)
    return out


def checked_pfind(py_file: Path):
    """Return the exact checked payload, with no source loader or compile fallback."""
    pyc = Path(importlib.util.cache_from_source(str(py_file), optimization=""))
    artifact = pyc.read_bytes()
    if len(artifact) <= 16 or artifact[:4] != importlib.util.MAGIC_NUMBER:
        raise ValueError("incompatible bytecode header")
    if artifact[4:8] != b"\x03\x00\x00\x00":
        raise ValueError("pfind bytecode must use checked hashes")
    if artifact[8:16] != importlib.util.source_hash(py_file.read_bytes()):
        raise ValueError("stale pfind bytecode")
    return artifact[16:]


def prepare_pfind(py_file: Path):
    pyc = importlib.util.cache_from_source(str(py_file), optimization="")
    return py_compile.compile(str(py_file), cfile=pyc, doraise=True, optimize=0,
                              invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)


def compile_source(py_file, root):
    if py_file == root / PFIND_FILE:
        prepare_pfind(py_file)
    else:
        py_compile.compile(str(py_file), doraise=True)


def _pfind_is_fresh(py_file: Path) -> tuple[bool, Path, str]:
    pyc_path = Path(importlib.util.cache_from_source(str(py_file), optimization=""))
    try:
        checked_pfind(py_file)
    except (OSError, ValueError) as exc:
        return False, pyc_path, str(exc)
    return True, pyc_path, "ok"


def pyc_is_fresh(py_file: Path) -> tuple[bool, Path, str]:
    """Check whether `py_file` has an up-to-date PEP 3147 `.pyc` file with matching magic, source mtime, and size."""
    if py_file.parts[-3:] == Path(PFIND_FILE).parts:
        return _pfind_is_fresh(py_file)
    pyc_path = Path(importlib.util.cache_from_source(str(py_file)))
    if not pyc_path.is_file():
        return False, pyc_path, "missing"
    try:
        st = py_file.stat()
        with pyc_path.open("rb") as fh:                   # the header alone, not the whole file
            header = fh.read(16)
    except OSError as e:
        return False, pyc_path, f"unreadable: {e}"
    if len(header) < 16:
        return False, pyc_path, "truncated header"
    magic, flags, mtime_u32, size_u32 = struct.unpack("<4sIII", header)
    if magic != importlib.util.MAGIC_NUMBER:
        return False, pyc_path, "magic mismatch"
    if flags == 0:
        exp_mtime = int(st.st_mtime) & 0xFFFFFFFF
        exp_size = st.st_size & 0xFFFFFFFF
        if mtime_u32 != exp_mtime or size_u32 != exp_size:
            return False, pyc_path, f"stale header (pyc={mtime_u32}/{size_u32}, src={exp_mtime}/{exp_size})"
    return True, pyc_path, "ok"


def check(root: Path = ROOT, dirs: tuple[str, ...] = DEFAULT_DIRS) -> dict:
    """Verify every .py file under root has a fresh .pyc file."""
    root = Path(root).resolve()
    files = iter_py_files(root, dirs=dirs)
    stale: list[dict] = []
    fresh = 0
    for f in files:
        ok, pyc, reason = pyc_is_fresh(f)
        if ok:
            fresh += 1
        else:
            stale.append({"file": str(f.relative_to(root)), "pyc": str(pyc), "why": reason})
    return {
        "ok": len(stale) == 0 and len(files) > 0,
        "root": str(root),
        "total": len(files),
        "fresh": fresh,
        "stale_count": len(stale),
        "stale": stale,
    }


def _compile_one(f: Path, root: Path) -> str:
    """-> "" when `f` has its bytecode now, else why not. If __pycache__ or its .pyc was left root-owned inside a
    user-writable package directory, the stale __pycache__ is moved out of the way and it is tried once more."""
    try:
        compile_source(f, root)
        return ""
    except PermissionError as e:
        pyc_dir, first = f.parent / "__pycache__", e
    except (py_compile.PyCompileError, OSError) as e:
        return str(e)
    if not pyc_dir.is_dir():
        return str(first)
    try:
        pyc_dir.rename(f.parent / f".pycache-stale-{int(time.time())}")
        compile_source(f, root)
        return ""
    except (py_compile.PyCompileError, OSError) as e:
        return str(e)


def build(root: Path = ROOT, dirs: tuple[str, ...] = DEFAULT_DIRS, force: bool = False) -> dict:
    """Compile every .py file under root that has no current .pyc: only those, one after another, in this process.
    2026-12-24: every update started one Python for each processor of the computer and handed them all 1,192 files,
    also when none had changed: 6 CPU-seconds here, and more memory than a 4 GB laptop has free."""
    t0 = time.monotonic()
    root = Path(root).resolve()
    files = iter_py_files(root, dirs=dirs)
    stale = [f for f in files if force or not pyc_is_fresh(f)[0]]
    errors = [{"file": str(f.relative_to(root)), "error": why} for f in stale if (why := _compile_one(f, root))]
    left = sum(not pyc_is_fresh(f)[0] for f in stale)
    return {
        "ok": not errors and not left and bool(files),
        "root": str(root),
        "total": len(files),
        "fresh": len(files) - left,
        "compiled_now": len(stale) - len(errors),
        "stale_count": left,
        "errors": errors,
        "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 1),
    }


def main(argv=None) -> int:
    import argparse

    ap = argparse.ArgumentParser(
        prog="fieldkit compileonce",
        description="Ahead-of-time Python bytecode pre-compilation (.pyc) so tools never recompile on the fly.",
    )
    ap.add_argument("action", nargs="?", default="build", choices=("build", "check"), help="build (default) or check")
    ap.add_argument("--root", default=str(ROOT), help="repository root (default: Fieldkit root)")
    ap.add_argument("--force", action="store_true", help="recompile all .pyc files even if already fresh")
    ap.add_argument("--json", action="store_true", help="output JSON")
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    if a.action == "check":
        res = check(root)
        if a.json:
            print(json.dumps(res, indent=2))
        elif res["ok"]:
            print(f"COMPILEONCE CHECK: OK ({res['fresh']}/{res['total']} .pyc files fresh)")
        else:
            for s in res["stale"][:20]:
                print(f"  [STALE] {s['file']}: {s['why']}")
            print(f"COMPILEONCE CHECK: STALE ({res['stale_count']} of {res['total']} missing or stale; exit 3)")
            import sys

            from fieldkit import readable                # here: the installer runs `build` before anything else is there
            readable.err("NEXT: fieldkit compileonce build", stream=sys.stdout)
        return 0 if res["ok"] else 3

    res = build(root, force=a.force)
    if a.json:
        print(json.dumps(res, indent=2))
    elif res["ok"]:
        print(
            f"COMPILEONCE: OK ({res['fresh']}/{res['total']} .pyc files ready, "
            f"{res['compiled_now']} compiled in {res['elapsed_ms']} ms, 0 errors)"
        )
    else:
        for err in res["errors"]:
            print(f"  [ERROR] {err['file']}: {err['error']}")
        print(f"COMPILEONCE: FAILED ({len(res['errors'])} syntax/compile error(s), {res['stale_count']} stale)")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
