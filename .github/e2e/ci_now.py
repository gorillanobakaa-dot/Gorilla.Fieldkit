"""e2e for `fieldkit ci now`: the real entry point against a fake gh on the path (FIELDKIT_GH), busy and not logged in."""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / "tests"))
import fake_gh  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    sc = Path(tmp) / "sc.json"
    env = {**os.environ, "FAKE_GH_SCENARIO": str(sc), "FIELDKIT_GH": json.dumps([sys.executable, str(ROOT / "tests" / "fake_gh.py")]),
           "FIELDKIT_GHNOW_DIR": str(Path(tmp) / "cache")}

    def run(*a):
        r = subprocess.run([sys.executable, "-m", "fieldkit", *a], capture_output=True, text=True, env=env)
        print(r.stdout, r.stderr)
        return r

    sc.write_text(json.dumps(fake_gh.busy_scenario(time.time())), encoding="utf-8")
    r = run("ci", "now", "--json", "--fresh", "--limits", "linux=21,windows=20,macos=5")   # the fake scenario's limits, not the account's
    d = json.loads(r.stdout)
    assert r.returncode == 0 and d["runners"]["windows"]["waiting"] == 30 and d["runners"]["windows"]["free"] == 0, d
    r = run("gh")
    assert r.returncode == 0 and "FULL: the account's" in r.stdout and "30 jobs wait their turn" in r.stdout and "NEXT:" in r.stdout
    sc.write_text(json.dumps({"auth": False}), encoding="utf-8")
    r = run("ci", "now", "--fresh")
    assert r.returncode == 1 and "gh auth login" in r.stdout and "Traceback" not in r.stderr
print("ci now e2e ok")
