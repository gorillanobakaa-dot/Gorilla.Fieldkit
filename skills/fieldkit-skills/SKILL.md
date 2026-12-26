---
name: fieldkit-skills
description: "Check, install and package Agent Skills (SKILL.md), plus webtest, prefix-diff and mcp-eval. Use when writing, reviewing, installing or committing a skill, a skill does not show up, testing a local web app, or prompt caching misses."
license: AGPL-3.0-or-later
compatibility: "Needs the fieldkit command (Gorilla Fieldkit, github.com/gorillanobakaa-dot/Gorilla.Fieldkit; Python 3.11+ with PyYAML) on Windows, Linux, macOS. Works offline; no network access unless a step says so."
---

# Agent Skills in Fieldkit (fieldkit skills)

Every Fieldkit skill is an Agent Skills folder: `SKILL.md` with YAML frontmatter (`name` = folder name, lowercase
letters, digits and single hyphens, at most 64; `description` at most 1024; optional `license`, `compatibility` at most
500, `metadata` string to string, `allowed-tools`; nothing else), body under 500 lines, detail in `references/`,
`scripts/`, `assets/`. Over 70 agent platforms read this format, so one folder serves them all.

## Check an agent's config files (fieldkit antigravity)

```
fieldkit antigravity check hooks|mcp|plugin|json-config PATH   # one hooks.json, mcp_config.json, plugin folder, skills.json
fieldkit antigravity doors [FILE...] [--check-bins]            # every MCP server the Claude, Codex, Gemini, Antigravity configs reach
fieldkit antigravity migrate-workflows [ROOT] [--apply|--verify|--undo]   # .agent/workflows -> .agents/skills, undo keeps files
```

Run by the Rust `agy-tools` binary, built from source: `fieldkit emerge run agy-tools`. Not built: one NEXT line,
no slow fallback. `doors` lists remote URLs (each is a door) and fails on a legacy `/sse` endpoint, plain http or a
missing binary.

## Skills on demand

Agents do not list full descriptions at startup (`fieldkit/skills/skillsets.yaml`).

```
fieldkit skills find WORDS        one line per matching skill
fieldkit skills load NAME         the full SKILL.md
fieldkit skills sets [--apply]    Claude Code: names only, except skills used in the window
fieldkit skills check             has a startup list grown back? exit 3
python install_skills.py          other agents: the one stub skill; older full copies go to the recycle bin
```

## Check a skill (do this before every commit that touches one)

```
fieldkit skills validate                      # skills/, local/skills/ (strict), third_party/anthropic-skills/ + doors
fieldkit skills validate path/to/my-skill --strict
fieldkit skills validate --installed          # also: are the installed copies current on this machine?
```

The pre-commit hook runs it by itself, but only when the commit changes a skill, the adopted tree, `install_skills.py`
or `fieldkit/skills/`. Typical errors and their fix:

- `[yaml] ... mapping values are not allowed here`: the description holds `: `. Write it as a folded block:
  `description: >-` and the text indented on the next lines.
- `[description] ... (max 1024)`: cut words; move detail into the body.
- `[name-folder]`: the folder and `name` must be the same string.
- `[description-brackets]`: no `<` or `>` in a description (Anthropic's own validator refuses them).

New Fieldkit skill: write `name` and `description`, then `fieldkit skills align --apply` adds `license` and
`compatibility` (the platforms come from the tool cards whose `skill:` points at it).

## Install on this machine and the others

```
python install_skills.py            # ~/.claude/skills, and ~/.agents/skills, ~/.gemini/skills where they exist
fieldkit skills installed           # missing, outdated, foreign (a name taken by someone else's folder), orphan
fieldkit sync --apply               # on the Linux VAIO / the Air: take verified commits, then install the skills
```

`fieldkit sync` shows an `agent skills` row; `STALE` means run it with `--apply`. Only `fieldkit-*`/`gorilla-*`
folders and third-party names listed in the target's `.fieldkit-skills.json` receipt are ever written or removed.

## Adopted Anthropic skills (third_party/anthropic-skills/)

Pinned to one upstream commit in `ADOPTION.yaml`, with the owner's approval verbatim, the reason for each skill, what
was stripped (Google Fonts, CDN scripts, a script that called api.anthropic.com) and every door left with its reason.
Only skills with real scripts were adopted, each with a command:

| Skill | Command | What it does |
|---|---|---|
| webapp-testing | `fieldkit webtest --server "npm run dev" --port 5173 -- python test.py` | servers up, test, servers' whole process trees down; logs in server-N.log |
| claude-api | `fieldkit prefix-diff reqA.json reqB.json` or `--scan REPO` | offline: what changed in system/tools/messages between two requests |
| mcp-builder | `fieldkit mcp-eval eval.xml --api-base URL -t stdio -c python -a server.py` | a model answers questions through the server; refused without `--api-base` and `ANTHROPIC_API_KEY` |
| skill-creator | `fieldkit skills package DIR [OUT]` | validated, byte-identical `NAME.skill` zip |
| skill-creator | `fieldkit skills benchmark DIR` | benchmark.json + .md from eval runs, offline |
| skill-creator | `fieldkit skills eval --eval-set F --skill-path P --yes` | trigger rate of a description via `claude -p` (costs tokens) |

Not vendored: docx, pdf, pptx, xlsx (all rights reserved; `fieldkit office` does that work offline), doc-coauthoring
(no license). Dropped by the owner: the design, art, brand and communications skills.

## New upstream commit

```
fieldkit skills doors                        # today's tree: 0 unaccepted doors
# extract the new tarball into an empty folder, set `commit:` in ADOPTION.yaml, then:
fieldkit skills vendor <extracted>/anthropics-skills-<sha> --apply
```

A strip that no longer matches stops the rebuild (fail closed); a new door fails `fieldkit skills doors` until it is
stripped or accepted with a reason. Run `fieldkit telemetry scan third_party/anthropic-skills` as well.

## The plugins and skills themselves: `fk psua`

List first, back up, pause before remove, undo: `fieldkit psua list plugins --json` (read-only), `psua backup NAME`, `psua disable NAME`, `psua undo`; `psua remove NAME --yes` only for what is backed up. Try changes on a practice folder with `--sandbox`. Cookbook: `plugins-and-skills`.
