"""e2e: a detached fieldkit command with output over a page, stdout=DEVNULL, paging forced on, must exit (2026-12-15)."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import os
import subprocess
import sys
import tempfile

code = ("from fieldkit import pager\n"
        "with pager.budget([]):\n    [print('line', i) for i in range(300)]\n")
d = tempfile.mkdtemp(prefix="fk-e2e-hung-")
env = {**os.environ, "FIELDKIT_BUDGET": "on", "FIELDKIT_HUNG_DIR": d}
r = subprocess.run([sys.executable, "-c", code], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, env=env, timeout=120)
assert r.returncode == 0, r.returncode
assert not [f for f in os.listdir(d) if f.endswith(".json")], "a marker was left behind"
r = subprocess.run([sys.executable, "-m", "fieldkit", "hung"], capture_output=True, text=True, env=env, timeout=120)
assert r.returncode == 0, r.stdout + r.stderr
print("e2e hung: ok")
