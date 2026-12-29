"""e2e (owner order 2026-12-11, L2): fieldkit timers on this OS, through the real entry point. The inventory prints, the
check passes on this tree, and a stop that reads a clock with no row is found (exit 3)."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, timeout=300,
                       encoding="utf-8", errors="replace", cwd=ROOT)
    print(r.stdout[-1500:], r.stderr[-1500:])
    assert "Traceback" not in r.stderr, r.stderr
    return r


r = run(["timers"])
assert r.returncode == 0 and "slow is not stuck" in r.stdout, r.stdout
r = run(["timers", "check"])
assert r.returncode == 0 and "PASS" in r.stdout, r.stdout
sys.path.insert(0, str(ROOT))
from fieldkit.lifecycle import timers  # noqa: E402

with tempfile.TemporaryDirectory() as d:
    root = Path(d) / "fieldkit"
    root.mkdir()
    (root / "m.py").write_text("import time\ndef reap(p, s):\n    if time.time() - s > 9:\n        p.kill()\n", encoding="utf-8")
    found = timers.check(root)
    assert found and "m.py:reap" in found[0], found
print("E2E OK: timers on", sys.platform)
