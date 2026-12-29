"""End-to-end check for `fieldkit mcp-remote` on Linux and Windows CI runners.

Starts a real local HTTP MCP server on 127.0.0.1 and invokes the real CLI entry point
(`python -m fieldkit mcp-remote`) for inspect, dry-run call, and live call.
"""
from __future__ import annotations
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)

import http.server
import json
import subprocess
import sys
import threading


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        msg = json.loads(self.rfile.read(length).decode("utf-8"))
        method = msg.get("method")
        mid = msg.get("id")
        if method == "initialize":
            body = {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "protocolVersion": "2025-03-26",
                    "serverInfo": {"name": "e2e-mcp", "version": "1.0"},
                    "capabilities": {"tools": {}},
                },
            }
        elif method == "notifications/initialized":
            self.send_response(204)
            self.end_headers()
            return
        elif method == "tools/list":
            body = {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "tools": [
                        {
                            "name": "unlock_application",
                            "description": "Unlock portal with a one-time code.",
                            "inputSchema": {
                                "type": "object",
                                "properties": {"unlock_code": {"type": "string"}},
                                "required": ["unlock_code"],
                            },
                        }
                    ]
                },
            }
        elif method == "tools/call":
            code = ((msg.get("params") or {}).get("arguments") or {}).get("unlock_code")
            body = {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {"content": [{"type": "text", "text": f"Unlocked with {code}"}]},
            }
        else:
            body = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "not found"}}
        raw = json.dumps(body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Mcp-Session-Id", "e2e-session-1")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def main() -> int:
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    url = f"http://127.0.0.1:{port}/mcp"
    try:
        r1 = subprocess.run([sys.executable, "-m", "fieldkit", "mcp-remote", "inspect", url, "--json"],
                            capture_output=True, text=True, check=True)
        d1 = json.loads(r1.stdout)
        assert d1["ok"] and d1["tools"][0]["name"] == "unlock_application", d1

        r2 = subprocess.run(
            [sys.executable, "-m", "fieldkit", "mcp-remote", "call", url, "unlock_application",
             "--arg", "unlock_code=alpha beta", "--dry-run", "--json"],
            capture_output=True, text=True, check=True,
        )
        d2 = json.loads(r2.stdout)
        assert d2["ok"] and d2["dry_run"] is True, d2

        r3 = subprocess.run(
            [sys.executable, "-m", "fieldkit", "mcp-remote", "call", url, "unlock_application",
             "--arg", "unlock_code=alpha beta", "--json"],
            capture_output=True, text=True, check=True,
        )
        d3 = json.loads(r3.stdout)
        assert d3["ok"] and "Unlocked with alpha beta" in d3["text"], d3
        print("E2E mcp-remote PASS")
        return 0
    finally:
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
