# The Gorilla OpenCode cookbook

> Before you build or change a hook, loop, guard, check, CI step or a port here: `fk dont` (what NOT to build and
> what works instead, measured; `fieldkit/method/dont.yaml`). A roadblock you find becomes a row there the same day.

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
| macOS 10.13 | the Mac 10.13 `.pkg` (with an uninstaller) and the zip (Go cross-build, patched `crypto/x509`); the `.pkg` is written by `scripts/packaging/build_mac_pkg.py` in the `mac` stage, no Mac needed | ThinkPad L15 (no device is a precondition) | the `macos-x86_64` target of `release-candidate.yml` installs the `.pkg` on a GitHub macOS runner, runs it, uninstalls it and checks the removal; the build refuses a binary whose Mach-O minimum macOS is above 10.13 (10.13 itself cannot run on GitHub) |

All four use one name: **Gorilla OpenCode** followed by the version.

## The steps

The data is the `release` procedure of `projects/gorilla-opencode/cookbook.yaml`; this table adds the steps the
procedure does not yet carry (marked `OPEN`). `TAG` is `vX.Y.Z`, `CHECKOUT` is `Documents/Gorilla.Opencode`.

| step | system | what | command | gate |
|---|---|---|---|---|
| R1 | all | see the plan; the branch is ready, the local refs are fresh | `fieldkit emerge plan gorilla-opencode --mode release` | `fieldkit ship preflight` |
| R2 | all | build binaries, Mac build, packages, checksums; tests come from GitHub CI for the SHA (`tests: auto`) | `fieldkit emerge run gorilla-opencode --mode release` | `fieldkit emerge status gorilla-opencode` |
| I1 | Win, Debian, Arch | installers proof: install the built package, check every item on disk (exe, `.lnk` icon and AppUserModelID, conhost target, PATH, `.desktop` `Terminal=false` and `StartupWMClass`, hicolor icons, clean uninstall) | the `installers-proof` workflow (every PR that touches `packaging/` or `cmd/install*`) | every checklist item true; the release is refused otherwise |
| I2 | macOS | Mac proof on GitHub: install the `.pkg`, `--version`, uninstall, check removal (data folder kept); the build checks minos <= 10.13 | the `release-candidate` workflow, target `macos-x86_64` | every checklist item true; version equals TAG |
| I3 | all | icons verified on screen, never only by file check (the taskbar, the dock) | `fieldkit shot` / `fk mac-shot` on the device | a picture that shows the gorilla |
| R3 | all | the "What is built in" table of the release page, from the program's own files | `python scripts/release/build_release_page.py helpers --write ReleaseNotes/GITHUB-RELEASE-NOTES-vV.md` | the same with `--check` |
| R4 | all | the plain-language part comes first, in full | `fieldkit release-page check FILE` | exit 0 |
| R4b | all | the owner's new screenshots are embedded in the release page (never a link) and replace the old pictures in the README gallery; none shows an email address, account or swearing | `fieldkit release-page check FILE --readme README.md --version TAG` | exit 0 (fails when the README has no picture from TAG) |
| R5 | all | publish through the one release door, with the candidate file | `fieldkit ship gh-release TAG -- --candidate FILE` | `git ls-remote --exit-code --tags origin TAG` |
| N1 | Win, Debian, Mac | install on L15, VAIO, Air; read the version back | L15: run `setup.exe`; VAIO: `sudo apt install ./FILE.deb`; Air: `fieldkit macair install ZIP` | `gorilla-opencode --version` equals TAG, and `which -a gorilla-opencode` lists ONE copy (lesson 6) |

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
| 6 | The VAIO showed 0.1.171 while 0.1.174 was installed: an old copy in `~/.local/bin` hid `/usr/bin`. | Checklist item `no_shadow_copy` in every installer kind, and N1 (`which -a`): see lesson 17. |
| 7 | Branch `release/x` is refused; use `release-x`. The tag needs notes at the tag commit. | `fieldkit ship` refuses both; R4 is run before R5. |
| 8 | The Mac 10.13 build crashed on `_SecTrustCopyCertificateChain` after the go 1.26 bump, and the build said "ok" because it looked for one symbol only. | `scripts/build-darwin-legacy.sh` patches every macOS-12-only call and sets the minimum OS; step I2 runs it on the real Air. |
| 9 | A new user's first click opened Windows Terminal's default font, because the profile was written only when the program first ran. | `gorilla-opencode install` writes the profile fragment before it makes the shortcut (brief `opencode-install-profile-first`); one constant for the profile name. |
| 10 | The first request was over its token limit on the real machine and green on CI. | `TestOrder17_Part2_FirstRequestWithinLimit`; the machine's installed tools count, so the release build runs it on the L15. |
| 11 | Two tests stalled 799 s: the polite web wait slept holding a lock and ignored cancellation. | `politehttp` Limiter waits on the request context (brief `opencode-politehttp-context-wait`). |
| 12 | 0.1.175 to 0.1.179 were never published: a new GitHub build recipe shipped `/usr/bin/opencode`, version 0.0.0 and no helpers; the Linux proof script was never committed (`.gitignore *.sh`); and a release rule demanded a Mac .pkg proven on one MacBook Air. | **No release needs one device** (rules/rules.yaml BUILDS, owner 2026-12-18): every installer, the Mac .pkg included, builds the same on the Debian VAIO or the Windows L15 with `fieldkit pipeline run gorilla-opencode`; GitHub only installs and proves those files (release-inputs.yml takes them from the draft release by sha256). Compare every file with the last release before upload. The .deb stays gzip/xz, never zstd. |
| 13 | 0.1.180 publish: `SHA256SUMS-vX` was refused as 'assets missing from build evidence' (no install proof covers it). | `check_proofs` in `fieldkit/method/releasecandidate.py` skips `SHA256SUMS-*.txt`; the page table carries the hashes. Test `test_sums_file_needs_no_install_proof`. |
| 14 | 0.1.180 publish: a CRLF `page.md` (table appended on Windows) gave 'existing release does not match the candidate page'. | `ship gh-release` creates the draft from an LF copy of the page and compares bodies with CRLF normalised. Test `test_promote_crlf_page_and_local_sums_removed`. |
| 15 | 0.1.180 publish: `LOCAL-BUILD-SHA256SUMS.txt` left in the draft by release-inputs gave 'online asset is unexpected'. | `ship gh-release` deletes it from the draft before checking assets (same test). |
| 16 | `ship ci-wait` (PR, run id, `--main --sha`) assumed a `tests.yml` workflow and failed with HTTP 404 on Gorilla.Opencode; the tool router refuses hand-made waits, so the release stalled. | `train.main_cover_all` reads every workflow of the repository's push runs; `tests/test_ci_wait_main.py`. |
| 17 | `ship push --auto` did not declare the PR final for the merge train; PRs sat green 3 h. | Branch `fix/p54-auto-declares-final` (merged in this PR): auto declares the head final. |
| 18 | `release-inputs.yml` was written untested and failed 3 ways on v0.1.175: Git Bash rewrote ISCC `/DName=value` into paths (set `MSYS_NO_PATHCONV=1`), goreleaser file names were guessed (copy by glob from `dist/`), makepkg as an unprivileged user could not install `depends` (install them as root first). | Gorilla.Opencode PR 333 fixed the three; a dry-run job (`workflow_dispatch`, no upload) runs on every PR touching `packaging/` or that workflow, so it is never first run at release time. Step R5. |
| 19 | A failed release tag cannot be moved: the fix forced a version bump (0.1.175 to 0.1.176). | Step R5 runs the installer build on the release PR before the tag. |
| 20 | Self-hosted runners that never existed (`fieldkit-release-inputs`, `mac-bridge`) blocked every release two weeks. | `fk gh runners --repo O/R`: a label that `gh api repos/O/R/actions/runners` does not list is a finding (`runners.check_labels`, mutation in `tests/gh_runners_mutations.yaml`). |
| 21 | An old copy in `~/.local/bin` shadowed a fresh install. | Branch `feat/installer-no-shadow` (merged in this PR): checklist item `no_shadow_copy`; step R13 runs `which -a`. Closes the OPEN of lesson 6. |
| 22 | A tool printed nothing for 10 minutes behind an end-of-run filter. | Tools stream stage lines; never hide a long run's progress. |
| 23 | A tool refusal or interrupt was reported as "the owner stopped me". | Memory `tool-refusal-is-not-the-owner`: a refusal is not an owner order. |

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
