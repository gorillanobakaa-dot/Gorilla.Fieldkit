"""e2e: fieldkit default-terminal on a real machine. Windows: the real HKCU values change, read back and are undone
exactly (conhost, since a runner may lack Windows Terminal; wt is refused with exit 3 when it is missing).
Linux: not-this-platform, exit 0, nothing written."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile

env = dict(os.environ, FIELDKIT_DEFAULT_TERMINAL_DIR=tempfile.mkdtemp())


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "default-terminal", *args, "--json"],
                       capture_output=True, text=True, env=env)
    return r.returncode, json.loads(r.stdout)


if sys.platform != "win32":
    rc, out = fk("status")
    assert rc == 0 and out["status"] == "not-this-platform", out
    print("PASS default-terminal: not-this-platform on", sys.platform)
    sys.exit(0)

rc, before = fk("status")
assert rc == 0, before
rc, out = fk("set", "conhost")
assert rc == 0, out
rc, now = fk("status")
assert now["now"] == "conhost", now
rc, out = fk("undo")
assert rc == 0, out
rc, after = fk("status")
assert after["values"] == before["values"] or after["now"] == before["now"] == "auto", (before, after)
rc, out = fk("set", "wt")
if rc == 0:
    assert fk("status")[1]["now"] == "wt"
    fk("undo")
else:                                         # Windows Terminal is missing on this runner: refused, nothing written
    assert rc == 3 and "is not installed" in out["message"], (rc, out)
    assert fk("status")[1]["values"] == after["values"], "a refusal must write nothing"
print("PASS default-terminal: set, read back and undone on Windows")
