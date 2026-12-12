"""e2e for `fieldkit gh pr` and `gh log`: the real entry point against a fake gh on the path (FIELDKIT_GH)."""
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

    sc.write_text(json.dumps(fake_gh.detail_scenario(time.time())), encoding="utf-8")
    r = run("gh", "pr", "--json", "--fresh")
    d = json.loads(r.stdout)
    assert r.returncode == 0 and {p["verdict"] for p in d["prs"]} >= {"MOVING", "RED: own fault", "STUCK WITH PROOF"}, d
    r = run("gh", "log", "3", "--repo", "acme/App")
    assert r.returncode == 0 and "tests/test_a.py::test_one" in r.stdout and "NEXT:" in r.stdout
    sc.write_text(json.dumps({"auth": False}), encoding="utf-8")
    r = run("gh", "pr", "--fresh")
    assert r.returncode == 1 and "auth login" in r.stdout and "Traceback" not in r.stderr
print("gh pr e2e ok")
