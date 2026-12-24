# Fieldkit capabilities added since v0.6.0

This page lists, release by release, what Fieldkit gained after the front page was last rewritten (v0.6.0, October 2026).
It has two parts: a plain-language part, then a developer part.
The front page, [README.md](../README.md), explains the main areas in depth.

## Part 1: in plain words

Each line is one thing you can now do. Technical words are translated in brackets.

### Finding your way

- Type `fk` to see every short command, what it does, and the full command it stands for.
- Type `fk what` and describe your goal in plain words to find the right tool.
- Type `fk man NAME` to read a manual page, offline.
- Press Tab in PowerShell for a menu of commands with a short explanation each.
- Long answers open in a pager (a viewer that shows one screen at a time).
- Long command output is shortened on screen, and the full text is saved (`fieldkit trim`).

### Your decisions as the owner

- `fk inbox`: only what you alone can do.
- `fk review`: one full-screen list of everything waiting, one item at a time, in plain words.
- `fk review 679`: only that request, one answer, then it closes. Press `A` once or twice, it is the same one yes. On the main list `A A` approves all that is new.
- `fieldkit ideas add`: keep an idea for later, without stopping the current job.

### Safety

- Refusals give one line and the exact command to use instead.
- Hard lines explain their reason.
- Long builds stop if the processor gets too hot, and when the fan-control program reports a fault.
- Before an install or update touches anything, a read-only check runs first.
- Downloads of helper programs are refused unless their fingerprint (a unique checksum) is on record.
- One audit command checks requests, test results, claims, and git; another checks all your computers at once.

### Publishing

- One command sends your work, opens the pull request (proposed change), and merges it once all tests pass.
- After two failed test runs of your own, the branch is set aside, and work continues elsewhere.
- Many waiting changes can be tested and merged together.
- Tests run on 40 machines at once, and only the ones your change affects.

### AI sessions as a team

- One session (Zero) coordinates the rest, and another takes over if it stops.
- Sessions hear each other's messages while they work.
- A side job that stalls or dies is flagged.
- A session that fills its memory hands over to a fresh one, across three AI programs.
- A failed job is retried at a stronger setting.
- Expensive models do not start without approval; work pauses when the account's allowance runs low.
- Status reports are short and easy to scan.

### Two computers

- Signed, numbered notes travel between the Windows and Linux laptops over a cable.
- Heavy jobs go to whichever computer is free.
- A health probe checks that the AI helper on the other computer really works.

### Builds

- 26 build recipes, each a list of checked stages.
- A stage that already ran is not repeated; a stage can run on the other computer.
- A small fix can be made in one checked step.
- Python code is compiled once ahead of time, so tools start faster.

### Everyday tools

- Convert any document or picture into plain text, offline, with text recognition for images.
- Learn what kind of local AI model file you have, and its speed, before loading it.
- Run 13 everyday jobs as a test and keep the result.
- Find the likely cause of an unexplained shutdown.
- Ask which internet connections a program makes.
- Drive a web browser with nothing extra installed.
- Set up GitHub with every step checked.
- Install Gorilla Size and Gorilla Trash for your account on Windows and Linux.
- Take ownership of a file or folder from the Windows right-click menu.
- Talk once to any remote HTTP or SSE MCP server (`fk mcp-inspect`, `fk mcp-call`) to inspect its tools, preview a call with `--dry-run`, or run one tool without installing the server permanently.

## Part 2: for developers

Grouped by release. PR numbers refer to this repository.

| Release | Added or changed |
|---|---|
| v0.7.1 | Roles (`roles.yaml`, `lifecycle/roles.py`), `task start --model/--accept`, reviewer verdicts; zero-test selection for code-free diffs; TWO STRIKES rule; windowless hooks; recipes for 23 projects; household offload. |
| v0.7.2 | `fieldkit task watch` (UNHANDLED, STALLED, DIED); model spend guard (`models.yaml`); `fieldkit ideas add\|list\|brief\|review`; main-checkout guard (#222), tag guard and `ship release-ready` (#219). |
| v0.7.3 | `fieldkit strikes list\|park\|unpark\|check`; `ship ci-wait` parks on the 2nd red; `task start` refuses a brief with no plan id; `docs/WHERE-THINGS-LIVE.md`. |
| v0.8.0 | Rules as data (`rules/rules.yaml` -> `CORE.md`, `fieldkit rules lint`, #264); rules installed on every agent (#267); archive guard (#265); `fieldkit review` (#244, #253); `ship push --auto` (#242, #251); `fieldkit web` (#245-#247); Zero takeover (#239, #240). |
| v0.8.1 | Hard-line refusals print the mandate's reason (#273); per-repository CI OS jobs (#274); `emerge gorilla-opencode` refuses a CRLF tree (#275). |
| v0.9.1 | `fieldkit models gguf`; `fieldkit accept` (13 jobs); `fieldkit power investigate`; `fieldkit github`; `fieldkit pins`; `fieldkit observe`; `fieldkit repair` (11 actions); `review --inbox`; capture and distillation (P18). |
| v0.9.2 | Refusal ledger shared over the cable (#412); permanent Zero (#413); SITREP4 check-ins (#415). |
| v0.9.3 | Owner-only inbox kinds; plain "what / if you approve / if you leave" words; plan rows matched by idea id and date. |
| v0.9.4 | Per-session ear (`peers link relay listen`); deaf stations reported by the comms check. |
| v0.10.0 | `fieldkit emerge` content-addressed stages, offload, fix judge; `fieldkit firefox` procedure; one release per OS per window; `choice.yaml` and quota guard; `core/childrun` and `contain`; `fieldkit parity os`; `ship batch`; CI sharded per OS. |
| v0.10.2 | Clean lesson workspace; messages while you work; platform-record gate; capture retention; Zero native inbox hooks; OS parity release gate. |
| v0.10.4 | Fewer repeated checks; progress recovery after interruption; handing a job to another session; publishing with the existing signed approval; build and leak-gate restart. |
| v0.10.6 | `fieldkit install preflight` (P47); Gorilla Size and Gorilla Trash setup; clean-slate audit; Take Ownership; search helper prepared at setup; Linux listener path fix. |
| v0.10.8, v0.10.9 | CI at 20 shards per OS, release workflow sharded to match; pre-commit check for PowerShell, workflows and new tools; Windows installer fix. |
| v0.10.13 | `fieldkit escalate` (low, high, xhigh rungs), `escalate cache`, `integration cache` (#689). |
| v0.10.14 | Linux parity in leakgate, buildh and thermal (#690); budget pause not a quota error (#693); cable return notes carry exit code and log tail (#694); `claude-health` and `claude-settings` probes (#695). |
| v0.10.15 | `fieldkit pycache` (#496); UTF-8 subprocess text (#703); account-wide quota guard (#705); ship ref classifier and report-only prune (#706); sitrep archive gate (#707); compacted portable core rules (#710, #711). |
| v0.10.16 | Session-mode enforcement for Antigravity spawn tools (#713); portable Antigravity hooks and context gate (#714). |
| v0.10.17 | `fieldkit network` unified CLI (#716); cross-provider session discovery and guarded `fieldkit handoff` (#717). |
| v0.10.18 | Antigravity rotation thresholds; `fieldkit antigravity start-session`; Antigravity hooks v2.0.0; model catalog and session modes. |
| v0.10.19 | Skills on demand (#748); `fieldkit trim` and the output hook (#730, #736); `ship push --auto --job/--hold` (#724-#747); TPFanControl fault guard (#746); `session-review`, `handoff --list/--dry-run`; `gorilla-audit` (Rust); `office convert`; model tuning; CI fallback split. |
| after v0.10.19 | `fk` menu fits 80 columns; `fk man`, `fk help`; PowerShell Tab menu with tooltips; `doctor` repairs a stale `fk`; `fk audit` (I-43); tool router one-line refusals and bounded reads (I-41); `size find --head/--tail/--lines`; `fk review` full-screen index, approve-all confirmation, redraw on resize (#785-#788). |
| next release | `fieldkit mcp-remote inspect\|call` (`fk mcp-inspect`, `fk mcp-call`) one-shot Streamable HTTP / SSE MCP client with `--dry-run`, `--arg k=v`, `--bearer-env`, plain `http://` guard, and AOT bytecode (#838); dual-track release docs pre-rendered in `docs/dual-track/mcp-remote/`. |
