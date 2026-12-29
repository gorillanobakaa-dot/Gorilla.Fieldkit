"""e2e: `fieldkit models bench plan` and `models preset` on this OS, with the real host reader. LM Studio is not on the runner:
a small loopback server answers the one question the plan asks it (which models are installed)."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "models", *args], capture_output=True, text=True, timeout=180)
    print("$ models", " ".join(args), "->", r.returncode)
    print(r.stdout[-3000:], r.stderr[-2000:])
    return r


class Installed(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"models": [{"key": key, "type": "llm", "format": "gguf", "size_bytes": size, "max_context_length": 8192,
                                       "loaded_instances": []} for key, size in (("small", 2 ** 29), ("huge", 2 ** 41))]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


server = HTTPServer(("127.0.0.1", 0), Installed)
threading.Thread(target=server.serve_forever, daemon=True).start()
r = fk("bench", "plan", "--port", str(server.server_port))
assert r.returncode == 0, r.returncode
plan = json.loads(r.stdout[:r.stdout.index("NEXT:")])
small, huge = (next(m for m in plan["models"] if m["key"] == k) for k in ("small", "huge"))
assert plan["resources"]["profile"] == "adaptive" and plan["resources"]["cores"] >= 1, plan["resources"]
# Whether it fits is measured: the free RAM of the moment against what trial 1 needs. A shared runner (macOS 7 GB,
# Linux and Windows under load) can have less free than that, and then the plan must refuse it for that reason.
first = next(t for t in small["eligible"] + small["excluded"] if t["trial"] == 1)
fits = first["start_gib"] <= plan["available_gib"]
assert (1 in [t["trial"] for t in small["eligible"]]) == fits, ("eligible exactly when it fits", first, plan["available_gib"])
# a shared runner of any system can have less free RAM than trial 1 needs at that moment: the line above is the proof
assert not huge["eligible"], "a model bigger than the RAM is not tried"
server.shutdown()
assert fk("bench", "plan", "--port", "9").returncode == 1, "no LM Studio is an error, not a pass"

with tempfile.TemporaryDirectory() as d:
    f, ready = Path(d) / "blank.json", Path(d) / "ready.json"
    assert fk("preset", "blank", str(f)).returncode == 0
    p = json.loads(f.read_text(encoding="utf-8"))
    field = next(x for x in p["load"]["fields"] if x["key"] == "llm.load.contextLength")
    field["value"] = "a lot"
    f.write_text(json.dumps(p), encoding="utf-8")
    assert fk("preset", "check", str(f)).returncode == 3, "a wrong value is found"
    field["value"] = 8192
    f.write_text(json.dumps(p), encoding="utf-8")
    assert fk("preset", "check", str(f), str(ready)).returncode == 0 and ready.is_file()
assert "gemma-4-26b-fast" in fk("preset", "list").stdout
print("e2e models bench: PASS")
