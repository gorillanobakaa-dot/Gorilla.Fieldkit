# What "built in" means

## In plain words

When we say a feature is **built in**, we mean it is really part of the product, not something that happens to sit
next to it. A feature can be written, work on one computer, and still be unusable by everyone else because nobody
told the AI about it, nobody can find it, or it was never tried on the other computers. Built in rules that out.

A feature is **built in** only when all eight of these are true:

1. **Carried.** It ships with the product. It is pinned to an exact version and checksum (sha256), and it is never
   downloaded while you are using it.
2. **Known to the AI.** The AI is told that it exists, where it lives and how to call it. An AI that does not know a
   tool exists will never use it.
3. **Visible to you.** You can see it. In Gorilla OpenCode it shows up in `/arsenal`, `/help`, `/context` and
   `/settings`. In Fieldkit it shows up in `fieldkit tools list`, `fieldkit cards show`, the skills and `--help`.
4. **On the release page.** The release page has a table called "What is built in". A program writes that table; a
   person never types it, so it cannot go out of date.
5. **On every system.** It works on Windows, Linux and macOS, or the closest equivalent is named. If one system
   cannot have it, `/arsenal` says so on that system instead of hiding it.
6. **Tested.** There is a test, and the test fails if any of 1 to 5 is missing.

7. **Two doors, every agent.** A person alone, offline, with no AI, can reach it by a plain command (door one) and
   by a text screen (door two; a tool with no screen says in plain words why). Every AI agent (Claude Code,
   Antigravity, Codex, Kiro, OpenCode, a small local model) reaches it by the same command. It is never locked to one
   vendor's hook, settings file or tool name. A graphical window is the far goal, not now.
8. **Made for a person.** People in general hold about four things in mind at once (Cowan, 2001; Miller, 1956, had said
   about seven), and they press a key twice to be done with it. Every new tool says what a person must keep in mind to
   use it, four things at most, and what a second press does.

If even one is missing, the feature is not built in, and the job is not done.

One program checks this the same way every time, so nobody has to remember the list:
`fieldkit integration check`.

## For developers

### The rule

A capability (a helper program, a tool, a command, a feature) counts as built in only when all eight hold. The
definition is written here once; `AGENTS.md`, `rules/CORE.md` and the Gorilla.Opencode `AGENTS.md` point to it.

| # | Condition | Evidence the checker reads |
|---|-----------|----------------------------|
| 1 | Carried | An entry pinned by version and sha256 in the repo's carried-tools registry. No run-time fetch of an unpinned file. |
| 2 | Known to the AI | A line in the AI-facing registry/prompt of the repo: name, where, how to call. |
| 3 | Visible | Gorilla OpenCode: listed by `/arsenal`, `/help`, `/context`, `/settings`. Fieldkit: a card in `fieldkit tools list` / `cards show`, a skill, a `--help` entry. |
| 4 | On the release page | The generated "What is built in" table (never hand-typed) lists it. |
| 5 | On every system | Per-system status for Windows, Linux and macOS: supported, or an equivalent named, or an explicit "not on this system" that `/arsenal` prints. |
| 6 | Tested | A test that fails when any of 1 to 5 is removed for this capability. |
| 7 | Two doors, every agent | Fieldkit card (`fieldkit/desk/tools.yaml`): `doors: {cli: COMMAND, tui: COMMAND \| null, tui_why: TEXT}` and `agents: all \| [list]` with `agents_why`. Rules 7-cli (a plain command, not `.claude/`, `CLAUDE_CODE_*`, `mcp__*`), 7-tui (a screen or a reason), 7-agents (all, or a reason). Old cards without a screen sit in `fieldkit/desk/doors_baseline.txt`, a list that only shrinks. `fk doors` lists them. |
| 8 | Made for a person | Fieldkit card: `person: {holds: [1 to 4 lines], twice: TEXT}`. Rule 8-person. Cards from before 2026-12-24 sit in `fieldkit/desk/person_baseline.txt`, a list that only shrinks. |

### Before the code: the person

`fk integrate new` refuses a new command whose template does not answer two questions: what must a person hold in mind
to use it (at most four things: Cowan, 2001; Miller, 1956, had said about seven), and what does a second press or a
second run do. The answers stay on the tool card (`person:`).

### The enforcing command

```
fieldkit integration check --repo PATH [--changed BASE]
fieldkit integration self-test --kind opencode|fieldkit
```

- `check` reads the registries of the repo at `PATH` (one per surface, below) and exits 0 when every capability
  satisfies all eight, 3 when it finds a gap (each gap names the capability and the missing condition), 1 on error.
- `--changed BASE` limits the check to capabilities added or touched since git ref `BASE`, so a pull request only
  pays for its own change (TESTS ONCE).
- `self-test` seeds one omission per condition into a fixture of the given kind and exits 0 only when `check`
  caught every one. A checker that cannot fail proves nothing.

### The registries each surface reads

Each repo keeps the data (YAML or Go tables); the checker compares them against each other and against the
capability list.

| Surface | Fieldkit | Gorilla OpenCode |
|---------|----------|------------------|
| 1 Carried | `tools.yaml`, recipe pins | carried-tools table (version + sha256) in the build/package scripts |
| 2 Known to the AI | skills (`fieldkit-*`), `AGENTS.md`, `rules/` | the system prompt's tool list |
| 3 Visible | `tools list`, `cards show`, skills, `--help` | `/arsenal`, `/help`, `/context`, `/settings` |
| 4 Release page | `fieldkit release-page compose` table | generated "What is built in" table |
| 5 Every system | `platform_index.json`, card `platforms` / `platforms_why` | per-OS availability, shown in `/arsenal` |
| 6 Tested | `tests/` covering the card or command | Go tests of the table and the commands |

### Adding a capability

1. Add it to every registry above in the same change.
2. Run `fieldkit integration check --repo . --changed origin/main`.
3. Commit only when it exits 0. A model with little reasoning needs nothing else: the command lists what is
   missing.

A new Fieldkit command: run `fk integrate new --template > new.yaml`, fill the fields (command, title, module, test,
effects, undo, cost, plain sentences, rationale), then `fk integrate new new.yaml`. One filled template writes the
tool card, the rationale, the undo mark, the cost class, the find sentences, the skill line, the help entry, the
optional CI signature and the generated command tree and short names. A missing field is refused with one plain line
and nothing is written. The check (`2-rationale`, `3-undo`) then holds every card to the same pieces.

Never weaken the checker to get a pass. If it is wrong on a real tree, prove that and change the data.

### Where the check runs, and the review checklist

The same command stops an unintegrated change at every step, so a reviewer never has to find it by eye:

| Step | What runs | On a gap |
|------|-----------|----------|
| `git commit` | `hooks/pre-commit` (Fieldkit), `.githooks/pre-commit` (OpenCode): `integration check --repo . --changed HEAD` | commit refused |
| branch push (`fieldkit ship` push) | `integration check` on what the branch changed since `origin/main` | exit 3, nothing pushed |
| `fieldkit release-page compose` | `integration check` on what changed since the last tag (`--since REF`) | exit 3, no page written |
| pull request CI | `integration check --repo . --changed origin/BASE` (OpenCode installs Fieldkit pinned by commit) | red check |

Review checklist (a reviewer ticks these by reading the output, not the diff):

- [ ] CI shows `integration check` green on the pull request, with `--changed` the PR base.
- [ ] A new tool, package, command or helper appears in all seven surfaces above, not only in code.
- [ ] No rule in `surfaces.yaml` or `mutations.yaml` was loosened in this change; a loosened rule needs a proof on a real tree.

### Scale (owner: "design for extreme scale")

A hook, scanner or gate that runs on every turn or every file is built for a run of months and a very large tree. It
carries a scaling-curve test: `fieldkit.core.scalecurve.assert_scales(fn, make, sizes)` times it at three input sizes
and fails when the time grows faster than n log n (a loop inside a loop over the input). Examples:
`tests/test_scale_curve.py`. A scanner that cannot be tested this way (it is bound by a network or a disk) names why
in its card.
