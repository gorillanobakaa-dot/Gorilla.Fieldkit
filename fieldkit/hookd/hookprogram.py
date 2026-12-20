"""The compiled hook program follows its source.

Every hook starts `rust/gorilla-hook/target/release/gorilla-hook`. Git never carries that file, so an update that moves
the installed copy moves the source and leaves the old program running: on 2026-12-20 a merged and "installed" repair
was still not live, because the program dated from 6 December. `installed sync` calls `follow`: when the source in HEAD
is not the one the program was built from, the recipe runs once in the background and the result is written beside the
program. The sync never waits for it and never fails because of it.

    python -m fieldkit.hookd.hookprogram TREE        build now, in this window, and record the result
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .. import proc as fkproc
from ..core.checkout_hold import _alive, _born
from .rustproof import binary_path

RECIPE = "gorilla-hook"
TRIES = 3                      # a source that does not build is said, not built again at every sync for months
COMMAND = "python -m fieldkit.hookd.hookprogram"

def source_id(tree):
    """The git id of rust/gorilla-hook in HEAD: it changes with the source and with nothing else."""
    r = fkproc.run(["git", "-C", str(tree), "rev-parse", "--verify", "-q", "HEAD:rust/gorilla-hook"], capture_output=True,
                   text=True, timeout=60)
    return r.stdout.strip() if r.returncode == 0 else ""

def state_path(tree):
    return binary_path(tree).with_name("built-from.json")

def read(tree):
    try:
        row = json.loads(state_path(tree).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return row if isinstance(row, dict) else {}

def write(tree, **row):
    part = state_path(tree).with_suffix(f".{os.getpid()}.part")
    part.write_text(json.dumps(row), encoding="utf-8")
    os.replace(part, state_path(tree))

def digest(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""

def has_cargo():
    return bool(shutil.which("cargo") or any((Path.home() / ".cargo" / "bin" / n).is_file() for n in ("cargo", "cargo.exe")))

def start(tree):
    """The build, in the background: -> its pid."""
    kw = {} if os.name == "nt" else {"start_new_session": True}
    with open(state_path(tree).with_name("built-from.log"), "wb") as log:
        return fkproc.Popen([sys.executable, "-m", "fieldkit.hookd.hookprogram", str(tree)], cwd=str(tree),
                            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **kw).pid

def follow(tree, start=start, cargo=has_cargo, alive=_alive):
    """-> "" when the program matches its source (or this computer uses no compiled program), else one clause that
    says what was started or what is wrong."""
    program = binary_path(tree)
    if not program.is_file():
        return ""                                      # the hooks run through the Python client here
    want = source_id(tree)
    row = read(tree)
    if not want or (row.get("source") == want and row.get("state") == "ok" and row.get("sha256") == digest(program)):
        return ""
    if row.get("state") == "building" and row.get("pid") and alive(row["pid"], row.get("born")):
        return "; hook program: its rebuild is still running"
    tries = int(row.get("tries") or 0) if row.get("source") == want and row.get("state") != "ok" else 0
    old = "; hook program OUTDATED: the hooks still run the old one"
    if not cargo():
        return f"{old}, and this computer has no Rust compiler (cargo) to rebuild it"
    if tries >= TRIES:
        return f"{old}; {tries} rebuilds failed. See {state_path(tree).with_name('built-from.log')}, then: {COMMAND} \"{tree}\""
    try:
        write(tree, source=want, state="building", tries=tries + 1, pid=0)
        pid = start(tree)
        write(tree, source=want, state="building", tries=tries + 1, pid=pid, born=_born(pid))
    except OSError as e:
        return f"{old}; the rebuild did not start ({str(e)[:80]})"
    return "; hook program: its source changed, rebuild started in the background"

def build(tree, run=fkproc.run):
    """Run the recipe and record what the program on disk was really built from. -> exit code."""
    want, row = source_id(tree), read(tree)
    tries = int(row.get("tries") or 1) if row.get("source") == want else 1
    code = run([sys.executable, "-m", "fieldkit", "emerge", "run", RECIPE, "--no-fix"], cwd=str(tree)).returncode
    program = binary_path(tree)
    sha = digest(program)
    try:
        pinned = sha and sha in program.with_name("SHA256SUMS").read_text(encoding="utf-8")
    except OSError:
        pinned = False
    ok = code == 0 and bool(pinned) and source_id(tree) == want
    write(tree, source=want, state="ok" if ok else "failed", tries=tries, sha256=sha)
    print(f"hook program: {'PASS: built from' if ok else 'FAIL: not proven built from'} source {want[:10]}")
    return 0 if ok else 1

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0].startswith("-"):
        print(__doc__)
        return 0 if argv in (["-h"], ["--help"]) else 2
    return build(Path(argv[0]).resolve())

if __name__ == "__main__":
    sys.exit(main())
