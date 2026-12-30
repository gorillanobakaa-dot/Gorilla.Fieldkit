"""The compiled hook program follows its source.

Every hook starts `rust/gorilla-hook/target/release/gorilla-hook`. Git never carries that file, so an update that moves
the installed copy moves the source and leaves the old program running: on 2026-12-20 a merged and "installed" repair
was still not live, because the program dated from 6 December. `installed sync` calls `follow`: when the source in HEAD
is not the one the program was built from, the recipe runs once in the background and the result is written beside the
program. The sync never waits for it and never fails because of it.

    python -m fieldkit.hookd.hookprogram TREE [--recipe NAME]   build now, in this window, and record the result

Every program in PROGRAMS follows its source this way. 2026-12-20: the owner typed `fk relapse FILE` and was told
"the gorilla-audit installed here is older than this command" with a build command to type: the merged tool was not
running for a person at a terminal.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .. import proc as fkproc
from ..core.checkout_hold import _alive, _born
from .rustproof import binary_path as _hook_binary

RECIPE = "gorilla-hook"
#: every compiled program a person or a hook runs: recipe -> (what the messages call it, its own install verb or None)
PROGRAMS = {"gorilla-hook": ("hook program", None), "gorilla-audit": ("audit program", ["install"])}


def binary_path(tree, recipe=RECIPE):
    if recipe == RECIPE:
        return _hook_binary(tree)
    return Path(tree) / "rust" / recipe / "target" / "release" / (recipe + (".exe" if os.name == "nt" else ""))


def installed_copy(recipe):
    """-> the copy `PROGRAM install` put on PATH, or None."""
    exe = recipe + (".exe" if os.name == "nt" else "")
    base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else None
    for c in ([Path(base) / "Fieldkit" / "bin" / exe] if base else []) + [Path.home() / ".local" / "bin" / exe]:
        if c.is_file():
            return c
    hit = shutil.which(recipe)
    return Path(hit) if hit else None
TRIES = 3                      # a source that does not build is said, not built again at every sync for months
COMMAND = "python -m fieldkit.hookd.hookprogram"

_SOURCE_IDS = {}               # (commit, recipe) -> id; a commit's content never changes

def source_id(tree, recipe=RECIPE):
    """The git id of rust/RECIPE in HEAD: it changes with the source and with nothing else. One commit always gives one
    id, so work folders on the same commit ask git once (G19.132: four `rev-parse` at each update)."""
    from ..core import installed
    key = (installed.commit_of(tree), recipe)
    if key[0] and key in _SOURCE_IDS:
        return _SOURCE_IDS[key]
    r = fkproc.run(["git", "-C", str(tree), "rev-parse", "--verify", "-q", f"HEAD:rust/{recipe}"], capture_output=True,
                   text=True)
    got = r.stdout.strip() if r.returncode == 0 else ""
    if key[0] and got:
        if len(_SOURCE_IDS) > 50:                      # a process that lives for months keeps a bounded table
            _SOURCE_IDS.clear()
        _SOURCE_IDS[key] = got
    return got

def state_path(tree, recipe=RECIPE):
    return binary_path(tree, recipe).with_name("built-from.json")

def read(tree, recipe=RECIPE):
    try:
        row = json.loads(state_path(tree, recipe).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return row if isinstance(row, dict) else {}

def write(tree, recipe=RECIPE, **row):
    path = state_path(tree, recipe)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f".{os.getpid()}.part")
    part.write_text(json.dumps(row), encoding="utf-8")
    os.replace(part, path)

def digest(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""

def has_cargo():
    return bool(shutil.which("cargo") or any((Path.home() / ".cargo" / "bin" / n).is_file() for n in ("cargo", "cargo.exe")))

def start(tree, recipe=RECIPE):
    """The build, in the background: -> its pid."""
    kw = {} if os.name == "nt" else {"start_new_session": True}
    state_path(tree, recipe).parent.mkdir(parents=True, exist_ok=True)
    with open(state_path(tree, recipe).with_name("built-from.log"), "wb") as log:
        return fkproc.Popen([sys.executable, "-m", "fieldkit.hookd.hookprogram", str(tree), "--recipe", recipe], cwd=str(tree),
                            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **kw).pid

def file_failure(title, why, command):
    """ONE item in the agents' list of failures (the same title updates it, never a second): -> True when it was filed.
    A build that fails is an agent's job, never a question for the owner."""
    try:
        from ..autopilot import inbox
        return bool(inbox.add(title, why, command, kind="failed", explain=dict(
            project="Fieldkit", plain=title,
            approve_effect="The program is built again in this window and the result is shown.",
            leave_effect="The old program keeps running; nothing else changes.")).get("n"))
    except (OSError, ValueError, ImportError):
        return False

def gave_up(tree, recipe, old, tries, tell):
    """The words after TRIES failed builds: the failure is filed once for the agents, else the command is shown."""
    label = PROGRAMS.get(recipe, (recipe,))[0]
    log = state_path(tree, recipe).with_name("built-from.log")
    cmd = f'{COMMAND} "{tree}"' + ("" if recipe == RECIPE else f" --recipe {recipe}")
    if tell(f"The {label} could not be rebuilt", f"{tries} rebuilds of one source failed; see {log}", cmd):
        return f"{old}; {tries} rebuilds failed, filed once for the agents (inbox); see {log}"
    return f"{old}; {tries} rebuilds failed. See {log}, then: {cmd}"

def follow(tree, start=start, cargo=has_cargo, alive=_alive, recipe=RECIPE, tell=file_failure):
    """-> "" when the program matches its source (or this computer uses no compiled program), else one clause that
    says what was started or what is wrong."""
    label = PROGRAMS.get(recipe, (recipe,))[0]
    program = binary_path(tree, recipe)
    if not program.is_file() and (recipe == RECIPE or installed_copy(recipe) is None):
        return ""                                      # never built here: the Python side runs instead
    want = source_id(tree, recipe)
    row = read(tree, recipe)
    if not want or (row.get("source") == want and row.get("state") == "ok" and row.get("sha256") == digest(program)):
        return ""
    if row.get("state") == "building" and row.get("pid") and alive(row["pid"], row.get("born")):
        return f"; {label}: its rebuild is still running"
    tries = int(row.get("tries") or 0) if row.get("source") == want and row.get("state") != "ok" else 0
    old = f"; {label} OUTDATED: " + ("the hooks still run the old one" if recipe == RECIPE else "the old one still runs")
    if not cargo():
        return f"{old}, and this computer has no Rust compiler (cargo) to rebuild it"
    if tries >= TRIES:
        return gave_up(tree, recipe, old, tries, tell)
    try:
        write(tree, recipe, source=want, state="building", tries=tries + 1, pid=0)
        pid = start(tree) if recipe == RECIPE else start(tree, recipe)
        write(tree, recipe, source=want, state="building", tries=tries + 1, pid=pid, born=_born(pid))
    except OSError as e:
        return f"{old}; the rebuild did not start ({str(e)[:80]})"
    return f"; {label}: its source changed, rebuild started in the background"

def install(new, program):
    """Put the built program in place. Windows refuses to overwrite one that is running but lets it be renamed."""
    part = program.with_name(f"{program.name}.{os.getpid()}.new")
    shutil.copy2(new, part)
    try:
        os.replace(part, program)
    except PermissionError:
        old = program.with_name(program.name + ".old")
        os.replace(program, old)
        try:
            os.replace(part, program)
        except OSError:
            os.replace(old, program)                   # never a moment without a hook program
            raise


def tail(proc, lines=4, width=400):
    """-> the last non-empty lines a finished command printed (stdout, then stderr), one line, for the log."""
    text = "\n".join(x for x in (getattr(proc, "stdout", "") or "", getattr(proc, "stderr", "") or "") if x)
    return " | ".join([x.strip() for x in text.splitlines() if x.strip()][-lines:])[-width:]


def build(tree, run=fkproc.run, recipe=RECIPE):
    """Run the recipe in a worktree of its own and record what the program on disk was really built from. -> exit code.
    The recipe waits for the commit's CI and holds the checkout it reads; run in the installed copy, it kept every
    update out for as long as CI was queued (2026-12-20)."""
    tree = Path(tree)
    want, row = source_id(tree, recipe), read(tree, recipe)
    tries = int(row.get("tries") or 1) if row.get("source") == want else 1
    program, ok, why = binary_path(tree, recipe), False, "the recipe failed"
    program.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="hook-build-"))
    apart = tmp / "tree"
    try:
        made = fkproc.run(["git", "-C", str(tree), "worktree", "add", "--detach", "--quiet", str(apart), "HEAD"],
                          capture_output=True, text=True, timeout=600)
        if made.returncode:
            why = f"no worktree to build in: {(made.stderr or '').strip()[:120]}"
        elif source_id(apart, recipe) != want:
            why = "the installed copy moved while the build started"
        # a cached build is "there" in the tree that built it, not in this one: drop the record, the build takes seconds
        elif run([sys.executable, "-m", "fieldkit", "emerge", "forget", recipe], cwd=str(apart)).returncode:
            why = "the cached build could not be dropped"
        elif (made := run([sys.executable, "-m", "fieldkit", "emerge", "run", recipe, "--no-fix"], cwd=str(apart),
                          capture_output=True, text=True)).returncode == 0:
            new = binary_path(apart, recipe)
            sha, sums = digest(new), new.with_name("SHA256SUMS")
            if sha and sums.is_file() and sha in sums.read_text(encoding="utf-8"):
                install(new, program)
                shutil.copy2(sums, program.with_name("SHA256SUMS"))
                ok = digest(program) == sha
                after = PROGRAMS.get(recipe, (None, None))[1]
                if ok and after:                       # the copy a person runs from PATH, not only the one in the tree
                    put = run([str(program), *after], capture_output=True, text=True, timeout=300)
                    ok, why = put.returncode == 0, "its own install step failed: " + (tail(put) or f"exit {put.returncode}")
            if not ok and why == "the recipe failed":
                why = "the program is not the one SHA256SUMS pins"
        else:                                          # the cause, not only "it failed" (2026-12-20: 3 silent failures)
            why = "the recipe failed: " + (tail(made) or f"exit {made.returncode}, no output")
    except (OSError, subprocess.SubprocessError) as e:
        why = str(e)[:160]
    finally:
        fkproc.run(["git", "-C", str(tree), "worktree", "remove", "--force", str(apart)], capture_output=True, timeout=600)
        shutil.rmtree(tmp, ignore_errors=True)         # the folder this function made, nothing else
    proven = row.get("state") == "ok" and row.get("source") == want and row.get("sha256") == digest(program)
    if ok or not proven:                               # a failed rebuild says nothing about a program already proven
        write(tree, recipe, source=want, state="ok" if ok else "failed", tries=tries, sha256=digest(program))
    print(f"{PROGRAMS.get(recipe, (recipe,))[0]}: {'PASS: built from source ' + want[:10] if ok else 'FAIL: ' + why}")
    return 0 if ok else 1

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    recipe = RECIPE
    if len(argv) == 3 and argv[1] == "--recipe" and argv[2] in PROGRAMS:
        argv, recipe = argv[:1], argv[2]
    if len(argv) != 1 or argv[0].startswith("-"):
        print(__doc__)
        return 0 if argv in (["-h"], ["--help"]) else 2
    return build(Path(argv[0]).resolve(), recipe=recipe)

if __name__ == "__main__":
    sys.exit(main())
