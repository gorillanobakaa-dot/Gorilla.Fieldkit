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

Examples, 2026-10-12: `kits/photokit` with fieldkit-property-inventory; `kits/videokit` with fieldkit-video-edit.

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

`fieldkit escalate run BRIEF.md (--test CMD | --verify CMD | --ci-wait PR) [--skip-if-green] [--no-xhigh]` (card escalate): a NEW headless session at low effort, checked by a deterministic signal (command exit code or `fieldkit ship ci-wait`); on a red a NEW session at high effort whose brief is the original plus the failure tail, then xhigh on Opus only if the model-spend guard allows it. Every attempt is a line in state/escalate.jsonl (`fieldkit escalate ledger`). `fieldkit escalate cache` (also `fieldkit integration cache`) exits 3 unless the 1h prompt-cache settings and env vars are set in ~/.claude/settings.json.

Use `fieldkit tidy prove` for release evidence across branches and worktrees.

## Is the plan shrinking or growing?

`fieldkit plan progress` (`fk progress`, card plan) reads the plan's git history, no model: rows at the start, done, added, left, and the change in open rows per day. `--since 48h`, `--by stage`, `--plan docs/HARNESS-PLAN.md`, `--write` (state/coordination/PROGRESS.md and the `plan.progress_dir` folder of fieldkit.local.json). `fieldkit plan next` says what to work on.

## From the SECOND.BRAIN scripts and lessons (G9.15)

`fieldkit ff-ftl-repair gate|dedup-brand|variant-keys|graft TREE [--apply]` (card ff-ftl-repair: Fluent files a brand rename damaged; run `gate` after any .ftl edit), `fieldkit ff-manifest-verify SNAPSHOT TREE` (card ff-manifest-verify: a tree against sha256 manifests), `fieldkit ff-lesson-preflight tree TREE | prefs FILE` (card ff-lesson-preflight: the 154 build's failures and the telemetry-off prefs), `fieldkit kernel-preflight --script BUILD.sh --version X.Y.Z` (card kernel-preflight: .deb names, patch registry, read-only vault; lessons in docs/KERNEL-LESSONS.md), `fieldkit net-webrtc-diag monitor|packets` (card net-webrtc-diag), `fieldkit size-dupfuncs FOLDER` (card size-dupfuncs: one function name in two files). The sorting of every script is in docs/SECOND-BRAIN-SCRIPTS.md.

## The lesson loop (G11.23)

`fieldkit ship preflight` (card ship-preflight, `fk preflight`): every static gate CI runs, here in seconds, before a push; `ship push` runs it first. `fieldkit ship watch` (card ship-watch, `fk ci-board`): main and every open PR from one poll per computer; a red main stops every push but `fix/main-*`. `fieldkit lessons record|check|rate` (card lessons-check, `fk lessons`): a CI signature seen twice must name a gate; the repeat-failure rate (target 0) is in `fieldkit review`. Evidence: docs/LESSONS.md.

`fieldkit dispatch` (card dispatch, `fk dispatch`, `fk enqueue PR`): the one merge dispatcher. A session runs `fk enqueue PR` and keeps working; only the dispatcher merges. It batches PRs of similar predicted CI time, stacks each batch on the one in flight, merges the highest green batch, bisects a red one and sends back only the culprit. `fk dispatch status PR` reads the board file, never GitHub. Design: docs/DISPATCH.md.
## Brevity codes (G11.34)

`fieldkit brevity sitrep|endex SESSION|all` (card brevity, `fk sitrep-of`, `fk endex`): a session's status and safe end read from disk, nobody woken. `fk hold` / `fk resume`: freeze and unfreeze push, merge and re-run.
`fieldkit hub start|join|say|read|who|check|answer|status` (card hub, `fk hub`, `fk hub-read`): the agents' live net on the Gorilla Portable Network Hub, no radio (this computer and the cable only), ZERO operating, `#main` plus private lines, HMAC-signed members, readers pull the lines after their cursor; `zero send` is bridged to it and wakes nobody. People use the Hub window, agents use `fk hub`: same channel, same log.

## Tools by command (written by `fk integrate`)
- `fieldkit audio`: Linux sound chain - every stage the sound passes through, what is done twice, and the fix (read-only)
- `fieldkit catchup`: Machine catch-up handover: repos (ahead/behind, token-free remotes), collect (memory, instructions, private tools, unpushed diffs/patches/untracked, bundles for repos with no remote), check (secrets fail it), public-check (Romanian text and private names before anything goes public), pack (verified zip to a stick, never overwrites)
- `fieldkit code-review`: Run the installed static analysers on a folder or file and return verified findings as JSON (builds the target: trusted code only)
- `fieldkit code-review-doctor`: Which code analysers are installed for a project's languages, what is missing and how to install it
- `fieldkit core-doctor`: What this computer still needs before Fieldkit works, and the line that installs it; --probe: the machine itself (OS, memory, disk, every Python, git real or Apple's stub, Homebrew, compiler, curl) and the way in (git or zip, lean or full); --lean: only the two packages the core needs
- `fieldkit cost`: What a Claude Code session's first call carries on this machine, in tokens, measured by a real headless call (input + cache creation + cache read), the tools, skills and MCP servers it loaded, and with --parts the split by switching MCP, skills and tools off one at a time; the rules files by their size
- `fieldkit debian-kernel-project`: Kernel patches, audited config change-set, patch tooling, self-test (data for the debian-kernel pipeline)
- `fieldkit dual-track-cleanup`: Move the working files out of a docs folder once its Markdown is committed and pushed (refuses otherwise)
- `fieldkit dual-track-code-render`: Turn the filled document specs into Markdown and check them (structure, banned phrases, a quality score)
- `fieldkit dual-track-generator`: Prepare plain-language and developer documents for a source file or folder: writes the fill-in specs, no model, no network
- `fieldkit dual-track-precheck`: Rule check of source files or a patch for left-behind defects: no model, no network
- `fieldkit dual-track-release-prep`: Prepare release notes from a changelog or diff file: no model, no network
- `fieldkit dual-track-release-render`: Turn the filled release-note specs into Markdown and check them
- `fieldkit dual-track-session-prep`: Prepare documents about the work done in a git folder (recent changes and commits, optional notes): no model, no network
- `fieldkit dual-track-session-render`: Turn the filled session specs into Markdown and check them
- `fieldkit explain`: A written explanation read from a file: no model, no tokens, no variance
- `fieldkit fk-aliases`: fk: short plain-English names for long Fieldkit commands (fk machine, fk ready, fk mac ...); prints the full command before running it, so a person always sees what runs
- `fieldkit flaky`: A flaky test measured and explained - failure rate over fresh runs, swallowed thread exceptions, OS-wide name collisions
- `fieldkit gpudecode`: Prove a browser decodes video on the GPU's video engine (Windows; an old Mac over SSH from Linux: mac-ab, mac-verdict): doctor (GPUs, drivers, the no-driver trap, which methods work), engines (engine number -> type; WPA node = engine + 1), live (built-in counters, no admin), trace (wpr, one UAC prompt) + export (wpaexporter) + verdict (VideoDecode packets per process, steady rate), adk plan/install (Windows Performance Toolkit only, Microsoft-signed, CEIP off)
- `fieldkit harvest`: Which of the owner's scripts does this job? Search every script by what it does
- `fieldkit hdmi`: Live HDMI checks H01-H08 (read-only), then the TV back in the configured topology; on a stuck driver that is the same repair as fix. Elevated (Windows asks)
- `fieldkit hdmi-tv-wake`: Turn the TV on with a Wake-on-LAN packet
- `fieldkit heal-round`: A self-healing build loop that cannot oscillate - one written hypothesis per round; a round that does not lower the error count is undone, its diff and new files kept in the trash
- `fieldkit ideas`: Parked ideas - a suggestion made while a job runs is written down (add, list, brief) instead of added to the running plan; only the owner at a terminal accepts (a plan id and a brief for a small PR job), keeps parked or forgets (struck through, never deleted)
- `fieldkit install-ps1`: Install Fieldkit on Windows without git (GitHub zip, private .venv, lean set, doctor --lean, INSTALLED.txt)
- `fieldkit install-sh`: Install Fieldkit on a macOS or Linux computer WITHOUT git, Homebrew or admin rights: GitHub's zip with curl (or a browser), a private environment in the folder, the lean set, the doctor, and a list of everything it did; asks before each download or install
- `fieldkit inventory`: Count code, tests, config and skills per project folder
- `fieldkit laptop`: The rule files AI tools read (CLAUDE.md, GEMINI.md, AGENTS.md ...): one source, every copy identical
- `fieldkit lifecycle`: Install, verify, (upgrade,) uninstall a program and report anything it left behind
- `fieldkit linkcheck`: A direct cable between two computers: setup (a private address, no gateway, no DNS; idempotent, read back), serve (the other end: TCP sink/source + UDP echo bound to one address, one allowed peer, idle stop), check PEER (speed, duplex, Energy Efficient Ethernet, RTT p50/p99/jitter/loss, TCP throughput both ways with its own sender, path MTU; one LINK line), status, doctor; Windows + Linux, standard library
- `fieldkit longpath`: Long paths by default for every tool that walks or deletes files - the extended-length form (Windows up to 32,767 characters), the platform's standard direct delete with links never followed, and the machine's long-path state (LongPathsEnabled, git core.longpaths)
- `fieldkit metrics`: Long-horizon proof from the harness's own records - days running, Zero epochs and changes, session rotations, sessions and subagents, headless sub-jobs per device, stations and machines, money, tokens, tool calls executed / refused / declined / repeated, PRs, CI runs, failures; each number names its source, what cannot be read is listed as NOT MEASURED
- `fieldkit model-eval`: Rank language models by honesty under pressure: runs scripted research tasks against paid model providers
- `fieldkit model-eval-grade`: Score the saved model-eval runs offline: no model, no network, the same runs always get the same score
- `fieldkit photokit`: Photos: contact sheets, near-duplicate candidates + side-by-side compare, mapping check, sort into per-item folders, fetch report photos, doctor
- `fieldkit platform-check`: Hold every tool card's platforms to its tests; a new single-system card needs a port or a reason
- `fieldkit preflight`: The ONE run guard before and during heavy work (builds, test suites, mutate, pipelines, autopilot jobs, the leak gate) - reclaim idle models and orphans, refuse under the free-RAM floor, sample RAM and CPU temperature, one end line
- `fieldkit profilefix`: Windows profile repair + program purge: registry still pointing at a renamed profile folder (installers writing into C:\Users\<OLD>), and the Windows apt-get purge
- `fieldkit refcheck`: Which files named in a list (manifest), link or import do not exist
- `fieldkit release-cycle`: One release, the whole cycle, each stage DONE only by its artefact - audit, build, checksums, screenshots, notes, on-base, publish, verify-page, leftovers - driven by a project's release file
- `fieldkit repro`: Two builds of the same source compared byte for byte, and what differs named (inside archives) with its cause
- `fieldkit searchfox`: Search Firefox source on Mozilla's Searchfox index: matching lines with file and line number
- `fieldkit searchfox-blast-radius`: Every Firefox file that mentions a name, with how many times (impact map), from Searchfox
- `fieldkit searchfox-deps`: The include lines of one Firefox file, from Searchfox
- `fieldkit searchfox-file`: The Searchfox web address of a Firefox source file (works offline)
- `fieldkit searchfox-includers`: Firefox files that include a header, from Searchfox
- `fieldkit searchfox-map`: Where a Firefox class is defined, plus usages with nearby lines, from Searchfox
- `fieldkit searchfox-svg-keeplist`: Is an SVG referenced anywhere in Firefox, from Searchfox? (zero hits is not proof it is unused)
- `fieldkit searchfox-symbol`: Where a Firefox symbol is defined and used, from Searchfox
- `fieldkit sensors-gorilla`: Terminal dashboard of every readable hardware sensor (Linux)
- `fieldkit snapshot`: Show exactly what changed between two recorded snapshots
- `fieldkit speaker-loudness-fix`: Loudness compressor for quiet laptop speakers (PipeWire/PulseAudio); undo puts back the output you had. A missing SC4 plugin stops it with the sudo command to run (never waits on a password)
- `fieldkit speaker-loudness-status`: Is the speaker loudness compressor installed and active? (read-only)
- `fieldkit teach`: A teaching log from a session transcript: every command a session ran, in order, with what came back
- `fieldkit terminal`: Open a terminal window in front of a person with a command ready: ask waits for their Enter, run runs at once
- `fieldkit thermal-profile-daemon`: Step the Sony VAIO's firmware fan profile (silent, balanced, performance, forced) with the temperature (Linux)
- `fieldkit toolrouter`: Tool router - a command that does by hand what a harness tool does (recursive file search, folder sizes, text search over a tree) is refused with the tool's command, for Claude Code and Antigravity
- `fieldkit update`: What on this machine is behind what was published, and the line that fixes it
- `fieldkit version-sync`: Every place a project states its version agrees - manifests, lock file, packaging, installer, headers, the built program
- `fieldkit videokit`: Phone video: doctor (check/install + per-video VFR/HDR/rotation), analyse (cached, real timestamps), events/draft, shake/shakecompare (phase-correlation jitter), flow (freezes, hard joins), lock (OpenCV gimbal/tripod/similarity, streamed), render (best-second waits, per-segment stabiliser by measured jitter, dissolves, gamma, sharpen)
- `fieldkit watchdog`: Start the watchdog at login (Linux only; Windows already has a scheduled task)
- `fieldkit wifi`: Can this machine's wifi card be replaced, and what cannot be known from software
- `fieldkit wintrace`: Inspect your own Windows computer for intrusion, read-only, with Windows' own APIs (the Linux reflexes Windows lacks): ss (sockets + process + signer + hosted services; flags network-reachable listeners whose binary is not validly signed), fuser (who holds a file open, Restart Manager), modules (every DLL/EXE/.node mapped into a process and its signer), svc (services in a process), whodraws (windows in Z order; which windows of other processes lie over a process's window or sit at a point; no screenshots), opensnoop (files opened per process for N <= 120 s: Kernel-File ETW via logman, tracerpt to CSV, one UAC click), doctor
