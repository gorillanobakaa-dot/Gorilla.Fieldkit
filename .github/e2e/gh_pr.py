"""e2e for `fieldkit ci now`, `gh runs|branches|--since|update|close` and `gh pr|log`: the real entry point against a fake gh on the path (FIELDKIT_GH). One script, one fake setup."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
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
    sc.write_text(json.dumps(fake_gh.detail_scenario(time.time())), encoding="utf-8")
    r = run("gh", "pr", "--json", "--fresh")
    d = json.loads(r.stdout)
    assert r.returncode == 0 and {p["verdict"] for p in d["prs"]} >= {"MOVING", "RED: own fault", "STUCK WITH PROOF"}, d
    r = run("gh", "log", "3", "--repo", "acme/App")
    assert r.returncode == 0 and "tests/test_a.py::test_one" in r.stdout and "NEXT:" in r.stdout
    sc.write_text(json.dumps({"auth": False}), encoding="utf-8")
    r = run("gh", "pr", "--fresh")
    assert r.returncode == 1 and "auth login" in r.stdout and "Traceback" not in r.stderr
print("gh e2e ok: ci now, runs/branches/since, pr/log")
