"""Speak MCP to any remote HTTP / Streamable HTTP server without installing it permanently.

Origin: built to handle one-shot remote MCP portals (such as application unlock flows like the
OpenAI Foundation Fellowship `/external/mcp` endpoint) without adding an untrusted remote server
to an IDE or agent configuration.

Future uses:
  - Inspect any remote Streamable HTTP MCP server before trusting or configuring it: server info,
    protocol version, capabilities, tools (with schemas and estimated token size), resources, prompts.
  - Run one-shot remote MCP tool calls (portal unlocks, verification codes, onboarding checks,
    debugging your own HTTP MCP server) from PowerShell, Bash, or an AI agent.
  - Validate a tool call before sending it with `--dry-run` (fetches `tools/list` and checks the
    tool name and required arguments without invoking `tools/call`).

Examples:
    fieldkit mcp-remote inspect https://example.org/mcp
    fieldkit mcp-remote inspect https://example.org/mcp --all --json
    fieldkit mcp-remote call https://example.org/mcp unlock_application --arg unlock_code="word1 word2"
    fieldkit mcp-remote call https://example.org/mcp my_tool --args '{"id": 42}' --dry-run
    fieldkit mcp-remote call https://example.org/mcp my_tool --bearer-env MY_MCP_TOKEN --arg query=hello

Short aliases (`fk`):
    fk mcp-inspect https://example.org/mcp
    fk mcp-call https://example.org/mcp unlock_application --arg unlock_code="word1 word2"

Threat model:
  - Refuses plain `http://` to non-localhost hosts unless `--allow-http` is explicitly passed.
  - Reads bearer tokens from an environment variable (`--bearer-env VAR`) so secrets stay out of
    shell history and output; custom header values are never echoed back.
  - Exit 0 on success, 2 on bad input, 3 on HTTP/network/protocol/tool error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from . import emit

CLIENT = {"name": "fieldkit-mcp-remote", "version": "1.0.0"}
DEFAULT_PROTOCOL = "2025-03-26"
#: the versions this client can speak; a server may answer with an older or newer one than the one asked for
KNOWN_PROTOCOLS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def _validate_url(url: str, allow_http: bool = False) -> str | None:
    """Return an error string if `url` is invalid or insecure, else None."""
    parsed = urllib.parse.urlparse(url)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme not in ("http", "https") or not host:
        return f"invalid MCP server URL (expected https://...): {url}"
    if scheme == "http" and host not in LOCAL_HOSTS and not allow_http:
        return (
            f"refusing plain http:// to non-local host '{host}' "
            "(use https:// or pass --allow-http explicitly)"
        )
    return None


def _parse_kv(items: list[str]) -> tuple[dict, str | None]:
    """Parse repeatable `key=value` CLI items into a dict (auto-decoding JSON literals when valid)."""
    out: dict = {}
    for item in items or []:
        if "=" not in item:
            return {}, f"invalid --arg {item!r}: expected key=value"
        k, v = item.split("=", 1)
        k = k.strip()
        if not k:
            return {}, f"invalid --arg {item!r}: empty key"
        stripped = v.strip()
        if stripped in ("true", "false", "null") or (
            stripped and (stripped[0] in "[{\"" or stripped[0].isdigit() or (stripped[0] == "-" and len(stripped) > 1))
        ):
            try:
                out[k] = json.loads(stripped)
                continue
            except ValueError:
                pass
        out[k] = v
    return out, None


def _parse_headers(header_list: list[str], bearer_env: str | None) -> tuple[dict[str, str], str | None]:
    """Build extra HTTP headers from `--header 'K: V'` and `--bearer-env VAR`."""
    headers: dict[str, str] = {}
    for raw in header_list or []:
        if ":" not in raw:
            return {}, f"invalid --header {raw!r}: expected 'Name: Value'"
        k, v = raw.split(":", 1)
        k = k.strip()
        if not k:
            return {}, f"invalid --header {raw!r}: empty header name"
        headers[k] = v.strip()
    if bearer_env:
        token = os.environ.get(bearer_env)
        if not token:
            return {}, f"environment variable {bearer_env!r} is not set or empty"
        headers["Authorization"] = f"Bearer {token}"
    return headers, None


def parse_http_payload(raw_bytes: bytes, content_type: str):
    """Parse a Streamable HTTP MCP response (`application/json` or `text/event-stream`)."""
    raw = raw_bytes.decode("utf-8", errors="replace")
    ctype = (content_type or "").lower()
    if "text/event-stream" in ctype:
        events = []
        for line in raw.splitlines():
            if line.startswith("data:"):
                data = line[5:].strip()
                if not data or data == "[DONE]":
                    continue
                try:
                    events.append(json.loads(data))
                except ValueError:
                    events.append(data)
        if len(events) == 1:
            return events[0]
        return events
    text = raw.strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except ValueError:
        return text


def _pick_rpc_message(parsed, req_id):
    """Extract the JSON-RPC response dict matching `req_id` from a dict or SSE event list."""
    if isinstance(parsed, dict):
        return parsed
    if isinstance(parsed, list):
        for item in parsed:
            if isinstance(item, dict) and item.get("id") == req_id:
                return item
        for item in parsed:
            if isinstance(item, dict) and ("result" in item or "error" in item):
                return item
    return None


class RemoteMCPSession:
    """Stateless-or-sessioned JSON-RPC 2.0 client for Streamable HTTP MCP servers."""

    def __init__(self, url: str, protocol: str = DEFAULT_PROTOCOL, timeout: float = 20.0,
                 extra_headers: dict[str, str] | None = None):
        self.url = url
        self.protocol = protocol
        self.timeout = timeout
        self.extra_headers = dict(extra_headers or {})
        self.session_id: str | None = None
        self._next_id = 1

    def rpc(self, method: str, params: dict | None = None, notify: bool = False):
        req_id = None if notify else self._next_id
        if not notify:
            self._next_id += 1
        payload: dict = {"jsonrpc": "2.0", "method": method}
        if req_id is not None:
            payload["id"] = req_id
        if params is not None:
            payload["params"] = params
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": f"{CLIENT['name']}/{CLIENT['version']}",
        }
        headers.update(self.extra_headers)
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        req = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
                if sid:
                    self.session_id = sid
                parsed = parse_http_payload(resp.read(), resp.headers.get("Content-Type", ""))
                return resp.status, _pick_rpc_message(parsed, req_id) if not notify else parsed, None
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")[:500]
            return e.code, None, f"HTTP {e.code}: {err_body or e.reason}"
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            return 0, None, f"network error: {e}"

    def initialize(self) -> dict:
        t0 = time.monotonic()
        status, msg, err = self.rpc(
            "initialize",
            {
                "protocolVersion": self.protocol,
                "capabilities": {},
                "clientInfo": CLIENT,
            },
        )
        elapsed = round(time.monotonic() - t0, 2)
        if err or not isinstance(msg, dict):
            return {"ok": False, "status": status, "error": err or "non-JSON response to initialize",
                    "handshake_seconds": elapsed}
        if "error" in msg:
            return {"ok": False, "status": status, "error": f"initialize refused: {msg['error']}",
                    "handshake_seconds": elapsed}
        res = msg.get("result") or {}
        got = res.get("protocolVersion")
        if got != self.protocol and got not in KNOWN_PROTOCOLS:
            return {"ok": False, "status": status, "handshake_seconds": elapsed,
                    "error": f"asked for protocol {self.protocol}, the server answered {got!r}, which this client does not speak"}
        # Best-effort notifications/initialized (some stateless servers return 202/204/200)
        self.rpc("notifications/initialized", notify=True)
        return {
            "ok": True,
            "status": status,
            "protocol": res.get("protocolVersion"),
            "serverInfo": res.get("serverInfo") or {},
            "capabilities": res.get("capabilities") or {},
            "has_session_id": bool(self.session_id),
            "handshake_seconds": elapsed,
        }


def _summarize_tool(tool: dict) -> dict:
    schema = tool.get("inputSchema") or {}
    props = schema.get("properties") or {}
    required = list(schema.get("required") or [])
    params = {}
    for pname, pspec in props.items():
        ptype = pspec.get("type", "any") if isinstance(pspec, dict) else "any"
        pdesc = (pspec.get("description") or "") if isinstance(pspec, dict) else ""
        params[pname] = {"type": ptype, "required": pname in required, "description": pdesc[:120]}
    return {
        "name": tool.get("name"),
        "description": (tool.get("description") or "")[:200],
        "required": required,
        "parameters": params,
        "bytes": len(json.dumps(tool)),
    }


def inspect_server(url: str, protocol: str = DEFAULT_PROTOCOL, timeout: float = 20.0,
                   extra_headers: dict[str, str] | None = None,
                   include_resources: bool = False, include_prompts: bool = False) -> dict:
    """Handshake with a remote HTTP MCP server and list its tools (plus optional resources/prompts)."""
    rep: dict = {"url": url, "ok": False, "problems": []}
    sess = RemoteMCPSession(url, protocol=protocol, timeout=timeout, extra_headers=extra_headers)
    init = sess.initialize()
    rep["handshake_seconds"] = init.get("handshake_seconds")
    if not init.get("ok"):
        rep["problems"].append(init.get("error") or "initialize failed")
        return rep
    rep["protocol"] = init.get("protocol")
    rep["serverInfo"] = init.get("serverInfo")
    rep["capabilities"] = init.get("capabilities")
    rep["has_session_id"] = init.get("has_session_id")

    status, tl, err = sess.rpc("tools/list", {})
    if err or not isinstance(tl, dict) or "error" in tl:
        rep["problems"].append(err or f"tools/list error: {(tl or {}).get('error')}")
        return rep
    tools_raw = (tl.get("result") or {}).get("tools") or []
    size = len(json.dumps(tl.get("result")))
    rep["tools"] = [_summarize_tool(t) for t in tools_raw]
    rep["tool_list_bytes"] = size
    rep["tool_list_tokens_est"] = size // 4

    if include_resources:
        _, rl, rerr = sess.rpc("resources/list", {})
        if not rerr and isinstance(rl, dict) and "result" in rl:
            rep["resources"] = (rl["result"] or {}).get("resources") or []
        else:
            rep["resources_error"] = rerr or str((rl or {}).get("error"))
    if include_prompts:
        _, pl, perr = sess.rpc("prompts/list", {})
        if not perr and isinstance(pl, dict) and "result" in pl:
            rep["prompts"] = (pl["result"] or {}).get("prompts") or []
        else:
            rep["prompts_error"] = perr or str((pl or {}).get("error"))

    rep["ok"] = not rep["problems"]
    return rep


def call_tool(url: str, tool_name: str, arguments: dict | None = None,
              protocol: str = DEFAULT_PROTOCOL, timeout: float = 20.0,
              extra_headers: dict[str, str] | None = None, dry_run: bool = False) -> dict:
    """Handshake with a remote HTTP MCP server and invoke `tool_name` (or validate only if `dry_run`)."""
    args = dict(arguments or {})
    rep: dict = {"url": url, "tool": tool_name, "arguments": args, "dry_run": dry_run, "ok": False, "problems": []}
    sess = RemoteMCPSession(url, protocol=protocol, timeout=timeout, extra_headers=extra_headers)
    init = sess.initialize()
    rep["handshake_seconds"] = init.get("handshake_seconds")
    if not init.get("ok"):
        rep["problems"].append(init.get("error") or "initialize failed")
        return rep
    rep["protocol"] = init.get("protocol")
    rep["serverInfo"] = init.get("serverInfo")

    if dry_run:
        _, tl, err = sess.rpc("tools/list", {})
        if err or not isinstance(tl, dict) or "error" in tl:
            rep["problems"].append(err or f"tools/list error: {(tl or {}).get('error')}")
            return rep
        tools_raw = (tl.get("result") or {}).get("tools") or []
        match = next((t for t in tools_raw if t.get("name") == tool_name), None)
        if not match:
            names = [t.get("name") for t in tools_raw]
            rep["problems"].append(f"tool {tool_name!r} not found on server (available: {names})")
            return rep
        required = list((match.get("inputSchema") or {}).get("required") or [])
        missing = [r for r in required if r not in args]
        if missing:
            rep["problems"].append(f"missing required argument(s) for {tool_name!r}: {', '.join(missing)}")
            return rep
        rep["matched_tool"] = _summarize_tool(match)
        rep["ok"] = True
        return rep

    status, res, err = sess.rpc("tools/call", {"name": tool_name, "arguments": args})
    rep["http_status"] = status
    if err or not isinstance(res, dict):
        rep["problems"].append(err or "non-JSON response to tools/call")
        return rep
    if "error" in res:
        rep["problems"].append(f"tools/call refused: {res['error']}")
        return rep
    result = res.get("result") or {}
    rep["result"] = result
    rep["isError"] = bool(result.get("isError"))
    texts = [
        c.get("text", "")
        for c in (result.get("content") or [])
        if isinstance(c, dict) and c.get("type") == "text"
    ]
    if texts:
        rep["text"] = "\n".join(texts)
    if rep["isError"]:
        rep["problems"].append(f"tool {tool_name!r} returned isError=true")
        return rep
    rep["ok"] = True
    return rep


def _render_inspect(rep: dict) -> list[str]:
    info = rep.get("serverInfo") or {}
    label = f"{info.get('name', '?')} {info.get('version', '')}".strip()
    lines = [
        f"MCP remote {rep['url']}: {'OK' if rep['ok'] else 'PROBLEM'}",
        f"  server={label}  protocol={rep.get('protocol', '?')}  "
        f"handshake={rep.get('handshake_seconds', '?')}s  "
        f"session_id={'yes' if rep.get('has_session_id') else 'no'}",
    ]
    if "tools" in rep:
        lines.append(
            f"  tools={len(rep['tools'])}  list_size={rep.get('tool_list_bytes', 0)} B "
            f"(~{rep.get('tool_list_tokens_est', 0)} tokens)"
        )
        for t in rep["tools"]:
            req = ", ".join(t.get("required") or []) or "none"
            lines.append(f"    - {t['name']} (required: {req})  {t['description']}")
    if "resources" in rep:
        lines.append(f"  resources={len(rep['resources'])}")
    if "prompts" in rep:
        lines.append(f"  prompts={len(rep['prompts'])}")
    for p in rep.get("problems") or []:
        lines.append(f"  problem: {p}")
    if rep["ok"] and rep.get("tools"):
        first = rep["tools"][0]
        req_hint = " ".join(f"--arg {r}=VALUE" for r in (first.get("required") or []))
        lines.append(f"NEXT: fieldkit mcp-remote call {rep['url']} {first['name']} {req_hint} --dry-run".rstrip())
    return lines


def _render_call(rep: dict) -> list[str]:
    mode = "DRY-RUN" if rep.get("dry_run") else "CALL"
    lines = [f"MCP remote {mode} {rep['tool']} @ {rep['url']}: {'OK' if rep['ok'] else 'PROBLEM'}"]
    if rep.get("dry_run") and rep.get("ok"):
        lines.append(f"  would send arguments: {json.dumps(rep.get('arguments') or {}, ensure_ascii=False)}")
        lines.append("  re-run without --dry-run to execute.")
    if rep.get("text"):
        for line in rep["text"].splitlines():
            lines.append(f"  {line}")
    elif rep.get("result") and not rep.get("dry_run"):
        lines.append("  " + json.dumps(rep["result"], ensure_ascii=False)[:400])
    for p in rep.get("problems") or []:
        lines.append(f"  problem: {p}")
    return lines


def _build_parser(prog: str = "fieldkit mcp-remote") -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog=prog,
        description=(
            "Speak MCP (JSON-RPC 2.0 over Streamable HTTP / SSE) to any remote HTTP MCP server "
            "without adding it to your IDE or agent config. Use `inspect` to list server info and "
            "tools first, then `call` (with `--dry-run` to preview) to invoke a tool."
        ),
        epilog=(
            "Options (accepted by inspect and call):\n"
            "  --protocol VER        MCP protocol version (default: 2025-03-26)\n"
            "  --timeout SECS        HTTP timeout in seconds (default: 20)\n"
            "  --header 'Name: Val'  extra HTTP header (repeatable; never echoed)\n"
            "  --bearer-env VAR      read Authorization Bearer token from env var VAR\n"
            "  --allow-http          allow plain http:// to non-localhost hosts\n"
            "  --args JSON           (call) tool arguments as a JSON object\n"
            "  --arg KEY=VALUE       (call) single argument (repeatable; merged over --args)\n"
            "  --dry-run             (call) validate tool and required args via tools/list only\n"
            "  --resources/--prompts/--all  (inspect) also list resources and/or prompts\n"
            "  --json                machine-readable JSON output\n\n"
            "Examples:\n"
            "  fieldkit mcp-remote inspect https://example.org/mcp\n"
            "  fieldkit mcp-remote call https://example.org/mcp unlock_application --arg unlock_code=\"a b c\" --dry-run\n"
            "  fieldkit mcp-remote call https://example.org/mcp unlock_application --arg unlock_code=\"a b c\"\n"
            "  fk mcp-inspect https://example.org/mcp\n"
            "  fk mcp-call https://example.org/mcp unlock_application --arg unlock_code=\"a b c\""
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--protocol", default=DEFAULT_PROTOCOL, help=f"MCP protocol version (default: {DEFAULT_PROTOCOL})")
    common.add_argument("--timeout", type=float, default=20.0, help="HTTP request timeout in seconds (default: 20)")
    common.add_argument("--header", action="append", default=[], metavar="'Name: Value'",
                        help="extra HTTP header (repeatable; values are not echoed)")
    common.add_argument("--bearer-env", metavar="VAR",
                        help="read Authorization Bearer token from environment variable VAR")
    common.add_argument("--allow-http", action="store_true",
                        help="allow plain http:// to non-localhost hosts (off by default)")
    common.add_argument("--json", action="store_true", help="machine-readable JSON output")

    sub = ap.add_subparsers(dest="action", required=True, metavar="ACTION")

    p_ins = sub.add_parser("inspect", aliases=["list"], parents=[common],
                           help="handshake and list tools (and optionally resources/prompts) on a remote MCP server")
    p_ins.add_argument("url", help="remote MCP endpoint URL (https://...)")
    p_ins.add_argument("--resources", action="store_true", help="also list resources/list")
    p_ins.add_argument("--prompts", action="store_true", help="also list prompts/list")
    p_ins.add_argument("--all", action="store_true", help="list tools, resources, and prompts")

    p_call = sub.add_parser("call", parents=[common],
                            help="call one tool on a remote MCP server (use --dry-run to validate first)")
    p_call.add_argument("url", help="remote MCP endpoint URL (https://...)")
    p_call.add_argument("tool", help="exact tool name from `inspect`")
    p_call.add_argument("--args", default=None, help="tool arguments as a JSON object string")
    p_call.add_argument("--arg", action="append", default=[], metavar="KEY=VALUE",
                        help="single tool argument (repeatable; merged over --args)")
    p_call.add_argument("--dry-run", action="store_true",
                        help="verify tool name and required arguments via tools/list without calling tools/call")
    return ap


def main(argv=None, prog: str = "fieldkit mcp-remote") -> int:
    ap = _build_parser(prog=prog)
    ns = ap.parse_args(argv)

    url_err = _validate_url(ns.url, allow_http=ns.allow_http)
    if url_err:
        print(url_err, file=sys.stderr)
        return 2
    headers, hdr_err = _parse_headers(ns.header, ns.bearer_env)
    if hdr_err:
        print(hdr_err, file=sys.stderr)
        return 2

    if ns.action in ("inspect", "list"):
        rep = inspect_server(
            ns.url,
            protocol=ns.protocol,
            timeout=ns.timeout,
            extra_headers=headers,
            include_resources=ns.resources or ns.all,
            include_prompts=ns.prompts or ns.all,
        )
        emit(rep, ns.json, _render_inspect(rep))
        return 0 if rep["ok"] else 3

    # call
    args_dict: dict = {}
    if ns.args:
        try:
            loaded = json.loads(ns.args)
        except ValueError as e:
            print(f"--args must be a JSON object: {e}", file=sys.stderr)
            return 2
        if not isinstance(loaded, dict):
            print("--args must be a JSON object", file=sys.stderr)
            return 2
        args_dict.update(loaded)
    kv, kv_err = _parse_kv(ns.arg)
    if kv_err:
        print(kv_err, file=sys.stderr)
        return 2
    args_dict.update(kv)

    rep = call_tool(
        ns.url,
        ns.tool,
        arguments=args_dict,
        protocol=ns.protocol,
        timeout=ns.timeout,
        extra_headers=headers,
        dry_run=ns.dry_run,
    )
    emit(rep, ns.json, _render_call(rep))
    return 0 if rep["ok"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
