"""E2E for fieldkit send: the real entry points on a clean runner (Windows and Linux).

`send --list` exits 0 and prints a total line; an unknown target exits 2 with a plain line; `antigravity send --help`
exits 0 (it was "unknown option" on 2026-12-16).
"""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import subprocess
import sys


def fk(*args):
    return subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, timeout=120,
                          stdin=subprocess.DEVNULL)


r = fk("send", "--list")
assert r.returncode == 0 and "total:" in r.stdout, r.stdout + r.stderr
r = fk("send", "no-such-target-xyz", "hello")
assert r.returncode == 2 and "no session, agent or computer" in r.stderr, r.stdout + r.stderr
r = fk("antigravity", "send", "--help")
assert r.returncode == 0 and "usage: fieldkit antigravity send" in r.stdout, r.stdout + r.stderr
print("send e2e ok")
