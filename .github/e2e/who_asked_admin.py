"""e2e: the real `fieldkit who asked-admin` entry point on this OS. It reads the record of program starts and prints
the starts that asked for administrator rights; it writes nothing. Where no record is kept it says so. Never a traceback."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import subprocess
import sys

r = subprocess.run([sys.executable, "-m", "fieldkit", "who", "asked-admin", "--json"], capture_output=True, text=True,
                   timeout=300, encoding="utf-8", errors="replace")   # waiter: a CI job's own limit
print(r.stdout[-3000:], r.stderr[-3000:])
assert "Traceback" not in r.stderr, r.stderr
assert r.returncode in (0, 3), r.returncode
a = json.JSONDecoder().raw_decode(r.stdout[r.stdout.find("{"):])[0]
assert isinstance(a["total"], int) and isinstance(a["asks"], list) and a["source"], a
print("ok")
