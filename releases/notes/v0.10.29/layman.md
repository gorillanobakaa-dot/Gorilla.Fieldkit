# Fieldkit v0.10.29 — Release zero-retry hardening for detached main, skipped CI checks, and draft confirmation

**Date:** 2026-12-03
**Previous version:** v0.10.28

---

## Why this release exists

If `fieldkit ship release` or `fieldkit ship gh-release` refused a release even though your code matched `origin/main` and all required checks had passed, or aborted right after creating a GitHub draft release because GitHub had not returned it yet, this release fixes those failure modes.

## What you will notice

**Detached `origin/main` and `skipped` / `neutral` CI checks in `fieldkit ship release`**
- Before: `release()` required `branch == base` (rejecting detached `HEAD` even when `HEAD == origin/main`) and required every check run to have `conclusion == "success"` (rejecting `skipped` and `neutral` checks).
- After:  `release()` accepts `branch in (base, "")` when the working tree is clean and `HEAD == origin/main`, and treats `("success", "skipped", "neutral")` conclusions as passing.
- Affects: Maintainers and automated sessions running `fieldkit ship release`.

**Draft confirmation retry in `_promote_draft()`**
- Before: After `gh release create --draft`, `_promote_draft()` called `gh.release(tag)` once and immediately raised `Refused("the new draft could not be confirmed")` if GitHub had not surfaced the new draft yet.
- After:  `_promote_draft()` polls `gh.release(tag)` up to four times with a short pause (`pause(2)`, injectable for tests) until the draft is visible before rejecting.
- Affects: Maintainers and automated sessions publishing GitHub releases via `fieldkit ship gh-release`.

## Deliberately not done

- **Allowing dirty checkouts or mismatched commits** — Detached `HEAD` is accepted only when the working tree has no tracked modifications and `HEAD` equals `origin/main`.

## Privacy and security

Fieldkit runs locally with zero telemetry, analytics, or crash pings. This release makes no changes to permissions, credentials, network bindings, or data collection.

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

**Step 2:** Fetch tags from `origin` and check out `v0.10.29`.
```
git fetch --tags origin
git checkout v0.10.29
```
✓ Git confirms `HEAD` is at tag `v0.10.29`.

**Step 3:** Verify the installed version.
```
python -m fieldkit --version
```
✓ Prints `0.10.29` and exits with status `0`.

**To go back:** Run `git checkout v0.10.28` inside your `Fieldkit` folder.

## If something goes wrong

**`fieldkit ship release` still refuses a detached checkout.**
The detached `HEAD` does not match `origin/main` or has uncommitted changes to tracked files.
What to do: Fetch `origin`, reset or check out `origin/main` cleanly, and re-run `fieldkit ship release`.
Status: Expected safety check

## Common questions

**Q: Does accepting `skipped` or `neutral` check runs allow failed CI through?**
A: No. Any completed check run whose conclusion is outside `("success", "skipped", "neutral")` — such as `failure`, `cancelled`, or `timed_out` — still fails the CI gate immediately.

## Bottom line

Upgrade to Fieldkit `v0.10.29` if you run automated or manual Fieldkit releases. The update removes three spurious release blockers—detached `origin/main` checkouts, `skipped`/`neutral` check conclusions, and GitHub draft-creation eventual consistency—while keeping every safety check intact.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| PR #829 adds detached `origin/main` support, `skipped`/`neutral` CI acceptance, and draft confirmation retries | 📄 stated in input | PR #829 (commits `063cc3ee` and `61d62e4b`, merged at `eed67013`) |
| Four polling attempts with two-second pauses cover typical GitHub API propagation lag without masking persistent errors | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*