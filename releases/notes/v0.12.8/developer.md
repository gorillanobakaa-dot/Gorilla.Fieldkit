# Fieldkit 0.12.8: a self-started model job needs a proven fault, a record and a message; the daily limit counts again
**Date:** 2026-12-31

---

## Summary

Every model job the keeper starts unasked passes `lifecycle/selfrepair.review()` at the one door `keeper._start`. It answers four questions without a model; a no, an unknown kind or an exception starts nothing (fail closed).

## Known alternatives considered

Switching self-repair off was rejected: a real crash would then wait for a person. Asking a small model whether the fault is real was rejected: that costs credit as well, and files already hold the answer.

## Architecture impact

The kinds, their proofs, their detector files and the words of the message are data in `lifecycle/selfrepair.yaml`. Records live in `state/keeper/selfrepair/` (one .yaml and one .md per job). A false alarm shuts its kind until the sha256 of the detector file changes. `red_fix` and `sent_back` do not pass the review: their proof is the failed test or the reviewer's finding.

## Toolchain

```
Python 3.11+; build and release only through `fieldkit emerge run fieldkit --mode release --var tag=v0.12.8`; tests in GitHub CI on ubuntu-latest and windows-latest, sharded.
```

## Resource deltas

Keeper round, slow clock (Windows EcoQoS as a stand-in for a core of 2010): median 4.8 CPU-s, 66 MB, 3 starts (0.12.7, six quiet rounds) to a median of 6.0 CPU-s, 66 MB, 5 starts (31 December 09:50-11:10, 16 rounds; highest 11.5 CPU-s, 75.2 MB, 19 starts). Budget 5 CPU-s, 80 MB, 25 starts: CPU is over it. All scheduled loops: 138 CPU-s and 130 starts an hour to 163 CPU-s and 164 starts. The review itself: 0.016 s for one job, 0.0 s in a quiet round. Not measured on a real laptop of 2010.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/lifecycle/selfrepair.py, selfrepair.yaml` | added | Did not exist: an alarm older than a set time started a job. | review(), the proofs, the record, the start and end message, the verdict of a job. |
| `fieldkit/lifecycle/keeper.py, keeper.yaml, prwake.py` | modified | `_start` checked the limit and the free places only. | `_start` asks for the proof first; rule `self_repair` runs last in a round and tells the person. |
| `fieldkit/cookbook/watch.py` | modified | Every keeper line with ok false counted as a failed rule. | Only a line that begins with `rule failed: ` does. |
| `fieldkit/lifecycle/keeper.py` | modified | A finding of the notice rule and a job over the daily limit were written with ok false. | A finding is ok true; a job over the limit is queued. |
| `fieldkit/lifecycle/forget.py` | modified | A new job was dropped from the daily count in the round that started it. | Records are kept for two days (OWN_DAYS). |
| `fieldkit/zero/listen.py` | modified | The listener printed alarms only. | It also prints the whole self-repair message, with the order to show it. |
| `fieldkit/method/rsi.py, fieldkit/desk/man.yaml` | modified | `fk rsi` had no view of self-started repairs. | `fk rsi repairs` (= `fieldkit keeper repairs`). |
| `fieldkit/autopilot/answerfirst.py` | modified | Only `text` blocks after the person's message counted as an answer; a `thinking` block with words, which Claude Code shows on the screen, did not. Marks were also set in unattended jobs. | A `thinking` block with words counts (hidden reasoning is stored empty: 21,620 empty against 684 with words in 1,791 transcripts). Nothing is marked when FIELDKIT_JOB_DIR or FIELDKIT_AUTOPILOT is set. |
| `fieldkit/method/dont.yaml` | modified | The causes were not written down. | Five rules: prove the fault before you pay, a finding is not a failed rule, a clean-up keeps what a limit counts, a printed list and its manual page change together, an answer counts in every form it is shown. |

## Subsystem changes

**OTHER:** The page of 0.12.7 now names the cost of taking in a new version, 101 CPU-seconds in one round (pull request 4833). Tests: a change of fieldkit/method/rsi.py now also runs tests/test_man.py (tests/testmap.yaml).

## Test coverage

- **Added:** tests/test_self_repair.py and its proof list; new cases in tests/test_keeper_forgets.py, tests/test_job_truth.py, tests/test_g19_558_notice_rule.py, tests/test_cookbook_audit.py.
- **Removed:** None stated.
- **Notes:** At bf153440 (run 52940984493): 18,353 passed in 33 Linux shards, 17,284 passed in 30 Windows shards, 9 macOS end-to-end jobs green (office-convert, fieldkit-find, unified-aliases, models-bench, free, scorecard, session-review, voice-hook, roadmap). The full suite does not run on macOS. The gate repair adds three tests and two proof rows in tests/test_answerfirst.py. Each guard has a mutation row: the test must fail when the guard is taken out. The message has been tested with invented faults only; no real one has passed the review yet.

## Security posture

No new network endpoint, no telemetry, no new permission. The review reads local files and answers the round has already read. No CVE addressed.

## Deployment

**Prerequisites:**
- An installed Fieldkit 0.12.x, or a clean Windows 10/11, Debian-family or Intel macOS 10.13+ machine

```bash
# fetch
fk update
# Expected: the last line names version 0.12.8
# verify
fieldkit installed check
# Expected: PASS, HEAD = the tag's commit
# verify_active
fk rsi repairs
# Expected: a first line that counts the running, ended and false repair jobs
# rollback
fk undo
# Expected: the previous version is active again
```

**Rollback:**
  1. Undo the update
     `fk undo`

## Known issues

**[low]** The merge train starts every five minutes and merges nothing (deferred to next version)
- Cause: The keeper reads the pull request's own check list; a separately dispatched proof run that failed is not in it, while the train reads all checks of the commit.
- Remedy: Read `state/keeper/batch-run.log` for a LEFT line and repair the change it names.

**[medium]** A keeper round is above the budget (deferred to next version)
- Cause: The quiet median is 6.0 CPU-seconds against a budget of 5; the cause is not read yet (each round starts two `git status` and one `gh auth token`). A round with a chore costs more.
- Remedy: `fieldkit hog check` names the part that cost most.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| The three false alarms and their causes | 📄 stated in input | fieldkit/method/dont.yaml, rule loop.prove-the-fault-before-you-pay |
| The daily limit counted none of the new jobs | 📄 stated in input | fieldkit/method/dont.yaml, rule loop.a-clean-up-never-drops-what-a-limit-counts |
| The review stands at the one door | 📄 stated in input | fieldkit/lifecycle/keeper.py, function _start |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*