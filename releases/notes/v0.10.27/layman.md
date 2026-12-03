# Fieldkit v0.10.27 — Dual-track release-page enforcement, rotated-session PreInvocation stop fix, and IDE sidebar visibility hardening

**Date:** 2026-12-03
**Previous version:** v0.10.26

---

## Why this release exists

Live use of Fieldkit v0.10.26 revealed three concrete bugs: release pages could be composed without running `dual_track.py`, rotated Antigravity IDE sessions did not stop follow-up user prompts in `PreInvocation` because the hook sent `systemMessage` instead of `errorMessage.userMessage`, and IDE session creation did not propagate `environmentId` or verify sidebar visibility via `ListConversations`. Fieldkit v0.10.27 fixes all three issues in PR #825 and updates the `v0.10.26` notes to full `dual_track.py` output.

## What you will notice

**Enforced `dual_track.py` release notes in `fieldkit release-page` (PR #825)**
- Before: `fieldkit release-page compose` and `check` accepted short hand-written notes that omitted `dual_track.py` markers and plain-language install steps.
- After:  `fieldkit/gdocs/releasepage.py` runs `check_dual_track()` and refuses any release page whose plain-language or developer track was not rendered by `dual_track.py` or lacks a `How to install` section.
- Affects: Maintainers and readers of Fieldkit and Gorilla project release pages.

**Immediate rotated-session stop in Antigravity `PreInvocation` and `PostInvocation` (PR #825)**
- Before: Rotated sessions returned `systemMessage` with `terminationBehavior: terminate`, so new user prompts still reached the model until `PreToolUse` blocked tools.
- After:  `_rotated_terminate_response()` in `fieldkit/antigravity/hooks.py` returns `errorMessage.userMessage` paired with `terminationBehavior: terminate`, matching Antigravity's hook contract so follow-up turns stop before calling the model.
- Affects: Antigravity IDE users with 300k auto-rotation hooks enabled.

**IDE session `environmentId` propagation and sidebar listing check (PR #825)**
- Before: `fieldkit antigravity start-session` copied `projectId` but ignored `environmentId`, did not set `archived: false` explicitly, and did not verify `ListConversations`.
- After:  `start_session()` and `open_side_sessions()` propagate `environmentId` when present, set `archived: false` alongside `pinned`, and check `ListConversations` to report `visible_in_sidebar`.
- Affects: Antigravity IDE users launching rotated or `--side` sessions.

## Deliberately not done

- **Auto-archiving rotated Antigravity sessions** — Rotated sessions remain visible and unpinned as `[SUPERSEDED -> ...]` so you can review them and archive manually.

## Privacy and security

Fieldkit runs locally with zero telemetry, analytics, or crash pings. `ConversationService` requests remain strictly loopback-only (`127.0.0.1` / `::1`) and `fieldkit privacy scan` passes with zero findings across 2362 tracked files.

## How to install

**Before you start:**
- Windows 10/11, Linux, or macOS with Python 3.11 or newer installed.
- Git installed (or the GitHub source archive).

**Step 1:** Open a terminal and move into your Fieldkit folder (or clone the repository first).
```
git clone https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit.git Fieldkit
cd Fieldkit
```
✓ You are inside the `Fieldkit` folder and `git status` completes cleanly.

**Step 2:** Fetch tags and check out `v0.10.27`.
```
git fetch --tags origin
git checkout v0.10.27
```
✓ Git confirms HEAD is at tag `v0.10.27`.

**Step 3:** Verify the installed version.
```
python -m fieldkit --version
```
✓ Prints `0.10.27` and exits with status 0.

**To go back:** Run `git checkout v0.10.26` inside your `Fieldkit` folder.

## If something goes wrong

**`fieldkit release-page compose` refuses with `was not rendered by dual_track.py`.**
The `layman.md` or `developer.md` file was written by hand instead of rendered with `dual_track.py`.
What to do: Run `dual_track.py release prep` and `dual_track.py release render --validate` to generate both tracks, then re-run `fieldkit release-page compose`.
Status: Enforced by design in v0.10.27.

## Common questions

**Q: Do I need to reinstall Antigravity hooks after upgrading to v0.10.27?**
A: If `Fieldkit-installed` is synced to `v0.10.27`, the existing `guard.py` automatically imports the updated `fieldkit/antigravity/hooks.py` on the next hook call.

## Bottom line

Upgrade to Fieldkit v0.10.27 to get immediate `PreInvocation` stops on rotated Antigravity sessions, safer IDE session placement, and enforced `dual_track.py` release pages.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Fieldkit v0.10.27 ships PR #825 fixing release-page dual-track checks, hooks.py, and session_start.py | 📄 stated in input | git log v0.10.26..HEAD commit bed950c7 / PR #825 |
| Enforcing dual_track.py in release-page prevents future releases from shipping incomplete plain-language notes | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*