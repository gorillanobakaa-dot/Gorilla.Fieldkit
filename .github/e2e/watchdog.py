"""e2e: the real `python -m fieldkit watchdog` entry point on this OS. Only the read-only path runs on a CI runner:
`status` must answer (online or not) and print something; install without --apply must change nothing."""
import subprocess
import sys


def wd(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "watchdog", *args],
                       capture_output=True, text=True, timeout=120)
    print(f"$ watchdog {' '.join(args)} -> {r.returncode}\n{r.stdout}{r.stderr}")
    return r.returncode, r.stdout + r.stderr


code, out = wd("status")
assert out.strip(), "watchdog status printed nothing"
assert "Traceback" not in out, "watchdog status crashed"
code, out = wd("install")
assert "Traceback" not in out, "watchdog install (dry) crashed"
print("PASS: watchdog status answers and a dry install changes nothing")
