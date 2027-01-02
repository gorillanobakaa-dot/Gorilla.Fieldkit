# Fieldkit 0.12.11: one manifest of everything a machine gets, and a release that fails when the package lacks any of it
**Date:** 2027-01-02

---

## Summary

Programs, toolbox collections, timers, shell menus and the elevation helper existed only on the development machine. They now ship in the release archive, `fieldkit/portable/manifest.yaml` names every one of them, and `fieldkit portable apply|check|remove --machine` acts on that list. Four gates keep list, package and machine equal.

## Known alternatives considered

Downloading the programs at first use was rejected: an install must work without a network. Switching the watchers on by default was rejected: a program that starts by itself needs the person's yes.

## Architecture impact

New modules fieldkit/portable/machine.py, fieldkit/portable/unhook.py, fieldkit/desk/readybin.py and fieldkit/gaps/system.py. ~/.fieldkit/portable.json remembers that the person said yes, so a silent update keeps it.

## Toolchain

```
Python 3.11+; build and release only through `fieldkit emerge run fieldkit --mode release --var tag=v0.12.11`; tests in GitHub CI on ubuntu-latest and windows-latest, sharded.
```

## Resource deltas

Release archive about 29 MB to about 33 MB. The shipped watchdog loads 18 MB through the light door (fieldkit/standing.py). The total of all standing programs on a 2010 laptop was not measured.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/portable/manifest.yaml` | modified | Listed hooks, rules and skills only. | Also names the machine items: programs, timers, menus, voice. |
| `fieldkit/portable/machine.py` | added | Did not exist. | apply, check, remove and rest for the machine items. |
| `fieldkit/portable/unhook.py` | added | Did not exist. | Takes Fieldkit's own entries out of agent settings and leaves the person's. |
| `fieldkit/desk/readybin.py` | added | Did not exist. | Builds, packs and checks the ready programs; `check` stops the release when one is missing. |
| `fieldkit/gaps/system.py` | added | Did not exist. | Compares the publishing computer with the list. |
| `fieldkit/method/tagguard.py` | modified | Did not ask what a new user gets. | Row `new-user` refuses the release when a gap is open. |
| `.github/workflows/installers.yml` | modified | Installed a package without the programs. | Builds the whole package, installs it with everything, checks each item and uninstalls. |

## Subsystem changes

**OTHER:** install.ps1, install.sh and the Windows, Debian and Mac installers ask one question for the machine items.

## Test coverage

- **Added:** tests/test_everything_is_listed.py and tests/test_new_computer.py with tests/new_computer_mutations.yaml; .github/installers/verify-everything-linux.sh.
- **Removed:** None stated.
- **Notes:** Main at 17f12bfc3 (run 53319747717) is green. The full suite does not run on macOS; the installation does.

## Security posture

No new network endpoint, no telemetry. Scheduled tasks and user timers run as the user. Elevation stays behind the system's own prompt. No CVE addressed.

## Deployment

**Prerequisites:**
- An installed Fieldkit 0.12.x, or a clean Windows 10/11, Debian-family or Intel macOS 10.13+ machine

```bash
# fetch
fk update
# Expected: the last line names version 0.12.11
# configure
fk portable apply --machine
# Expected: one line for each item
# verify
fk portable check --machine
# Expected: PORTABLE: OK
# rollback
fk undo
# Expected: the previous version is active again
```

**Rollback:**
  1. Take the machine items out
     `fk portable remove`
  2. Undo the update
     `fk undo`

## Known issues

**[low]** `portable check --machine` names an item as not for this computer (deferred to by design)
- Cause: The item needs another system or a desktop session.
- Remedy: None needed; the line gives the reason.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Everything is listed | 📄 stated in input | tests/test_everything_is_listed.py |
| A new computer gets every item | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/actions/runs/53318267186 |
| The package is checked before publication | 📄 stated in input | fieldkit/desk/readybin.py |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*