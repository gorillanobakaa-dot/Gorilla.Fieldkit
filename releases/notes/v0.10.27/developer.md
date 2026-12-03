# Fieldkit v0.10.27 — Dual-track release-page guard, PreInvocation errorMessage fix, and IDE environmentId propagation

**Version:** v0.10.27
**Date:** 2026-12-03

---

## Summary

Covers `v0.10.26..v0.10.27` (PR #825, commit `bed950c7`, 10/10 CI checks green). Enforces `dual_track.py` output in `fieldkit/gdocs/releasepage.py`, updates `releases/notes/v0.10.26/` to validated `dual_track.py` notes, switches `_rotated_terminate_response()` in `fieldkit/antigravity/hooks.py` to `errorMessage.userMessage` + `terminationBehavior: terminate`, and propagates `environmentId`, `archived: false`, and `ListConversations` visibility verification in `fieldkit/antigravity/session_start.py`.

## Known alternatives considered

Keeping `systemMessage` with `metadata.user_markdown` in `PreInvocation` was rejected because live testing on session `43ef3510` showed prompts still reached the model; Antigravity's `hooks.md` contract specifies `errorMessage.userMessage` with `terminationBehavior: terminate`.

## Architecture impact

Adds `check_dual_track()` to `fieldkit/gdocs/releasepage.py` (enabled by default in `check()`), updates `_rotated_terminate_response()` in `fieldkit/antigravity/hooks.py`, and extends `start_session()` and `open_side_sessions()` in `fieldkit/antigravity/session_start.py` with `environmentId`, `archived: false`, and `visible_in_sidebar`.

## Toolchain

```
Python 3.12, pytest on GitHub Actions Linux and Windows CI
```

## Resource deltas

10 files changed (+499/-54 lines in PR #825); zero new runtime dependencies.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/gdocs/releasepage.py` | Added `check_dual_track()` enforcing `DUAL_TRACK_LAYMAN_MARK`, `DUAL_TRACK_DEVELOPER_MARK`, and `LAYMAN_INSTALL_RE` (`How to install`) | `release-page compose` and `check` accepted hand-written tracks without `dual_track.py` structure. | Refuses tracks not rendered by `dual_track.py` or missing `How to install`. |
| `fieldkit/antigravity/hooks.py` | Updated `_rotated_terminate_response()` to emit `{"errorMessage": {"userMessage": msg}}` + `"terminationBehavior": "terminate"` | Emitted `systemMessage` with empty text + `user_markdown`, which did not stop follow-up prompts in `PreInvocation`. | Follows the `hooks.md` contract so `PreInvocation` and `PostInvocation` terminate immediately with a visible user message. |
| `fieldkit/antigravity/session_start.py` | Propagated `environmentId`, set `archived: false` on `UpdateConversation`, and verified `ListConversations` | Omitted `environmentId` and did not check `ListConversations` after `CreateConversation`. | Includes `environmentId` when present, guarantees `archived: false`, and records `project_id`, `environment_id`, and `visible_in_sidebar`. |

## Subsystem changes

**GDOCS:** `releasepage.check()` enforces `dual_track.py` markers and `How to install` heading; `releases/notes/v0.10.26/` regenerated via `dual_track.py`.

**ANTIGRAVITY:** `hooks.py` uses `errorMessage.userMessage` on rotated terminate; `session_start.py` propagates `environmentId` and verifies sidebar visibility.

## Test coverage

- **Added:** Added `test_hand_written_tracks_without_dual_track_are_refused` in `tests/test_releasepage.py`, `test_ide_start_propagates_environment_id_unarchives_and_verifies_sidebar_listing` in `tests/test_antigravity_session_start_ide.py`, and updated `tests/test_antigravity_rotate_300k.py` and `tests/test_release_cycle.py`.
- **Removed:** None.
- **Notes:** PR #825 passed 10/10 GitHub Actions CI checks on Linux and Windows.

## Security posture

Strictly loopback `ConversationService` validation unchanged; `fieldkit privacy scan . --git` passed with 0 findings across 2362 files; `fieldkit.no_console` passed with 0 findings.

## Deployment

**Prerequisites:**
- Python 3.11+ and Git installed.

```bash
# Fetch and check out v0.10.27
git fetch --tags origin && git checkout v0.10.27
# Expected: HEAD is at v0.10.27
# Verify version and release-page check
python -m fieldkit --version && python -m fieldkit release-page check releases/notes/v0.10.27/page.md
# Expected: 0.10.27 and OK
```

**Rollback:**
  1. Check out v0.10.26.
     `git checkout v0.10.26`

## Known issues

**[low]** Legacy unit test fixtures without `dual_track.py` footers fail `releasepage.check()`.
- Cause: `require_dual_track` defaults to `True` in `releasepage.check()`.
- Remedy: Include `How to install` and the `dual_track.py` markers in test fixtures, or pass `require_dual_track=False` only for synthetic layout tests.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| PR #825 passed 10/10 GitHub Actions CI checks on Linux and Windows | 📄 stated in input | fieldkit ship ci-wait 825 output: MERGED - CI green for bed950c72a (10 check runs) |
| Zero new runtime dependencies are added by PR #825 | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*