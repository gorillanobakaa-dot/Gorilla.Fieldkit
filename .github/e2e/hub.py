"""e2e: the real `fieldkit hub` entry point on this OS against a small Hub that checks signatures the way
src/hub/src/members.rs does: status says UP, say is signed and accepted, read hands over the lines after the cursor
and nothing twice, a wrong key is refused, and with the Hub gone status says DOWN with a NEXT line."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import hashlib
import hmac
import os
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

KEY = os.urandom(32)
LINES = []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, text):
        b = text.encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _who(self, body):
        h = self.headers
        msg = f"{h['X-Hub-Member']}\n{h['X-Hub-Time']}\n{h['X-Hub-Nonce']}\n{self.command}\n{self.path}\n".encode() + body
        if h.get("X-Hub-Sig") != hmac.new(KEY, msg, hashlib.sha256).hexdigest():
            self._send(401, "signature")
            return None
        return h["X-Hub-Member"]

    def do_GET(self):
        if self._who(b"") is None:
            return
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
        after = int(q.get("after", 0))
        fresh = [(i, t) for i, t in LINES if i > after]
        last = fresh[-1][0] if fresh else after
        self._send(200, "\n".join([f"@ main={last} priv=0 on=1 check=-"] + [f"{i} 12:00 {t}" for i, t in fresh]) + "\n")

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        who = self._who(body)
        if who is None:
            return
        form = dict(urllib.parse.parse_qsl(body.decode()))
        LINES.append((len(LINES) + 1, f"{who}: {form.get('text', '')}"))
        self._send(200, "ok")


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = Path(tempfile.mkdtemp(prefix="hub-e2e-"))
(tmp / "hub").mkdir()
(tmp / "hub" / "members.key").write_text(KEY.hex())
ENV = {"FIELDKIT_HUB_DIR": str(tmp / "hub"), "FIELDKIT_HUB_ADDR": f"127.0.0.1:{srv.server_address[1]}",
       "FIELDKIT_HUB_STATE": str(tmp / "state")}


def fk(*args, env=None):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "hub", *args], capture_output=True, text=True, timeout=120,
                       encoding="utf-8", errors="replace", env=dict(os.environ, **ENV, **(env or {})))
    print(r.stdout[-2000:], r.stderr[-2000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout + r.stderr


rc, out = fk("status", "--as", "alpha")
assert rc == 0 and "HUB UP" in out, out
rc, out = fk("say", "SITREP e2e green", "--as", "alpha")
assert rc == 0 and "SAID to #main: ok" in out, out
rc, out = fk("read", "--as", "bravo")
assert rc == 0 and "1 12:00 alpha: SITREP e2e green" in out, out
rc, out = fk("read", "--as", "bravo")
assert rc == 0 and "alpha: SITREP" not in out, "after N: a line is never handed over twice\n" + out
(tmp / "hub" / "members.key").write_text(os.urandom(32).hex())
rc, out = fk("say", "forged", "--as", "alpha")
assert rc == 1 and "NEXT: fk hub status" in out and not any("forged" in t for _, t in LINES), out
srv.shutdown()
srv.server_close()
rc, out = fk("status", "--as", "alpha")
assert rc == 3 and "HUB DOWN" in out and "NEXT: fk hub start" in out, out
print("OK hub e2e on", sys.platform)
