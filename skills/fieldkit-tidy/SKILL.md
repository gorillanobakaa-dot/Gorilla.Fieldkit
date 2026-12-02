---
name: fieldkit-tidy
description: Reconcile local repositories and worktrees against GitHub and the latest published release without losing work. Use whenever asked if local is behind GitHub, what is not in the release, to clean stale branches or worktrees, or to sync a repository. Works on Windows, Linux, and macOS.
license: AGPL-3.0-or-later
compatibility: "Needs the fieldkit command (Gorilla Fieldkit, github.com/gorillanobakaa-dot/Gorilla.Fieldkit; Python 3.11+ with PyYAML) plus git and gh."
---

# Reconcile a repository (`fieldkit tidy`)

Run `fieldkit tidy run`; if it prints NEXT, run that; stop at TIDY OK.

## Commands

```
fieldkit tidy status [--repo PATH] [--all] [--quiet] [--json]
fieldkit tidy prove  [--repo PATH] [--ref vX] [--claims FILE] [--verify-features] [--json]
fieldkit tidy plan   [--repo PATH] [--all] [--json]
fieldkit tidy run    [--repo PATH] [--apply | --dry-run] [--all] [--json]
fieldkit tidy verify [--repo PATH] [--all] [--json]
```

## Rules

- Never audit branches or worktrees by hand with `git cherry`, `git worktree list`, or `git branch --merged`; run `fieldkit tidy prove` instead.
- Never delete an `UNPROVEN`, `NOT-IN-RELEASE`, `PORT-FAILED`, or `REAL-WORK` item.
- `fieldkit tidy run` defaults to non-destructive mode; pass `--apply` to execute proven actions (each journaled in `state/tidy/journal.jsonl` with a restore line).
- Stop when `fieldkit tidy verify` prints `TIDY OK` (exit 0), or follow the single `NEXT:` line it prints (exit 3).
