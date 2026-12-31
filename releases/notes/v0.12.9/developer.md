# Fieldkit 0.12.9: the keeper's folder walk rests, and two chores keep their answers until their inputs change
**Date:** 2026-12-31

---

## Summary

A keeper round of 0.12.8 used a median of 6.0 CPU-s against a budget of 5. The cause: `rule_tidy` walked 358 worktrees at two `git status` a round (15 hours) although it is due every two hours, so it ran in every round. The walk now skips folders that stood still. The hourly second-list check and the roadmap page keep their answers as well.

## Known alternatives considered

Reading more folders a round was rejected: 11 CPU-s in one round. Running the plan check less often was rejected: it would find a second list later; keeping the answer costs only the file times.

## Architecture impact

No new store. `tidy_known` in keeper.json holds [number, when] per folder; `filekept.ask` (key: size and time of every input file) and `mainkept.ask` (key: the commit of origin/main) carry the other two. Outside a keeper round every question is still asked.

## Toolchain

```
Python 3.11+; build and release only through `fieldkit emerge run fieldkit --mode release --var tag=v0.12.9`; tests in GitHub CI on ubuntu-latest and windows-latest, sharded.
```

## Resource deltas

Keeper round, slow clock (Windows EcoQoS as a stand-in for a core of 2010), 31 December 14:20-16:30, 26 rounds with the last old walk still running: median 6.4 CPU-s, highest 13.7, up to 74.6 MB. The eight quiet rounds whose walk was recorded: median 5.8 CPU-s, 4.75 without the walk (calculated by subtracting its recorded 1.0-1.2 CPU-s; not yet observed). Second-list check, normal clock: 0.53 to 0.17 CPU-s with unchanged files. Progress rule, slow clock: 4.6 own CPU-s on its first run, then 1.5 and 1.1. Roadmap page: four child processes to none while main stands still. Rounds with a rare chore stay over budget: gaps 22, a slot refill 21, milestone_aar 32 CPU-s and 99.8 MB (16:32-16:41).

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/lifecycle/keeper.py` | modified | `_tidy_walk` read every worktree again in each walk. | `_tidy_start` keeps the answer of a folder that did not move for up to TIDY_AGAIN_S (7 days); `_tidy_keep` stores answers with their time. |
| `fieldkit/tidy/inventory.py` | modified | No cheap way to ask whether a worktree moved. | `moved_since(folder, when)`: file times of the folder, HEAD, index and logs/HEAD; doubt counts as moved. |
| `fieldkit/masterplan.py` | modified | `check` read about 1,900 texts on every call. | `_kept_lists` keeps the answer of `second_lists` in a keeper round until a file changes. |
| `fieldkit/method/orderrows.py` | modified | `in_briefs` read about 2,100 briefs on every call. | The answer is kept until a brief or the list of plan rows changes. |
| `fieldkit/roadmap/core.py` | modified | `rows_at` and `_closed_today` started four git processes for each page. | Both are kept under the commit of origin/main; any other ref is read each time. |
| `fieldkit/method/dont.yaml` | modified | The cause was not written down. | New rule loop.a-spread-walk-ends-before-it-is-due-again, also in the design list; two older rules name the new cases. |

## Subsystem changes

**OTHER:** Two new cookbook steps for a round that costs too much (projects/fieldkit/cookbook.yaml, W3y and W4y).

## Test coverage

- **Added:** tests/test_chores_keep_their_answers.py with tests/chores_keep_mutations.yaml (6 of 6 caught); two tests in tests/test_one_chore_a_round.py and three rows in tests/one_chore_mutations.yaml (7 of 7 caught).
- **Removed:** None stated.
- **Notes:** The tests run on main at 36d00b3e6 (run 52978152331) is green: 110 jobs passed, the others were skipped because the change does not touch them. The full suite does not run on macOS.

## Security posture

No new network endpoint, no telemetry, no new permission. The kept answers are local files. No CVE addressed.

## Deployment

**Prerequisites:**
- An installed Fieldkit 0.12.x, or a clean Windows 10/11, Debian-family or Intel macOS 10.13+ machine

```bash
# fetch
fk update
# Expected: the last line names version 0.12.9
# verify
fieldkit installed check
# Expected: PASS, HEAD = the tag's commit
# verify_active
fk --version
# Expected: 0.12.9
# rollback
fk undo
# Expected: the previous version is active again
```

**Rollback:**
  1. Undo the update
     `fk undo`

## Known issues

**[medium]** A keeper round with a chore is above the budget (deferred to next version)
- Cause: Rare chores (gaps, half_written, milestone_aar, a slot refill, taking in a new version) cost 8 to 32 CPU-seconds in one round.
- Remedy: `fieldkit hog check` names the part that cost most.

**[low]** An uncommitted edit deep in a still worktree is reported late (deferred to by design)
- Cause: `moved_since` reads the file times of the worktree root and of git's own files, not of every subfolder.
- Remedy: `fieldkit tidy status` reads every folder at once.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| The walk never rested | 📄 stated in input | fieldkit/method/dont.yaml, rule loop.a-spread-walk-ends-before-it-is-due-again |
| The two chores keep their answers | 📄 stated in input | tests/test_chores_keep_their_answers.py |
| The numbers of the rounds | 📄 stated in input | state/hog/loops.jsonl on the owner's laptop, 31 December 2026 |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*