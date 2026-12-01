# v0.10.21, in plain language

**Date:** 2026-12-01

---

## Why this release exists

Coding agents were starting with expensive models, extra tools, and large startup descriptions, while the background keeper was scanning every leftover worktree every 5 minutes. Version v0.10.21 enforces one Economy policy across 7 agents, lets any agent start another in Economy mode, limits Codex to its cheap tier, and stops the keeper from re-scanning old or already-merged folders.

## What you will notice

**Agent economy rules**
- Before: Antigravity, agy, Codex, Gorilla OpenCode, OpenCode, and Kiro had no shared check or apply tool for model and subagent limits.
- After: `fieldkit economy check`, `apply`, `strip`, `restore`, and `enforce_launch` (PR #798) read `policy.yaml`, check each agent's config, write cheap defaults with a backup first, move unlisted startup skills/plugins aside with a restore manifest, and restore them on demand. `fk economy` and `fk man economy` are included.
- Affects: everyone running coding agents

**Two-way agent bridge**
- Before: Starting `agy` from another tool could pass `--effort` to Hydrogen (which fails), pass `--continue` on huge logs, or split PowerShell arguments on inner quotes.
- After: `fieldkit agents ask` (PR #798) applies Economy settings first, checks in with `fieldkit zero checkin`, and opens a visible fresh session locally (Windows Terminal/console, Linux terminal emulator, macOS Terminal.app, or `tmux` over SSH), over the cable, or via opt-in key-only SSH (`fieldkit agents doctor` checks `sshd`).
- Affects: everyone coordinating agents across tools or machines

**Codex cheap tier**
- Before: Codex could stay on `gpt-6.2-astra` and `fieldkit economy apply codex` did not replace a disallowed model.
- After: PRs #800 and #801 restrict Codex in `policy.yaml` to `gpt-5.6-luna`, `gpt-6-luna`, and `gpt-6.2-sol` (dropping `gpt-6.2-astra`), and `fieldkit economy apply codex` switches a disallowed model to `gpt-5.6-luna`.
- Affects: Codex users

**Quieter background keeper**
- Before: Every 5-minute keeper tick scanned every worktree and scratch folder and ran `gh pr list` inside the loop.
- After: PR #799 skips `fieldkit-scratch` folders, branches already merged into `origin/main`, and branches older than 7 days with no open pull request, using 1 `gh pr list --state open --json headRefName` call before the loop and printing `keeper: checked N, skipped M worktrees`.
- Affects: Linux and Windows keeper users
