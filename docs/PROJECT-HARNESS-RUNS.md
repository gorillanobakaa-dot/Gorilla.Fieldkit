# Each project's harness, run for real (plan row F5)

State on 2026-12-13, Windows laptop. Source of every line: `fieldkit emerge status RECIPE` (the last report on this machine).

| Project | Recipe | Last run | Steps that worked | Steps that did not run | Works? |
|---|---|---|---|---|---|
| Firefox (Windows) | `firefox-windows` | 2026-11-17, iterate | patchset, preflight, source, migrate-preflight, bootstrap, build, package, restore-power | deps (skip); harness-task, harness-steps, build-gate, build-verify, package-checks, install, post-install, leak-gate (release tier) | build and package yes; the release half was not run |
| Firefox (Debian) | `firefox-debian` | none on this machine | - | all | not known: needs the Debian machine, which is off |
| Gorilla OpenCode | `gorilla-opencode` | 2026-12-12, iterate | toolchain, modules, vet, test, build, repro, mac, packages, arch, checksums | published, align (release tier) | yes, up to the release tier |
| Debian kernel | `debian-kernel` | none on this machine | - | all | not known: builds only on Debian |
| Antigravity | `agy-tools` | 2026-12-13, iterate | test, build, checksums, privacy | repro (release tier) | yes, with `--var exe=.exe` on Windows; without it the build step reports a missing file |
| Gorilla.Web | `gorilla-web` | 2026-12-11, iterate | crates, build, checksums, privacy, test-compile | test (release tier) | yes, up to the release tier |

## Open

- The two Debian recipes, when the Debian machine is on.
- The release tier of all four Windows runs: it installs programs and runs for hours, so it belongs to a release, not to a check.
- `agy-tools` should choose `.exe` by itself on Windows; today a person has to type the variable.
