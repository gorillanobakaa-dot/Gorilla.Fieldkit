"""e2e: the real `fieldkit peers link` command line on this OS (plan G9.16): notes by address are read once, the JSON is
valid, a put lands in the durable inbox with a manifest, and `connect` says plainly that nothing is paired."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
tmp = Path(tempfile.mkdtemp())
env = dict(os.environ, FIELDKIT_LINK_HOME=str(tmp / "link"), FIELDKIT_INBOX_DIR=str(tmp / "Fieldkit-inbox"),
           HOME=str(tmp), USERPROFILE=str(tmp), PYTHONPATH=str(ROOT))


def fk(*args, code=0):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "peers", "link", *args], capture_output=True, text=True,
                       env=env, cwd=ROOT, timeout=120)
    assert r.returncode == code, (args, r.returncode, r.stdout, r.stderr)
    return r.stdout


seed = f"""
import base64, hashlib
from fieldkit.peers import link
link.store("message", {{"from_host": "vaio", "to": "any", "text": "hello from the other computer"}})
link.store("message", {{"from_host": "vaio", "to": "some other session", "text": "not for the console reader"}})
data = b"cable bytes"
b = link.receive({{"verb": "put-begin", "name": "r.txt", "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                  "from_host": "vaio"}})
link.receive({{"verb": "put-chunk", "id": b["id"], "n": 0, "data": base64.b64encode(data).decode()}})
assert link.receive({{"verb": "put-end", "id": b["id"]}})["ok"]
"""
subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, %r)\n" % str(ROOT) + seed], check=True,
               env=env, cwd=ROOT)

first = json.loads(fk("inbox", "--json"))
assert len(first) == 3, first                                    # a console reader sees every note, once
assert json.loads(fk("inbox", "--json")) == [], "read notes came back"
assert len(json.loads(fk("inbox", "--all", "--json"))) == 3
assert len(json.loads(fk("inbox", "--since", "1h", "--json"))) == 3
st = json.loads(fk("inbox", "status", "--json"))
assert st["total"] == 3 and st["unread"] == 0, st
saved = list((tmp / "Fieldkit-inbox").rglob("r.txt"))
assert len(saved) == 1 and saved[0].read_bytes() == b"cable bytes"
manifest = json.loads((saved[0].parent / "manifest.json").read_text(encoding="utf-8"))
assert manifest[0]["sha256"] == hashlib.sha256(b"cable bytes").hexdigest(), manifest
out = fk("connect", "--json", code=3)
assert json.loads(out)["evidence"].startswith("NOT CONNECTED"), out
print("e2e link inbox ok")
