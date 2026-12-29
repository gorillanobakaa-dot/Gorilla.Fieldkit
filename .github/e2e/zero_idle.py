"""e2e (I-60): on a fresh install, the real `fieldkit zero` entry points on this OS never take the seat from a Zero
whose process runs, even long after its lease lapsed; once that process is gone, only the named 2IC takes it."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil

tmp = Path(tempfile.mkdtemp(prefix="zero-idle-e2e-"))
ENV = dict(os.environ, FIELDKIT_COORDINATION_DIR=str(tmp / "coord"), FIELDKIT_AUTOPILOT_STATE=str(tmp / "autopilot"),
           FIELDKIT_LINK_HOME=str(tmp / "link"), HOME=str(tmp / "home"), USERPROFILE=str(tmp / "home"))
for key in ("CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CODEX_SESSION_ID", "GEMINI_SESSION_ID"):
    ENV.pop(key, None)


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "zero", *args], capture_output=True, text=True, timeout=600,
                       encoding="utf-8", errors="replace", env=ENV)
    print("$ fieldkit zero", " ".join(args), "->", r.returncode, "\n", r.stdout[-3000:], r.stderr[-3000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout + r.stderr


def seat_line():
    """The status line that names Zero (the plan line may come before it)."""
    return next(x for x in fk()[1].splitlines() if x.startswith("ZERO ESTABLISHED"))


def lapse(zero_pid):
    """Zero's lease ended three lease lengths ago; `zero_pid` is the process recorded at its check-in."""
    p = tmp / "coord" / "net-stations.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    rec = next(v for k, v in d["stations"].items() if k.startswith("claude:aaaaaaaa@"))
    rec.update(lease_until=time.time() - 3 * 1800, last=time.time() - 4 * 1800, pid=zero_pid.pid,
               pid_start=round(psutil.Process(zero_pid.pid).create_time(), 3) if zero_pid.poll() is None else 1.0)
    p.write_text(json.dumps(d), encoding="utf-8")


zero = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
try:
    assert fk("open", "--as", "claude:aaaaaaaa", "--2ic", "claude:bbbbbbbb")[0] == 0
    lapse(zero)
    code, out = fk("handover", "--assume", "--as", "claude:bbbbbbbb")
    assert code == 4 and "is IDLE, not MISSING" in out, (code, out)
    assert "Zero IDLE" in fk()[1]
finally:
    zero.kill()                                        # this script's own child
    zero.wait()
lapse(zero)
code, out = fk("handover", "--assume", "--as", "claude:cccccccc")
assert code == 4 and "only the named 2IC" in out, (code, out)
code, out = fk("handover", "--assume", "--as", "claude:bbbbbbbb")
assert code == 0, (code, out)
assert "claude:bbbbbbbb" in seat_line()
assert fk("drill")[0] == 0
print("PASS zero-idle e2e")
