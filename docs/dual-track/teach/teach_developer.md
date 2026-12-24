# fieldkit.teach: a teaching log extracted from a coding-agent session transcript (calls, render, write)

> Generated 2026-10-14 | Source: `teach`

---

## Purpose

The `teach` command of the session program (rust/gorilla-audit/src/handoff_w5.rs) reads one coding-agent session transcript (a JSON-lines file under the agent's sessions folder) and writes one markdown log of every Bash or PowerShell tool call in order, with the matched tool result and its is_error flag. fieldkit/teach/__init__.py only asks that program and passes its answer on; until 2026-12-24 a second reader in Python lived there. Trust level: reads one user-owned file, writes one file the caller names. The one program it starts is the session program. It is a formatter over a record the session cannot edit; the record is the authority. The module exists for one reason the maintainer stated on 2026-10-14: a job a model does once on a machine (today: checking an old working folder against the latest published patch set, command by command) should leave a complete operational record from which the harness can later be given a pipeline stage, a signature or a card. The transcript is that record already; this module only reshapes it. It deliberately keeps the two things a reader of such a record needs most and a model's own report tends to blur: the exact command text, including multi-line here-documents, and whether the result block carried is_error. Everything else about the session (its reasoning, its claims of success, its file edits through other tools) is out of scope by default and can be widened with --tools. The log is written once, is plain markdown, and can be checked against the transcript line by line, which is the property that makes it usable as evidence instead of as a story.

## Known Alternatives Considered

Rejected: a live wrapper that appends each command as it runs (~/.agents/teach.sh, which still exists for logs that must live in a project folder as they happen), because the transcript on disk already "holds every tool call and every result in order". Rejected: the session's narration, because the log "says what was run, not why; the session's own words are left out on purpose". Rejected on 2026-12-24: a second reader in Python beside the one in the session program, because "each repair had to be made twice".

## Architecture

- **Pattern:** Two thin functions, write() and propose(), build the arguments, run the session program with `--format json` and return its first line as a dict. When the program refuses, they return its own words as {ok: false, why}. The program reads the transcript in one pass: a line that is not JSON is skipped, because a live session can leave a partial last line; each tool call of a kept tool becomes a record, and the result with the same tool_use_id gives it its text and its error flag. The old Python answers are kept in tests/fixtures/handoff_w5/teach_golden.json, and tests/test_session_parity_w5.py compares the program with them.
- **Trust boundary:** The transcript is trusted as the record of what ran; its text is copied verbatim into the log. The log is NOT trusted as safe to publish: it carries whatever the commands printed. The caller's --out path is written without confirmation; an existing file is overwritten.
- **Attack surface:** One file path read as text (lines that are not JSON are skipped); one output path written. A hostile transcript can only make a large or odd log. Nothing is executed; here-document bodies are copied as text inside a fenced block.
- **Dependencies:** `json`, `fieldkit.proc`, `fieldkit.desk.audit` (finds the session program)

## Flags & Configuration

| Name | Type | Default | Effect | Notes |
|------|------|---------|--------|-------|
| `session` | `string` | `newest` | a session id prefix, a .jsonl path, or newest (most recently modified transcript) | resolved by the session program; a miss is REFUSED, exit 3 |
| `--out` | `string` | `none (required)` | the markdown file written | overwritten if it exists |
| `--since` | `string` | `empty` | tool calls whose transcript timestamp sorts before this ISO string are dropped | plain string comparison against the transcript's own timestamp format |
| `--tools` | `string` | `Bash,PowerShell` | tool names kept | comma-separated; other tool calls are ignored entirely |
| `--max-chars` | `int` | `4000` | output kept per command in the log | the cut line says how many characters were left out |
| `--title` | `string` | `Teaching log` | the H1 of the log |  |
| `--json` | `bool` | `false` | the write() result as JSON | {ok, source, out, commands, failed} or {ok: false, why, out} |

## API Surface

| Symbol | Description | Side Effects |
|--------|-------------|--------------|
| `write()` | asks the program for the log of one session: {ok, source, out, commands, failed} | the program writes `out` |
| `propose()` | asks the program for drafts from one log: {ok, out, commands, failed, stages, signatures, cards} | the program writes the drafts into `out` |

## Kill Switches

### `_ask(): `if exe is None``
- **Condition:** the session program is not on this computer and cannot be fetched
- **Effect:** nothing written, exit 3, with the way to get the program
- reversible

### `no transcript or no command in the log`
- **Condition:** the program refuses
- **Effect:** nothing written, exit 3; an empty log would be a false record
- reversible

## Dead Code

- **`none found on 2026-12-24`** — the module has three functions, all reached by the CLI and the tests (risk: none)

## Performance

- **CPU:** not measured
- **MEMORY:** not measured: the whole transcript is read line by line, but all kept records stay in memory until render
- **IO:** one read of the transcript, one write of the log; not measured
- **NOTES:** no numbers in MEASUREMENTS.md for this group

## Security

- **Remote execution:** none
- **Data handling:** verbatim copy of command text and output from a private file into a file the caller names; the log inherits the transcript's sensitivity
- **Attack surface:** one input file parsed as JSON lines; one output file
- **Notes:** run `fieldkit privacy scan` on the log before it leaves the machine; the docstring and the layman track say so The one realistic misuse is publishing the log unread. The rendered page reproduces, verbatim, the output of commands such as `git remote -v`, `ls -la` in a home folder, or an environment dump, so it carries user names, folder layouts and whatever a careless command printed. The tool does not try to detect this, by design: detection belongs to the privacy scanner, which is the single gate the whole project uses before anything is pushed, and duplicating a weaker copy of it here would give a false sense of safety. The technical debt list proposes wiring the scanner in as a refusal, which would keep one implementation.

## Error Conditions

| Error | Cause | Remedy |
|-------|-------|--------|
| `REFUSED: no transcript found for '<session>' under the agent's sessions folder` | no file matches the name | use newest, a longer id prefix, or the .jsonl path |
| `a call shows (no output)` | no tool_result with that tool_use_id followed in the transcript (session ended, or the result block had no text) | read the transcript at that time; the call itself is still recorded |
| `'... more characters not shown'` | result longer than max_chars | raise --max-chars |
| `a transcript line is not JSON` | a partial last line while the session is still being written, or a corrupted record | none needed: the line is skipped and the rest of the file is read; re-run after the session ends if the tail matters |
| `the log has entries whose command box is empty` | --tools included a tool whose input has no `command` field (an editor or reader tool) | expected for non-shell tools; the description line still names what was done |

## Tasks

### Run the tests for this module

Before and after changing which blocks are kept or how results are matched.

**Prerequisites:**
- Fieldkit installed with the test extra

**Step 1:** Run:

```powershell
cd (fieldkit where)
```
  - Expected: the Fieldkit folder
**Step 2:** Run:

```powershell
python -m pytest -q tests/test_teach.py
```
  - Expected: every test passes

**After this task:** The arguments, the answer and the refusal are covered here; the log's content is covered by tests/test_session_parity_w5.py.

### Make a teaching log of one job inside a long session

A session that ran all day holds several jobs; the log should cover one.

**Prerequisites:**
- the time the job started, in the transcript's own format (ISO, UTC)

**Step 1:** Run:

```powershell
fieldkit teach newest --out LOG.md --since 2026-10-14T14:40
```
  - Expected: wrote LOG.md: N command(s), M failed, from <transcript>
**Step 2:** Run:

```powershell
fieldkit privacy scan LOG.md
```
  - Expected: 0 finding(s), or the lines to reword before the log is shared

**After this task:** LOG.md holds the job's commands in order; the transcript is unchanged.

### Keep other tools in the log

A job done mostly through file edits leaves a short Bash-only log.

**Step 1:** Run:

```powershell
fieldkit teach newest --out LOG.md --tools Bash,PowerShell,Edit,Write
```
  - Expected: entries for those tools too; for non-shell tools the command field is empty and the description carries the detail

**After this task:** The rendered command box is empty for tools without a command input; this is a known limit (see technical debt).

### Turn one job's log into drafts

`propose` writes draft stages, failure stubs and cards from a log. A person edits them before anything is used.

**Prerequisites:**
- a log written for one job (see the --since task)

**Step 1:** Run:

```powershell
fieldkit teach propose LOG.md --out drafts
```
  - Expected: the number of stages, failure stubs and cards written
**Step 2:** Edit each draft. It never guesses a cause, never invents a fix and never marks a stage verified.
  - Expected: no draft text left in a file you keep

**After this task:** The drafts folder holds the material; the log stays as the record it came from.

### Change what the log holds

The log is made in one place, the session program, so a change is made once and reaches every system with the next release.

**Prerequisites:**
- the harness checkout, with the Rust tools for a build on this computer

**Step 1:** Change `teach_log` (the log) or `teach` (the drafts) in `rust/gorilla-audit/src/handoff_w5.rs`.
  - Expected: no change in `fieldkit/teach/__init__.py`, unless a new option must be passed on
**Step 2:** Compare the program with the kept answers. A difference you did not intend is a defect. For an intended one, change the kept answer in the same commit and say why:

```powershell
python -m pytest -q tests/test_session_parity_w5.py
```
  - Expected: every test passes

**After this task:** the program and tests/fixtures/handoff_w5/teach_golden.json agree.

## Troubleshooting

**Symptom:** the command says that the session program is not on this computer
**Cause:** no program was built here, none came with this copy of Fieldkit, and the one from the newest release could not be fetched (no network, or no ready program for this kind of computer)
**Remedy:** connect and run the command again. After a failed try it waits an hour before the next one, so that a computer with no network is not kept waiting at each command. A program built on this computer from `rust/gorilla-audit` is used as well
**Verify:** `fieldkit teach newest --out LOG.md` prints the number of commands

**Symptom:** REFUSED although the session exists
**Cause:** the id prefix matches no file name under the agent's sessions folder
**Remedy:** give the .jsonl path
**Verify:** the result's source field names the file

**Symptom:** --since drops everything
**Cause:** the string sorts after every transcript timestamp (wrong year or a local time written as UTC)
**Remedy:** use the transcript's own format, e.g. 2026-10-14T14:40
**Verify:** commands count rises

**Symptom:** a result is attached to the wrong command
**Cause:** cannot happen by id: results are matched by tool_use_id; if the transcript reuses ids the later result wins
**Remedy:** inspect the transcript
**Verify:** the ids in the transcript are unique

**Symptom:** the log for a job started at a known wall-clock time misses its first commands
**Cause:** transcript timestamps are UTC with a Z; a local time given to --since sorts later than the first commands
**Remedy:** subtract the local offset, or give the time an hour earlier and cut by hand
**Verify:** the first entry's time is at or before the job's start

## Technical Debt

🟡 **LOW** — non-shell tools render with an empty command box; only `input.command` is read → render file_path or a JSON summary of the input for non-shell tools
🟡 **LOW** — --since compares strings, not times → parse both to datetime when the transcript timestamp format is confirmed stable
🟠 **MEDIUM** — no privacy scan is run by the tool itself → call fieldkit.core.privacy.scan_text on the rendered log and append a REVIEW section naming the lines, or refuse to write when findings exist and --allow-private is not given

## Impact If Removed

The `fieldkit teach` command, its card and tests/test_teach.py stop working. Nothing else imports the module; the session program keeps its own `teach`. The live wrapper ~/.agents/teach.sh still works for logs written as a job runs; the transcript-based route, which misses nothing and costs nothing during the job, is gone.

## Claim Sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| The transcript already holds every tool call and result in order | 📄 stated in input | holds every tool call and every result in order |
| Narration is excluded on purpose | 📄 stated in input | the session's own words are left out on purpose |
| One reader answers, the session program | 📄 stated in input | The one reader is the session program |
| The only program started is the session program | 🤖 model inference | *(none — model judgment)* |
| An existing --out file is overwritten | 🤖 model inference | *(none — model judgment)* |
| Performance is not measured | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured developer documentation.*