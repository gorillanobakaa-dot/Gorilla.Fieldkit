# fieldkit.method.mcp_remote — Streamable HTTP / SSE MCP Client

> Generated 2026-12-04 | Source: `mcp-remote`

---

## Purpose

Implements a zero-dependency, one-shot JSON-RPC 2.0 MCP client over Streamable HTTP (supporting both application/json and text/event-stream SSE responses) exposed on the Fieldkit CLI as `fieldkit mcp-remote` and via short aliases `fk mcp-inspect` and `fk mcp-call`. Its role is to let human operators and coding agents inspect remote HTTP MCP servers (serverInfo, protocolVersion, capabilities, tools, token footprint, resources, prompts), validate tool calls with `--dry-run`, or execute a single tool call (such as portal unlock endpoints) without permanently adding untrusted remote servers to IDE or agent configurations. Trust level: read-write network client returning third-party server output, failing closed on plain `http://` to non-localhost hosts and never echoing secret headers or bearer tokens.

## Known alternatives considered

Not available in the source material.

## Architecture

- **Pattern:** CLI subparser dispatcher (`_build_parser`, `main`) backed by a per-invocation stateful `RemoteMCPSession` wrapper over `urllib.request`, with pure helpers for URL validation (`_validate_url`), key=value argument coercion (`_parse_kv`), header/token loading (`_parse_headers`), HTTP/SSE decoding (`parse_http_payload`, `_pick_rpc_message`), tool schema summarisation (`_summarize_tool`), and report rendering (`_render_inspect`, `_render_call`). Output formatting and refusal tracking delegate to `fieldkit.method.emit`. Dispatched dynamically from `fieldkit/cli.py` via the `METHODS` table with `prog=f'fieldkit {args[0]}'` so `--help` renders accurate command names.
- **Trust boundary:** Trusts local CLI flags, local environment variables named by `--bearer-env`, and the host OS TLS certificate store used by `urllib.request`. Does not trust remote HTTP responses: decodes JSON and SSE defensively, truncates HTTP error bodies (500 chars), tool descriptions (200 chars), parameter descriptions (120 chars), and raw non-text results (400 chars), and blocks plain `http://` for any host outside `LOCAL_HOSTS` unless `--allow-http` is explicitly supplied.
- **Attack surface:** Untrusted remote MCP server responses (malformed JSON/SSE, oversized HTTP bodies read via `resp.read()`, prompt-injection text inside tool descriptions or call output); user- or agent-supplied URLs (no SSRF block for private local network IP ranges if an operator explicitly passes an `https://` or `--allow-http` internal address); misconfigured headers or tokens.
- **Dependencies:** `argparse`, `json`, `os`, `sys`, `time`, `urllib.error`, `urllib.parse`, `urllib.request`, `fieldkit.method.emit`

## Flags and configuration

| Name | Type | Default | Effect | Notes |
|------|------|---------|--------|-------|
| `--protocol` | `string` | `2025-03-26` | Sets `protocolVersion` in the `initialize` JSON-RPC request. | Shared flag accepted by both `inspect` (alias `list`) and `call`. |
| `--timeout` | `float` | `20.0` | Per-HTTP-request socket timeout in seconds passed to `urllib.request.urlopen`. | Applies independently to each RPC step (initialize, notifications/initialized, list, call). |
| `--header` | `string` | `[]` | Repeatable `'Name: Value'` extra HTTP header merged onto every POST request. | Header values are never echoed in JSON or text output; entries without ':' or with an empty name exit 2. |
| `--bearer-env` | `string` | `None` | Reads `os.environ.get(VAR)` and sets `Authorization: Bearer <token>` on outgoing requests. | Unset or empty environment variable exits 2 before any network I/O; token value is never printed. |
| `--allow-http` | `bool` | `False` | Explicit opt-in permitting plain `http://` URLs for hosts outside `LOCAL_HOSTS`. | `localhost`, `127.0.0.1`, and `::1` are always permitted over `http://` for local testing. |
| `--json` | `bool` | `False` | Emits the structured report dict as JSON via `fieldkit.method.emit`. | Shared flag accepted by both `inspect` and `call`. |
| `--resources / --prompts / --all` | `bool` | `False` | On `inspect`, additionally invokes `resources/list` and/or `prompts/list`. | Failures on optional resource/prompt lists are stored in `resources_error` / `prompts_error` without failing `tools/list`. |
| `--args` | `string` | `None` | On `call`, JSON object string supplying base tool arguments. | Invalid JSON or non-dict values exit 2 before any network request. |
| `--arg` | `string` | `[]` | On `call`, repeatable `KEY=VALUE` argument merged on top of `--args`. | Auto-decodes JSON literals (`true`, `false`, `null`, numbers, arrays, objects); falls back to raw string. |
| `--dry-run` | `bool` | `False` | On `call`, calls `tools/list` to verify tool existence and required arguments without invoking `tools/call`. | Exits 3 if the tool is absent or any required parameter is missing. |

## API surface

| Symbol | Description | Side Effects |
|--------|-------------|--------------|
| `_validate_url` | Validates HTTP/HTTPS scheme and host and enforces the non-local plain HTTP refusal. | none |
| `_parse_kv` | Parses repeatable `key=value` CLI items with JSON scalar/container coercion. | none |
| `_parse_headers` | Parses `--header` entries and loads `Authorization: Bearer` from `--bearer-env`. | Reads `os.environ` when `bearer_env` is provided. |
| `parse_http_payload` | Decodes `application/json` or `text/event-stream` (`data:` lines) HTTP responses. | none |
| `RemoteMCPSession` | Per-invocation JSON-RPC 2.0 session tracking request ids and `Mcp-Session-Id`. | Sends HTTP POST requests via `rpc()` and `initialize()`. |
| `inspect_server` | Executes handshake, `tools/list`, and optional `resources/list` and `prompts/list`. | Network HTTP POST calls to `url`. |
| `call_tool` | Executes handshake and either validates via `tools/list` (`dry_run`) or calls `tools/call`. | Network HTTP POST calls to `url`; remote tool execution when `dry_run` is False. |
| `_pick_rpc_message` | Selects the JSON-RPC response dict matching `req_id` from a single dict or an SSE event list, falling back to the first dict containing `result` or `error`. | none |
| `_summarize_tool` | Extracts tool name, 200-char truncated description, required parameter list, per-parameter type/required/120-char description map, and serialized JSON byte length. | none |
| `_render_inspect` | Formats an `inspect_server` report dict into human-readable summary lines ending with a `NEXT:` dry-run command hint when tools are present. | none |
| `_render_call` | Formats a `call_tool` report dict (dry-run or live) into human-readable lines, printing extracted text blocks or 400-char truncated raw JSON results. | none |
| `main` | CLI entry point dispatched by `fieldkit/cli.py` `METHODS` table. | Reads env vars if `--bearer-env` is set, performs HTTP POSTs, writes to stdout/stderr. |

## Kill switches

### `_validate_url`
- **Condition:** scheme == 'http' and host not in LOCAL_HOSTS and not allow_http
- **Effect:** Refuses execution with exit code 2 before opening any network connection.
- reversible
- Explicitly overridden with `--allow-http`.

### `call_tool`
- **Condition:** dry_run=True
- **Effect:** Stops after `tools/list` validation; `tools/call` is never transmitted.
- reversible
- Emitted as the default `NEXT:` command at the bottom of `inspect` output.

## Performance

- **CPU:** Not measured. Uses standard library JSON and line parsing only.
- **MEMORY:** Not measured. Full HTTP response body is read into memory per request via `resp.read()`.
- **IO:** 2 to 4 sequential HTTP POST requests per CLI invocation; zero local disk writes.
- **NOTES:** Ahead-of-time bytecode compilation is maintained via `fieldkit compileonce build` and verified by `fieldkit compileonce check`.

## Security

- **Remote execution:** Remote tool logic executes on the target MCP server only when `call` is invoked without `--dry-run`. No local code execution occurs from server responses.
- **Data handling:** Bearer tokens are loaded from environment variables and never printed; custom header values are never included in output; server responses are treated as untrusted third-party data.
- **Attack surface:** No hard byte cap on `resp.read()`; no SSRF filter for private local network IP ranges when an operator explicitly passes an `https://` or `--allow-http` internal host.
- **Notes:** Plain `http://` is blocked by default for all hosts outside `LOCAL_HOSTS`.

## Error conditions

| Error | Cause | Remedy |
|-------|-------|--------|
| `exit 2: invalid MCP server URL / refusing plain http:// / invalid --arg / invalid --header / --args must be a JSON object / env var not set` | Local input validation failed before any network socket was opened. | Fix the URL scheme/host, flag syntax, JSON object syntax, or export the environment variable. |
| `exit 3: HTTP 4xx/5xx or network error` | Remote server rejected the request, timed out past `--timeout`, or failed DNS/TLS handshake. | Verify URL reachability, authentication headers (`--bearer-env` / `--header`), and `--timeout`. |
| `exit 3: initialize refused / tools/list error / tools/call refused / isError=true / tool not found / missing required argument(s)` | Remote MCP server returned a JSON-RPC error, tool-level `isError=true`, or dry-run schema mismatch. | Run `fieldkit mcp-remote inspect URL --json` to inspect exact tool names and required parameter schemas. |

## Tasks

### Inspect and dry-run a remote HTTP MCP server

Standard two-step verification before executing any live remote tool call on an unfamiliar MCP endpoint.

**Prerequisites:**
- Fieldkit installed and available on PATH.
- A reachable `https://` MCP endpoint (or local `http://127.0.0.1` test server).

**Step 1:** Inspect the remote endpoint and capture full JSON metadata including tools, resources, prompts, and estimated token size.

```powershell
fieldkit mcp-remote inspect https://example.org/mcp --all --json
```
  - Expected: Exit code 0 with JSON containing `ok: true`, `serverInfo`, `protocol`, `tools`, and `tool_list_tokens_est`.
**Step 2:** Validate the target tool name and required arguments via `tools/list` without invoking `tools/call`.

```powershell
fieldkit mcp-remote call https://example.org/mcp unlock_application --arg unlock_code="word1 word2" --dry-run --json
```
  - Expected: Exit code 0 with `ok: true`, `dry_run: true`, and `matched_tool` summary.
**Step 3:** Execute the live call once dry-run validation passes, supplying any required token via `--bearer-env`.

```powershell
fieldkit mcp-remote call https://example.org/mcp unlock_application --arg unlock_code="word1 word2" --json
```
  - Expected: Exit code 0 with `ok: true`, `isError: false`, and server reply in `text` / `result`.

**After this task:** Server capabilities and tool execution are verified with zero persistent configuration added to any IDE or agent.

### Verify card, command tree, integration surfaces, and bytecode after modifying mcp_remote.py

Run after modifying CLI flags, subcommands, docstrings, or behaviour in `fieldkit/method/mcp_remote.py`.

**Prerequisites:**
- Working directory is the Fieldkit repository root.
- Changes are staged or present on a feature branch.

**Step 1:** Regenerate `cmdtree.json` and check that the live parser matches the committed command tree and tool card.

```powershell
fieldkit cmd write
fieldkit cmd stale
fieldkit cards check mcp-remote
```
  - Expected: `cmdtree.json` reports FRESH and `cards check mcp-remote` reports `1 card(s) checked, 0 failing`.
**Step 2:** Run the privacy scan and ahead-of-time bytecode build and check to confirm no personal data leaks and all `.pyc` files are current.

```powershell
fieldkit privacy scan . --git
fieldkit compileonce build
fieldkit compileonce check
```
  - Expected: Privacy scan reports 0 findings, and `compileonce check` reports all `.pyc` files fresh with 0 errors.

**After this task:** All integration surfaces, command tree, card contract, privacy gate, and AOT bytecode are synchronized and ready for CI.

### Test SSE and bearer-token handling locally against a loopback server

Use when verifying changes to `parse_http_payload`, `_pick_rpc_message`, `Mcp-Session-Id` propagation, or `--bearer-env` redaction without touching external networks.

**Prerequisites:**
- Local HTTP MCP mock server listening on `127.0.0.1` (for example, `.github/e2e/mcp_remote.py` or `tests/test_mcp_remote.py`).
- Environment variable set in the test shell when checking `--bearer-env`.

**Step 1:** Verify that `fieldkit mcp-remote` rejects plain `http://` for non-local hosts before any socket is opened.

```powershell
fieldkit mcp-remote inspect not-a-url
```
  - Expected: Exits with code 2 and prints the validation error to stderr.
**Step 2:** Verify the registered card metadata and offline manual pages for both short aliases.

```powershell
fieldkit cards show mcp-remote
```
  - Expected: Outputs the JSON card showing `effects: [network]`, `safety: read-write`, `platforms: [windows, linux]`, and the `tests/test_mcp_remote.py` test command.

**After this task:** Local validation, card registration, and protocol handlers are verified prior to pushing to GitHub CI.

## Troubleshooting

**Symptom:** `TypeError: main() got an unexpected keyword argument 'prog'` when invoked through `fieldkit mcp-remote`
**Cause:** `fieldkit/cli.py` dispatches `METHODS` modules with `mod.main(args[1:], prog=f'fieldkit {args[0]}')`.
**Remedy:** Keep `prog: str = 'fieldkit mcp-remote'` in `main()` and forward it into `_build_parser(prog=prog)`.
**Verify:** Run `fieldkit mcp-remote --help` and confirm exit code 0 with usage starting `usage: fieldkit mcp-remote`.

**Symptom:** `main()` returns `None` instead of integer exit code `0` or `3`
**Cause:** `fieldkit.method.emit()` writes formatted output and returns `None` instead of an exit code.
**Remedy:** Call `emit(...)` as a statement, then explicitly `return 0 if rep['ok'] else 3`.
**Verify:** Confirm unit tests in `tests/test_mcp_remote.py` assert integer `0` and `3` return codes.

**Symptom:** `fieldkit cards check mcp-remote` reports a flag missing from command help
**Cause:** Options placed only on subparsers (`inspect` / `call`) do not appear in top-level `fieldkit mcp-remote --help`.
**Remedy:** List shared and subcommand flags in the top-level parser `epilog` in `_build_parser()`.
**Verify:** Run `fieldkit cards check mcp-remote` and confirm `0 failing`.

**Symptom:** `test_the_committed_tree_is_the_live_one` fails in CI after adding or changing flags
**Cause:** `fieldkit/core/cmdtree.json` was not regenerated after editing `_build_parser()`.
**Remedy:** Run `fieldkit cmd write` and commit the updated `fieldkit/core/cmdtree.json`.
**Verify:** Run `fieldkit cmd stale` and confirm `FRESH: cmdtree.json matches the live parsers`.

**Symptom:** Server returns `text/event-stream` with multiple SSE events and `rpc()` fails to match the response
**Cause:** The remote server emitted notification frames ahead of the JSON-RPC result or omitted `id` on an event.
**Remedy:** Inspect `parse_http_payload` and `_pick_rpc_message`: `parse_http_payload` ignores empty `data:` lines and `[DONE]`, and `_pick_rpc_message` matches `item.get('id') == req_id` before falling back to the first dict with `result` or `error`.
**Verify:** Run `tests/test_mcp_remote.py` parametrized with `sse=True` in CI.

**Symptom:** Stateful remote MCP server rejects `tools/list` or `tools/call` after `initialize` succeeds
**Cause:** The server requires the `Mcp-Session-Id` header issued during `initialize` to be echoed back on subsequent POST requests.
**Remedy:** Confirm `RemoteMCPSession.rpc()` captures both `Mcp-Session-Id` and lowercase `mcp-session-id` from `resp.headers` and attaches `Mcp-Session-Id` on all follow-up requests.
**Verify:** Check `has_session_id: true` in `fieldkit mcp-remote inspect URL --json` output.

## Technical debt

🟡 **LOW** — Unbounded `resp.read()` on HTTP responses → Add a configurable maximum response byte limit before decoding JSON or SSE payloads from untrusted endpoints.
🟡 **LOW** — No explicit HTTP DELETE session teardown for `Mcp-Session-Id` → Optionally send an HTTP DELETE carrying `Mcp-Session-Id` when closing stateful sessions.

## Impact if removed

Removing `fieldkit/method/mcp_remote.py` breaks the `fieldkit mcp-remote` CLI verb registered in `fieldkit/cli.py`, breaks the public `fk mcp-inspect` and `fk mcp-call` aliases and manual pages in `fieldkit/desk/`, fails the `mcp-remote` card check in `fieldkit/desk/tools.yaml`, breaks `tests/test_mcp_remote.py`, and fails the `e2e-mcp-remote-linux` and `e2e-mcp-remote-windows` CI jobs.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Module uses only Python standard library modules plus `fieldkit.method.emit`. | 📄 stated in input | from . import emit |
| `_validate_url` blocks plain `http://` for hosts outside `LOCAL_HOSTS` unless `allow_http` is True. | 📄 stated in input | LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"}) |
| `RemoteMCPSession` captures `Mcp-Session-Id` from response headers and attaches it to follow-up requests. | 📄 stated in input | headers["Mcp-Session-Id"] = self.session_id |
| Adding a byte cap on `resp.read()` would bound memory usage against hostile remote servers. | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured developer documentation.*