---
name: fieldkit-tools
description: "Find existing owner tools for a job (PowerShell validation, encoding repair and more), check whether a script is safe to probe, and scan for secrets or personal data. Use before writing or running an unfamiliar script, and before any commit, push or release."
license: AGPL-3.0-or-later
compatibility: "Needs the fieldkit command (Gorilla Fieldkit, github.com/gorillanobakaa-dot/Gorilla.Fieldkit; Python 3.11+ with PyYAML). Works offline; no network access unless a step says so."
---

# Tools registry and privacy scan

## Resume a saved session

Use `fieldkit handoff --list --project NAME` to find local session IDs and last saved times. Use `fieldkit handoff ID --provider codex --model gpt-6.2-astra --thinking medium --dry-run` to review a redacted card. A provider launch sends the card to that provider and requires approval.

## Before writing a new script

```
fieldkit tools list [--harness desk|build|office|core] [--json]
fieldkit tools list --all        # plus every script gathered into toolbox/ (about 260)
```

On a new computer, `fieldkit fit` (`fk fit`) names the kind of developer machine it is and the cards that apply;
`fieldkit fit setup NAME` lists their steps. `fieldkit cards distill` (`fk distill`) sorts your own local tools into
publish, local or merge; `fieldkit cards rationale --scope private` checks their local explanations.
`fieldkit plan next` shows where the harness plan stands.

GitHub repositories and local folders are gathered into `toolbox/<name>/` by
`fieldkit gather` (public rules in imports.yaml, your own in local/imports.yaml).
The public list includes searchfox-tools, code-review-toolkit, pfind, model-eval,
the dual-track generator and the debian-kernel tooling. `fieldkit gather --test` runs their own test
suites, and `fieldkit gather --check` shows where a copy differs from its source.
Change the source, not the toolbox copy: the toolbox is regenerated.

Use `fieldkit pfind` for text and code references. `fieldkit gather --only pfind`
prepares its checked bytecode when it gathers the source. `fieldkit compileonce build`
repairs missing, stale or incompatible artifacts. The launcher uses bytecode for every search.

The list shows each tool's purpose, the systems it runs on, whether it changes things,
and whether it has a test. If a tool already does the job, use it. Tools marked
`changes` modify files or system state, so ask the owner before running one.

A test that fails sometimes: `fieldkit flaky repeat TEST`. `fk flaky` lists the tests that batch CI skips because they
passed on a re-run; `fieldkit flaky drop NODE` takes a fixed one off.

## When you build a tool during a job (the owner's standing rule)

Anything written on the fly becomes a harness tool in the same session. It is never left as a loose script.
A tool is finished when it has all of these:
1. **One script with subcommands**: an argparse `__main__` guard and no work at import, with a README that
   says what was measured and what the limits are. Put it in `kits/<name>/` in this repo when it is generic
   and holds nothing personal (privacy scan first), otherwise in `local/kits/<name>/` (git-ignored). A script
   saved in `Documents/Scripts` during the session is only a scratch copy that survives the session: it is
   not finished until step 5 has moved it in.
2. **`doctor [--install]`**:
   - it probes the machine for every dependency: interpreter version, Python packages, external
     programs, and the program features used (for example ffmpeg filters);
   - it prints the exact install command for each missing one, and exits 1 while anything is missing;
   - `--install` fetches what can be fetched unattended (pip from PyPI, scoop or winget, apt with sudo);
   - it states what only the owner can do (browser extensions, sign-ins).
   Run `doctor` first on any machine. Say who supplies each install before installing.
3. **A card and a test**: `fieldkit/desk/tools.yaml` and `tests/` for a kit in this repo, or `local/tools.yaml`
   and `local/tests/` (git-ignored) for a private tool. The test runs the real tool on real or synthetic data
   and shows it failing as well as passing.
4. **A skill** in `skills/fieldkit-<job>/SKILL.md` holding the procedure: the order of steps, the decisions
   made by looking, what was measured, the traps hit, and what is refused or needs the owner. A private
   procedure (the owner's machines, their accounts) goes in `local/skills/` instead (git-ignored).
   Install either with `python install_skills.py`.
5. **Inside Fieldkit, not in Scripts.** A tool first saved in `Documents/Scripts` is moved in with
   `fieldkit adopt NAME --apply` (to `local/kits/`; it repoints cards, shortcuts, Startup, skills and memory, and
   rolls back if its tests fail). Private tests find tools through `local/tests/_owner.py`.
6. `fieldkit sweep --run-tests` exits 0, and `fieldkit privacy scan` is clean before anything public.

Examples, 2026-10-12: `kits/rental_inventory_photos` with fieldkit-rental-inventory; `kits/videokit` with fieldkit-video-edit.

## Before running a script you have not used

```
fieldkit tools check [--id NAME]
```

The check is `probe-safe` only when the code has a `__main__` guard, uses argparse
and does no work at module level. A tool marked `DO NOT PROBE` runs its whole job
even when called with `--help` (on 2026-09-29 `organize.py --help` created folders).
Read the code of such a tool instead of running it.

`fieldkit tools check --run-tests` runs only the tests listed in the registry.

## Windows 11 first right-click menu (Gorilla Trash)

`fieldkit recyclebin list|preview|open|copy|restore|gui` (Windows) is the Recycle Bin viewer: it lists what is in the bin (name, folder, date, size), previews a picture or text file, opens an item in any program, copies items out and restores only the chosen ones, and never deletes; `install-explorer` / `uninstall-explorer` add or remove "View with Fieldkit" on the right-click menu (card `recycle-bin-viewer`).

`fieldkit trashmenu build|install-admin|register|status` builds, trusts (elevated, via the elevate tool) and registers the signed sparse package that puts "Empty with Gorilla Trash..." in the first menu. Windows only.

## Find by what you want to do

`fieldkit find WORDS` searches tools, commands, recipes and skills at once, in plain words, with misspellings corrected;
`fieldkit find --json WORDS` is the short form for a model, `fieldkit find --show ID` explains one result. It runs nothing.

## Any file or AI session to Markdown, dependencies (gorilla-audit)

`fieldkit audit md FILE` (or `ga md FILE` after `gorilla-audit install`) turns any file to Markdown;
`fieldkit audit s export ID` exports a session; `fieldkit audit deps plan PATH`, then `deps install PLAN_ID`
installs missing tools after one typed yes (UAC on Windows, sudo on Linux). `fieldkit audit CMD --help` has examples.

## Installed programs become tools

`fieldkit programs find` lists the command-line programs on this computer (PowerToys, Sysinternals, scoop and winget installs, the rest of PATH) with the harness each belongs to; `fieldkit programs cards --apply` writes their cards to this computer's local/tools.yaml (never the public list). Safety not read from programs.yaml is irreversible.

## Before any commit, push or release

```
fieldkit privacy scan REPO --git        # exactly what git would publish
```

It finds:
- tokens and API keys, including a token written into a URL;
- Windows and Linux user paths;
- email addresses;
- the private words listed in `fieldkit.local.json`.

Values are shown masked. Exit code 3 means there are findings; fix them before
publishing. A line holding a deliberate fake, such as a test fixture, can carry the
comment `privacy-scan: allow`.

Then push with the tool, never with a hand-typed `git push` (the tool router refuses one in every clone the
owner-wide mandate covers):

```
fieldkit mandate doctor                 # mandate in force? days left, keys, every covered hook honoring the gate
fieldkit ship push --repo CLONE         # a feat/ fix/ release- night/ branch, fast-forward, through the gate
fieldkit ship push --tag vX --repo CLONE        # a new tag on a commit GitHub has
fieldkit ship gh-release vX --repo CLONE -- --title vX --notes-file NOTES.md   # CI green, tag on GitHub
```

Never hand the owner a GORILLA_OWNER_APPROVED line per push: that flag is the owner's own manual path for what the
mandate does not cover (deletes, moved tags, the decision register) or when no mandate is in force.

## Slow hooks: the resident hook server (hookd)

`fieldkit hookd status|on|off` points Claude Code's tool-call and prompt hooks at one warm process (under 100 ms
instead of 120-300). Same hook functions and verdicts; any server fault runs the old cold path. Undo: `fieldkit hookd off`.

## Machine facts

`fieldkit host --json` reports the system, the distribution and the CPU count.

## Capture: what an earlier agent already made

`fieldkit capture find WORDS` before rebuilding a script, command or procedure: the capture store (state/capture/) keeps
every script and command an agent wrote or ran, one-offs and failed attempts included, with the fix that followed.
The agents' hooks run `fieldkit capture hook --agent claude|gemini|opencode`; `capture ledger --strict` exits 3 if
anything captured was lost, and `capture verify` checks the hash chain.

## Does Gorilla OpenCode manage the everyday jobs? (acceptance suite)

`fieldkit accept list|run --model M|report`: see, delete, move a file, tail, find, grep, unzip, JSON, download, image
convert, OCR, probe a video, each through `gorilla-opencode -p` in a fresh folder with its own config pinned to the
model. The judge reads the disk (a model's "done" is never believed); a missing program is SKIP. Same jobs on Windows
and Linux (HARNESS-PLAN P5); rows land in state/accept/results.jsonl.

More tools by job: `fieldkit web browsers` (card web-browsers: every installed browser), `fieldkit web fetch URL` (card web-fetch: a page as text, using Gorilla.Web or an installed browser when HTTP is blocked),
`fieldkit web more CURSOR` (card web-more: next slice of a saved Gorilla.Web page or search), `fieldkit web download URL --output FILE` (card web-download: download a file via Gorilla.Web and print its SHA-256),
`fieldkit web search WORDS` (card web-search: Gorilla.Web or the Gorilla OpenCode engines), `fieldkit web doctor` (card web-doctor: which browsers cannot be driven
and the fix), `fieldkit network` / `fieldkit show` / `fieldkit diagnose` / `fieldkit connect` (cards network, network-show, network-diagnose, network-connect: unified cross-platform Wi-Fi, routing, router, and 100% offline connection diagnostics; see skill fieldkit-network), `fieldkit app NAME` (find and start a program), `fieldkit observe` (open files, ports, processes),
`fieldkit rules` (the core rules as data, linted), `fieldkit review` (the owner's one review of parked ideas and
inbox items), `fieldkit onestart` (card onestart: every owner-only action a job may need, checked and asked once before the job starts), `fieldkit cmd check TEXT|--file F` (card cmd: before you give anyone a command, a sudoers line or a brief, check that every fieldkit verb exists; exit 3 names the closest real command).
fieldkit appcapture start|show|stop|recycle|status APP   capture a desktop app's real requests (tokens redacted) before writing any client code; fieldkit modelcatalog verify checks a client's model ids/UA against the backend's real reply (docs/APP-TRAFFIC-FIRST.md)
`fieldkit economy check|apply [AGENT|--all]` (card economy): deterministic agent economy enforcer (policy, check, apply).
`fieldkit agents ask --to AGENT BRIEF` (card agents): two-way agent bridge in Economy mode (local, cable, SSH).

## Cheapest session that passes: escalate

`fieldkit escalate run BRIEF.md (--test CMD | --verify CMD | --ci-wait PR) [--skip-if-green] [--no-xhigh]` (card escalate): a NEW low-effort headless session, checked by an exit code or `fieldkit ship ci-wait`; on red a NEW high-effort session with the failure tail, then xhigh on Opus if the spend guard allows. Every attempt is a line in state/escalate.jsonl (`fieldkit escalate ledger`). `fieldkit escalate cache` exits 3 unless the 1h prompt-cache settings are set in ~/.claude/settings.json.

Use `fieldkit tidy prove` for release evidence across branches and worktrees.

## Is the plan shrinking or growing?

`fieldkit plan progress` (`fk progress`, card plan) reads the plan's git history, no model: rows at the start, done, added, left, and the change in open rows per day. `--since 48h`, `--by stage`, `--plan docs/HARNESS-PLAN.md`, `--write` (state/coordination/PROGRESS.md and the `plan.progress_dir` folder of fieldkit.local.json). `fieldkit plan next` says what to work on.

## From the SECOND.BRAIN scripts and lessons (G9.15)

`fieldkit ff-ftl-repair gate|dedup-brand|variant-keys|graft TREE [--apply]` (card ff-ftl-repair: Fluent files a brand rename damaged; run `gate` after any .ftl edit), `fieldkit ff-manifest-verify SNAPSHOT TREE` (card ff-manifest-verify: a tree against sha256 manifests), `fieldkit ff-lesson-preflight tree TREE | prefs FILE` (card ff-lesson-preflight: the 154 build's failures and the telemetry-off prefs), `fieldkit kernel-preflight --script BUILD.sh --version X.Y.Z` (card kernel-preflight: .deb names, patch registry, read-only vault; lessons in docs/KERNEL-LESSONS.md), `fieldkit net-webrtc-diag monitor|packets` (card net-webrtc-diag), `fieldkit size-dupfuncs FOLDER` (card size-dupfuncs: one function name in two files). The sorting of every script is in docs/SECOND-BRAIN-SCRIPTS.md.

## Scripts that did the same job with other values, as one tool (G9.3)

`fieldkit kerneltweak list | config TREE | install-files TREE --preview|--apply|--undo|--verify` (card kerneltweak):
the debian-kernel injector's 249 `.config` flags and the installer's 12 patched files as data, on any kernel source tree,
Windows or Linux; an old card id (`tb-debian-kernel-kernel-config-injector`) does what its script did, and the scripts
that do more (namer, make_patches, self-test) still run themselves. `fieldkit firefox oneshot capture | list | ID
--preview|--apply|--undo|--verify` (card firefox-oneshot): the one-shot Firefox source patches read without running
them; each one that only replaces text becomes data (private, in local/firefox/oneshot.yaml) and `--verify` says
whether the fix is still in the tree. Windows tweaks: `fieldkit wintweak` (skill fieldkit-win11).

## The lesson loop (G11.23)

`fieldkit ship preflight` (card ship-preflight, `fk preflight`): every static gate CI runs, here in seconds, before a push; `ship push` runs it first. `fieldkit ship watch` (card ship-watch, `fk ci-board`): main and every open PR from one poll per computer; a red main stops every push but `fix/main-*`. `fieldkit lessons record|check|rate` (card lessons-check, `fk lessons`): a CI signature seen twice must name a gate; the repeat-failure rate (target 0) is in `fieldkit review`. Evidence: docs/LESSONS.md.

`fieldkit dispatch` (card dispatch, `fk dispatch`, `fk enqueue PR`): the one merge dispatcher. A session runs `fk enqueue PR` and keeps working; only the dispatcher merges. It batches PRs of similar predicted CI time, stacks each batch on the one in flight, merges the highest green batch, bisects a red one and sends back only the culprit. `fk dispatch status PR` reads the board file, never GitHub. Design: docs/DISPATCH.md.
## Brevity codes (G11.34)

`fieldkit brevity sitrep|endex SESSION|all` (card brevity, `fk sitrep-of`, `fk endex`): a session's status and safe end read from disk, nobody woken. `fk hold` / `fk resume`: freeze and unfreeze push, merge and re-run.
`fieldkit override GATE --why "one sentence"` (card override, `fk override`, `fk overrides`): a workflow gate that is wrong here (a bug, an owner-approved step) is passed once instead of stopping or looping; the use is logged and opens one repair of that gate. Hard lines are never passed (`fieldkit override gates`).
`fieldkit hub start|join|say|read|who|check|answer|status` (card hub, `fk hub`, `fk hub-read`): the agents' live net on the Gorilla Portable Network Hub, no radio (this computer and the cable only), ZERO operating, `#main` plus private lines, HMAC-signed members, readers pull the lines after their cursor; `zero send` is bridged to it and wakes nobody. People use the Hub window, agents use `fk hub`: same channel, same log.

`fieldkit costguard` (card costguard, `fk wake-cost SESSION`, `fk retire-session SESSION`, `fk cap`): never wake a quiet session; a costly wake is refused and a fresh small job takes it; optional spend caps, off by default. Design: docs/COSTGUARD.md.

## Tools by command (written by `fk integrate`)

`fieldkit audio` `fieldkit catchup` `fieldkit code-review` `fieldkit code-review-doctor` `fieldkit core-doctor`
`fieldkit cost` `fieldkit debian-kernel-project` `fieldkit dual-track-cleanup` `fieldkit dual-track-code-render`
`fieldkit dual-track-generator` `fieldkit dual-track-precheck` `fieldkit dual-track-release-prep`
`fieldkit dual-track-release-render` `fieldkit dual-track-session-prep` `fieldkit dual-track-session-render`
`fieldkit explain` `fieldkit fk-aliases` `fieldkit flaky` `fieldkit gpudecode` `fieldkit harvest` `fieldkit hdmi`
`fieldkit hdmi-tv-wake` `fieldkit heal-round` `fieldkit ideas` `fieldkit install-ps1` `fieldkit install-sh`
`fieldkit inventory` `fieldkit laptop` `fieldkit lifecycle` `fieldkit linkcheck` `fieldkit longpath`
`fieldkit metrics` `fieldkit model-eval` `fieldkit model-eval-grade` `fieldkit rental-inventory-photos` `fieldkit platform-check`
`fieldkit refcheck` `fieldkit release-cycle` `fieldkit repro` `fieldkit searchfox` `fieldkit searchfox-blast-radius`
`fieldkit searchfox-deps` `fieldkit searchfox-file` `fieldkit searchfox-includers` `fieldkit searchfox-map`
`fieldkit searchfox-svg-keeplist` `fieldkit searchfox-symbol` `fieldkit sensors-gorilla` `fieldkit snapshot`
`fieldkit speaker-loudness-fix` `fieldkit speaker-loudness-status` `fieldkit teach` `fieldkit terminal`
`fieldkit thermal-profile-daemon` `fieldkit toolrouter` `fieldkit update` `fieldkit version-sync` `fieldkit videokit`
`fieldkit watchdog` `fieldkit wifi` `fieldkit wintrace`
## Stand-alone kits

`fieldkit kit` lists them; `fieldkit kit NAME --help` shows one kit's options.

- `fk json-check` = `fieldkit kit validate-json`: check that every JSON file in a folder parses
- `fk pwsh-check` = `fieldkit kit validate-pwsh`: syntax-check every PowerShell script in a folder
- `fk mojibake` = `fieldkit kit sweep-encoding`: find text files with broken characters
- `fk backup-fresh` = `fieldkit kit preflight-backup`: is there a fresh backup of this file or folder?
- `fk safe-replace` = `fieldkit kit blast-radius`: replace a file only if the change is small
- `fk same-files` = `fieldkit kit duplicate-report`: find files with identical content
- `fk fix-citations` = `fieldkit kit citation-fixer`: turn local Microsoft Learn paths into real web addresses
- `fk ms-docs` = `fieldkit kit msdocs`: keep an offline copy of Microsoft Learn pages up to date
- `fk prompt-cost` = `fieldkit kit prompt-audit`: what written instructions cost and where they contradict
- `fk token-count` = `fieldkit kit prompt-tokens`: count the tokens in a text or file
- `fk tool-manners` = `fieldkit kit tool-discipline-benchmark`: does a model use tools only when asked?
- `fk no-index` = `fieldkit kit markdir-ignore`: tell search tools to skip one folder, and prove it
- `fk tools-missing` = `fieldkit kit env-bootstrap`: list and install missing command-line tools
- `fk net-triage` = `fieldkit kit nettriage`: why is the internet not working? (Windows)
- `fk wifi-radios` = `fieldkit kit wifiradios`: which wifi radios are here and what each really is
- `fk admin-run` = `fieldkit kit elevate`: run an admin script with one Yes from the person (Windows)
- `fk go-hang` = `fieldkit kit gohang`: find the Go test package that hangs
- `fk tv` = `fieldkit kit hdmi-harness`: diagnose and connect an HDMI TV (Windows)
- `fk gh` = `fieldkit gh` (card gh): GitHub sitrep, runners and queue
- `fk black-theme` = `fieldkit kit black-gorilla-theme`: a pure black, high-contrast desktop theme (Linux)
- `fieldkit undo` (`fk undo`): last 10 actions, a number takes one back
- `fieldkit timers` (`fk timers`): every stop that reads a clock, with its proof or limit.

## From the SECOND.BRAIN data (G9.18)

`fieldkit uk-data tables [WORDS] | find POSTCODE-OR-PLACE-OR-CODE | get TABLE [--where COL=VAL]` (card uk-data, short name `fk uk-data`): the owner's UK open-data file (ONS postcodes, TfL, Ofcom, area codes), read-only; every answer names its table, publisher and licence. The file stays local: `FIELDKIT_UK_DB` or `{"brain": {"uk_db": FILE}}` in fieldkit.local.json.

`fieldkit brain search WORDS | recall WORDS | write lesson --title T --problem P --solution S | rebuild [--dry-run]` (card brain, G9.20, G9.21): the owner's SECOND.BRAIN concepts on Windows and Linux. `search` is SQLite FTS5 and always works; `recall` needs chromadb, which the tool never installs (it says so and points to `search`). Data stays local: `FIELDKIT_BRAIN_DIR` or `{"brain": {"root": FOLDER}}` in fieldkit.local.json.
