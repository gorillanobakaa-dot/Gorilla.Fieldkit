# Startup audit, Sysinternals under the mandate, first-screen questions

**Version:** 0.12.4
**Date:** 2026-12-25

---

## Summary

`fk who storm` and `fk who startup` show what starts programs. `fk who license` and `fk who tools` act only under a labelled line of the signed owner-wide mandate. A further change that prints approval questions before the details is still in open pull requests; include it only after they merge.

## Known alternatives considered

Not available in the source material.

## Architecture impact

Accepting the license now depends on the signed mandate line; without it the command refuses.

## Toolchain

```
N/A
```

## Resource deltas

N/A

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| ``fieldkit/who/license.py`` | added | None | Accepts the license only under the mandate line; undo removes only what it recorded. |
| ``fieldkit/who/fetch.py`` | added | None | Installs with `winget` and reads the result back from disk. |

## Subsystem changes

**OTHER:** `who storm` groups process-start records (Windows event 4688, Linux `auditd`) by parent and command shape; `who startup` compares the startup places with an accepted baseline. Both only read.

## Test coverage

- **Added:** `tests/test_who.py`, `tests/test_who_license.py`
- **Removed:** None
- **Notes:** CI runs them.

## Security posture

The license and install actions change the system and require the signed mandate. The two audit commands read only.

## Deployment

**Prerequisites:**
- A signed owner-wide mandate for the license and install actions

```bash
# install
fk update
# Expected: Version 0.12.4
# verify_active
fieldkit explain who-license
# Expected: The explanation card
```

**Rollback:**
  1. Undo the update
     `fk undo`

## Known issues

**[low]** `who storm` exits 3
- Cause: The process-start record is off.
- Remedy: Run `fieldkit power audit`.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| The Linux reader is not proven on a live host | 📄 stated in input | The Linux reader of `who storm` on a live host with auditd |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*