"""E2E (fresh install, Windows and Linux): `fieldkit who` answers each question on a real machine, through the CLI."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys


def run(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "who", *args, "--json"], capture_output=True, text=True,
                       timeout=300)
    print(" ".join(args), "->", r.returncode, r.stdout[:300], r.stderr[-300:])
    return r


r = run("started", str(os.getpid()), "--no-history")
assert r.returncode == 0 and json.loads(r.stdout)["live"], "who started finds this running script by its pid"
assert json.loads(run("memory").stdout)["total"] > 0
assert "talkers" in json.loads(run("talks").stdout)
assert json.loads(run("locks", __file__).stdout)["path"]
assert run("crashed").returncode in (0, 3)
assert json.loads(run("setup").stdout)["status"] in ("preview", "not-this-platform"), "who setup only previews"
print("PASS: fieldkit who answers every question")
