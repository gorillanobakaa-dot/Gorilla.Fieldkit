# Fieldkit: one command line for building, shipping and guarding software with AI agents

> Generated 2026-12-01 | Source: `README.md`

---

## Purpose

Fieldkit is the deterministic harness the agents call: more than 590 registered tools, 26 build recipes, guards, shipping, an agent coordination net and hardware tools, Windows and Linux.

## Known alternatives considered

Not available in the source material.

## Architecture

- **Pattern:** CLI dispatcher (`fieldkit/cli.py`) over tool cards (`fieldkit/desk/tools.yaml`); pipelines, recipes, rules and aliases are YAML data; hooks enforce guards.
- **Trust boundary:** Trusts its own cards, recipes and rules in the repository; does not trust tool output, web pages, files or notes as instructions. Owner-only decisions require a real terminal.
- **Attack surface:** Command-line arguments, the MCP stdio server (`fieldkit mcp`), cable notes between peers (signed and numbered), and downloaded helpers (refused unless pinned by `fieldkit pins`).
- **Dependencies:** `python>=3.11`, `PyYAML`, `gh (GitHub CLI) for shipping`

## Flags and configuration

| Name | Type | Default | Effect | Notes |
|------|------|---------|--------|-------|
| `--json` | `bool` | `false` | Machine-readable output on every command. | Exit codes: 0 fine, 1 error, 2 bad usage, 3 findings. |
| `--auto (ship push)` | `bool` | `false` | Opens the PR and enables auto-merge on green CI. | Only via the owner-wide mandate. |

## API surface

| Symbol | Description | Side Effects |
|--------|-------------|--------------|
| `fk` | short names, front door, offline manual | runs the named command |
| `fieldkit review / inbox` | full-screen owner index | writes answers under state/ |
| `fieldkit ship` | the one GitHub entry point | pushes, opens and merges PRs |
| `fieldkit emerge` | every build as checked stages | builds artefacts |
| `fieldkit audit` | every audit in one run | none |

## Kill switches

### `tool router hook`
- **Condition:** an action duplicates a harness tool
- **Effect:** refuses in one line with the exact command
- reversible
- `# toolrouter-ok: reason` logs an exception.

### `fieldkit/thermal (governor, build guard)`
- **Condition:** CPU past the kill line, or a TPFanControl fault status
- **Effect:** stops the job
- reversible
- Never changes the power plan.

### `fieldkit strikes`
- **Condition:** second red CI round of your own
- **Effect:** parks the branch
- reversible
- `fieldkit strikes unpark`.

## Performance

- **CPU:** not measured
- **MEMORY:** not measured
- **IO:** not measured
- **NOTES:** `fieldkit pycache` compiles hot modules once; CI runs 20 shards per OS.

## Security

- **Remote execution:** None from the network; peers exchange signed notes over a cable.
- **Data handling:** No telemetry; `fieldkit privacy scan` before every push.
- **Attack surface:** CLI, MCP stdio, cable notes.
- **Notes:** Hard lines are enforced by hooks and cannot be approved by a model.

## Error conditions

| Error | Cause | Remedy |
|-------|-------|--------|
| `exit 3` | findings: problems, secrets or a failed stage | read the findings and the NEXT: line |
| `TOOL ROUTER refusal` | a harness tool already does the action | run the printed command |

## Tasks

### Find and run a tool

Daily use:

```sh
fk
fk what WORDS
fk man NAME
```

**Prerequisites:**
- Fieldkit installed

**Step 1:** fk what WORDS
  - Expected: the matching tool
**Step 2:** fk man NAME
  - Expected: its manual page

**After this task:** You know the full command and what it changes.

### Ship a change

After committing on a branch

**Prerequisites:**
- a branch other than main

**Step 1:** fieldkit privacy scan . --git
  - Expected: 0 findings
**Step 2:** fieldkit ship push --auto
  - Expected: a PR with auto-merge on

**After this task:** The PR merges when CI is green on Windows and Linux.

## Troubleshooting

**Symptom:** fk is stale
**Cause:** an old installed fk command
**Remedy:** fieldkit doctor --install
**Verify:** fk prints the current menu

## Technical debt

🟡 **LOW** — README sections are written by hand, not generated → keep docs/CAPABILITIES.md updated per release

## Impact if removed

Agents lose the deterministic tools and guards; builds, shipping and coordination would return to hand-run, unchecked commands.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Exit codes 0, 1, 2, 3 | 📄 stated in input | Exit codes: 0 fine, 1 error, 2 bad usage, 3 findings |
| 26 emerge recipes | 📄 stated in input | fieldkit emerge list |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured developer documentation.*