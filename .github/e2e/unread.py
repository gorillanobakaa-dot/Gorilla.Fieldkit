"""E2E for peers-unread and peers-ear: the real entry points on a clean runner (Windows and Linux).

A fresh computer has a DOWN ear (exit 3). A cable note for a session is an unread row with an owner (check exit 3)
until it is acked (check exit 0). One ear round writes a heartbeat; the Linux unit keeps it alive with Restart=always.
"""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

home = Path(tempfile.mkdtemp(prefix="fk-unread-"))
env = dict(os.environ, FIELDKIT_LINK_HOME=str(home / "link"), PYTHONUTF8="1")


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "peers", *args], env=env, capture_output=True, text=True,
                       timeout=120)
    print(f"$ fieldkit peers {' '.join(args)} -> {r.returncode}\n{r.stdout}{r.stderr}")
    return r


def expect(cond, what):
    if not cond:
        raise SystemExit(f"FAIL: {what}")
    print(f"PASS: {what}")


expect(fk("ear", "status").returncode == 3, "a computer whose ear never ran reports EAR DOWN, exit 3")

inbox = home / "link" / "inbox"
inbox.mkdir(parents=True)
at = time.strftime("%Y-%m-%d %H:%M:%S")
(inbox / "0001-message.json").write_text(json.dumps({"n": 1, "kind": "message", "to": "e2e session",
                                                    "from_host": "peer", "at": at, "text": "please answer"}),
                                         encoding="utf-8")
r = fk("unread", "check", "--station", "e2e session")
expect(r.returncode == 3 and "#1" in r.stdout, "a cable note for a session is unread, with its id, exit 3")
expect(fk("unread", "ack", "#1").returncode == 0, "ack marks it read")
expect(fk("unread", "check", "--station", "e2e session").returncode == 0, "after the ack nothing is unread, exit 0")

expect(fk("ear", "run", "--once").returncode == 0, "one ear round runs")
beat = json.loads((home / "link" / "unread" / "ear.json").read_text(encoding="utf-8"))
expect(beat.get("pid") and beat.get("at"), "the round wrote a heartbeat")
expect(fk("ear", "units", str(home / "units")).returncode == 0, "the Linux unit is written for review")
unit = (home / "units" / "fieldkit-ear.service").read_text(encoding="utf-8")
expect("Restart=always" in unit and "peers ear run" in unit, "the unit restarts the ear always")
print("E2E unread: PASS")
