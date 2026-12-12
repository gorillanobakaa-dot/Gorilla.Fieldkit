"""e2e for `fieldkit gh runs`, `gh branches` and `gh --since`: the real entry point against a fake gh (FIELDKIT_GH)."""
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

    sc.write_text(json.dumps(fake_gh.history_scenario(time.time())), encoding="utf-8")
    r = run("gh", "runs", "--json", "--fresh")
    assert r.returncode == 0 and json.loads(r.stdout)["counts"]["queued"] == 1
    r = run("gh", "branches", "--fresh")
    assert r.returncode == 0 and "merged but not deleted" in r.stdout and "NEXT:" in r.stdout
    r = run("gh", "--since", "48h", "--json", "--fresh")
    assert r.returncode == 0 and json.loads(r.stdout)["prs"]["merged"] == 4
    sc.write_text(json.dumps({"pulls": {"5": {"state": "open", "head": {"sha": "h1", "ref": "b5"},
                                              "mergeable_state": "behind"}}}), encoding="utf-8")
    r = run("gh", "update", "5", "--repo", "acme/App", "--dry-run")         # an action, proven, changes nothing
    assert r.returncode == 0 and r.stdout.startswith("WOULD: update #5"), r.stdout
    r = run("gh", "close", "5", "--repo", "acme/App")                       # a close without --why is refused
    assert r.returncode == 2 and "--why" in r.stdout
    sc.write_text(json.dumps({"auth": False}), encoding="utf-8")
    r = run("gh", "runs", "--fresh")
    assert r.returncode == 1 and "auth login" in r.stdout and "Traceback" not in r.stderr
print("gh runs/branches/since e2e ok")
