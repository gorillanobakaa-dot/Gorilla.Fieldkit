# Fieldkit v0.10.26 — Antigravity Harness, IDE side sessions, and cross-language no-console gate

**Version:** v0.10.26
**Date:** 2026-12-03

---

## Summary

Covers `v0.10.25..v0.10.26` (PR #821, PR #822, PR #823, and PR #824). Delivers the unified Antigravity Harness (`fieldkit/lifecycle/antigravity_harness.py`), visible `[SUPERSEDED -> ...]` sidebar renaming and unpinning on rotation (`fieldkit/antigravity/session_start.py`), rotated-session termination notices (`fieldkit/antigravity/hooks.py`), fresh zero-context IDE side sessions (`--side` / `--replace`), cross-language Python/Rust/Go no-console spawn enforcement (`fieldkit/no_console.py`), Rust `DETACHED_PROCESS` spawn hardening, and `fieldkit hog consoles` flood/orphan reaping.

## Known alternatives considered

Auto-archiving rotated conversations inside `start_session()` was considered and rejected so operators retain sidebar visibility for post-rotation inspection and archive manually. Using `CREATE_NO_WINDOW` alone for all Rust child spawns was replaced with `DETACHED_PROCESS` (`0x0000_0008`) plus `CREATE_NO_WINDOW` fallback for shell and shim invocations.

## Architecture impact

Consolidates Antigravity `ConversationService` administration into `fieldkit/lifecycle/antigravity_harness.py`, updates `fieldkit/cli.py`, `fieldkit/desk/tools.yaml`, and `fieldkit/desk/aliases_generated.yaml` (521 published tool cards), extends `fieldkit/antigravity/session_start.py` with `open_side_sessions()` and `_mark_old_conversation_superseded()`, adds cross-language scanning in `fieldkit/no_console.py`, and registers `gorilla-tidy` in `fieldkit/emerge/inventory.yaml`.

## Toolchain

```
Python 3.12 (pytest CI on Linux and Windows), Rust/Cargo (gorilla-tidy, gorilla-audit, agy-tools), GitHub Actions CI
```

## Resource deltas

No additional runtime memory overhead; adds 599+ lines in `fieldkit/lifecycle/antigravity_harness.py` and unit tests across six test modules.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/lifecycle/antigravity_harness.py` | Added unified Antigravity Harness commands (`list`, `archive`, `delete --confirm --backup`, `pin`, `audit`, `skills`, `export`, `dispatch`, `sweep`, `mark-superseded`, `watchdog`) | Antigravity sidebar administration required ad-hoc HTTP calls and separate scripts. | Single loopback-validated CLI module handles session lifecycle, Economy audit, skill parking, backup-first delete, and superseded marking. |
| `fieldkit/antigravity/session_start.py` | Added `open_side_sessions()` (`--side`, `--replace`, `--delete-old`) and `_mark_old_conversation_superseded()` | Rotated sessions kept their original title and pinned state; side sessions required manual UI creation. | Rotation unpins and renames predecessors to `[SUPERSEDED -> <successor>]` with tag `superseded` without auto-archiving; `--side` opens fresh zero-context IDE sessions. |
| `fieldkit/antigravity/hooks.py` | Added `_rotated_terminate_response()` in `pre_invocation()` and `post_invocation()` | Post-rotation termination returned empty output without naming the successor session. | Returns `injectSteps` with the successor title and short ID alongside `terminationBehavior: terminate`. |
| `fieldkit/no_console.py` | Extended no-console static gate to Python, Rust, and Go sources | Static checks only guarded Python subprocess calls. | Detects bare Windows console spawns in Python, Rust (`Command::new`), and Go (`exec.Command` / `exec.CommandContext`) with `proc_allow.yaml` allowlisting. |
| `fieldkit/hog/consoles.py` | Added 60s flood detection and orphan shell reaping | Only reported empty console windows. | Detects and reaps shell floods and orphaned `powershell`/`pwsh`/`cmd` processes safely. |

## Subsystem changes

**ANTIGRAVITY:** Unified harness CLI, loopback-only `ConversationService` validation, `[SUPERSEDED -> ...]` renaming, `--side`/`--replace` session launching, and card consolidation in `fieldkit/desk/tools.yaml`.

**WINDOWS-NO-CONSOLE:** Rust helper crates (`rust/gorilla-tidy/`, `rust/gorilla-audit/`, `rust/agy-tools/`) use `DETACHED_PROCESS` with `CREATE_NO_WINDOW` fallback and `Stdio::null()`; `fieldkit/no_console.py` enforces rules across Python, Rust, and Go.

## Test coverage

- **Added:** Added unit tests in `tests/test_antigravity_harness.py`, `tests/test_antigravity_rotate_300k.py`, `tests/test_antigravity_session_start_ide.py`, `tests/test_no_console_spawn.py`, `tests/test_hog_consoles.py`, and `tests/test_alias_coverage.py`.
- **Removed:** None.
- **Notes:** Verified green on GitHub Actions Linux and Windows CI matrices for PR #821, PR #822, PR #823, and PR #824.

## Security posture

All `ConversationService` HTTP calls pass through `validate_ls_address()` which enforces strict loopback (`127.0.0.1` / `::1`) fail-closed. `ANTIGRAVITY_CSRF_TOKEN` is transmitted only in the loopback HTTP header and never written to logs or disk. `fieldkit privacy scan` passes with zero findings.

## Deployment

**Prerequisites:**
- Python 3.11+ and Git installed.
- Optional: Rust toolchain (`cargo`) if rebuilding `gorilla-tidy` via `fieldkit emerge`.

```bash
# Fetch and check out tag v0.10.26
git fetch --tags origin && git checkout v0.10.26
# Expected: HEAD is now at f8523cac
# Verify Fieldkit version and no-console gate
python -m fieldkit --version && python -m fieldkit.no_console
# Expected: 0.10.26 and 0 finding(s)
# Verify Windows console hygiene (Windows only)
python -m fieldkit hog consoles
# Expected: PASS (empty: 0, terminal windows: 0, floods: 0, orphan shells: 0)
```

**Rollback:**
  1. Check out the previous release tag.
     `git checkout v0.10.25`

## Known issues

**[medium]** PreInvocation hook with `systemMessage` + `terminationBehavior: terminate` does not block new user prompts on rotated sessions in Antigravity IDE. (deferred to v0.10.27)
- Cause: Antigravity's `PreInvocation` contract requires `errorMessage.userMessage` paired with `terminationBehavior: terminate`.
- Remedy: Upgrade to v0.10.27 once released, which switches `_rotated_terminate_response()` to `errorMessage.userMessage`.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| PR #821, PR #822, PR #823, and PR #824 are included in v0.10.26 | 📄 stated in input | git log v0.10.25..v0.10.26 merge commits #822, #823, #824 |
| No additional runtime memory overhead is introduced by the CLI harness module | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*