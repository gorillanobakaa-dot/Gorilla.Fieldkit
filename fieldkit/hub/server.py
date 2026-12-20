# Version: 1.0.0 · updated 26-12-19-16-30
"""The agents' room, in plain Python: the same wire the Rust Hub's `hub agents` speaks (client.py has the wire).

    python -m fieldkit.hub.server [--port 8099] [--cable IP]

Why it exists: no installed hub.exe has the `agents` verb yet, and the room must be on by itself on any computer
(Windows, Linux, 4 GB, no internet). Standard library only, one thread per request, state in memory (ids start at 1 on
a restart; clients see `reset=1` and read the new run from the start). Listens on 127.0.0.1 and, with --cable, on one
private cable address (never a wildcard or public one). Creates members.key on first start. Nothing leaves the cable.
"""
import argparse
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SKEW_S = 120
MAX_TEXT = 600
KEPT = 2000
ONLINE_S = 300
WAIT_MAX_S = 25
_NAME = __import__("re").compile(r"^[A-Za-z0-9._:@-]{1,48}$")


def ensure_key(d):
    """members.key in folder d; made on first use (64 hex chars). -> the key bytes."""
    d = Path(d)
    f = d / "members.key"
    try:
        return bytes.fromhex(f.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        pass
    d.mkdir(parents=True, exist_ok=True)
    raw = secrets.token_hex(32)
    tmp = d / f"members.key.{os.getpid()}.tmp"
    tmp.write_text(raw, encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    try:
        os.link(tmp, f)                      # first writer wins; a racing second session keeps the winner's key
    except OSError:
        pass
    try:
        tmp.unlink()
    except OSError:
        pass
    return bytes.fromhex(f.read_text(encoding="utf-8").strip())


class Room:
    def __init__(self, key):
        self.key = key
        self.cv = threading.Condition()
        self.main = []                       # (id, hh:mm, from, text)
        self.priv = []                       # (id, hh:mm, from, to, text)
        self.seen = {}                       # member -> last time
        self.nonces = {}                     # nonce -> time
        self.check = 0
        self.answered = set()

    def auth(self, h, method, target, body):
        name = h.get("X-Hub-Member") or ""
        if not _NAME.match(name):
            return None
        try:
            t = int(h.get("X-Hub-Time") or 0)
        except ValueError:
            return None
        nonce = h.get("X-Hub-Nonce") or ""
        now = time.time()
        if abs(now - t) > SKEW_S or not nonce:
            return None
        msg = f"{name}\n{t}\n{nonce}\n{method}\n{target}\n".encode() + body
        if not hmac.compare_digest(hmac.new(self.key, msg, hashlib.sha256).hexdigest(), h.get("X-Hub-Sig") or ""):
            return None
        with self.cv:
            for n in [n for n, at in self.nonces.items() if now - at > 2 * SKEW_S]:
                del self.nonces[n]
            if nonce in self.nonces:
                return None
            self.nonces[nonce] = now
            self.seen[name] = now
        return name

    def say(self, who, to, text):
        text = " ".join(text.split())[:MAX_TEXT]
        hhmm = time.strftime("%H:%M")
        with self.cv:
            if to.startswith("@"):
                to = to[1:]
                if who != "ZERO" and to != "ZERO":
                    return "no"
                self.priv.append((len(self.priv) + 1 if not self.priv else self.priv[-1][0] + 1, hhmm, who, to, text))
                self.priv = self.priv[-KEPT:]
                res = "sent"
            else:
                self.main.append((len(self.main) + 1 if not self.main else self.main[-1][0] + 1, hhmm, who, text))
                self.main = self.main[-KEPT:]
                res = "ok"
            self.cv.notify_all()
        return res

    def lines(self, who, after, pafter, wait, mx):
        deadline = time.time() + min(max(wait, 0), WAIT_MAX_S)
        with self.cv:
            while True:
                nm = self.main[-1][0] if self.main else 0
                npv = self.priv[-1][0] if self.priv else 0
                reset = after > nm or pafter > npv
                a, pa = (0, 0) if reset else (after, pafter)
                fm = [r for r in self.main if r[0] > a]
                fp = [r for r in self.priv if r[0] > pa and who in (r[2], r[3])]
                if fm or fp or reset or time.time() >= deadline:
                    break
                self.cv.wait(max(0.05, min(1.0, deadline - time.time())))
            rows = [(r[0], 0, f"{r[0]} {r[1]} {r[2]}: {r[3]}") for r in fm] \
                + [(r[0], 1, f"p{r[0]} {r[1]} {r[2]}> {r[4]}") for r in fp]
            more = 0
            if mx and len(rows) > mx:
                more, rows = len(rows) - mx, rows[:mx]
            lastm = max([r[0] for r in rows if r[1] == 0] or [a]) if more else (fm[-1][0] if fm else (nm if reset else a))
            lastp = max([r[0] for r in rows if r[1] == 1] or [pa]) if more else (fp[-1][0] if fp else (npv if reset else pa))
            on = sum(1 for t in self.seen.values() if time.time() - t < ONLINE_S)
            chk = "-" if not self.check else f"{self.check}" + ("" if who in self.answered else "!")
            head = f"@ main={lastm} priv={lastp} on={on} check={chk}" + (f" more={more}" if more else "") \
                + (" reset=1" if reset else "")
            return "\n".join([head] + [r[2] for r in rows]) + "\n"

    def people(self, who):
        now = time.time()
        return json.dumps({"me": who, "check": ({"id": self.check} if self.check else None), "topic": "",
                           "people": [{"n": n, "on": now - t < ONLINE_S, "op": n == "ZERO",
                                       "ans": str(self.check) if n in self.answered else ""}
                                      for n, t in sorted(self.seen.items())]})


def make_handler(room):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, text):
            b = text.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def _who(self, body=b""):
            who = room.auth(self.headers, self.command, self.path, body)
            if who is None:
                self._send(401, "signature")
            return who

        def do_GET(self):
            who = self._who()
            if who is None:
                return
            u = urllib.parse.urlsplit(self.path)
            q = dict(urllib.parse.parse_qsl(u.query))
            try:
                if u.path == "/net/lines":
                    self._send(200, room.lines(who, int(q.get("after", 0)), int(q.get("pafter", 0)),
                                               int(q.get("wait", 0)), int(q.get("max", 0))))
                elif u.path == "/net/wait":
                    self._send(200, room.people(who))
                else:
                    self._send(404, "no")
            except ValueError:
                self._send(400, "bad")

        def do_POST(self):
            body = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 8192))
            who = self._who(body)
            if who is None:
                return
            form = dict(urllib.parse.parse_qsl(body.decode("utf-8", "replace")))
            path = urllib.parse.urlsplit(self.path).path
            if path == "/net/say":
                self._send(200, room.say(who, form.get("to", "#main"), form.get("text", "")))
            elif path == "/net/check":
                if who != "ZERO":
                    self._send(200, "no")
                    return
                with room.cv:
                    room.check += 1
                    room.answered = set()
                    room.cv.notify_all()
                self._send(200, "ok")
            elif path == "/net/answer":
                with room.cv:
                    room.answered.add(who)
                self._send(200, "ok")
            else:
                self._send(404, "no")

    return H


def check_cable(ip):
    a = ipaddress.ip_address(ip)
    if a.is_unspecified or a.is_multicast or not (a.is_private or a.is_link_local or a.is_loopback):
        raise ValueError(f"{ip} is not a private cable address")
    return str(a)


def serve(d, port=8099, cable=None, host="127.0.0.1", started=None):
    key = ensure_key(d)
    room = Room(key)
    H = make_handler(room)
    srvs = [ThreadingHTTPServer((host, port), H)]            # a taken port raises: the room already runs
    addrs = [f"{host}:{port}"]
    if cable and cable != host:
        srvs.append(ThreadingHTTPServer((check_cable(cable), port), H))
        addrs.append(f"{cable}:{port}")
    for s in srvs:
        s.daemon_threads = True
    try:
        (Path(d) / "agents-net.addr").write_text(",".join(addrs), encoding="utf-8")
    except OSError:
        pass
    for s in srvs[1:]:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    if started is not None:
        started.extend(srvs)                                 # the caller can shutdown() exactly these
    try:
        srvs[0].serve_forever()
    finally:
        for s in srvs:
            s.server_close()


def main(argv=None):
    p = argparse.ArgumentParser(prog="fieldkit.hub.server", description=__doc__)
    p.add_argument("--port", type=int, default=8099)
    p.add_argument("--cable")
    p.add_argument("--dir")
    a = p.parse_args(argv)
    from . import client
    d = a.dir or client.hub_dir()
    try:
        serve(d, a.port, a.cable)
    except OSError as e:
        print(f"not started: {e}", file=sys.stderr)
        return 1
    except ValueError as e:
        print(f"not started: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
