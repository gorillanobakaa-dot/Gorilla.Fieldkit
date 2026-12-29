"""e2e for fieldkit signin: the real command lists agents in English and by language number, and refuses a bad language."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import os
import subprocess
import sys
import tempfile


# a runner has no coding agent: put a stand-in `claude` on PATH so the list is the real one
BIN = tempfile.mkdtemp(prefix="fk-signin-e2e-")
for name in ("claude", "claude.cmd"):
    path = os.path.join(BIN, name)
    with open(path, "w") as f:
        f.write("@echo off\n" if name.endswith(".cmd") else "#!/bin/sh\n")
    os.chmod(path, 0o755)
ENV = {**os.environ, "PATH": BIN + os.pathsep + os.environ.get("PATH", "")}


def fk(*a):
    return subprocess.run([sys.executable, "-m", "fieldkit", "signin", *a], capture_output=True, text=True, env=ENV)


r = fk()
assert r.returncode == 0 and "Coding agents" in r.stdout, r.stdout + r.stderr
r = fk("--lang", "2")
assert r.returncode == 0 and "Agenti de cod" in r.stdout, r.stdout + r.stderr
r = fk("--lang", "99")
assert r.returncode == 2, r.stdout + r.stderr
print("signin e2e ok")
