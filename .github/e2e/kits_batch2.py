"""End to end on the runner's own system: the five script-folder kits list their scripts and refuse an unknown one."""
import subprocess
import sys

NAMES = ["agent-sandbox", "firefox-scripts", "windows-diagnostics", "fan-installer", "gpnh-bench"]


def kit(*args, want=0):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "kit", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=300)
    print(f"kit {' '.join(args)} -> {r.returncode}")
    assert r.returncode == want, r.stdout[-2000:] + r.stderr[-2000:]
    return r.stdout


for n in NAMES:
    assert "NEXT:" in kit(n)
kit("gpnh-bench", "no-such-script", want=2)
print("PASS", len(NAMES), "kits")
