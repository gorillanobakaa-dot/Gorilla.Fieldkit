# v0.10.20, for developers
**Date:** 2026-12-01

---

## Summary

Covers `v0.10.19..origin/main`, pull requests 750 to 795: 110 files changed, 7,716 insertions, 124 deletions. It adds generated short names, manual pages and completion for the command tree, output paging, one-line router refusals, full-screen `fk inbox` and `fk review`, `fk audit`, a ship job record with resume, hook latency work, and session-start self-update (I-45).

## Known alternatives considered

Not available in the source material.

## Architecture impact

The room hook now starts a background update once per session on `UserPromptSubmit` or `SessionStart`. A resident hook server (F3.4) serves hooks. CI fails when a command has no short name.

## Toolchain

```
Python; no build step
```

## Resource deltas

`fieldkit sync` on one Windows laptop: more than ten minutes before, seconds after parsing tool cards once (as stated in PR 794). No measured hook latency figure is stated here.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/desk/aliases.yaml` | modified | No `update` alias. | `fk update` runs `sync --apply`; `fk updates` runs `update`. |
| `fieldkit/core/sync.py` | modified | `--apply` fast-forwarded a clean tree on green CI. | It also moves a clean, detached primary checkout to the newest `origin/main` commit that passed CI; the checkout guard is unchanged. |
| `fieldkit/autopilot/room.py` | modified | No self-update. | `_update` stamps the session and calls `sync.auto_update()`; failures never break the hook. |

## Subsystem changes

**TUI:** `fk` menu fits 80 columns and does not cut descriptions; `fk what`, `fk man`, `fk help`; PowerShell and Bash completion (I-42); one page is 30 lines or 1,500 characters; full-screen newest-first index for `fk inbox` and `fk review` with redraw on resize; A twice confirms approve-all (#785 to #788); End shows the last page.

**OTHER:** `fk audit` (requests, ci, claims, supervisor, slate, tokens) (I-43); one-line guard and router refusals, bounded one-file reads run (I-41); `size find --head/--tail/--lines` prints a single named file.

**OTHER:** `ship` keeps one job record with plan and status; `push --auto --resume JOB` continues it (I-39). CI estimates missing test timings and still refuses stale data.

**OTHER:** Router search routes enforced for Gorilla OpenCode and Kiro; native search tools of other agents refused (P44). Antigravity: export to `Desktop/Review` at each stop, send back answers asking the owner to run a command, workspace and IDE titles in session-review.

**OTHER:** `gorilla-audit` capability matrix and git parity fixture; `app start` reports the PID it started; `emerge gorilla-opencode` seeds toolbox helpers by pinned name with hashes checked; resident hook server and hook latency cuts (F3.4).

## Test coverage

- **Added:** `tests/test_sync_update.py`; startup, capture route and Windows different-owner Take Ownership tests (P45, P43, P46).
- **Removed:** None stated.
- **Notes:** Tests run in GitHub CI on Windows and Linux.

## Security posture

Self-update adds unattended fast-forward of a clean checkout to commits that passed CI from the configured upstream. Guard block decisions are unchanged by the text rewrite.

## Deployment

**Prerequisites:**
- Git and Python
- A Fieldkit checkout

```bash
# install
fieldkit sync --apply
# Expected: LEVEL
# verify
fieldkit version-sync . --expect 0.10.20
# Expected: every place states 0.10.20
# verify_active
fieldkit doctor --install
# Expected: fk command installed and current
# rollback
git checkout v0.10.19
# Expected: HEAD at v0.10.19
```

**Rollback:**
  1. Check out the previous tag.
     `git checkout v0.10.19`

## Known issues

**[low]** `fk` is missing or stale.
- Cause: Old installed command.
- Remedy: `fieldkit doctor --install`

**[low]** P41 visual first-menu check is not recorded.
- Cause: It needs a visual check.
- Remedy: Look at the first menu.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| fk update is new | 📄 stated in input | I-45: Fieldkit updates itself at session start (fk update) |
| A twice confirms approve-all | 📄 stated in input | approve-all confirm highlighted; A twice confirms |
| counts | 📄 stated in input | 596 tools, 58 groups, 26 recipes, 38 skills |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*
