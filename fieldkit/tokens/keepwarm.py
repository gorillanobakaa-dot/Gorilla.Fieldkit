"""cost keepwarm: a LOCAL proxy that keeps the provider's prompt cache warm during a short pause. OFF by default.

usage:
    fieldkit cost keepwarm status          on/off, today's keep-alives and their cost
    fieldkit cost keepwarm on | off        the per-machine switch (state/keepwarm.json)
    fieldkit cost keepwarm serve           run the proxy (refuses while off); point the agent at it:
                                           ANTHROPIC_BASE_URL=http://127.0.0.1:PORT

Threat model (who acts, who learns what):
  * Acts: this proxy, on this machine, only after YOU switched it on and started it. It binds to 127.0.0.1 only.
  * Learns: the provider you already talk to receives the same prompt again as a one-token request (a cache read).
    No other party gets anything. Prompt and key stay in memory, never on disk; the ledger holds only time, token
    counts and dollars. Nothing is sent when no session was seen: after IDLE_STOP_S without traffic it exits itself.
  * Cost: a keep-alive is a cache READ of the prompt (about a tenth of the input price); `status` shows the day's sum.
"""
import argparse
import http.client
import http.server
import json
import ssl
import sys
import threading
import time
import urllib.parse
from datetime import date
from pathlib import Path

from ..core import settings

UPSTREAM = "https://api.anthropic.com"
WARM_AFTER_S = 240          # the cache lives 300 s: refresh before it lapses
MAX_PINGS = 3               # a short pause only: then let it lapse (cost stays bounded)
IDLE_STOP_S = 900           # no agent traffic for this long: the proxy stops by itself
READ_PRICE_PER_MTOK = 0.30  # cache-read $/Mtok, rough; the real bill is on the provider's page
HOP = {"host", "content-length", "connection", "transfer-encoding", "accept-encoding"}


def _dir():
    return Path(settings.state_root()) / "state"


def switch_file():
    return _dir() / "keepwarm.json"


def ledger_file():
    return _dir() / "keepwarm-ledger.jsonl"


def is_on():
    try:
        return bool(json.loads(switch_file().read_text(encoding="utf-8")).get("enabled"))
    except (OSError, ValueError, AttributeError):
        return False


def set_on(flag):
    switch_file().parent.mkdir(parents=True, exist_ok=True)
    switch_file().write_text(json.dumps({"enabled": bool(flag)}), encoding="utf-8")


def record(tokens, path=None):
    """One ledger line: time, cached tokens read, dollars. Never any content."""
    path = Path(path) if path else ledger_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    row = {"t": time.time(), "tokens": int(tokens), "usd": round(tokens * READ_PRICE_PER_MTOK / 1e6, 6)}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    return row


def day_cost(day=None, path=None):
    """-> {"pings", "tokens", "usd"} for a local day (default today)."""
    day = day or date.today()
    path = Path(path) if path else ledger_file()
    out = {"pings": 0, "tokens": 0, "usd": 0.0}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for ln in lines:
        try:
            r = json.loads(ln)
            if date.fromtimestamp(r["t"]) != day:
                continue
            out["pings"] += 1
            out["tokens"] += int(r["tokens"])
            out["usd"] += float(r["usd"])
        except (ValueError, KeyError, TypeError):
            continue
    out["usd"] = round(out["usd"], 4)
    return out


def keepalive_body(body):
    """The last request body turned into a one-token, non-streaming request. None when it is not a messages call."""
    try:
        d = json.loads(body)
    except ValueError:
        return None
    if not isinstance(d, dict) or "messages" not in d:
        return None
    d["max_tokens"], d["stream"] = 1, False
    d.pop("thinking", None)
    return json.dumps(d).encode()


class State:
    """What the proxy remembers, in memory only."""

    def __init__(self):
        self.lock = threading.Lock()
        self.last = None        # (path, headers, body) of the newest messages call
        self.seen = 0.0         # when the agent last talked to us
        self.pings = 0

    def note(self, path, headers, body):
        with self.lock:
            self.last, self.seen, self.pings = (path, headers, body), time.time(), 0

    def due(self, now=None):
        """-> the keep-alive to send now, or None; or "stop" when idle too long."""
        now = now or time.time()
        with self.lock:
            if self.last is None:                   # nothing seen yet: the serve loop owns the start-up idle stop
                return None
            if now - self.seen > IDLE_STOP_S:
                return "stop"
            if self.pings >= MAX_PINGS or now - self.seen < WARM_AFTER_S * (self.pings + 1):
                return None
            self.pings += 1
            return self.last


def _post(host, path, headers, body):
    c = http.client.HTTPSConnection(host, context=ssl.create_default_context(), timeout=120)
    try:
        c.request("POST", path, body, headers)
        r = c.getresponse()
        return r.status, r.getheaders(), r.read()
    finally:
        c.close()


def make_handler(state, upstream=UPSTREAM, post=_post):
    host = urllib.parse.urlparse(upstream).netloc

    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def log_message(self, *a):   # nothing about content, nothing on screen
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            hdr = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
            if self.path.split("?")[0].endswith("/messages"):
                state.note(self.path, hdr, body)
            status, rh, data = post(host, self.path, hdr, body)
            self.send_response(status)
            for k, v in rh:
                if k.lower() not in HOP:
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST

    return H


def ping_once(state, upstream=UPSTREAM, post=_post, ledger=None):
    """Send the due keep-alive. -> "stop", a ledger row, or None."""
    job = state.due()
    if job in (None, "stop"):
        return job
    path, hdr, body = job
    kb = keepalive_body(body)
    if kb is None:
        return None
    status, _, data = post(urllib.parse.urlparse(upstream).netloc, path, hdr, kb)
    if status != 200:
        return None
    try:
        u = json.loads(data).get("usage") or {}
    except ValueError:
        return None
    return record(int(u.get("cache_read_input_tokens") or 0), ledger)


def serve(port=0, upstream=UPSTREAM):
    state = State()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), make_handler(state, upstream))
    print("keepwarm: listening on 127.0.0.1:%d; use ANTHROPIC_BASE_URL=http://127.0.0.1:%d" % ((srv.server_port,) * 2))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    started = time.time()
    try:
        while True:
            time.sleep(15)
            if not is_on():
                break
            r = ping_once(state, upstream)
            if r == "stop" or (state.last is None and time.time() - started > IDLE_STOP_S):
                break
    except KeyboardInterrupt:
        pass
    srv.shutdown()
    print("keepwarm: stopped")
    return 0


def status_line():
    c = day_cost()
    return "keepwarm %s; today %d keep-alive(s), %d cached tokens, $%.4f" % (
        "ON" if is_on() else "off", c["pings"], c["tokens"], c["usd"])


def main(argv=None):
    p = argparse.ArgumentParser(prog="fieldkit cost keepwarm", description="Keep the prompt cache warm (local, off by default).")
    p.add_argument("action", choices=["status", "on", "off", "serve"], nargs="?", default="status")
    p.add_argument("--port", type=int, default=0)
    a = p.parse_args(sys.argv[1:] if argv is None else argv)
    if a.action in ("on", "off"):
        set_on(a.action == "on")
    elif a.action == "serve":
        if not is_on():
            print("keepwarm: off on this machine. Switch on: fieldkit cost keepwarm on")
            return 1
        return serve(a.port)
    print(status_line())
    return 0


if __name__ == "__main__":
    sys.exit(main())
