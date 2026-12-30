# Fieldkit 0.12.6: background load cut at its sources (process starts, repeated GitHub reads, eager imports, whole-file rewrites), machine profile, park switch, rsi tree

**Version:** 0.12.6
**Date:** 2026-12-30

---

## Summary

Three root causes of the load at rest: (1) every timer and wait loaded the whole command line package to run one module; (2) the resting keeper ran four looks, each with its own `gh pr list` and git reads, every five minutes even when their input had not changed; (3) an update of the installed package rewrote and compared every file. Each is removed at its source, no check was dropped and no limit was raised.

## Known alternatives considered

Trimming working sets was rejected: it lowers the number and not the need. Merging the heat watch into another program was rejected: it is a safety program. A cap on program starts a second was rejected: a parent that waits for its child would wait for its own place.

## Architecture impact

`fieldkit/standing.py` answers the long-lived commands before the command tree is loaded; `-h`, `--on` and a terminal still take the normal way. `Code.outdated()` ends a standing program and starts it again after an update. The keeper's resting looks share one list per pass (`quietlook.Shared`) and stop when the signature of their input equals that of the last pass that found nothing, for at most 900 s.

## Toolchain

```
Python 3.11+; build and release only through `fieldkit emerge run fieldkit --mode release --var tag=v0.12.6`; tests in GitHub CI on ubuntu-latest and windows-latest, sharded.
```

## Resource deltas

One laptop, 30 December, scheduled loops at the slow clock (CPU-seconds read about 4.7 times the normal cost). All loops: 906 CPU-seconds in the hour to 09:28, 742 in the hour to 12:20 (18 % less; both hours held merges and updates, so the work was not identical). Resting looks: 276 to 136 CPU-seconds, about 720 to 321 programs. Private memory of Fieldkit's own programs: 484 MB at 09:17; 60 readings from 11:20 to 12:19: lowest 149, median 230, highest 383 MB, 9 over the 300 MB budget. Largest left: the keeper round (254 CPU-seconds an hour) and the pass over ended job folders (238, after several merges).

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/standing.py` | added | Did not exist: each standing program imported `fieldkit.cli` and all it reaches. | Imports only the module that the command names; restarts itself on new code. |
| `fieldkit/lifecycle/quietlook.py, keeper.py` | added | Four looks, each with its own list, every pass. | One question decides whether anything moved. |
| `fieldkit/lifecycle/tasks.py` | modified | The job ledger was read as one text, then split. | Read line by line; equal short names and values are shared. |
| `fieldkit/method/batch.py` | modified | The merge run loaded its whole journal (22,215 rows) at each read, and built the next bundle again for every change that turned green. | `journal_rows` parses only the asked kinds (peak 19.9 to 1.2 MB); a ready bundle is kept while both test places are taken and takes late changes when it opens. |
| `fieldkit/core/wheelfiles.py, fieldkit/core/sync.py` | added | An update wrote every file of the installed package. | Writes the files whose content differs; an unchanged tree starts no copy. |
| `fieldkit/proc.py` | modified | On Windows `git` and `gh` were started through a launcher: two programs for each call. | Starts the real program. |
| `fieldkit/core/machine.py, routing.yaml` | modified | The class of a computer came from threads and memory. | Also from the processor's year and the disk's write speed; the line falls with heat and disk load. |
| `fieldkit/lifecycle/slotfill.py, escalate/run.py` | modified | A failed job never reached the stronger model: the permission named another version. | The second failure climbs to the model the owner allowed. |
| `fieldkit/lifecycle/slotfill.py` | modified | The idle alarm did not know every reason a row waits for. | A row that waits for a release, a date, a merge or a running job is no reason to ring. |
| `fieldkit/method/brakes.py` | added | A new number that delays or stops work was found only by a test that a selection could miss. | A push check asks for its reason or measurement. |
| `fieldkit/parkswitch.py` | added | A finding became a plan row. | While the owner's switch is on, commands that add a row park the text as an idea. |
| `fieldkit/method/rsi.py, projectgoal.py` | added | Capture, mistakes, sharing and floors were separate commands. | `fieldkit rsi` is one tree over them; `fieldkit goals` keeps a reached goal as a floor. |
| `fieldkit/peers/link_find.py, kits/elevate.py` | modified | The cable finder put a card number behind an IPv4 address; the stick needed a typed command. | IPv6 only; the stick has a file to double-click. |

## Subsystem changes

**OTHER:** Merge train: two bundles in tests together; a bundle in its tests is not thrown away for one more green change; a change of plan text alone starts no test machine.

**OTHER:** Release: the stages run in a clean work folder made at main.

## Test coverage

- **Added:** tests/test_standing.py, tests/test_quietlook.py, tests/test_patchleak.py, tests/test_machine.py, tests/test_proc_one_program.py, tests/test_park_switch.py, tests/test_p170_rsi.py and their proof lists.
- **Removed:** None stated.
- **Notes:** A stand-in for a program start is taken back from every module default after the test that made it (tests/_patchleak.py); it had turned joined runs red while each change alone was green.

## Security posture

No new network endpoint, no telemetry. The GitHub sign-in is still kept for one keeper round in memory only. The machine profile stays in the local state folder. No CVE addressed.

## Deployment

**Prerequisites:**
- An installed Fieldkit 0.12.x, or a clean Windows 10/11, Debian-family or Intel macOS 10.13+ machine

```bash
# fetch
fk update
# Expected: the last line names version 0.12.6
# verify
fieldkit installed check
# Expected: PASS, HEAD = the tag's commit
# verify_active
fieldkit who memory
# Expected: the background programs with their megabytes and the total
# verify_active
fieldkit machine show
# Expected: the class of this computer and why
# rollback
fk undo
# Expected: the previous version is active again
```

**Rollback:**
  1. Undo the update
     `fk undo`

## Known issues

**[low]** A standing program still shows its old size after the update
- Cause: A program started before 0.12.6 does not know how to renew itself.
- Remedy: Restart the computer once; from then on they renew themselves.

**[medium]** The merge train run starts 25 to 36 `gh auth token` (deferred to next version)
- Cause: The sign-in is read for each question of the run.
- Remedy: None in this version; the change waits for the owner.

**[low]** Task Manager names conhost.exe Gorilla OpenCode (deferred to next version)
- Cause: The Start Menu shortcut targets conhost.exe on purpose; Windows lends its name to every copy.
- Remedy: `fieldkit who started NAME` names the shortcut.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Update of the installed package 90 to about 0.4 CPU-seconds, on a copy | 📄 stated in input | docs/plan/rows/G19.132.md |
| Round with an update 127-147 to 29.9 CPU-seconds; plan shipment 338 to 152 programs; daily look 174 questions to 0 | 📄 stated in input | docs/plan/rows/G19.518.md, table Counts |
| Fieldkit's own programs: 484 MB before; after: 60 readings in an hour, lowest 149, median 230, highest 383 MB, 9 over 300 | 📄 stated in input | docs/plan/rows/G19.521.md, step 7; `fieldkit who memory` at 09:17 and one reading a minute from 11:20 to 12:19 on 30 December |
| 60 programs and 23 CPU-seconds a resting pass before | 📄 stated in input | docs/plan/rows/G19.518.md, step 8: hours 08:28 to 09:28 and 11:20 to 12:20 on 30 December |
| Job list read: peak 57 to 31 MB, same content | 📄 stated in input | docs/plan/rows/G19.521.md |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*