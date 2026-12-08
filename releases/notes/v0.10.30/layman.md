# Fieldkit v0.10.30 — One-command finished-session sweep, sibling `Fieldkit-installed` sync with `.pyc` pre-compilation, and `Stop` hook key hardening

**Date:** 2026-12-03
**Previous version:** v0.10.29

---

## Why this release exists

When you finish work across several Antigravity IDE sessions, you should not have to inspect transcripts by hand or check GitHub manually before archiving finished chats. At the same time, updating Fieldkit must keep every local copy that hooks load (`Fieldkit` and `Fieldkit-installed`) aligned and pre-compiled into `.pyc` bytecode so tools start immediately without recompiling on the fly.

## What you will notice

**One-command finished-session cleanup in `fieldkit antigravity sweep`**
- Before: `fieldkit antigravity sweep --archive-done` archived only `superseded`, `rotate-idle`, and `>= 24h` `stale-idle` sessions, leaving recent finished sessions open and without checking whether their GitHub PRs were still open.
- After:  Adds `--include-finished`, `--check-gh`, `--idle-minutes` (default `10`), and `--dry-run`. Any idle session older than `--idle-minutes` whose mentioned GitHub PRs are all `MERGED` or `CLOSED` is classified `finished-idle` and archived in one command; any session with an `OPEN` PR is marked `open-pr` and kept; any unreadable GitHub response fails closed and keeps the session safe.
- Affects: Everyone managing Antigravity IDE sessions with Fieldkit.

**Sibling `Fieldkit-installed` sync + ahead-of-time `.pyc` compilation in `fieldkit installed sync`**
- Before: `fieldkit installed sync` updated only the primary `Fieldkit` checkout and did not update a sibling `Fieldkit-installed` worktree or run `compileonce.build()`, so `guard.py` could continue running older hook code from `Fieldkit-installed`.
- After:  `fieldkit installed sync` also fast-forwards a clean sibling `Fieldkit-installed` worktree sharing the same Git repository and runs `fieldkit.compileonce.build()` on both trees so every `.pyc` file is fresh ahead of time.
- Affects: Windows and Linux users running Antigravity hooks via `guard.py`.

**`Stop` hook loop-breaker fallback key**
- Before: `stop_hook()` keyed `stop_rotate_blocks` only on `conversationId`.
- After:  `stop_hook()` falls back to `transcriptPath` (`conv or tp`), ensuring at most one `300k` continue nudge even if `conversationId` is absent.
- Affects: Antigravity IDE users with `300k` auto-rotation hooks enabled.

## Deliberately not done

- **Forcing or resetting dirty `Fieldkit-installed` worktrees** — If a sibling `Fieldkit-installed` worktree has uncommitted changes or has diverged, `fieldkit installed sync` leaves it untouched and reports why.

## Privacy and security

Fieldkit runs locally with zero telemetry, analytics, or crash pings. GitHub PR checks in `sweep --check-gh` are opt-in and fail closed on any network or CLI error.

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

**Step 2:** Fetch tags from `origin` and check out `v0.10.30`.
```
git fetch --tags origin
git checkout v0.10.30
```
✓ Git confirms `HEAD` is at tag `v0.10.30`.

**Step 3:** Verify the installed version and pre-compiled bytecode.
```
python -m fieldkit --version
python -m fieldkit compileonce check
```
✓ Prints `0.10.30` and `COMPILEONCE CHECK: OK` with exit status `0`.

**To go back:** Run `git checkout v0.10.29` inside your `Fieldkit` folder.

## If something goes wrong

**`fieldkit antigravity sweep --archive-done --include-finished --check-gh` keeps an idle session.**
The session either mentions an `OPEN` pull request (`open-pr`), has been idle for fewer than `--idle-minutes`, or `gh` could not verify the PR state (fail-closed).
What to do: Re-run with `--dry-run --json` to inspect `open_prs` and `unverified_prs` for that session.
Status: Expected safety behavior

## Common questions

**Q: Can I preview which sessions will be archived before modifying anything?**
A: Yes. Pass `--dry-run` together with `--archive-done --include-finished --check-gh` to print every `WOULD ARCHIVE` line without archiving any conversation.

## Bottom line

Upgrade to Fieldkit `v0.10.30` for one-command finished-session archiving with GitHub PR safety checks and automatic syncing + `.pyc` pre-compilation of both `Fieldkit` and `Fieldkit-installed`.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| PR #831 adds sweep --include-finished/--check-gh/--dry-run, sibling Fieldkit-installed sync + compileonce.build(), and Stop hook fallback key | 📄 stated in input | PR #831 (commit `6650298009`, merged at `757d705f`) |
| Failing closed on unreadable GitHub PR state prevents accidental archiving of in-flight work | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*