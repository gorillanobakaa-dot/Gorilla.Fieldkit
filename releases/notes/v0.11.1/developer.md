# Fieldkit 0.11.1: unattended-run hardening, single job-model decision, portable install parity, and a lost-card integration gate

**Version:** 0.11.1
**Date:** 2026-12-19

---

## Summary

Version 0.11.1 collects the fixes merged between `v0.10.30` (3 December 2026) and 19 December 2026, about 880 pull requests. The fixes come from 16 days of unattended runs. Each fix ships with a test. Scope: job lifecycle (stop only on proof, queue instead of drop), thermal and Windows Update restart protection (`fk update-no-restart`), one model decision per job (`jobmodel.decide`, difficulty normal, hard or extreme), short `fk` aliases with `fk man` pages, an action journal behind `fk undo`, report templates in seven languages, multi-agent adapters, the `fk portable` completeness check, and test selection on pull requests. The release gate itself gains two fixes: `cmd_audio`, `cmd_searchfox` and `cmd_dual_track` import `fkproc` locally, and `osparity.check` builds the platform index from the cards when the git-ignored `platform_index.json` is absent. The integration check gains the change kind `packages_lost_card` and the card field `packages:`. Tag `v0.11.0` exists but is not published: its page was over GitHub's 125,000-character release body limit, and a tag never moves, so `v0.11.1` carries the same release with the page fix.

## Known alternatives considered

For the 12 packages that lost their card in card merges (14 to 17 December), one job re-added the old cards. That undoes the approved merges: `tests/test_merge_plan.py` and `tests/test_merge_sessions.py` assert the old ids are gone. The release instead lets the absorbing card own the package through `packages:`.

## Architecture impact

Card schema: a card can list extra packages it owns in `packages:`. Integration check: `check_package_card` accepts that list, and `changed_names` re-checks a package whose card a change removes. Job model: `jobmodel.decide` is the single place that chooses the model; a standing permission raises the ceiling only.

## Toolchain

```
Python 3.11 or newer; no compiled parts in the core. Build and release: `fieldkit emerge run fieldkit --mode release --var tag=v0.11.1`, then `fieldkit ship gh-release v0.11.1`.
```

## Resource deltas

Not available in the source material.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| ``fieldkit/cli.py`` | modified | `cmd_audio`, `cmd_searchfox` and `cmd_dual_track` raise `NameError: fkproc` | Each imports `fieldkit.proc as fkproc` locally |
| ``fieldkit/desk/osparity.py`` | modified | `check` reads the git-ignored `platform_index.json`; on a clean tree the release parity row fails | `_platform_index` builds the index from the cards with `platform_gate.build_index` when the file is absent |
| ``fieldkit/integration/core.py`` | modified | A pull request re-checks only packages it adds; a card merge leaves packages without a card unseen | Change kind `packages_lost_card` re-checks them; `check_package_card` accepts a card's `packages:` list |
| ``fieldkit/integration/surfaces.yaml`` | modified | Package capability changes: `packages_added` only | Adds `packages_lost_card` on `fieldkit/desk/tools.yaml` |
| ``fieldkit/desk/tools.yaml`` | modified | 12 packages have no owning card | Cards `plan`, `hog`, `sessions`, `sitrep`, `build-harness`, `cost`, `models`, `network` and `wintweak` list them in `packages:` |
| ``pyproject.toml`, `fieldkit/__init__.py`` | modified | Version `0.10.30` | Version `0.11.1` |
| ``fieldkit/gdocs/releasepage.py`` | modified | The page lists every tool with a row and a reason: 180,000 characters for 413 tools, and GitHub refuses the release body (HTTP 422, over 125,000) after the tag is pushed | With `--since` the previous tag, only new or changed tools keep a row and a reason; the others are named in one line; `check` refuses a page over 125,000 characters before the tag |

## Subsystem changes

**OTHER:** Lifecycle: stop only on proof; queued jobs replace dropped jobs; thermal admission waits instead of killing.

**OTHER:** Windows: `fk update-no-restart` sets the Windows Update no-auto-restart policy, with `--undo` and a backup.

**OTHER:** Models: `jobmodel.decide`, difficulty levels, `fk hard`, `fk scorecard`.

**OTHER:** Install: `fk portable` and clean-machine CI jobs on Windows, Linux and macOS.

**OTHER:** CI: pull requests run `testcost`-selected tests; the full suite runs on `main` and nightly.

## Test coverage

- **Added:** `tests/test_cli_local_imports.py` (every `fkproc` user imports it; the check can fail), `tests/test_osparity.py::test_index_is_built_from_the_cards_when_the_generated_file_is_absent`, `tests/test_integration.py::test_a_package_whose_card_is_merged_away_is_checked_again`, `tests/test_integration.py::test_a_merged_card_may_own_the_folded_package`, plus the tests of each merged pull request.
- **Removed:** Not available in the source material.
- **Notes:** Tests run in GitHub CI on Linux and Windows. A full `fieldkit integration check --repo .` reports `494 capabilities checked, all built in`.

## Security posture

No telemetry is added. `fk update-no-restart` changes a Windows policy only in an elevated window and records a backup for `--undo`. No new network services.

## Deployment

**Prerequisites:**
- Python 3.11 or newer
- Git, or the release zip

```bash
# fetch
git fetch --tags origin
# Expected: The tag `v0.11.1` is listed by `git tag -l v0.11.1`
# install
git checkout v0.11.1
# Expected: `HEAD is now at` the `v0.11.1` commit
# verify
python -m fieldkit --version
# Expected: `0.11.1`
# verify_active
fk portable
# Expected: Every component listed as present; exit status `0`
# rollback
git checkout v0.10.30
# Expected: `python -m fieldkit --version` prints `0.10.30`
```

**Rollback:**
  1. Check out the previous tag
     `git checkout v0.10.30`
  2. Undo the Windows restart policy if you applied it
     `fk update-no-restart --undo`

## Known issues

**[medium]** `fk` is not recognized after `fieldkit sync --apply` (deferred to 0.11.1)
- Cause: The runtime repair reinstalls the editable package and removes `fk.exe` while it runs
- Remedy: Run `python -m fieldkit` until the launcher returns; open a new terminal

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| About 880 pull requests merged since v0.10.30 | 📄 stated in input | about 880 changes since v0.10.30 |
| Re-adding the old cards would undo the approved merges | 📄 stated in input | test_duplicate_sessions_cards_removed |
| The `fk` launcher loss comes from the sync runtime repair | 🤖 model inference | *(none — model judgment)* |
| The `packages:` list keeps the integration gate as strict as before | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*