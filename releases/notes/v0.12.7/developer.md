# Fieldkit 0.12.7: the keeper round within its budget for a 2010 laptop (in-process GitHub reads, answers kept by commit and by file, bounded state), CPU ceiling for background work
**Date:** 2026-12-31

---

## Summary

The round budget is 5 CPU-seconds, 80 MB and 25 program starts, read on the slow clock (Windows EcoQoS) as a stand-in for a core of 2010. Causes removed at the source: one `gh` process per question, git questions about a commit that did not move, files read and parsed again each round, state that only grew, modules imported and never used, and chores that met in one round. No check was dropped and no limit was raised.

## Known alternatives considered

Trimming working sets was rejected: it lowers the number and not the need. A longer pause between rounds was rejected: it hides the cost and delays the work. A resident service was rejected: it holds memory all day on a 2 GB laptop.

## Architecture impact

`github/inproc.py` answers a fixed set of read-only questions inside a round, through `analytics/ghclient.Client`; anything else, an error or an unclear answer falls back to `gh`. `lifecycle/mainkept.py` keeps an answer under the commit it belongs to, `lifecycle/filekept.py` under the size and time of its files. `core/ceiling.py` caps the processor rate of background work.

## Toolchain

```
Python 3.11+; build and release only through `fieldkit emerge run fieldkit --mode release --var tag=v0.12.7`; tests in GitHub CI on ubuntu-latest and windows-latest, sharded.
```

## Resource deltas

Keeper round, slow clock: 30-49 CPU-s, 94 MB, 76-146 program starts (30 December 15:21-15:31, while work was going on) to a median of 4.8 CPU-s, 66 MB, 3 starts (31 December 02:26-02:51, six quiet rounds; highest 7.3 CPU-s, 71 MB, 17 starts). All scheduled loops together: 570 CPU-s and 1,023 starts an hour (evening of 30 December, 28 rounds, work going on) to 138 CPU-s and 130 starts (31 December, 25 quiet minutes). Not measured on a real laptop of 2010.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/github/inproc.py` | added | Did not exist: each read started `gh`. | Main's commit, pull requests and runs are read in process, inside a round only. |
| `fieldkit/lifecycle/mainkept.py, filekept.py` | added | The same git and file reads in every round. | Kept until the commit or a file changes; a failed answer is never kept. |
| `fieldkit/core/installed.py, fieldkit/core/sync.py` | modified | A fetch each round for a folder that waits behind main. | Fetches only when GitHub's main moved; HEAD, branch and origin are read from git's files. |
| `fieldkit/lifecycle/keeper.py, prmirror.py, forget.py` | modified | State and pull request copies grew for ever and were rewritten each round. | Marks of ended things are dropped; the copy is one text, written when a line changed. |
| `fieldkit/lifecycle/tasks.py` | modified | Every job copied for each reader; a new month lost the jobs that had ended a moment before. | Ended jobs are handed out read-only; a new month carries open and recent jobs. |
| `fieldkit/lifecycle/keeper.py, fieldkit/tidy/inventory.py, fieldkit/github/kpi.py` | modified | Every part that was due ran in the same round; `git status` in 30 work folders took 11 CPU-seconds and ran into its own time limit. | Most now-and-then parts take turns, one a round; two work folders are read per round and the walk keeps its place; the KPI pass runs hourly while no pull request is open and no job runs. |
| `fieldkit/lifecycle/watch.py` | modified | For each job the whole ledger was searched for a newer one; the room log was read each round. | One pass builds the newest job per row; the room is read only while a job runs. |
| `fieldkit/core/ceiling.py and the push checks` | modified | Background work could use half of a modern processor for up to a minute. | One shared job object holds it at 20 % of all cores (Windows); on Linux and macOS each process paces itself to the same share. The push checks run on the slow clock and within 2 GB. |
| `fieldkit/method/batch.py` | modified | 25 to 36 `gh auth token` in one run of the merge train. | The sign-in is read once a run and stays in memory (approved by the owner). |
| `fieldkit/core/aftermerge.py` | added | The helper after a pull or a branch switch started six programs. | One program. |
| `fieldkit/lifecycle/slotfill.py` | modified | The idle alarm stood over a finished plan and counted its own row as work. | Every idle alarm asks the starter; an alarm row is no work. |
| `fieldkit/review.py` | modified | The age of a review item was read from the calendar, not from the clock given by the caller. | One clock for the whole count. |
| `fieldkit/method/dont.yaml` | modified | Causes were rules, found only by who searched. | A `design:` list of questions, shown at the start of every new program and change. |

## Subsystem changes

**OTHER:** Hooks: the helper after a pull or a branch switch starts one program instead of six.

**OTHER:** Main health: the state of all test runs is one question; the long list is read only when the short one does not say green.

## Test coverage

- **Added:** tests/test_round_asks_github_itself.py, tests/test_main_answers_kept.py, tests/test_file_answers_kept.py, tests/test_one_chore_a_round.py, tests/test_keeper_quiet_round.py (extended) and their proof lists.
- **Removed:** None stated.
- **Notes:** Each guard has a mutation row: the test must fail when the guard is taken out.

## Security posture

No new network endpoint, no telemetry. The in-process reader sends GET requests and read-only GraphQL queries to api.github.com. The sign-in is held in memory for one round or one merge run and is not written to disk. No CVE addressed.

## Deployment

**Prerequisites:**
- An installed Fieldkit 0.12.x, or a clean Windows 10/11, Debian-family or Intel macOS 10.13+ machine

```bash
# fetch
fk update
# Expected: the last line names version 0.12.7
# verify
fieldkit installed check
# Expected: PASS, HEAD = the tag's commit
# verify_active
fieldkit who memory
# Expected: the background programs with their megabytes and the total
# rollback
fk undo
# Expected: the previous version is active again
```

**Rollback:**
  1. Undo the update
     `fk undo`

## Known issues

**[medium]** A keeper round is above the budget (deferred to next version)
- Cause: A round with a chore (timers 6.1, own memory 5.3, road map 7.3 CPU-seconds; the plan count about 9, estimated from its parts), or a round in which main moved (19.3 CPU-seconds with an update of the installed copy; 101 CPU-seconds, once, when the version number changed: 31 December 03:08, cause not read yet).
- Remedy: `fieldkit hog check` names the part that cost most.

**[low]** Task Manager names conhost.exe Gorilla OpenCode (deferred to next version)
- Cause: The Start Menu shortcut targets conhost.exe on purpose; Windows lends its name to every copy.
- Remedy: `fieldkit who started NAME` names the shortcut.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Round before: 30 to 49 CPU-seconds, 94 MB, 76 to 146 programs | 📄 stated in input | 30 December, 15:21 to 15:31, state/hog/loops.jsonl |
| Quiet round now: 4.1 to 4.2 CPU-seconds, 65 to 66 MB, 2 to 3 programs; median of six rounds 4.8 CPU-seconds, highest 7.3 CPU-seconds, 71 MB, 17 programs | 📄 stated in input | six keeper rounds of 31 December, 02:26 to 02:51, state/hog/loops.jsonl of the owner's laptop on the slow clock |
| The causes and their costs, one by one | 📄 stated in input | fieldkit/method/dont.yaml, the design list and its rules |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*