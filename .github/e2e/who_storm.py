"""e2e: the real `fieldkit who storm` entry point on this OS: it reads the computer's own record of program starts and
changes nothing. A runner may keep no such record: then the answer names what is missing and the exit is 3, never a
traceback. A time that is not one is refused (exit 2). The resource watchdog's loop warnings name this command, so the
words it prints are run here as they stand."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys

sys.path.insert(0, os.getcwd())
from fieldkit.hog import rules  # noqa: E402


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, timeout=300,
                       encoding="utf-8", errors="replace")
    print(r.stdout[-3000:], r.stderr[-3000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout


named = rules.WHO_STARTS.split()
assert named[0] == "fieldkit", named
rc, out = fk(*named[1:], "--minutes", "1", "--json")
assert rc in (0, 3), rc
d = json.JSONDecoder().raw_decode(out[out.find("{"):])[0]
assert isinstance(d["total"], int) and isinstance(d["missing"], list) and d["minutes"] == 1, d
assert (rc == 0) == bool(d["total"] or d["loops"]), (rc, d["total"], d["loops"])
if rc == 3:
    assert len(d["missing"]) == 2, d["missing"]          # the start record and the loop costs, each named
rc, out = fk(*named[1:], "--at", "noon")
assert rc == 2 and "12:04" in out, (rc, out)
print("E2E OK: who storm on", sys.platform, "exit", "0 or 3 as the records allow")
