# Fieldkit 0.12.10: the keeper's rare chores read what their answer uses, and one failed question ends the asking for a round
**Date:** 2026-12-31

---

## Summary

Five once-a-day keeper chores cost 8 to 95 CPU-s in one round against a budget of 5, because each read far more than its answer used. They now name their sources, share one folder walk, ask once for all entries and parse only the record lines that can answer. Separately, `job_truth` started 83 `gh` processes in a round without internet; the first "no net" now answers for the rest of that round.

## Known alternatives considered

Running the chores less often was rejected: the cost of the one round stays the same. Skipping `job_truth` for a time after an outage was rejected: the next round asks again, so a line that is back is seen within one round.

## Architecture impact

One new store, state/keeper/one-walk.json, written by lifecycle/onewalk.py and valid for one hour. The "no net" answer lives only in the round (slotfill.round_keep) and is never written to disk.

## Toolchain

```
Python 3.11+; build and release only through `fieldkit emerge run fieldkit --mode release --var tag=v0.12.10`; tests in GitHub CI on ubuntu-latest and windows-latest, sharded.
```

## Resource deltas

Slow clock (Windows EcoQoS as a stand-in for a core of 2010), old and new code side by side on the same data, CPU-s: a version-number-only install 95 to about 3 (wheel step, on a copy); lost_prs 11.6 to 2.3 (116 to 20 processes); milestone draft 14.3 to 7.2 (39 to 3 processes); gaps plus half_written 18.2 to 6.7; price_check 7.9 to 5.1, peak memory 729 to 35 MB. The round without internet (31 December 21:57): 39.7 CPU-s, 111 processes, 83 of them from job_truth; its cost after the repair was not measured in a real outage. Rounds of 0.12.9, 19:31-20:56: median 4.7 CPU-s for the 12 quiet ones, 5.2 for all 18.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/core/wheelfiles.py` | modified | Any change of pyproject.toml ran a whole pip build. | A change of the version number alone moves the .dist-info record; anything else still builds. |
| `fieldkit/method/batch.py` | modified | `lost_prs` asked git and GitHub once for each batch member. | `_members` reads all batch heads with one git log, `_carried_elsewhere` asks GitHub once for all. |
| `fieldkit/lifecycle/onewalk.py` | added | `gaps` and `half_written` each walked the same folders. | One walk, kept for an hour, answers both. |
| `fieldkit/sitrep/gather.py` | modified | The draft called the full collector. | `some(names)` gathers only the named sources. |
| `fieldkit/tokens/session_cost.py` | modified | A session record was parsed whole and held in memory. | `_answers` reads line by line and parses only assistant lines with usage. |
| `fieldkit/lifecycle/jobtruth.py` | modified | Every entry asked GitHub again without internet. | `_gh` keeps the first "no net" for the round and answers "not known" for the rest. |
| `fieldkit/bugreport/core.py` | modified | GitHub's "Could not resolve to a PullRequest" was read as no internet. | Only "could not resolve host" counts. |
| `fieldkit/method/dont.yaml` | modified | The causes were not written down. | New rules loop.a-rare-job-reads-what-its-answer-uses and loop.the-first-no-net-answers-for-the-round, both in the design list. |

## Subsystem changes

**OTHER:** One new cookbook step for a rare job that costs too much (projects/fieldkit/cookbook.yaml, W4x).

## Test coverage

- **Added:** tests/test_rare_chores_read_less.py with tests/rare_chores_mutations.yaml (11 of 11 caught); new cases in tests/test_wheelfiles.py (13 of 13 caught) and tests/test_job_truth.py (10 of 10 caught).
- **Removed:** None stated.
- **Notes:** The tests run on main at 8d4f95c78 (run 53048341989) is green. The full suite does not run on macOS.

## Security posture

No new network endpoint, no telemetry, no new permission. The kept walk is a local file. No CVE addressed.

## Deployment

**Prerequisites:**
- An installed Fieldkit 0.12.x, or a clean Windows 10/11, Debian-family or Intel macOS 10.13+ machine

```bash
# fetch
fk update
# Expected: the last line names version 0.12.10
# verify
fieldkit installed check
# Expected: PASS, HEAD = the tag's commit
# verify_active
fk --version
# Expected: 0.12.10
# rollback
fk undo
# Expected: the previous version is active again
```

**Rollback:**
  1. Undo the update
     `fk undo`

## Known issues

**[low]** A keeper round with a chore is above the budget (deferred to next version)
- Cause: The milestone draft, the first leftover check and price_check still cost 5.1 to 7.2 CPU-seconds, once a day; a slot refill or the progress rule can add to any round.
- Remedy: `fieldkit hog check` names the part that cost most.

**[low]** `job_truth` says "not known" for many jobs (deferred to by design)
- Cause: The first question of that round found no internet.
- Remedy: None needed; the next round asks again.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| The rare chores read what they use | 📄 stated in input | tests/test_rare_chores_read_less.py |
| One failed question ends the asking for a round | 📄 stated in input | tests/test_job_truth.py |
| The numbers of the rounds | 📄 stated in input | state/hog/loops.jsonl on the owner's laptop, 31 December 2026 |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*