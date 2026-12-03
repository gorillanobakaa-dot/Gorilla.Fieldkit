# Fieldkit v0.10.28 — Stop hook 300k loop prevention, prefix-matched rotation markers, and sidebar chat names on handoff

**Date:** 2026-12-03
**Previous version:** v0.10.27

---

## Why this release exists

If you saw a rotated Antigravity chat keep replying with `Stop hook blocked termination` messages or tell you to close an unreadable short ID like `ac9ef97a`, this release fixes both problems. Previously, passing an eight-character prefix session ID to `start_session()` wrote a short marker filename that did not match the full conversation ID sent by `PreInvocation`, `PostInvocation`, and `Stop` hooks, so the old session never terminated and repeated the `Stop` check on every turn. In addition, rotation notices named only the short session ID or the new chat title instead of telling you the exact sidebar name of the old tab to close.

## What you will notice

**Rotated Antigravity `Stop` hook loop and marker matching**
- Before: Short-prefix rotation markers (`rotated/<8char>.json`) did not match full conversation UUIDs in `is_rotated()`, and `stop_hook()` returned `decision: continue` without limit at `300k` or more tokens.
- After:  `_resolve_full_old_id()` upgrades short session IDs to full UUIDs in `start_session()`, `is_rotated()` matches eight-or-more-character prefixes across `PreInvocation`, `PostInvocation`, `PreToolUse`, and `Stop`, and `stop_hook()` caps `300k` continue nudges at one per conversation via `stop_rotate_blocks`.
- Affects: Antigravity IDE users with `300k` auto-rotation hooks enabled

**Sidebar chat names in rotation and close-tab messages**
- Before: Handover notices named short session IDs without the old chat's sidebar title, forcing you to click through multiple open tabs to find which chat to close.
- After:  `_mark_old_conversation_superseded()`, `_rotated_terminate_response()`, and `start_session()` include the old chat's sidebar title (`superseded_title` / `old_title` / `close_tab_hint`) alongside the successor title and short IDs.
- Affects: Everyone using Antigravity IDE session rotation

## Deliberately not done

- **Auto-archiving rotated Antigravity sessions** — Rotated chats stay visible and unpinned as `[SUPERSEDED -> ...]` in the sidebar so you can verify and archive them yourself.

## Privacy and security

Fieldkit runs locally with zero telemetry, analytics, or crash pings. This release makes no changes to permissions, network bindings, or data collection.

## How to install

**Before you start:**
- Windows 10/11, Linux, or macOS with Python 3.11 or newer installed.
- Git installed (or the GitHub source archive).

**Step 1:** Open a terminal and move into your `Fieldkit` folder (or clone the repository first).
```
git clone https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit.git Fieldkit
cd Fieldkit
```
✓ You are inside the `Fieldkit` folder and `git status` completes cleanly.

**Step 2:** Fetch tags from `origin` and check out `v0.10.28`.
```
git fetch --tags origin
git checkout v0.10.28
```
✓ Git confirms `HEAD` is at tag `v0.10.28`.

**Step 3:** Verify the installed version.
```
python -m fieldkit --version
```
✓ Prints `0.10.28` and exits with status `0`.

**To go back:** Run `git checkout v0.10.27` inside your `Fieldkit` folder.

## If something goes wrong

**An already-rotated session still shows an old short-prefix message until `Fieldkit-installed` updates.**
`guard.py` loads `fieldkit/antigravity/hooks.py` from `Fieldkit-installed` first when that folder exists.
What to do: Run `fieldkit installed sync` after `v0.10.28` releases so `Fieldkit-installed` advances to `v0.10.28`.
Status: Fixed in v0.10.28

## Common questions

**Q: Why did the old chat tab show only an eight-character ID instead of its sidebar title?**
A: Previous versions did not record `old_title` or `superseded_title` in `rot_rec`, and short-prefix `old_session` IDs prevented `UpdateConversation` from renaming the predecessor tab in the sidebar.

## Bottom line

Upgrade to Fieldkit `v0.10.28` if you run Antigravity IDE with `300k` session rotation. The update stops `Stop` hook loops at `300k` tokens, matches both short and full conversation IDs in rotation markers, and prints the exact sidebar chat titles to close and open. Tradeoff: capping `stop_hook()` at one `300k` continue nudge means a model that ignores that nudge can stop without rotating instead of looping indefinitely.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| PR #827 resolves short-prefix session IDs, caps Stop hook 300k nudges at one per conversation, and adds sidebar chat titles to rotation messages | 📄 stated in input | PR #827 (commit c3479f4d86, merged at 3b730b41f1) |
| Capping stop_hook() at one nudge trades strict re-prompting for eliminating unbounded 300k token loops | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*