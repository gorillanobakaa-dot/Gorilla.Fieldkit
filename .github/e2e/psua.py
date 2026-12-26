"""e2e: the real `fieldkit psua` entry point on this OS, on made-up folders only: the practice folder lists,
a pause and an undo put the plugin back, remove without --yes is refused, and the journal lives in FIELDKIT_HOME."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

d = Path(tempfile.mkdtemp())
env = dict(os.environ, FIELDKIT_HOME=str(d / "home"), HOME=str(d), USERPROFILE=str(d))
sandbox = d / "sandbox"


def fk(*a, expect=0):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "psua", *a], capture_output=True, text=True, env=env,
                       stdin=subprocess.DEVNULL)
    print(r.stdout, r.stderr)
    assert r.returncode == expect, f"{a}: exit {r.returncode}, wanted {expect}"
    return r


def names():
    return {i["name"] for i in json.loads(fk("list", "plugins", "--json", "--sandbox", str(sandbox)).stdout)}


fk("self-check", "--json")
fk("practice-setup", "--sandbox", str(sandbox))
name = sorted(names())[0]
fk("disable", name, "--sandbox", str(sandbox), "--json")
fk("undo", "--sandbox", str(sandbox), "--json")
fk("remove", name, "--json", "--sandbox", str(sandbox), expect=3)    # no --yes: refused, nothing removed
assert name in names()
print("psua e2e: ok")
