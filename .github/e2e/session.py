"""E2E for fieldkit session: the real entry point on a clean runner (Windows and Linux).

A typo exits 2 and names the closest verb; a verb's --help gives the old name; the menu with --json is valid JSON.
"""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import subprocess
import sys


def fk(*args):
    return subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, timeout=120,
                          stdin=subprocess.DEVNULL)


r = fk("session", "lst")
assert r.returncode == 2 and "Closest verb: list" in r.stderr, r.stdout + r.stderr
r = fk("session", "cost", "--help")
assert r.returncode == 0 and "old name:" in r.stdout, r.stdout + r.stderr
r = fk("session", "--json")
assert r.returncode == 0 and json.loads(r.stdout)["ok"] is True, r.stdout + r.stderr
r = fk("tree", "--json")
assert r.returncode == 0 and {"github", "session"} <= {t["id"] for t in json.loads(r.stdout)}, r.stdout + r.stderr
r = fk("github", "admin")
assert r.returncode == 0 and "refusals" in r.stdout, r.stdout + r.stderr
print("session e2e ok")
