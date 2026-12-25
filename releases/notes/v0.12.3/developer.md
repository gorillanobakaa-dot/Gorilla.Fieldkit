# Fieldkit 0.12.3: the privacy scan as a GitHub action, one plugin for Claude Code and Antigravity

**Version:** 0.12.3
**Date:** 2026-12-25

---

## Summary

0.12.3 shortens the description of the action to the limit of the GitHub Marketplace; the installed program is that of 0.12.2. The rest of this page covers both versions. `action.yml` in the repository root wraps `fieldkit.core.privacy.scan_path` as a composite action: annotations per finding, a step summary, the outputs `findings` and `files`. `plugins/gorilla-fieldkit` holds one plugin with two manifests that start `fieldkit mcp` over stdio. `hog consoles` resolves a window that Windows Terminal took over to the program that asked for it.

## Known alternatives considered

A Docker action was not chosen: it runs only on Linux runners. A JavaScript action was not chosen: it would need a second copy of the scan rules. A separate repository for the action was not chosen: the rules would drift from the command.

## Architecture impact

None for installed copies. The action runs the code of its own tag in a virtual environment under `RUNNER_TEMP`; the repository being scanned is only read.

## Toolchain

```
Python 3.11 or newer. The action uses the Python of the runner and PyYAML 6 as a wheel (`--only-binary :all:`).
```

## Resource deltas

None measured for the installed program. The proof run of the action took 31 s on three systems together.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| ``action.yml`` | modified | The description had 138 characters; the Marketplace form refused it. | Less than 125 characters, held by `tests/test_store_packages.py`. |
| ``action.yml`, `packaging/github-action/scan.py`` | added | The scan ran only as a command. | Composite action; exit 0 clean, 3 findings, 1 when no file was read. File names are escaped, so a scanned name cannot issue a workflow command. |
| ``plugins/gorilla-fieldkit/`` | added | `fieldkit mcp` was registered by hand. | Plugin for Claude Code and Antigravity with one skill and one MCP server entry. |
| ``.github/workflows/action-proof.yml`` | added | No proof. | A clean folder must pass and a folder with a key must fail on `ubuntu-latest`, `windows-latest` and `macos-latest`. |
| ``fieldkit/hog/flash.py`` | modified | An `OpenConsole.exe -Embedding` window was traced to `svchost`. | Traced to the owner of the waiting `conhost.exe`. |
| ``.github/ci_proofs.py`` | modified | Only `tests/*_mutations.yaml` ran at night. | Every `*mutations*.yaml` of the repository is chosen: 13 more lists with 288 planted faults. |
| ``projects/fieldkit/cookbook.yaml`` | modified | The tag step could not be ticked once the tag existed. | The step pushes the tag, and its check reads the tag on origin. |

## Subsystem changes

**RULES:** The rotation exemption of a second, temporary coordinator ended with its session.

## Test coverage

- **Added:** `tests/test_store_packages.py` with 5 planted faults, all caught; tests for the window tracing and the proof chooser.
- **Removed:** None.
- **Notes:** The scans that the Claude and Antigravity stores run themselves were not seen. Not measured on 2010 hardware.

## Security posture

The action needs only `contents: read`, sets `FIELDKIT_OFFLINE=1` during the scan and prints masked values. Its one network access is PyYAML from PyPI. The packages are not signed; `SHA256SUMS-v0.12.3.txt` lists every file.

## Deployment

**Prerequisites:**
- None for the packages
- Python 3.11 or newer and Git for the source tree

```bash
# fetch
git fetch --tags origin
# Expected: The tag `v0.12.3` is listed by `git tag -l v0.12.3`
# install
git checkout v0.12.3
# Expected: `HEAD is now at` the `v0.12.3` commit
# verify
python -m fieldkit --version
# Expected: `0.12.3`
# verify_active
python -m fieldkit portable
# Expected: Every component listed as present; exit status `0`
```

**Rollback:**
  1. Return to the previous version
     `git checkout v0.12.2`

## Known issues

**[low]** The action ends with exit 1 and says that nothing was scanned
- Cause: `actions/checkout` did not run before it, or `path` does not exist
- Remedy: Add the checkout step, or correct `path`

**[low]** SmartScreen or Gatekeeper warns
- Cause: The packages are not signed
- Remedy: Compare the checksum with `SHA256SUMS-v0.12.3.txt`, then run it

**[low]** No package for Apple silicon, Fedora or Arch (deferred to a later version)
- Cause: Not built and not tested
- Remedy: `install.sh`

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Action behaviour on three systems | 📄 stated in input | action-proof.yml, run 51692653723 |
| Every package comes from the tag | 📄 stated in input | release.yml calls installers.yml with the archive of the tag |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*