# Antigravity Stop hook loop breaker, prefix-aware rotation markers, and sidebar titles in handoff responses

**Version:** v0.10.28
**Date:** 2026-12-03

---

## Summary

Covers `v0.10.27..v0.10.28` (PR #827, commit `c3479f4d86`, merged at `3b730b41f1`). Fixes an infinite `Stop` hook loop on rotated `300k+` Antigravity sessions caused when `start_session()` wrote `state/rotate/rotated/<8char>.json` while hook payloads carried full conversation UUIDs, and adds `old_title`, `superseded_title`, and `close_tab_hint` to rotation state and `errorMessage.userMessage` so users see sidebar chat titles instead of raw IDs.

## Known alternatives considered

Not available in the source material.

## Architecture impact

Extends `is_rotated()` in `fieldkit/antigravity/session_start.py` to match eight-or-more-character prefixes via `_id_prefix_match()`, adds `_resolve_full_old_id()` to upgrade short IDs before `UpdateConversation` and `_mark_rotated()`, and adds a per-conversation `stop_rotate_blocks` counter in `context-warn-state.json` checked by `stop_hook()` in `fieldkit/antigravity/hooks.py`.

## Toolchain

```
Python 3.12, pytest on GitHub Actions Linux and Windows CI
```

## Resource deltas

3 files changed (`+208/-23` lines in PR #827); zero new runtime dependencies.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/antigravity/session_start.py` | modified | `is_rotated()` performed only exact `<clean>.json` lookup, `start_session()` retained short `session_id` prefixes, and `_mark_old_conversation_superseded()` returned `None`. | `_resolve_full_old_id()` upgrades short IDs from `ANTIGRAVITY_CONVERSATION_ID`, `ho["row"]["session"]`, or `transcript_path`; `is_rotated()` matches prefixes of eight or more characters; `_mark_old_conversation_superseded()` returns `old_title` and `superseded_title` stored in `rot_rec` alongside `close_tab_hint`. |
| `fieldkit/antigravity/hooks.py` | modified | `stop_hook()` returned `decision: continue` unconditionally when `context_status()` returned `ROTATE`, and `_rotated_terminate_response()` omitted the old tab's sidebar title. | `stop_hook()` records `stop_rotate_blocks` in `context-warn-state.json` and returns `{}` after one `300k` nudge per conversation; `_rotated_terminate_response()` and `context_status()` include both the closed chat's sidebar title and the successor chat's sidebar title with short IDs. |
| `tests/test_antigravity_rotate_300k.py` | modified | Tested only full-ID rotation markers and a single `stop_hook()` call without verifying old sidebar titles. | Adds `test_short_prefix_rotation_marker_and_stop_hook_loop_breaker` and asserts `Close tab` with `superseded_title` and short ID in `test_hooks_v2_249k_255k_305k_deny_terminate_and_stop`. |

## Subsystem changes

**OTHER:** Antigravity hooks (`fieldkit/antigravity/hooks.py`) and session rotation launcher (`fieldkit/antigravity/session_start.py`).

## Test coverage

- **Added:** `test_short_prefix_rotation_marker_and_stop_hook_loop_breaker` in `tests/test_antigravity_rotate_300k.py`, plus `Close tab` assertions in `test_hooks_v2_249k_255k_305k_deny_terminate_and_stop`.
- **Removed:** None.
- **Notes:** PR #827 passed GitHub Actions CI checks and merged via `fieldkit ship ci-wait 827 --merge` at `c3479f4d86`.

## Security posture

No changes to permissions, authentication, or network exposure; `ConversationService` calls remain loopback-only.

## Deployment

**Prerequisites:**
- `Python 3.11+` and `Git` installed.

```bash
# fetch
git fetch --tags origin && git checkout v0.10.28
# Expected: `HEAD` is at `v0.10.28`.
# verify
python -m fieldkit --version && python -m fieldkit release-page check releases/notes/v0.10.28/page.md
# Expected: Prints `0.10.28` and exits with status `0`.
```

**Rollback:**
  1. Check out `v0.10.27`.
     `git checkout v0.10.27`

## Known issues

**[medium]** Legacy rotation marker written under an eight-character prefix (`<8char>.json`) fails exact-stem lookup in older Fieldkit versions.
- Cause: Pre-`v0.10.28` `is_rotated()` checked only `<conversationId>.json`.
- Remedy: Upgrade `Fieldkit-installed` to `v0.10.28` via `fieldkit installed sync`; `is_rotated()` now matches eight-or-more-character prefixes.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| PR #827 changed three files (+208/-23) and merged on green CI at c3479f4d86 | 📄 stated in input | PR #827 (commit c3479f4d86, merged at 3b730b41f1) |
| Eight-character prefix matching avoids accidental collisions across conversation UUIDs | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*