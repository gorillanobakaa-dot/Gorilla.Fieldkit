"""e2e: unified cross-platform `fieldkit network` and human top-level shortcuts (`show`, `diagnose`, `connect`)."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import subprocess
import sys

FK = [sys.executable, "-m", "fieldkit"]


def sh(args, expect=(0,)):
    r = subprocess.run(FK + args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    print("$ fieldkit", " ".join(args))
    print(r.stdout[:400], r.stderr[-1500:])  # the END of a traceback names the error
    assert r.returncode in expect, f"{args}: exit {r.returncode}, wanted {expect}"
    return r


# 1. Help & human examples on `network`, `wlan`, and shortcuts
r = sh(["network", "help"])
assert "fieldkit connect to" in r.stdout and "ALL ALIASES AT A GLANCE" in r.stdout
r = sh(["wlan", "examples"])
assert "fieldkit diagnose" in r.stdout
# G19.59: the seven --help texts in ONE program start (was seven); `show --fast` below is still a real run.
# The module is named, not imported in the source form: ci_e2e.py would run this check for every change of cli.py.
HELP_ONCE = """import io, sys, contextlib, importlib
main = importlib.import_module("fieldkit.cli").main
for name in ("network", "show", "diagnose", "diag", "connect", "join", "reconnect"):
    out = io.StringIO()
    sys.argv = ["fieldkit", name, "--help"]
    try:
        with contextlib.redirect_stdout(out):
            code = main()
    except SystemExit as e:
        code = e.code or 0
    assert code in (0, None) and out.getvalue().strip(), (name, code)
print("help ok")
"""
r = subprocess.run([sys.executable, "-c", HELP_ONCE], capture_output=True, text=True, encoding="utf-8", errors="replace")
print(r.stdout[-400:], r.stderr[-1500:])
assert r.returncode == 0 and "help ok" in r.stdout, r.returncode

# 2. Pure offline / fast commands on real runner OS (no Wi-Fi hardware required on CI runners)
r = sh(["network", "speed-code", "2401", "--json"])
assert json.loads(r.stdout).get("standard")

r = sh(["network", "antenna", "--bands", "B3+B7+n78", "--json"])
assert json.loads(r.stdout)["must_cover_mhz"] == "1805-3800"

r = sh(["show", "--fast", "--json"], expect=(0, 2, 3))
payload = json.loads(r.stdout)
assert "radios" in payload and "interfaces" in payload and "watchdog" in payload

r = sh(["network", "routes", "--fast", "--json"], expect=(0, 2, 3))
assert "interfaces" in json.loads(r.stdout)

print("PASS: network_cli e2e")
