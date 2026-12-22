# Fieldkit - instructions for coding agents

The rules for every project are in `rules/CORE.md` (the one source; your global CLAUDE.md, GEMINI.md or
~/.codex/AGENTS.md carries a copy). This file holds only what is Fieldkit's own. Details: `docs/AGENTS-REFERENCE.md`. An agent with no
global rules file (Gorilla OpenCode) reads `rules/CORE.md` first.
Read once per session: `docs/MANIFESTO.md` (the goal, and what sabotage means here) and `PHILOSOPHY.md` (why and for whom).
Where the harness is going: `docs/VISION.md`; the work, item by item: `fk master` (the one master plan, `docs/plan/rows`;
`docs/HARNESS-PLAN.md` is its history).
Where a plan, idea, hand-over or brief goes: `docs/WHERE-THINGS-LIVE.md`.

Prefer Fieldkit commands to one-off scripts: the model chooses, Fieldkit runs it deterministically. Find one: `fk what WORDS`, `fk man NAME`.

## Commands

Commands accept `--json` and print the next step as `NEXT:`. Exit codes: 0 fine, 1 error, 2 bad usage, 3 findings
(problems, secrets or a failed stage). Find tools with `fieldkit tools find WORDS`, `fieldkit tools list`,
`fieldkit cards show NAME`, or fieldkit-* skills.

```
fieldkit emerge list|plan|run|status RECIPE      every build, compile and package (rules/CORE.md BUILDS)
fieldkit emerge repair RECIPE --files F ...       a small frontend fix in one step: no stages, checked, next patch
fieldkit testcost staged                          the tests CI runs for your change (the pre-commit hook prints them)
fieldkit mandate status --repo .                   check existing approval at the start of a job that needs to ship
fieldkit guard -- CMD ...                         every heavy command on the Windows laptop
fieldkit ship push [--tag vX] / ship gh-release   pushes and releases, through the owner-wide mandate
fieldkit inbox add TITLE WHY [COMMAND]            what only the owner may do, for the one morning review
fieldkit size find|recycle|hash ...               search, recycle (never a permanent delete), hashes
fieldkit privacy scan PATH --git                  before any commit, push or release
fieldkit integration check --repo . --changed BASE   is the new feature built in (docs/INTEGRATION.md)
fieldkit task start BRIEF.md [--on peer]          a side job, headless, here or on a linked computer
fieldkit rotate check --source AGENT --cwd . --newest    session length (Claude Code: the hook does it)
fieldkit sync [--apply]                           both machines against GitHub, at session start and end
```

Machine-specific paths live in `fieldkit.local.json` (git-ignored, never published). The owner's own tools, sources
and tests live in `local/` (git-ignored). `state/` is git-ignored: plans and reports there are not shared until the
owner says "add it to git" (a plan-row document is the exception: rules/CORE.md DONE).

## Changing Fieldkit

- Before you build or change a hook, loop, guard, check, CI step, message, rules file or a port: `fk dont` (the
  measured DON'T / DO list, `fieldkit/method/dont.yaml`). A roadblock you find becomes a row there the same day.
- "Built in" has one definition, all six conditions: `docs/INTEGRATION.md`. `fieldkit integration check` enforces it.

- Tests run in CI (rules/CORE.md TESTS ONCE). A new check needs a test that proves it can fail (`fieldkit mutate`).
- Pipelines, signatures, recipes and the registry are data (YAML). Change the data before the code.
- A tool is written for Windows and Linux; CI runs both. A card naming one system needs `platforms_why`. After
  changing a card's `platforms` or entry, run `python -m fieldkit.core.platform_gate --write`. Never hand-resolve
  `tools.yaml`, `platform_index.json` or `docs/groups.yaml`: `fieldkit merge-driver` merges them.
- Inside a tool, a reader that exists on one system checks `sys.platform` and returns nothing elsewhere.
- How work gets done, as tools: `docs/METHODS.md`. A new method is added there and becomes a tool with a test.
- The core rules: edit `rules/rules.yaml`, run `fieldkit rules build` (writes rules/CORE.md) and `fieldkit rules sync`.

## Rules this code enforces

0. The explanation is the product: a release page carries the plain-language document in full, before the developer
   one (`fieldkit release-page compose`).
1. Verify the artefact, not the exit code.
2. Stop only what you started (by PID). Clean up what your job left with `fieldkit size recycle`. Exception: the
   scratch root (`fieldkit scratch new`, `scratch clean --mine` deletes directly); nothing is executed from it.
3. Do not probe a script that runs on load: `fieldkit tools check` first.
4. Nothing personal is published: `fieldkit privacy scan REPO --git` before any commit, push or release.
5. The same failure is never diagnosed twice: when `triage` says unrecognized, add the signature.
6. Report the platform honestly: a Debian-only stage on Windows reports `not-this-platform`.

## Decisions

A model never asks a bare question: `fieldkit build-harness briefs TASK` shows each open decision as a full brief.
Show the brief as it is. Only the owner records an answer (`decide`, at a real terminal). An unproven privacy or
security claim is made true and proven, never deleted.

## Two machines and the cable

- `fieldkit sync` at session start and end; `--apply` only fast-forwards a clean tree on green CI.
- Notes between the computers: `fieldkit peers link send`. The tool numbers and signs them; `--needs-you` and
  `--done --evidence ...` set the tags. A `!! LINK CHECK` line is a fact to resolve, never noise.
- The agent net: `fieldkit zero` says who Zero is; Claude Code sessions are checked in by the hook, other agents run
  `fieldkit zero checkin --as AGENT:NAME`. Owner words "zero", "roll call", "comms check" (owner, 2026-10-31): run
  `fieldkit zero check`, then `fieldkit zero rollcall --wait 10`; "sitrep": skill fieldkit-sitrep. Details: skill fieldkit-net.
