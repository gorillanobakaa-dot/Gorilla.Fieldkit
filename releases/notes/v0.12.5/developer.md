# Fieldkit 0.12.5: merge train takes late green changes and frees green ones from a red bisect; keeper fills a free place on job end and on merge; blocked rows freed by release or closed PR; kept shard logs

**Version:** 0.12.5
**Date:** 2026-12-29

---

## Summary

One day of unattended plan work on the 0.12.4 tree (2026-12-29) exposed throughput faults in the merge train (`fieldkit/method/batch.py`) and the keeper's slot fill (`fieldkit/lifecycle/slotfill.py`, `keeper.py`). Each was repaired with a test and a proof list. Measured on that day before the repairs: 43 bundles carrying 192 changes by 14:43 (mean 4.5 per bundle, median 17 minutes between merges); 57 changes in 9 bundles between 15:20 and 18:20. The limit was the supply of green changes per trip, not the door size. No user-facing command was removed. Published inside the 24-hour window on the owner's order (inbox 777).

## Known alternatives considered

Not available in the source material, except: a rebuild of the prepared bundle at every look already existed (G19.498); `_join_late` adds the remaining late changes at open time and leaves the prepared head as tested when the push fails.

## Architecture impact

`batch.prepared_for` now takes `pol` and `push` and may return a head newer than the prepared one; callers must not assume the prepared head. `batch.journal` of a merge calls `keeper.merge_done`, so a merge is an event for the slot fill, not something found at the next beat. A row record gains `blocked_open`; `slotfill.released` / `_release_over` are read on every pass. `fieldkit/method/mistakes.yaml` is merged entry by entry by `fieldkit merge-driver`.

## Toolchain

```
Python 3.11+; build and release only through `fieldkit emerge run fieldkit --mode release --var tag=v0.12.5`; tests in GitHub CI on ubuntu-latest and windows-latest, sharded.
```

## Resource deltas

Tool hook, allowed call: 29 Fieldkit modules loaded again, not 34 (G19.566). Job places used on the reference laptop: 31 % on the last counted day, 66 % over two hours on 2026-12-29 20:45; target 80 %, NOT reached. Installer size: N/A (not measured for this version).

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/method/batch.py` | modified | A prepared batch opened with the members it was built with. | `_join_late` joins the green changes it never tried, up to the size limit; a conflicting one is left out and journaled; `status` prints left-out counts per file (`left_per_file`). |
| `fieldkit/method/batch.py` | modified | A red batch's culprit search held every green labelled change. | Green changes outside the red batch are bundled at the same level (`_apart`, `_rest_groups`); a batch in tests ends when main fails the same check. |
| `fieldkit/method/batch.py` | modified | A plan-text batch could be called green on a red required check. | Never green while a check GitHub requires is red (G19.547). |
| `fieldkit/lifecycle/slotfill.py` | modified | A blocked row was looked at again once a day. | A published release or a closed request frees it; the reason is read every pass; a freed row starts at once (G19.553). |
| `fieldkit/lifecycle/slotfill.py` | modified | An approved owner item left its row parked; one parked row held its group. | The approval opens the row; the group goes on without the parked row (G19.548). |
| `fieldkit/lifecycle/keeper.py` | modified | The loop rest also applied with a free place; a merge was seen at the next beat. | Job end and merge ask the scheduler at once (`merge_done`); the rest numbers are unchanged (G19.556). |
| `.github/workflows/*.yml (seven files)` | modified | A failed shard left only GitHub's log, unreadable without sign-in. | Each test job saves its output file, also after a failure (`shard-log-*` artifacts). |
| `fieldkit/autopilot/answerfirst.py, toolrouter.py` | modified | The answer-first mark imported hardlines on every call. | It reads the state folder from the loaded module or the environment; no extra import on an allowed call (G19.566). |
| `fieldkit/method/mistakes.yaml, projects/fieldkit/cookbook.yaml` | modified | - | New records and procedures for each fault of the day, among them `finished-changes-seem-to-wait-at-the-merge-door` and step A2 of `an-approved-job-does-not-start`. |

## Subsystem changes

**OTHER:** Merge train: late joins, red bisect apart from green, per-file left-out count.

**OTHER:** Keeper slot fill: event-driven fill on job end and merge; release and closed-request readers; kept run logs for a blocked job that names a run (G19.555).

**OTHER:** Release stage: the telemetry scan reads the git tree, not nested worktrees (G19.543).

**TUI:** Roadmap: PARTLY with steps done of all steps.

## Test coverage

- **Added:** tests/test_g19_569_late_green_joins.py, tests/test_batch_prepared.py rows, tests/test_row_rechecked_before_start.py, proof lists tests/g19_569_late_green_mutations.yaml and others named in the rows.
- **Removed:** None stated.
- **Notes:** A new don't rule must name a proof file that exists (`new-rule-proof` gate). One timing test of the whole hook process flaked at 121 ms against 100 ms and held the train for 37 minutes; the bar was not raised, the hook was made lighter (G19.566).

## Security posture

No new network endpoint in the installed program. CI only: the pack step in tests.yml holds `GH_TOKEN` for `.github/e2e/auditbin_fetch.py` (owner item 751); `relupdate.latest` still reads GitHub without a token. Workflow changes are limited to the kept-output step (owner items 759, 761). No CVE addressed.

## Deployment

**Prerequisites:**
- An installed Fieldkit 0.12.x, or a clean Windows 10/11, Debian-family or Intel macOS 10.13+ machine

```bash
# fetch
fk update
# Expected: the last line names version 0.12.5
# verify
fieldkit installed check
# Expected: PASS, HEAD = the tag's commit
# verify_active
fieldkit ship batch status
# Expected: the last bundles; a line 'left out today' when a change was left out
# rollback
fk undo
# Expected: the previous version is active again
```

**Rollback:**
  1. Undo the update
     `fk undo`

## Known issues

**[medium]** SLOTS IDLE with 'all tries used' (deferred to next version)
- Cause: `AGAIN_AFTER_TRIES_S = 86400` in slotfill.py: a row past MAX_TRIES is tried again once a day.
- Remedy: `fieldkit queue retry ROW --why WORDS`

**[medium]** Only one batch pull request is in tests (deferred to next version)
- Cause: The train tests one batch at a time.
- Remedy: None; the draft-second-batch change is open, not merged.

**[low]** A row stays 'blocked for the owner' after the approval (deferred to next version)
- Cause: The worker's free-text reason names no inbox item number.
- Remedy: `fieldkit inbox list`, then `fieldkit queue retry ROW --why WORDS` (cookbook step A2).

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| 43 bundles, 192 changes, mean 4.5, median 17 minutes by 14:43; 57 changes in 9 bundles 15:20 to 18:20 | 📄 stated in input | state/ship batch journal, read by Zero 2026-12-29 14:43 and 18:20 |
| 29 modules, not 34, on an allowed hook call | 📄 stated in input | commit 'An allowed call of the tool hook loads 29 Fieldkit modules again, not 34 (G19.566 steps 1-2)' |
| Job places 31 % last counted day, 66 % over two hours | 📄 stated in input | `fieldkit keeper status`, 2026-12-29 20:45 |
| Hook timing flake 121 ms against 100 ms, main red 15:37 to 16:14 | 📄 stated in input | tests/test_zero_command.py; G19.566 |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*