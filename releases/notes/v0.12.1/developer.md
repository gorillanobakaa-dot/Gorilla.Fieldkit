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
Python 3.11 or newer. Windows: Inno Setup 6. Debian: dpkg-deb. macOS: pkgbuild, productbuild; minimum 10.13, Intel.
```

## Resource deltas

| What | Before | After |
|------|--------|-------|
| First start without git | no command tree | command tree built in 3.8 s on the development laptop |
| Windows setup file | none | about 59 MB, brings Python |
| Debian package | none | about 24 MB |
| macOS package | none | about 58 MB, brings Python |

## Code changes

- `fieldkit/core/generated.py`: a missing `git` reads as "no cache"; the files are built in place.
- `fieldkit/core/publictext.py`: `gh api -F name=@FILE` keeps its path; the text of the file is cleaned.
- `install.ps1`: one line on the error stream of the last check no longer ends the install (PowerShell 5.1).
- `packaging/`, `.github/installers/`, `.github/workflows/installers.yml`: new.
- `fieldkit release candidate`: makes a release folder from the installers one GitHub run built and proved.

## Test coverage

- **Added:** An install, start, search and removal on `windows-latest`, `debian:stable`, `ubuntu:latest` and `macos-15-intel`; mutation plans for the installers, the generated files and the text cleaner.
- **Notes:** The Debian and Ubuntu runs use plain containers without git. The macOS runner has git, so the start without it is proven there only by the shared code.

## Security posture

No new network service and no telemetry. The packages are not signed; `SHA256SUMS-v0.12.1.txt` lists every file. The Debian maintainer scripts and the macOS package never write to agent settings.

## Deployment

**Prerequisites:**
- None for the installers; Python 3.11 or newer for the source tree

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
```

**Rollback:**
  1. Return to the previous version
     `git checkout v0.12.0`

## Known issues

**[low]** Unsigned packages raise SmartScreen and Gatekeeper warnings
- Cause: No certificate
- Remedy: Compare the checksum, then *Run anyway* or right-click, *Open*

**[low]** No package for Apple silicon, Fedora or Arch
- Cause: Not built and not tested
- Remedy: `install.sh`
