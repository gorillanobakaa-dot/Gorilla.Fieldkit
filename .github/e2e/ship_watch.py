"""e2e: the real `fieldkit ship watch` entry point on this OS: one board of main and the open PRs from one poll,
read again from the shared file without a second poll (exit 0 green or unknown, 3 when main is red)."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def fk(*args, cwd=None, env=None):
    r = subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, timeout=600,
                       encoding="utf-8", errors="replace", cwd=cwd, env=dict(os.environ, **(env or {})))
    print(r.stdout[-3000:], r.stderr[-3000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout


def git(repo, *a):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=e2e", "-c", "user.email=e2e", *a],
                   check=True, capture_output=True)

with tempfile.TemporaryDirectory() as d:
    env = {"FIELDKIT_CIWATCH_DIR": d}
    rc, out = fk("ship", "watch", "--json", env=env)
    assert rc in (0, 3), rc
    first = json.loads(out)
    if first.get("fresh"):
        rc, out = fk("ship", "watch", "--json", env=env)
        assert json.loads(out)["at"] == first["at"], "a second poll inside the TTL"
    else:                                       # GitHub gave no board: the reason is there, and the log says what was not tested
        assert first.get("error"), first
        print(f"::warning::ship watch: GitHub gave no board ({first['error']}), the second read was NOT TESTED")
print("E2E OK: ship watch on", sys.platform)
