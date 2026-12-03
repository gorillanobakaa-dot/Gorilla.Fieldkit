# Antigravity finished-session sweep, sibling Fieldkit-installed sync + compileonce, and Stop hook key hardening

**Version:** v0.10.30
**Date:** 2026-12-03

---

## Summary

Covers `v0.10.29..v0.10.30` (PR #831, commit `6650298009`, merged at `757d705f`). Extends `fieldkit antigravity sweep` with `--include-finished`, `--check-gh`, `--idle-minutes`, and `--dry-run`, updates `fieldkit.core.installed.sync()` to fast-forward a clean sibling `Fieldkit-installed` worktree and pre-compile `.pyc` bytecode via `fieldkit.compileonce.build()`, and keys `stop_rotate_blocks` in `fieldkit.antigravity.hooks.stop_hook()` on `conv or tp`.

## Known alternatives considered

Not available in the source material.

## Architecture impact

Adds bounded transcript PR URL extraction (`_session_pr_urls`) and cached fail-closed GitHub PR state lookup (`_gh_pr_state`) via `fieldkit.proc.run` in `fieldkit/lifecycle/antigravity_harness.py`, plus `_same_common_dir`, `_sync_sibling_installed`, and `_precompile` in `fieldkit/core/installed.py`.

## Toolchain

```
Python 3.12, pytest on GitHub Actions Linux and Windows CI
```

## Resource deltas

5 files changed (`+287/-19` lines in PR #831); zero new runtime dependencies.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/lifecycle/antigravity_harness.py` | modified | `sweep_sessions()` only marked `superseded`, `rotate-idle`, and `stale-idle` actionable and had no GitHub PR check or `--dry-run`. | Adds `--include-finished`, `--check-gh`, `--idle-minutes` (default `10.0`), and `--dry-run`; classifies idle sessions with 0 open PRs as `finished-idle`, sessions with open PRs as `open-pr`, fails closed on unverified PR states, and emits `would_archive` under `--dry-run`. |
| `fieldkit/core/installed.py` | modified | `sync()` updated only the primary installed tree and did not sync a sibling `Fieldkit-installed` worktree or run `compileonce.build()`. | `_sync_sibling_installed()` fast-forwards a clean sibling `Fieldkit-installed` worktree sharing the same Git common dir (even when primary is already level), and `_precompile()` runs `compileonce.build()` on both trees. |
| `fieldkit/antigravity/hooks.py` | modified | `stop_hook()` keyed `stop_rotate_blocks` only on `conv`. | Uses `block_key = conv or tp` so payloads lacking `conversationId` still enforce the single-block cap. |
| `tests/test_antigravity_harness.py` | modified | No test for `--include-finished`, `--check-gh`, or `--dry-run`. | Adds `test_sweep_include_finished_check_gh_and_dry_run`. |
| `tests/test_installed.py` | modified | No test for sibling `Fieldkit-installed` sync or `.pyc` pre-compilation. | Adds `test_sync_also_updates_sibling_fieldkit_installed_and_precompiles_pyc`. |

## Subsystem changes

**LIFECYCLE / CORE / ANTIGRAVITY:** `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/core/installed.py`, `fieldkit/antigravity/hooks.py`.

## Test coverage

- **Added:** `test_sweep_include_finished_check_gh_and_dry_run` in `tests/test_antigravity_harness.py` and `test_sync_also_updates_sibling_fieldkit_installed_and_precompiles_pyc` in `tests/test_installed.py`.
- **Removed:** None.
- **Notes:** PR #831 passed GitHub Actions Linux and Windows CI and merged via `fieldkit ship ci-wait 831 --merge` at `6650298009`.

## Security posture

`sweep --check-gh` is opt-in, uses `fieldkit.proc.run` (no console window), and fails closed if `gh` fails or returns an unknown state. `_sync_sibling_installed()` verifies the same Git common directory and refuses dirty or diverged worktrees.

## Deployment

**Prerequisites:**
- `Python 3.11+` and `Git` installed.

```bash
# fetch
git fetch --tags origin && git checkout v0.10.30
# Expected: `HEAD` is at `v0.10.30`.
# verify
python -m fieldkit --version && python -m fieldkit compileonce check
# Expected: Prints `0.10.30` and `COMPILEONCE CHECK: OK` with exit status `0`.
```

**Rollback:**
  1. Check out `v0.10.29`.
     `git checkout v0.10.29`

## Known issues

None identified in this release.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| PR #831 changed five files (+287/-19) and merged on green CI at `6650298009` (`757d705f`) | 📄 stated in input | PR #831 (`fieldkit ship ci-wait 831 --merge`) |
| Pre-compiling `.pyc` on every `installed sync` prevents on-the-fly bytecode recompilation on tool startup | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*