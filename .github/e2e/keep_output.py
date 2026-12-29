"""Every e2e script keeps what it printed as a file, also when it fails (G19.535, owner order 2026-12-29).

An e2e script starts with `import keep_output`. At GitHub (GITHUB_ACTIONS=true and RUNNER_TEMP set), or anywhere
when FIELDKIT_KEEP_OUTPUT names a folder, the script is then run once more as a child of itself; the child does the
work, and every line it prints goes to the screen as before AND into FOLDER/NAME-PID.log, written line by line, so
a crash, a failed assert or a cancelled machine still leaves the lines up to that moment. The exit code is the
child's. The job's last step saves the folder (workflow step "keep the output", `if: always()`).

Why a file: on 2026-12-29 GitHub handed out no run log for a red run three times, and the job had kept nothing.
The same on Linux, Windows and macOS: only Python's standard library, no shell.

Nothing happens when the script is imported by another program (a test), when it is already the child, or on a
computer where neither GitHub nor the variable asks for it: a person running the script by hand sees it as before.
"""
import os
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARK = "FIELDKIT_OUTPUT_KEPT"      # set for the child, so that it and the scripts it starts are not wrapped again
FOLDER = "fieldkit-output"         # under RUNNER_TEMP; the workflow step "keep the output" saves it


def folder(env):
    """Where the files go: the folder the person named, else the job's own at GitHub, else None (keep nothing)."""
    if env.get("FIELDKIT_KEEP_OUTPUT"):
        return Path(env["FIELDKIT_KEEP_OUTPUT"])
    if env.get("GITHUB_ACTIONS") == "true" and env.get("RUNNER_TEMP"):
        return Path(env["RUNNER_TEMP"]) / FOLDER
    return None


def target(argv, env, here=HERE, pid=None):
    """The file this run writes, or None: only a script of this folder, started by name, not yet wrapped."""
    script = Path(argv[0]).resolve() if argv and argv[0] else None
    if env.get(MARK) or not script or script.parent != Path(here) or script.suffix != ".py":
        return None
    where = folder(env)
    return where / f"{script.stem}-{pid or os.getpid()}.log" if where else None


def _copy(src, screen, kept, lock):
    for line in src:
        with lock:
            kept.write(line)
            kept.flush()
        screen.write(line)
        screen.flush()


def run(argv, file, env=None):
    """Run the script as a child; each line to the screen (its own stream) and to `file`. -> the child's exit code."""
    file.parent.mkdir(parents=True, exist_ok=True)
    child_env = {**(os.environ if env is None else env), MARK: "1"}
    with open(file, "wb") as kept:
        again = [sys.executable, *(getattr(sys, "orig_argv", None) or ["", *argv])[1:]]   # the same options, the same script
        child = subprocess.Popen(again, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=child_env)
        lock = threading.Lock()
        pumps = [threading.Thread(target=_copy, args=(src, screen, kept, lock))
                 for src, screen in ((child.stdout, sys.stdout.buffer), (child.stderr, sys.stderr.buffer))]
        for p in pumps:
            p.start()
        for p in pumps:
            p.join()
        code = child.wait()
        kept.write(f"\n[keep_output] exit code {code}\n".encode())
    return code if 0 <= code <= 255 else 1


_file = target(sys.argv, os.environ)
if _file:
    sys.exit(run(sys.argv, _file))
