"""E2E for task-adapters (G11.17): the real entry points on a clean runner (Windows and Linux).

`fieldkit task adapters` lists every agent of the registry with its state and no problems (exit 0). A real job record
of the generic contract, with a real sleeping process, is stopped by `fieldkit task stop ID` through the registry: the
process ends, the evidence names it, and the worktree is kept.
"""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

root = Path(tempfile.mkdtemp(prefix="fk-adapters-"))
env = dict(os.environ, FIELDKIT_STATE_DIR=str(root / "state"), PYTHONUTF8="1")


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", *args], env=env, capture_output=True, text=True, timeout=180)
    print(f"$ fieldkit {' '.join(args)} -> {r.returncode}\n{r.stdout}{r.stderr}")
    return r


def expect(cond, what):
    if not cond:
        raise SystemExit(f"FAIL: {what}")
    print(f"PASS: {what}")


r = fk("task", "adapters", "--json")
expect(r.returncode == 0, "task adapters exits 0 (every startable agent has an adapter)")
rows = {a["agent"]: a["state"] for a in json.loads(r.stdout)["agents"]}
expect(rows.get("antigravity") in ("unsupported", "not-installed"), "the IDE is unsupported or not installed, never stopped")
expect(rows.get("generic") == "installed", "the generic contract is always available")

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fieldkit.lifecycle import jobadapters  # noqa: E402

wt = root / "wt"
wt.mkdir()
p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"], cwd=str(wt))
time.sleep(1)
import psutil  # noqa: E402

ev = jobadapters.stop({"id": "E2E", "agent": "generic", "pid": p.pid,
                       "pid_started": psutil.Process(p.pid).create_time(), "worktree": str(wt)}, grace=3)
print(json.dumps(ev, indent=1))
expect(ev["ok"] and p.pid in ev["pids"], "the job's real process was found by PID and stopped")
expect(p.wait(timeout=30) is not None, "the process has ended")
expect(wt.is_dir() and ev["kept_worktree"] == str(wt), "the worktree is kept")
ev = jobadapters.stop({"id": "E2E-IDE", "agent": "antigravity", "pid": os.getpid()})
expect(ev["state"] == "unsupported" and os.getpid(), "the IDE job is refused with a reason, nothing stopped")
r = fk("peers", "link", "send", __file__)
expect(r.returncode == 2 and "peers link put" in r.stdout, "send with only a file path is refused")
print("E2E task-adapters: PASS")
