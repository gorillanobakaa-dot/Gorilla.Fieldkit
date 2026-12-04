# Talk Once to Any Remote AI Tool Server Without Installing It — Plain Language Guide

> Generated 2026-12-04 from `mcp-remote`

---

## Should you run this?

Run it when a website, portal, or developer gives you a remote HTTP MCP URL and you want to inspect its tools or run one tool call without permanently adding that server to your editor or AI app. Do not run call without --dry-run against an unfamiliar URL, do not pass --allow-http when sending secrets or one-time codes over a public network, and do not use it if you need a long-running local stdio MCP server (use fieldkit mcp-probe for stdio servers instead).

## Worst case, honestly

The most serious plausible harm happens if you run call without --dry-run against an untrusted, mistyped, or hostile remote URL, or if you pass sensitive text in your arguments. Because the remote server controls what its own tools execute, sending a single-use unlock code or private text to the wrong website could expose that code to an attacker, consume a one-time code on the wrong account, or trigger an unwanted write action on that remote service (for example, submitting a form or changing remote account state). This tool cannot undo actions that a remote server performs on its own database, cannot verify whether a remote server keeps logs of what you sent, and does not cap the size of an oversized HTTP response body in memory. On your own computer, however, the tool writes no local files, runs no code returned by the remote server, and leaves no persistent server configured.

## What data this touches

This tool sends HTTP POST requests only to the exact URL you type on the command line. It never phones home, never sends telemetry, and never contacts any third-party service in the background. During inspect it sends the client identifier fieldkit-mcp-remote, the protocol version (2025-03-26 by default), and list requests for tools/list (plus resources/list or prompts/list only if you ask for them). During call it sends the tool name and the exact argument values you supplied via --arg or --args. If you pass --bearer-env VAR, it reads that environment variable locally and puts its value into the Authorization header without printing the token to stdout or stderr. If you pass --header, it sends those custom headers without echoing their values back. The tool does not read local documents, does not write any files to your hard drive, and does not save any configuration after it exits. What the remote server itself does with the arguments you send is outside this tool's control and depends entirely on the remote operator.

## Before you trust it

Carry out these three local checks before pointing the tool at any remote website. None of these steps sends data over the internet.

**Step 1:** Open PowerShell on Windows (press the Windows key, type PowerShell, press Enter) or a terminal on Linux, then view the built-in help text.

```powershell
fieldkit mcp-remote --help
```
  - Look for: Pass: it prints usage for inspect and call, lists every flag including --dry-run, --bearer-env, and --allow-http, and shows examples with exit code 0. Fail: an unknown-command error or a Python traceback.
**Step 2:** Confirm that the tool refuses an invalid URL format locally without opening a network connection.

```powershell
fieldkit mcp-remote inspect not-a-url
```
  - Look for: Pass: it stops immediately with 'invalid MCP server URL (expected https://...): not-a-url' on stderr and exits with code 2. Fail: it hangs waiting on the network or exits with code 0.
**Step 3:** Confirm that the tool card is registered in Fieldkit and that Python bytecode is pre-compiled and fresh.

```powershell
fieldkit cards show mcp-remote
fieldkit compileonce check
```
  - Look for: Pass: cards show prints the mcp-remote card with its inputs and exit codes, and compileonce check reports OK with fresh .pyc files. Fail: card not found or stale bytecode reported.

## The big picture

Sometimes a website, an application portal, or a teammate asks you to connect an AI program to a remote server on the internet. A common example is a web portal that gives you a one-time unlock code and asks you to send that code through its remote MCP endpoint before opening a form. Without a one-shot client, you have to open your editor or AI app settings, register that unfamiliar server, restart or reload your client, send one short message, and then remember to delete the server afterwards.

This tool removes that setup and cleanup cycle. It lets you make one short, direct call to any remote HTTP or SSE MCP server straight from your terminal. You can look at what the server claims to be, inspect every tool it exposes, check how many tokens its tool list would consume, preview your exact arguments with a dry run, invoke a single tool if you decide to proceed, and then close the connection. Nothing is installed in your editor, nothing is added to your permanent settings, and no background process keeps running once the command exits.

It runs on Windows 11 and Linux using only Python standard library modules, executes from pre-compiled bytecode so it does not recompile on every run, and refuses unencrypted plain HTTP connections to remote websites unless you pass an explicit opt-in flag.

## Key concepts

| Name | What It Means | Real-World Comparison |
|------|--------------|------------------------|
| `MCP (Model Context Protocol)` | A standard message format that lets a client ask an AI tool server what tools, resources, and prompts it offers and run one of those tools. | A standard order form at a counter: any customer who fills out the form is understood without learning a private language. |
| `Streamable HTTP and SSE` | Two ways a web server can send back an MCP reply: either all at once as one JSON object, or as labelled data lines over an event stream. | Receiving a reply as one letter in an envelope versus receiving short notes slid under the door one by one. |
| `Handshake (initialize)` | The opening exchange where your computer and the remote server introduce themselves and agree on the protocol version before any tool runs. | Calling a reception desk, saying your name, and confirming which language you will both speak before asking for help. |
| `Session ID (Mcp-Session-Id)` | A short identifier the remote server can return in its HTTP response header so your follow-up requests stay tied to the same session. | A numbered ticket you receive at a cloakroom so the clerk knows which coat belongs to you on your next visit. |
| `Dry-run (--dry-run)` | A preview check that fetches the server tool list and verifies your tool name and required arguments without calling the tool. | Checking your packed bag against an airline checklist at home before driving to the airport. |
| `Environment variable (--bearer-env)` | A named slot in your terminal memory that holds a secret token so you never type the token itself onto the command line. | Handing over a locker number on a slip of paper instead of shouting your PIN across a crowded room. |
| `Estimated tokens` | A rough size measure of the server tool list calculated by dividing the JSON byte length by 4. | Weighing a restaurant menu before deciding whether you want to carry it in your pocket all day. |

## How it works — step by step

### Step 1: Validate the URL and headers before opening the network

Before opening any network socket, the program parses the URL you typed and checks its scheme and host. It accepts https:// for any host, and it accepts plain http:// only when the host is localhost, 127.0.0.1, or ::1. If you pass plain http:// for a remote website without --allow-http, the program stops immediately with exit code 2 and sends zero bytes over the wire. It also parses every --header entry (requiring a colon between name and value) and reads the environment variable named by --bearer-env, stopping with exit code 2 if that variable is missing or empty. Like a postal clerk who refuses to accept an unsealed postcard with a password written on the back and checks the address format before taking your envelope.

### Step 2: Perform the MCP handshake (initialize)

Once validation passes, the client builds a JSON-RPC 2.0 initialize request carrying protocolVersion (2025-03-26 by default), empty capabilities, and clientInfo (fieldkit-mcp-remote version 1.0.0). It sends this request by HTTP POST with Accept set to both application/json and text/event-stream, waiting up to 20 seconds (or your --timeout value). If the server answers with a Mcp-Session-Id response header, the client stores that session identifier in memory and attaches it to every remaining request in this run. It then sends a best-effort notifications/initialized message. Like calling a reception desk, agreeing on the language, receiving a call ticket number, and confirming you are ready to proceed.

### Step 3: Decode JSON or SSE replies and inspect the server menu

When you run inspect (or its alias list), the client sends a tools/list JSON-RPC request. The response parser checks the Content-Type header: if the server replies with text/event-stream, it extracts every data: line (ignoring empty lines and [DONE]) and selects the JSON-RPC object matching the request id; otherwise it decodes the response body as JSON. The client then summarises each tool with its name, description (trimmed to 200 characters), required fields, parameter types and descriptions (trimmed to 120 characters), and total tool list size in bytes and estimated tokens (bytes divided by 4). If you pass --resources, --prompts, or --all, it also requests resources/list and prompts/list and records any error on those optional calls separately without discarding the tool list. Like reading every dish, allergen, and price on a menu before deciding whether to order.

### Step 4: Merge arguments, run dry-run checks, or execute one tool call

When you run call, the client builds the argument dictionary by first parsing --args (if provided, rejecting anything that is not a JSON object with exit code 2) and then merging each repeatable --arg key=value pair on top. Values that look like true, false, null, numbers, arrays, or JSON objects are decoded automatically; everything else stays a plain string. If --dry-run is set, the client fetches tools/list, checks that your tool name exists on the server, verifies that every required parameter is present in your arguments, prints what it would send, and exits without sending tools/call. If --dry-run is not set, it sends tools/call with the tool name and merged arguments, extracts any text blocks from the reply content (or trims non-text JSON to 400 characters), prints the answer, and exits 0 on success or 3 if the server returns an HTTP error, JSON-RPC error, or isError=true. Like placing one checked order at a counter and getting a printed receipt.

## Quirky things worth knowing

### Plain http:// to remote websites is refused on purpose

The tool refuses unencrypted http:// URLs for any host outside localhost, 127.0.0.1, and ::1. This prevents you from accidentally sending an unlock code or bearer token in plain text across the public internet. If you deliberately test a non-local plain HTTP server on a private network, you must pass --allow-http explicitly.

### Repeatable --arg key=value avoids PowerShell JSON quoting traps

Typing nested quotes for JSON inside Windows PowerShell often breaks or strips characters. Passing --arg unlock_code="word1 word2" lets you supply each parameter separately without fighting JSON escaping. If you pass both --args and --arg, values from --arg override matching keys from --args.

### Exit code 2 and exit code 3 mean different things

Exit code 2 means your local command input was rejected before any network call (invalid URL, refused plain http://, malformed JSON in --args, bad --header syntax, or an unset --bearer-env variable). Exit code 3 means the remote server or network failed (HTTP 4xx/5xx, timeout, JSON-RPC error, missing tool, missing required argument in --dry-run, or tool returning isError=true).

### Long text fields are trimmed for readability

To stop a noisy remote server from flooding your terminal, tool descriptions are capped at 200 characters, parameter descriptions at 120 characters, non-text raw results at 400 characters, and HTTP error bodies at 500 characters. Use --json when you need structured output for another program.

### The tool does not check whether the remote server is trustworthy

A successful handshake and exit code 0 only prove that the remote server speaks MCP and answered without an error flag. The tool cannot verify who owns the remote domain, cannot guarantee that the server deletes your inputs, and cannot undo remote side effects.

## What this means for you

### Battery, Processor & Memory

Not measured. The tool imports only Python standard library modules and exits as soon as the single command finishes, with no background daemon left running. One limit to note: it reads the full HTTP response body into memory with no hard byte cap.

### Speed

Not measured. Total duration depends on the remote server response time within the 20-second default per-request timeout. Startup avoids on-the-fly recompilation because Fieldkit pre-compiles Python bytecode ahead of time with fieldkit compileonce.

### Your Privacy

No telemetry, analytics, or crash reports are sent. Network requests go only to the exact URL you specify, bearer tokens are read from environment variables via --bearer-env so they stay out of shell history and output, and custom --header values are never echoed back. However, anything you put in --arg or --args is transmitted to the remote server you chose.

### Your Internet

Data usage is not measured. Each run sends between 2 and 4 small JSON-RPC HTTP POST requests (initialize, notifications/initialized, and tools/list or tools/call, plus optional resources/list and prompts/list) and downloads only the JSON or SSE responses from that one endpoint.

## The off switch

**What it is:** Two built-in stops guard you before any remote action runs: --dry-run blocks tools/call from ever being sent while still checking the server's tool list and required arguments, and the URL validator blocks plain http:// connections to any non-local host unless you explicitly pass --allow-http.

**Without it:** Without --dry-run, a typo in a tool name or a missing field would go straight to a live remote execution endpoint. Without the URL validator, typing http:// instead of https:// would transmit bearer tokens or single-use unlock codes unencrypted across the network.

**Think of it like:** A hinged safety cover over a red button paired with a mail slot that physically rejects any envelope that has not been sealed.

## Inspect a remote MCP server and run one tool

**Before you start:**
- Fieldkit installed on Windows 11 or Linux with Python 3.11 or newer.
- The https:// URL of the remote MCP server you want to inspect or call.
- Optional: if the server needs an API token, store it in an environment variable in your terminal first.

**Step 1:** Open a terminal. On Windows, press the Windows key, type PowerShell, and press Enter. On Linux, open your terminal application.

```powershell
fieldkit mcp-remote --help
```
  - You should see: The terminal opens and displays the help summary for fieldkit mcp-remote, confirming that the command is available on your PATH.
**Step 2:** Inspect the remote server first so you can see its name, protocol version, exact tool names, required arguments, and estimated token size before sending any action.

```powershell
fieldkit mcp-remote inspect https://example.org/mcp
```
  - You should see: Prints MCP remote status OK, server name, protocol version, handshake time, every tool with its required parameters, and a suggested NEXT dry-run command. Nothing on the server is modified.
**Step 3:** Preview your tool call with --dry-run to confirm that the tool exists on the server and that every required argument is present, without executing tools/call.

```powershell
fieldkit mcp-remote call https://example.org/mcp unlock_application --arg unlock_code="word1 word2" --dry-run
```
  - You should see: Prints MCP remote DRY-RUN OK and displays the exact JSON arguments that would be sent. If the tool name is wrong or a required field is missing, it stops with exit code 3 and tells you what is missing.
**Step 4:** Remove --dry-run to execute the single tool call. If the server requires a bearer token, pass --bearer-env with the name of your environment variable so the token stays out of your command history.

```powershell
fieldkit mcp-remote call https://example.org/mcp unlock_application --arg unlock_code="word1 word2"
```
  - You should see: Prints MCP remote CALL OK followed by the server's text reply and exits with code 0. The connection closes immediately and nothing remains installed.

## If something goes wrong

**refusing plain http:// to non-local host**
You passed an unencrypted http:// address for a remote website instead of https://.
What to do: Change the URL to https://. Only add --allow-http if you deliberately intend to use an unencrypted remote connection on a private network.

**tool '...' not found on server or missing required argument(s)**
Either the tool name was misspelled or a required --arg parameter was omitted.
What to do: Run fieldkit mcp-remote inspect URL first and copy the exact tool name and required parameter names shown in the output.

**environment variable '...' is not set or empty**
You passed --bearer-env VAR, but that variable has not been set in your current terminal session.
What to do: Set the environment variable in your current terminal window, then re-run the command.

**HTTP 401, HTTP 403, or network error / timeout**
The remote server rejected your request for missing credentials, the URL is unreachable, or the server took longer than the 20-second default timeout.
What to do: Double-check the URL, pass --bearer-env or --header if the server requires authentication, or increase --timeout (for example --timeout 60) if the remote endpoint is slow.

**--args must be a JSON object or invalid --arg**
The text passed to --args was not valid JSON or not a JSON object, or an --arg item did not contain an equals sign.
What to do: Pass each parameter as --arg key=value instead, or wrap a valid JSON object string in quotes for --args.

## Why a developer would do this

Permanently registering an unfamiliar remote MCP server inside your editor or AI client keeps that server attached to future sessions and adds its tool schemas to your context window on every turn. A one-shot command-line client lets you inspect the server first, validate your exact inputs in dry-run mode, send one call with credentials kept out of shell history, and leave zero configuration behind.

## Why it matters that you can read this

Whenever a website instructs you to connect an AI client to its remote MCP endpoint, you are placing trust in the client software that carries your codes, tokens, and requests. Because this client is one readable Python file built strictly on the Python standard library, you or anyone you trust can inspect every line to confirm that it contacts only the URL you type, sends no hidden fields, redacts your authentication headers from output, refuses unencrypted remote links by default, and installs nothing permanently on your machine.

## Glossary

**JSON-RPC 2.0** — A lightweight message format for calling a named method and receiving either a result or an error.

**Bearer token** — A secret text credential sent in the Authorization HTTP header to prove permission to call a server.

**Localhost** — Your own computer (localhost, 127.0.0.1, or ::1), reached locally without sending traffic across the internet.

**Bytecode (.pyc)** — Pre-compiled Python files written ahead of time so Python does not re-parse source files on every run.

**HTTPS** — Encrypted web traffic that protects your requests, codes, and tokens while they travel across the network.

**Exit code** — A number a command returns when it finishes: 0 means success, 2 means bad local input, and 3 means a server or protocol problem.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Default protocol version is 2025-03-26 and default HTTP timeout is 20 seconds. | 📄 stated in input | DEFAULT_PROTOCOL = "2025-03-26" |
| Plain http:// is refused for non-local hosts unless --allow-http is passed. | 📄 stated in input | refusing plain http:// to non-local host |
| Supports both application/json and text/event-stream (SSE) responses and propagates Mcp-Session-Id. | 📄 stated in input | Parse a Streamable HTTP MCP response (`application/json` or `text/event-stream`). |
| Dry-run validates tool existence and required arguments via tools/list without calling tools/call. | 📄 stated in input | verify tool name and required arguments via tools/list without calling tools/call |
| Bearer tokens are read from an environment variable via --bearer-env and not echoed. | 📄 stated in input | Reads bearer tokens from an environment variable (`--bearer-env VAR`) so secrets stay out of |
| One-shot CLI usage avoids leaving untrusted remote MCP servers configured in an editor or AI client. | 🤖 model inference | *(none — model judgment)* |
| Using --arg key=value reduces quoting errors compared to inline JSON in PowerShell. | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Human Track. Its Developer Track twin covers the same changes in technical detail. Neither is a simplified copy of the other — they are the same truth in two languages.*