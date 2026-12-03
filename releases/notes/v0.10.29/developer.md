# Release pipeline zero-retry hardening: detached origin/main, skipped CI checks, and draft confirmation retry

**Version:** v0.10.29
**Date:** 2026-12-03

---

## Summary

Covers `v0.10.28..v0.10.29` (PR #829, commits `063cc3ee` and `61d62e4b`, merged at `eed67013`). Updates `fieldkit/method/shiprelease.py` so `release()` accepts clean detached `HEAD` checkouts matching `origin/main` and counts `skipped` and `neutral` check-run conclusions as green, and updates `fieldkit/method/releasecandidate.py` so `_promote_draft()` retries `gh.release(tag)` up to four times after creating a draft release.

## Known alternatives considered

Not available in the source material.

## Architecture impact

Adds an injectable `pause` hook (`getattr(gh, "pause", time.sleep)`) and bounded four-attempt polling loop around draft confirmation in `_promote_draft()` in `fieldkit/method/releasecandidate.py`, and aligns the final `green` predicate in `release()` in `fieldkit/method/shiprelease.py` with its early-exit `failed` check.

## Toolchain

```
Python 3.12, pytest on GitHub Actions Linux and Windows CI
```

## Resource deltas

4 files changed (`+78/-5` lines across commits `063cc3ee` and `61d62e4b` in PR #829); zero new runtime dependencies.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/method/shiprelease.py` | modified | `release()` required `branch == base` and `r[2] == "success"` for all check runs. | `release()` accepts `branch in (base, "")` when clean and `HEAD == origin/main`, and checks `r[2] in ("success", "skipped", "neutral")`. |
| `fieldkit/method/releasecandidate.py` | modified | `_promote_draft()` called `gh.release(tag)` once after `gh release create --draft` and failed immediately if `row` was `None` or not `draft`. | `_promote_draft()` retries `gh.release(tag)` up to four times with `pause(2)` between attempts before raising `Refused`. |
| `tests/test_releasecandidate.py` | modified | No test covered eventual consistency in draft confirmation. | Adds `test_promote_retries_draft_confirmation_on_github_eventual_consistency`. |
| `tests/test_ship_audit_release.py` | modified | No test covered detached `origin/main` or `skipped`/`neutral` check conclusions in `release()`. | Adds `test_release_accepts_detached_origin_main_and_skipped_or_neutral_ci`. |

## Subsystem changes

**SHIP / RELEASE:** `fieldkit/method/shiprelease.py` and `fieldkit/method/releasecandidate.py`.

## Test coverage

- **Added:** `test_promote_retries_draft_confirmation_on_github_eventual_consistency` in `tests/test_releasecandidate.py` and `test_release_accepts_detached_origin_main_and_skipped_or_neutral_ci` in `tests/test_ship_audit_release.py`.
- **Removed:** None.
- **Notes:** PR #829 passed GitHub Actions CI checks and merged via `fieldkit ship ci-wait 829 --merge` at `61d62e4bdc`.

## Security posture

No changes to permissions, authentication, or release gate verification; `_promote_draft()` still enforces `releasegate.guard` and verifies release title, tag, body, and asset digests before publishing.

## Deployment

**Prerequisites:**
- `Python 3.11+` and `Git` installed.

```bash
# fetch
git fetch --tags origin && git checkout v0.10.29
# Expected: `HEAD` is at `v0.10.29`.
# verify
python -m fieldkit --version && python -m fieldkit release-page check releases/notes/v0.10.29/page.md
# Expected: Prints `0.10.29` and exits with status `0`.
```

**Rollback:**
  1. Check out `v0.10.28`.
     `git checkout v0.10.28`

## Known issues

None identified in this release.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| PR #829 changed four files across two commits and merged on green CI at `61d62e4bdc` (`eed67013`) | 📄 stated in input | PR #829 (`fieldkit ship ci-wait 829 --merge`, commits `063cc3ee`, `61d62e4b`) |
| Bounded four-attempt polling prevents infinite loops on genuine API failures | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*