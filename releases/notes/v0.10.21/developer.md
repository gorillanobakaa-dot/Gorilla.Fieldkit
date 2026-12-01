# v0.10.21, for developers
**Date:** 2026-12-01

---

## Summary

Covers `v0.10.20..origin/main`, pull requests 798, 799, 800, and 801: 26 files changed, 1,902 insertions, 20 deletions. It adds `fieldkit economy` (policy, check, apply, strip, restore, launch enforcement), `fieldkit agents` (two-way Economy bridge, cross-OS visible `agy` launch, opt-in key-only SSH fallback), keeper worktree-skipping in `fieldkit/lifecycle/permanence.py`, and Codex cheap-tier model enforcement.

## Known alternatives considered

Not available in the source material.

## Architecture impact

- `fieldkit/economy/` introduces data-driven policy enforcement (`policy.yaml`) across 7 agents (`antigravity`, `agy`, `codex`, `gorilla-opencode`, `opencode`, `kiro`, `claude`, with `claude` marked `read_only: true`).
- `fieldkit/agents/` provides `ask` and `doctor`, always running `economy.core.apply_agent` before local launch and registering `fieldkit zero checkin --as AGENT:NAME`.
- `fieldkit/lifecycle/permanence.py` queries open PRs once per `scan()` via `_gh_open_prs` and skips scratch, merged, and >7-day PR-less worktrees via `_should_skip_keeper`.

## Toolchain

```
Python; no build step
```

## Resource deltas

- Keeper `scan()` reduces `gh pr list` calls from 1 per unmerged branch to 1 per tick (`session is None`).

## Code changes

| File | Change | Old Behavior | New Behavior |
|---|---|---|---|
| `fieldkit/economy/` | added | No shared agent economy enforcer. | `policy.yaml`, `check`, `apply`, `strip`, `restore`, `enforce_launch`, `fk economy`, `fk man economy` (PR #798). |
| `fieldkit/economy/policy.yaml`, `core.py` | modified | Codex allowed `gpt-6.2-astra`; `apply_agent` did not switch disallowed models. | Codex allows `gpt-5.6-luna`, `gpt-6-luna`, `gpt-6.2-sol`; `apply_agent` switches disallowed models to the first allowed model (PRs #800, #801). |
| `fieldkit/agents/` | added | No unified `fieldkit agents ask` / `doctor` bridge. | Local, cable, and key-only SSH fallback (`fieldkit.local.json` opt-in) with `economy apply` pre-step (PR #798). |
| `fieldkit/antigravity/session_start.py` | modified | Passed `--effort medium` to Hydrogen and used Windows/tmux only. | Fresh session only, omits `--effort` for Hydrogen, sanitizes inner `"`, and launches visibly on Windows, Linux, macOS, and SSH/`tmux` (PR #798). |
| `fieldkit/lifecycle/permanence.py` | modified | Scanned every worktree and scratch clone; called `gh pr list` per branch. | 1 `gh pr list --state open` call before loop; skips `fieldkit-scratch`, merged branches, and >7-day branches with no open PR (PR #799). |
