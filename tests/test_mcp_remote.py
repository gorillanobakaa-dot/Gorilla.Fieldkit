"""Tests for `fieldkit mcp-remote` (remote HTTP / Streamable HTTP MCP client)."""
from __future__ import annotations

import http.server
import json
import threading

import pytest

from fieldkit import aliases as A
from fieldkit import man
from fieldkit.method import mcp_remote


def _start_mock_mcp(*, sse: bool = False, require_bearer: str | None = None, session_id: str | None = "sess-42"):
    state = {"calls": [], "seen_sessions": [], "seen_auth": []}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            auth = self.headers.get("Authorization")
            state["seen_auth"].append(auth)
            if require_bearer and auth != f"Bearer {require_bearer}":
                self.send_response(401)
                self.end_headers()
                self.wfile.write(b"unauthorized")
                return
            sid = self.headers.get("Mcp-Session-Id")
            if sid:
                state["seen_sessions"].append(sid)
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
                        "serverInfo": {"name": "mock-remote", "version": "2.0"},
                        "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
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
                                "description": "Unlock an application with a single-use code.",
                                "inputSchema": {
                                    "type": "object",
                                    "properties": {
                                        "unlock_code": {"type": "string", "description": "Code from portal"},
                                        "retries": {"type": "integer"},
                                    },
                                    "required": ["unlock_code"],
                                },
                            },
                            {
                                "name": "fail_tool",
                                "description": "Always returns isError=true.",
                                "inputSchema": {"type": "object", "properties": {}},
                            },
                        ]
                    },
                }
            elif method == "resources/list":
                body = {"jsonrpc": "2.0", "id": mid, "result": {"resources": [{"uri": "mcp://doc/1"}]}}
            elif method == "prompts/list":
                body = {"jsonrpc": "2.0", "id": mid, "result": {"prompts": [{"name": "welcome"}]}}
            elif method == "tools/call":
                params = msg.get("params") or {}
                state["calls"].append(params)
                if params.get("name") == "fail_tool":
                    body = {
                        "jsonrpc": "2.0",
                        "id": mid,
                        "result": {"isError": True, "content": [{"type": "text", "text": "boom"}]},
                    }
                else:
                    args = params.get("arguments") or {}
                    body = {
                        "jsonrpc": "2.0",
                        "id": mid,
                        "result": {"content": [{"type": "text", "text": f"unlocked:{args.get('unlock_code')}"}]},
                    }
            else:
                body = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}}

            if sse:
                raw = f"event: message\ndata: {json.dumps(body)}\n\n".encode("utf-8")
                ctype = "text/event-stream"
            else:
                raw = json.dumps(body).encode("utf-8")
                ctype = "application/json"

            self.send_response(200)
            self.send_header("Content-Type", ctype)
            if session_id:
                self.send_header("Mcp-Session-Id", session_id)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/mcp", state


@pytest.mark.parametrize("sse", [False, True])
def test_inspect_json_and_sse_with_session_propagation(sse, capsys):
    srv, url, state = _start_mock_mcp(sse=sse)
    try:
        rc = mcp_remote.main(["inspect", url, "--all", "--json"])
        assert rc == 0
        out = json.loads(capsys.readouterr().out)
        assert out["ok"] is True
        assert out["serverInfo"]["name"] == "mock-remote"
        assert out["has_session_id"] is True
        assert len(out["tools"]) == 2
        assert out["resources"] == [{"uri": "mcp://doc/1"}]
        assert out["prompts"] == [{"name": "welcome"}]
        assert "sess-42" in state["seen_sessions"]
    finally:
        srv.shutdown()
        srv.server_close()


def test_call_dry_run_validates_without_invoking_tool(capsys):
    srv, url, state = _start_mock_mcp()
    try:
        rc = mcp_remote.main(["call", url, "unlock_application", "--arg", "unlock_code=a b c", "--dry-run", "--json"])
        assert rc == 0
        assert state["calls"] == []
        out = json.loads(capsys.readouterr().out)
        assert out["ok"] is True and out["dry_run"] is True

        # Missing required arg -> exit 3
        rc_missing = mcp_remote.main(["call", url, "unlock_application", "--dry-run", "--json"])
        assert rc_missing == 3
        capsys.readouterr()

        # Unknown tool -> exit 3
        rc_unknown = mcp_remote.main(["call", url, "no_such_tool", "--dry-run", "--json"])
        assert rc_unknown == 3
    finally:
        srv.shutdown()
        srv.server_close()


def test_call_live_args_coercion_and_tool_error(capsys):
    srv, url, state = _start_mock_mcp()
    try:
        rc = mcp_remote.main([
            "call", url, "unlock_application",
            "--args", '{"unlock_code": "from json"}',
            "--arg", "unlock_code=override code",
            "--arg", "retries=3",
            "--json",
        ])
        assert rc == 0
        out = json.loads(capsys.readouterr().out)
        assert out["ok"] is True
        assert out["text"] == "unlocked:override code"
        assert state["calls"][-1]["arguments"] == {"unlock_code": "override code", "retries": 3}

        rc_err = mcp_remote.main(["call", url, "fail_tool", "--json"])
        assert rc_err == 3
        err_out = json.loads(capsys.readouterr().out)
        assert err_out["isError"] is True and not err_out["ok"]
    finally:
        srv.shutdown()
        srv.server_close()


def test_bearer_env_and_plain_http_refusal(monkeypatch, capsys):
    secret = "tok-secret-not-echoed"
    srv, url, state = _start_mock_mcp(require_bearer=secret)
    try:
        # Plain http:// to non-localhost refused by default (exit 2)
        assert mcp_remote.main(["inspect", "http://example.com/mcp"]) == 2
        assert "refusing plain http://" in capsys.readouterr().err

        # Missing bearer env -> exit 2
        monkeypatch.delenv("TEST_MCP_TOKEN", raising=False)
        assert mcp_remote.main(["inspect", url, "--bearer-env", "TEST_MCP_TOKEN"]) == 2
        capsys.readouterr()

        # Valid bearer env works and never echoes the token
        monkeypatch.setenv("TEST_MCP_TOKEN", secret)
        assert mcp_remote.main(["inspect", url, "--bearer-env", "TEST_MCP_TOKEN", "--json"]) == 0
        raw_out = capsys.readouterr().out
        assert secret not in raw_out
        assert f"Bearer {secret}" in state["seen_auth"]
    finally:
        srv.shutdown()
        srv.server_close()


def test_aliases_and_man_pages_exist():
    aliases, _ = A.load_all()
    assert "mcp-inspect" in aliases
    assert "mcp-call" in aliases
    assert "mcp-remote inspect" in aliases["mcp-inspect"]["run"]
    assert "mcp-remote call" in aliases["mcp-call"]["run"]
    assert "mcp-remote inspect" in (man.page("mcp-inspect") or "")
    assert "mcp-remote call" in (man.page("mcp-call") or "")
