"""e2e: the real `fieldkit who busy` and `fieldkit who memory` on this OS: each reads the process table, changes nothing,
exits 0, prints no traceback and names the program that answered (a Windows program is never asked for on Linux)."""
import json
import subprocess
import sys


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, timeout=300,
                       encoding="utf-8", errors="replace")
    print(r.stdout[-2000:], r.stderr[-2000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout


for verb, extra in (("busy", ["--seconds", "1"]), ("memory", [])):
    rc, out = fk("who", verb, *extra, "--json")
    assert rc == 0, (verb, rc)
    d = json.JSONDecoder().raw_decode(out[out.find("{"):])[0]
    assert d["source"] and isinstance(d["line"], str), d
    if sys.platform != "win32":
        assert "PsList" not in d["source"] and "Windows" not in d["source"], d["source"]
print("E2E OK: who busy and who memory on", sys.platform)
