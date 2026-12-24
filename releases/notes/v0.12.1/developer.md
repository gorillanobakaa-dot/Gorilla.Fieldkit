# Fieldkit 0.12.1: first start without git, native installers, one install per update

**Version:** 0.12.1
**Date:** 2026-12-24

---

## Summary

v0.12.0 installed from the source zip has no command tree on a host without `git`: `core/generated.py` started `git` to find its cache folder and did not catch `FileNotFoundError`, so `cmdtree.json` was never written. This release fixes that, adds installers for Windows, Debian/Ubuntu and macOS (Intel), and stops an update from installing the same commit more than once.

## Known alternatives considered

Shipping the generated files inside the zip was not chosen: they depend on the Python version, and a build takes seconds. A signed installer was not chosen: no certificate. A frozen single executable was not chosen: `fk update` and the hooks need the source tree.

## Architecture impact

The installers wrap `install.ps1 -Setup` and `install.sh --setup`; there is one install path. On Debian and macOS the package holds a kit (`packaging/make-kit.sh`), and the first `fk` sets up `~/.local/share/Fieldkit` from it. `release.yml` makes the archive first, builds and installs the three packages through `installers.yml`, and only then the candidate.

## Toolchain

```
Python 3.11 or newer. Windows: Inno Setup 6. Debian: `dpkg-deb`. macOS: `pkgbuild` and `productbuild`, minimum 10.13, Intel.
```

## Resource deltas

| What | Before | After |
|------|--------|-------|
| First start without git | no command tree | command tree built in 3.8 s on the development laptop |
| Windows setup file | none | about 71 MB, brings Python; 185 MB on the disk, installed in 53 s |
| Debian package | none | about 34 MB; 130 MB on the disk, first start 13 s |
| macOS package | none | about 69 MB, brings Python; 300 MB on the disk, first start 49 s |

The times are from the clean GitHub computers that proved this release; an old laptop with a slow disk needs longer.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| ``fieldkit/core/generated.py`` | modified | A missing `git` raised `FileNotFoundError`; no `cmdtree.json`. | A missing `git` reads as no cache; the files are built in place. |
| ``fieldkit/core/publictext.py`` | modified | `gh api -F name=@FILE`: the home folder in the path became `~`. | The path stays; the text of the file is cleaned. |
| ``fieldkit/core/relupdate.py`` | modified | A wheel install in `site-packages` was taken for a release folder: an update moved every other package to `.update-backup`. | A package folder is never updated in place; release and wheel installs also get rules, hooks and skills. |
| ``fieldkit/__init__.py`` | modified | No check. | Refuses to load when a release was unpacked over a package folder, so the 0.12.0 updater puts every file back. |
| ``install.ps1`, `install.sh`` | modified | Questions at every step; one line on the error stream ended the install (PowerShell 5.1). | `-Setup` and `--setup` for the installers; the last check cannot end the install. |
| ``packaging/`` | added | No packages. | Inno Setup file, `.deb` and `.pkg` builders, one kit script. |
| ``.github/workflows/installers.yml`` | added | Installs were tested on runners that have git. | Builds, installs, starts, searches and removes each package; Debian and Ubuntu in plain containers. |
| ``.github/workflows/release.yml`` | modified | The candidate held the zip. | The zip is made first; the packages are built from it and proven before the candidate. |
| ``fieldkit release candidate`` | added | The folder of a release was made by hand. | Made from the installers that one GitHub run built and proved. |

## Subsystem changes

**UPDATE:** An update looks inside the lock and leaves a level copy that starts alone; the command stays in place while the copy is replaced.

## Test coverage

- **Added:** Install proofs on `windows-latest`, `debian:stable`, `ubuntu:latest`, `macos-15-intel`; mutation plans for the installers, the generated files and the text cleaner.
- **Removed:** None.
- **Notes:** The macOS runner has git, so a start without it is proven there only through the shared code. Not tried on 2010 hardware.

## Security posture

No new network service and no telemetry. The packages are not signed; `SHA256SUMS-v0.12.1.txt` lists every file. The Debian maintainer scripts and the macOS package never write to agent settings.

## Deployment

**Prerequisites:**
- None for the packages
- Python 3.11 or newer and Git for the source tree

```bash
# fetch
git fetch --tags origin
# Expected: The tag `v0.12.1` is listed by `git tag -l v0.12.1`
# install
git checkout v0.12.1
# Expected: `HEAD is now at` the `v0.12.1` commit
# verify
python -m fieldkit --version
# Expected: `0.12.1`
# verify_active
python -m fieldkit portable
# Expected: Every component listed as present; exit status `0`
```

**Rollback:**
  1. Return to the previous version
     `git checkout v0.12.0`

## Known issues

**[medium]** A 0.12.0 wheel install retries the update at most every 10 minutes and rolls back each time
- Cause: The 0.12.0 updater takes `site-packages` for a release folder and does not remember a refused try
- Remedy: Install 0.12.1 again the same way (`--wheel`)

**[low]** SmartScreen or Gatekeeper warns
- Cause: The packages are not signed
- Remedy: Compare the checksum with `SHA256SUMS-v0.12.1.txt`, then run it

**[low]** No package for Apple silicon, Fedora or Arch (deferred to next version)
- Cause: Not built and not tested
- Remedy: `install.sh`

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Resource table | 📄 stated in input | installers.yml artifacts of run 51671451414; build time measured on 2026-12-24 |
| Every package comes from the tag | 📄 stated in input | release.yml calls installers.yml with the archive of the tag |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*