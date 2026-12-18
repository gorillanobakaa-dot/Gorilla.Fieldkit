# The Gorilla OpenCode cookbook

One procedure, from "the code on main is ready" to "Gorilla OpenCode X is released and installed on the L15, the VAIO
and the Air". Owner order, 2026-12-17 (plan row P41d): "without a cookbook and a Gorilla OpenCode harness that teaches
what to do, how and when, we are doomed to repeat the same mistakes". The model is `docs/FIREFOX-COOKBOOK.md`; the
rules are `docs/COOKBOOK-VISION.md` (no lesson without a rule; one procedure with per-system fields; a status and a
proof per entry).

**In short:** `fieldkit cookbook next gorilla-opencode release` prints the one step to do now;
`fieldkit cookbook done gorilla-opencode release --cwd CHECKOUT` checks it and prints the next. Repeat until it says
done. No new command was added: the generic `fieldkit cookbook` already is the thin wrapper (MERGE THE PARTS), and
the steps are data in `projects/gorilla-opencode/cookbook.yaml`.

## Why this exists

Every OpenCode failure so far sat at a seam between two tools, and each was repaired by hand after the release:
an icon that was right in the exe and wrong on the taskbar, a release built from a stale ref, a release policy that
needed a runner that did not exist, an old copy of the program that hid the new one. The lessons below each name the
rule that now stops it, or say `OPEN` with a plan row. A lesson with no rule is not finished.

## The four systems

| system | what | device | how it is made and proved |
|---|---|---|---|
| Windows | `setup.exe` (Inno Setup, `packaging/windows/gorilla-opencode.iss`) and the bare exe | ThinkPad L15 | built by `fieldkit emerge run gorilla-opencode --mode release`; installed and checked by the GitHub `windows-latest` install proof |
| Debian | `.deb` (and `.rpm`, `tar.gz`) | VAIO (off since 2026-11-02; proof runs on `ubuntu-latest`) | same build; proof installs the `.deb` on `ubuntu-latest` |
| Arch | `.pkg.tar.zst` | none | proof installs it in an Arch container |
| macOS 10.13 | the Mac 10.13 zip (Go cross-build, patched `crypto/x509`) | MacBook Air 2011, SSH only (`ssh macair`) | proof is local, on the Air itself; GitHub has no such Mac |

All four use one name: **Gorilla OpenCode** followed by the version.

## The steps

The data is the `release` procedure of `projects/gorilla-opencode/cookbook.yaml`; this table adds the steps the
procedure does not yet carry (marked `OPEN`). `TAG` is `vX.Y.Z`, `CHECKOUT` is `Documents/Gorilla.Opencode`.

| step | system | what | command | gate |
|---|---|---|---|---|
| R1 | all | see the plan; compare with the last published release (binary name, version string, size, helpers); no new precondition | `fieldkit emerge plan gorilla-opencode --mode release` | `fieldkit ship preflight` |
| R2 | all | dry-run every release workflow on the release PR before any tag | run `release-inputs.yml` as a dry run on the release PR | green on that PR |
| R3 | L15 | compile all on the L15, streaming stage lines (about 20 min: build 24 s, mac 38 s, packages 8 min) | `fieldkit guard -- fieldkit pipeline run gorilla-opencode --only toolchain preflight modules vet build mac repro packages checksums --var version=V --var git_ref=SHA --var mac_go=1.26 --var tests=github-main` | `fieldkit emerge status gorilla-opencode` |
| R4 | Win | setup.exe with local Inno Setup, `MSYS_NO_PATHCONV=1` in Git Bash | `ISCC.exe /DAppVersion /DSourceExe /DOutDir` | setup.exe exists |
| R5 | all | release page: built-in table, plain-language part first | `build_release_page.py helpers --write`, `fieldkit release-page check` | exit 0 |
| R6 | all | main CI green on the SHA, then tag | `fieldkit ship push --tag vV --hotfix WHY` | `git ls-remote --exit-code --tags origin vV` |
| R7 | all | draft release with all files; `LOCAL-BUILD-SHA256SUMS.txt` lists exactly what release-inputs downloads | a draft release with `--verify-tag` | draft exists |
| R8 | all | release-inputs on the tag, then release-candidate per target with build_run | the two workflows | every run green |
| R9 | macOS | wrap the L15 Mac binary into a .pkg; no compile, no internet, never a precondition | `bash packaging/macos/build-pkg.sh V` | .pkg exists |
| R10 | all | publish through the one door | `fieldkit ship gh-release vV -- --candidate FILE` | tag on origin |
| R11 | all | install with icon proof, one copy on PATH (lesson 6, I1-I3, N1) | `gorilla-opencode --version` | `which -a` lists one |

Also served by `fk step gorilla-opencode release`. The proofs I1-I3 and installs N1 above still apply.

Branch names: a release branch is `release-X`, never `release/X` (lesson 7). The tag needs its notes at the tag commit.

## Handover

An install on another machine is a note, not a brief written by hand: the L15 session sends the VAIO a
`fieldkit peers link send` note that names the file, the SHA-256 from `SHA256SUMS-X.txt` and the check line of N1; the Air gets
the zip over `scp macair:` and the SHA-256 is compared there. The Air is reached by SSH only, never by the cable.

## Lessons, and the rule that enforces each

| # | lesson | rule |
|---|---|---|
| 1 | The taskbar and the dock showed the terminal's icon, not the gorilla: Windows Terminal and GNOME Terminal own the window. | Gorilla.Opencode PR 327 (Linux: `Terminal=false`, `StartupWMClass`, own terminal class; `build-deb` refuses a `.deb` whose entry would show the terminal icon) and PR 328 (Windows: conhost plus AppUserModelID `org.gorilla.OpenCode`). Install proof job T-20261217-203423-6a9422 (step I1). Icons are verified on screen (I3). |
| 2 | A stale local `origin/main` built a release without its notes. | goapp `_fresh_ref` (Fieldkit PR 1928): the build fetches the ref first. |
| 3 | Release builds re-ran tests GitHub CI had already passed. | `tests: auto` / `tests=github-main` in `fieldkit/build/pipelines/gorilla-opencode.yaml`: the SHA's CI result is the proof. |
| 4 | A test failed only when run after another one (process-wide loadout). | `config.ResetLoadout()` and TestMain isolation in `internal/config`. |
| 5 | Publishing was blocked for two weeks by a release policy that needed a runner that never existed. | The installer release rule (Fieldkit PR 1930): real installers, GitHub proof, Mac proof on the Air. Never wait on a self-hosted runner. |
| 6 | The VAIO showed 0.1.171 while 0.1.174 was installed: an old copy in `~/.local/bin` hid `/usr/bin`. | **OPEN: rule missing.** The installer must find and remove shadowing copies; checklist item N1 (`which -a`) and a test are plan row P54. |
| 7 | Branch `release/x` is refused; use `release-x`. The tag needs notes at the tag commit. | `fieldkit ship` refuses both; R4 is run before R5. |
| 8 | The Mac 10.13 build crashed on `_SecTrustCopyCertificateChain` after the go 1.26 bump, and the build said "ok" because it looked for one symbol only. | `scripts/build-darwin-legacy.sh` patches every macOS-12-only call and sets the minimum OS; step I2 runs it on the real Air. |
| 9 | A new user's first click opened Windows Terminal's default font, because the profile was written only when the program first ran. | `gorilla-opencode install` writes the profile fragment before it makes the shortcut (brief `opencode-install-profile-first`); one constant for the profile name. |
| 10 | The first request was over its token limit on the real machine and green on CI. | `TestOrder17_Part2_FirstRequestWithinLimit`; the machine's installed tools count, so the release build runs it on the L15. |
| 11 | Two tests stalled 799 s: the polite web wait slept holding a lock and ignored cancellation. | `politehttp` Limiter waits on the request context (brief `opencode-politehttp-context-wait`). |
| 12 | `ship ci-wait` assumed `tests.yml`, failed at once on Gorilla.Opencode, and the router refuses hand-made waits: the release stalled. | OPEN: fix ci-wait to read the repo's real workflows on the head SHA (plan P59). |
| 13 | `release-inputs.yml` was written untested three times (0.1.175-0.1.177): MSYS path rewrite, guessed file names, makepkg as non-root. A failed tag cannot be moved. | R2 dry run on the release PR; OPEN: CI check for PRs touching `packaging/` or the workflow. |
| 14 | Self-hosted runner labels that never existed blocked releases two weeks; a step needed a Mac or host the last release did not. | OPEN: check a workflow's runner label is listed by the repo's runners API, and no new precondition appears. |
| 15 | A tool printed nothing for 10 minutes behind an end-of-run filter. | R3: tools stream stage lines; never hide a long run's progress. |
| 16 | Windows SilentCleanup, keeper tick and hog watch each took a core during the build. | OPEN: `fieldkit guard` stops them for a build and says so. |
| 17 | A tool refusal or interrupt was reported as "the owner stopped me". | Memory `tool-refusal-is-not-the-owner`: a refusal is not an owner order. |
| 18 | 0.1.175 to 0.1.179 were never published: a new GitHub build recipe shipped `/usr/bin/opencode`, version 0.0.0 and no helpers; the Linux proof script was never committed (`.gitignore *.sh`); and a release rule demanded a Mac .pkg proven on one MacBook Air. | **No release needs one device** (rules/rules.yaml BUILDS, owner 2026-12-18): every installer, the Mac .pkg included, builds the same on the Debian VAIO or the Windows L15 with `fieldkit pipeline run gorilla-opencode`; GitHub only installs and proves those files (release-inputs.yml takes them from the draft release by sha256). Compare every file with the last release before upload. The .deb stays gzip/xz, never zstd. |

Older OpenCode lessons live in `Gorilla.Opencode/Changelogs/` and `state/briefs/opencode-*.md` (git-ignored). A lesson
found there that is not in the table is added to it in the same pull request that finds it.

## Repairs

| when | command | gate |
|---|---|---|
| a build failed | `fieldkit triage LOG --set gorilla-opencode` | a named signature, or add one |
| the pipeline stage list is unclear | `fieldkit emerge status gorilla-opencode` | each stage green |
| a feature is not visible to a person | `fieldkit integration check --repo . --changed origin/main` | exit 0 |
| a publish was refused | `fieldkit ship preflight`, then `fieldkit ship gh-release TAG -- --candidate FILE` | the refusal names the missing proof |

## A new lesson

When something fails at a seam, add a row to the lessons table with one of three kinds of rule: a `test` or `check`
that fails without the fix (name the file), a `signature` for `triage`, or `OPEN: rule missing` with a plan row. A
row that says only "be careful" is refused in review. If the lesson changes a step, change `cookbook.yaml` too, so
`fieldkit cookbook next` teaches it.
