# v0.10.24, in plain language

**Date:** 2026-12-02

---

## Why this release exists

Answering whether local clones match GitHub and cleaning stale branches and worktrees used to take multiple manual git checks across dozens of worktrees. Version v0.10.24 turns that entire audit and cleanup workflow into `fieldkit tidy`, wired into cards, hooks, the tool router, the keeper, sitrep, and a short skill recipe.

## What you will notice

**One command proves what is in the release (`fieldkit tidy`, PRs #813–#815)**
- Before: Checking stale branches, squash merges, superseded commits, and detached worktrees required hand-rolled git commands.
- After: `fieldkit tidy prove` classifies every branch, worktree, and dirty file against the published GitHub release with exact evidence, and `fieldkit tidy run --apply` reconciles only proven items with a journaled restore line.

**Permanence checks scan every worktree (PR #811)**
- Before: Explicit `fieldkit permanence check` runs could skip linked worktrees.
- After: Explicit permanence scans walk every worktree of every tracked repository and also print the `TIDY` status line.

**Required-checks gate reads `ci_os_jobs.yaml` (PR #812)**
- Before: `fieldkit ship` auto-merge hard-coded `test (ubuntu-latest)` when verifying required checks.
- After: The gate reads the configured Linux and Windows job names from `fieldkit/method/ci_os_jobs.yaml`.
