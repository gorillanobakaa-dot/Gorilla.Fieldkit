## What this is

Fieldkit is a toolbox that runs on your own computer and does the repeatable parts of software work. Version v0.10.26 ships the unified Antigravity Harness (`list`, `archive`, `delete --backup`, `pin`, `audit`, `skills`, `export`, `dispatch`, `sweep`, `mark-superseded`, `watchdog`), visible `[SUPERSEDED -> ...]` rotation markers and inline successor handover notices in rotated Antigravity sessions, fresh zero-context IDE side sessions (`--side` / `--replace`), and cross-language Windows no-console spawn enforcement (`DETACHED_PROCESS` in Rust crates, Python/Rust/Go gate, and hardened `hog consoles`).

## Should you download it?

Download it if you manage Antigravity IDE sessions from the command line, want rotated sessions clearly marked `[SUPERSEDED -> ...]` with a visible pointer to their active successor instead of going silently idle, or want Windows background tools (`gorilla-tidy`, `gorilla-audit`, `agy-tools`) and `hog consoles` hardened against stray console windows.

## Why this matters

Rotated Antigravity sessions no longer sit in the left sidebar looking active while silently dropping follow-up prompts: they are unpinned, visibly renamed `[SUPERSEDED -> #NN HH:MM]`, and display an inline message naming the successor session without auto-archiving so you can still review them. On Windows, Rust helper tools and the cross-language no-console gate prevent background child processes from flashing or leaking console windows.

---
# In plain language: everything in this release

This is the complete explanation, not a summary of one. Nothing below is behind a link.

<!-- plain-language track: in full, on this page -->

### Why this release exists

Managing multiple Antigravity IDE sessions by hand left rotated sessions sitting in the left sidebar under their original titles, making it hard to tell which conversation was active and which had already handed over its work. At the same time, Windows background tools needed stronger protection against flashing console windows and orphaned shell processes. Fieldkit v0.10.26 combines three merged pull requests (PR #821, PR #822, and PR #823) into one release that unifies Antigravity session administration, marks rotated sessions visibly without deleting or hiding them, adds zero-context side sessions, and enforces Windows no-console child process rules across Python, Rust, and Go.

### What you will notice

**Unified Antigravity Harness and visible superseded markers (PR #823)**
- Before: Listing, archiving, pinning, exporting, sweeping, or auditing Antigravity IDE sidebar sessions required ad-hoc calls, and rotated sessions stayed pinned under their original title.
- After:  The `fieldkit antigravity` command provides `list`, `archive`, `delete --confirm --backup`, `pin`, `audit`, `skills`, `export`, `dispatch`, `sweep`, `mark-superseded`, and `watchdog`. On rotation, the predecessor session is unpinned and renamed `[SUPERSEDED -> <successor>] <old title>` while remaining visible in the sidebar so you can still review it.
- Affects: Anyone managing Antigravity IDE sessions on Windows, Linux, or macOS.

**Fresh zero-context IDE side sessions (`--side` and `--replace`, PR #822)**
- Before: Opening a clean side session in the Antigravity IDE sidebar or retiring a full-context session required manual UI clicks.
- After:  Running `fieldkit antigravity start-session --side` opens one or more fresh zero-context sidebar sessions without rotating your current session, and `--replace` retires old inactive sessions (archiving by default, or deleting with `--delete-old`).
- Affects: Users who run parallel tasks in Antigravity IDE and want clean sessions with zero carried-over context.

**Cross-language no-console gate and `hog consoles` hardening (PR #821)**
- Before: Windows Rust helper tools (`gorilla-tidy`, `gorilla-audit`, `agy-tools`) and background shells could still flash visible console windows or leave orphaned `powershell`, `pwsh`, or `cmd` processes behind.
- After:  Rust child spawns use `DETACHED_PROCESS` with `CREATE_NO_WINDOW` fallback for shell and shim calls plus null standard input, `fieldkit/no_console.py` scans Python, Rust, and Go codebases for bare console spawns, and `fieldkit hog consoles` detects and reaps flood and orphan shell processes.
- Affects: Windows users running Fieldkit background helpers and automated builds.

### Deliberately not done

- **Auto-archiving rotated Antigravity sessions** — Rotated sessions stay unpinned and visibly renamed `[SUPERSEDED -> ...]` in the sidebar so you can inspect their history and archive them yourself when ready.
- **Opening the Antigravity bridge to non-loopback network addresses** — ConversationService calls remain restricted to loopback (`127.0.0.1` / `::1`) to prevent remote access to local sessions.

### Privacy and security

Fieldkit runs locally on your computer and sends zero telemetry, analytics, or crash reports. All Antigravity `ConversationService` requests validate loopback addresses (`127.0.0.1` or `::1`) fail-closed and never log or write `ANTIGRAVITY_CSRF_TOKEN` to disk. Before release, the repository passes `fieldkit privacy scan` with zero personal data findings.

### How to install

**Before you start:**
- A computer running Windows 10/11, Linux, or macOS with Python 3.11 or newer installed.
- Git installed (or the release source archive downloaded from GitHub).

**Step 1:** Open a terminal (PowerShell on Windows, Terminal on Linux or macOS) and move into your Fieldkit folder, or clone it if this is a new install.
```
git clone https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit.git Fieldkit
cd Fieldkit
```
✓ The prompt shows you are inside the `Fieldkit` folder and `git status` completes with zero errors.

**Step 2:** Fetch tags and check out release `v0.10.26`.
```
git fetch --tags origin
git checkout v0.10.26
```
✓ Git confirms HEAD is at tag `v0.10.26`.

**Step 3:** Verify that Fieldkit loads cleanly and reports version `0.10.26`.
```
python -m fieldkit --version
```
✓ The command prints `0.10.26` and exits with status 0.

**Step 4:** Check your machine prerequisites and installed tools.
```
python -m fieldkit doctor
```
✓ Doctor lists the checked dependencies and prints zero blocking errors.

**To go back:** To return to the previous release, run `git checkout v0.10.25` inside your `Fieldkit` folder.

### If something goes wrong

**`fieldkit antigravity list` reports that `ANTIGRAVITY_LS_ADDRESS` or `ANTIGRAVITY_CSRF_TOKEN` is missing.**
The Antigravity IDE language server environment variables are only exported inside an Antigravity IDE session shell.
What to do: Run the command from inside an Antigravity IDE terminal or pass `--surface cli` for `start-session`.
Status: Expected behavior by design.

**`fieldkit hog consoles` reports flood or orphan shells on Windows.**
A background script or older tool spawned a detached shell that stayed alive without a parent process.
What to do: Run `python -m fieldkit hog consoles` to inspect the list, then run `python -m fieldkit hog consoles --reap` to clean up verified orphan shells.
Status: Handled in v0.10.26.

### Common questions

**Q: Does marking a session as `[SUPERSEDED -> ...]` delete my chat history?**
A: No. Fieldkit only renames the sidebar title, unpins the old session, and adds the `superseded` tag. Your full transcript stays intact until you choose to archive or delete it.

**Q: Do I need Rust installed to use Fieldkit v0.10.26?**
A: Only if you rebuild the optional Rust helper crates (`gorilla-tidy`, `gorilla-audit`, `agy-tools`) with `fieldkit emerge`. All Python Fieldkit commands work with Python alone.

### Bottom line

Upgrade to Fieldkit v0.10.26 if you manage Antigravity IDE sessions from the command line, want rotated sessions visibly labeled instead of looking active, or run Windows background helpers and want console-window flashes prevented.

### Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Fieldkit v0.10.26 combines PR #821, PR #822, and PR #823 into one release | 📄 stated in input | Merge pull request #823, Merge pull request #822, and release v0.10.26 commit history between v0.10.25 and v0.10.26 |
| Unpinning and renaming rotated sessions without auto-archiving improves reviewability for users | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*

---

<!-- tools:begin (generated from fieldkit/desk/tools.yaml) -->
# Every tool in this release (521)

Each line is one tool: the command you type, what it does, and the systems it runs on. This list is made from the tool cards, so nothing the release carries is left off it.

| command | what it does | runs on |
|---|---|---|
| `fieldkit academic accessed` | Stamp a web source with today's date (once), in the profile's style and language | windows, linux |
| `fieldkit academic brief` | Read the assignment brief: type, word count, module, learning outcomes, AI rules and hidden AI instructions | windows, linux |
| `fieldkit academic build` | A finished Word document, slide deck or poster from the draft, in the country's layout | windows, linux |
| `fieldkit academic check` | Every pre-submission check in order, one verdict and the first fix; the work delivered only when it passes | windows, linux |
| `fieldkit academic countries` | The seven countries a student can study in, and what each sets (style, page, plagiarism tool) | windows, linux |
| `fieldkit academic dashes` | Long dashes in the work, where the country counts them against the student | windows, linux |
| `fieldkit academic date` | The submission date the brief or a deadline note states (a suggestion: setup still asks the dates) | windows, linux |
| `fieldkit academic extract` | Read every study file in the assignment folder into the searchable library | windows, linux |
| `fieldkit academic finish` | A Word file written by hand: Student ID header, page numbers, page size, language, no author name | windows, linux |
| `fieldkit academic init` | Start a student's profile (asks the name and country when they are missing) | windows, linux |
| `fieldkit academic language` | Sentences in the wrong language, and British/American spelling | windows, linux |
| `fieldkit academic local` | Assignments in OneDrive/Dropbox/Google Drive copied onto this computer, proven, the cloud copy renamed (never deleted) | windows, linux |
| `fieldkit academic menu` | The numbered menu for a person at the keyboard (English or Romanian); an agent runs the commands instead | windows, linux |
| `fieldkit academic next` | Days left to the deadline or upload, and the student's one next step | windows, linux |
| `fieldkit academic plagiarism` | Runs of words copied from the study sources, quoted or not, before the upload | windows, linux |
| `fieldkit academic portfolio` | A portfolio draft (.md) as a finished Word document in the student's layout | windows, linux |
| `fieldkit academic preflight` | The academic tools proven by building real files and measuring them: PREFLIGHT OK or which rule broke | windows, linux |
| `fieldkit academic record` | The student's marks and what markers keep saying (each fault with the marker's own sentence) | windows, linux |
| `fieldkit academic refs` | Citations against the reference list: missing, unused, duplicates, order, quotations without a page | windows, linux |
| `fieldkit academic search` | Find words or a quoted phrase in the study materials, with the page or slide to cite | windows, linux |
| `fieldkit academic setup` | Set up an assignment folder: asks the deadline and the upload date, then writes the checklist, skeleton and template | windows, linux |
| `fieldkit academic shortcut` | A Fieldkit Academic shortcut on the desktop and in the Start menu that opens the menu (only its own removed) | windows, linux |
| `fieldkit academic structure` | The sections a document type asks for, present or missing (headings in any of six languages) | windows, linux |
| `fieldkit academic style` | Reference entries and citations in the shape the referencing style asks for | windows, linux |
| `fieldkit academic template` | A Word/PowerPoint template of a document type, headings in the work language | windows, linux |
| `fieldkit academic types` | The 32 academic document types, or one type's sections and word shares | windows, linux |
| `fieldkit academic words` | Assessed word count (no title, references or appendices) against a target +/-10% | windows, linux |
| `fieldkit accept` | Everyday-jobs acceptance suite for Gorilla OpenCode: see, delete, move a file, tail, find, grep, unzip, JSON, download, image convert, OCR, probe a video, run through gorilla-opencode -p with any model; the judge reads the disk, a false claim is a MISS, a missing program is SKIP; pass/miss per model and OS | windows, linux, darwin |
| `fieldkit admit` | One machine-wide gate for heavy jobs (the full suite, mutate, builds, go test): at most N at once on this computer, the rest queue and never ask anyone; a hot CPU is offered one slot fewer | windows, linux |
| `fieldkit agent-models` | Agent-model guard - Claude Code's Explore subagent kept on Haiku and general-purpose on Sonnet on every computer: ~/.claude/agents/explore.md and general-purpose.md checked byte for byte once at SessionStart (reported, never rewritten by the hook), put back from the template by doctor --install when it is missing, switched to another model, altered or shadowed by a second definition, and an audit of the model every subagent really ran on | windows, linux, darwin |
| `fieldkit agents` | Two-way agent bridge in Economy mode (ask, doctor, SSH fallback) | windows, linux |
| `fieldkit antigravity` | Antigravity Harness: talk to Antigravity coding sessions via `fieldkit antigravity` (sessions, send, stream, listen, station, bind-check); replies are fenced as untrusted data, and the bridge only ever binds loopback or the cable (Windows and Linux) | windows, linux, darwin |
| `fieldkit antigravity check` | Antigravity Harness: validate an agent config file (hooks.json, mcp_config.json, a plugin folder, skills.json) via `fieldkit antigravity check` with the Rust agy-tools | windows, linux |
| `fieldkit antigravity doors` | Antigravity Harness: list every MCP server the Claude, Codex, Gemini and Antigravity configs can start or reach via `fieldkit antigravity doors` (remote URLs, legacy /sse, plain http, missing binaries) | windows, linux |
| `fieldkit antigravity` | Antigravity Harness (IDE + agy CLI) via `fieldkit antigravity`: list, archive, delete (--confirm --backup), pin, audit Economy bloat with customization:// links, park/unpark user skills, export Markdown, dispatch briefs to coding agents locally or --on peer, sweep idle 300k/stale sessions, and watchdog silent pinned sessions | windows, linux, darwin |
| `fieldkit antigravity migrate-workflows` | Migrate .agent/workflows to .agents/skills with preview, apply, verify and undo; undo moves files aside, nothing is deleted | windows, linux |
| `fieldkit antigravity start-session` | Antigravity Harness: launch visible Antigravity IDE left-sidebar sessions via `fieldkit antigravity start-session` (atomic 300k rotation handover OR fresh 0-context --side sessions and --replace repurposing of old inactive sessions) or visible agy CLI window | windows, linux, darwin |
| `fieldkit app` | Find and start any program by name on Windows, Linux and macOS - every match with path, version, how found (PATH, running process, App Paths, Uninstall keys, Start Menu shortcuts, Store apps / .desktop files, flatpak, snap / mdfind, application bundles) and whether it runs now; start it detached the way the OS does (CreateProcess/ShellExecute, gtk-launch/gio, open -a), the new PID verified after 3 s; never elevated, ambiguous names listed and never guessed | windows, linux, darwin |
| `fieldkit appcapture` | Capture a desktop app's REAL requests through a local proxy (HTTPS_PROXY + CA bundle, restart by PID), list endpoints, show bodies with tokens redacted - observe the real client before writing any client code | linux, windows |
| `fieldkit autoaccept` | Auto-accept (I-04) - a unit of work of any kind (a port, a build stage, an essay section) is accepted by the harness itself when every deterministic check passes AND an independent reviewer model on a higher ladder rung than the author says yes; policy switch auto_accept.enabled in fieldkit/lifecycle/autoaccept.yaml; every acceptance journaled with both models, the evidence and a rewind line, listed for the owner's after-the-fact review | windows, linux |
| `fieldkit autopilot` | Unattended agent runs (Claude Code, Antigravity, agy, Codex, Gorilla OpenCode) with specific model and thinking level, held by hard lines, quota guards and no credential | windows, linux |
| `fieldkit build-harness about-pages` | Every about: page of a copy of the installed build opened, read and judged; compared with the last other build | windows, linux |
| `fieldkit build-harness about-registry` | Every about: page the source can register (tree and pristine), what the newest build registered, the owner's verdict | windows, linux |
| `fieldkit build-harness accept` | The owner accepts waiting adapted ports in one go (applied, judged by meaning, checkpointed) | windows, linux |
| `fieldkit build-harness api-drift` | Upstream API changes (build/api-drift/firefox.yaml) found in the ported C/C++ files; --apply fixes them | windows, linux |
| `fieldkit build-harness approve` | The owner approves the planned steps of a task (nothing runs before this) | windows, linux |
| `fieldkit build-harness archive-gap` | Files the last archived (Linux-built) patch set changed that this port never touched | windows, linux |
| `fieldkit build-harness audit` | Audit the supervisor from the evidence - vault intact, owner settings untouched, journal hash chain, no answer keys | windows, linux |
| `fieldkit build-harness awake` | Keep the machine from idle-sleeping until a given process exits | windows, linux |
| `fieldkit build-harness binary-patches` | Every git binary patch of the set (pictures, icons) in the tree by hash; --apply restores the missing ones | windows, linux |
| `fieldkit build-harness brief` | One brief in full (brief show ID), or an owner-file-edit brief for a repo file (brief REPO PATH [--do SENTENCE]) | windows, linux |
| `fieldkit build-harness briefs` | Every open decision of a task as a full brief (decisions, deferred steps, owner edits, dispositions, claims) | windows, linux |
| `fieldkit build-harness build-gate` | Before the compile - every step done, final checks passed, no hand edits/skips/answer keys; records the tree | windows, linux |
| `fieldkit build-harness build-run` | The build loop on Windows - gate, owner's preflight, owner's build stage under watch, known stops fixed, package | windows |
| `fieldkit build-harness build-verify` | After the compile - tree unchanged since the gate, fresh real artifacts, pinned version, BuildID, about pages | windows, linux |
| `fieldkit build-harness calibrate` | Every check passes the known-good package and fails a copy broken the way it guards against | windows, linux |
| `fieldkit build-harness capture` | Network forensics of the built package on Windows and Linux - decrypted requests (mitm), DNS names, packets (admin on Windows; root or sudo -n and tcpdump on Linux) | linux, windows |
| `fieldkit build-harness carry` | Record that a hand step is already carried by named patches of the set (export-hand then skips it) | windows, linux |
| `fieldkit build-harness check-change` | The check after every source change - recorded, journal chain, UI rules, decisions, export-hand, replay | windows, linux |
| `fieldkit build-harness claims` | What the public patch set claims, held against the tree and the installed build (writes the audit report) | windows, linux |
| `fieldkit build-harness clip-check` | Is dialog text cut in the installed build? repeated, against stock Firefox of the same version | linux |
| `fieldkit build-harness companions` | A compile error naming a missing declaration -> its other half from the archived patch sets (dry-run with git) | windows, linux |
| `fieldkit build-harness compare` | Hold a task's result against a person-made result folder (the answer key), file by file | windows, linux |
| `fieldkit build-harness creep` | Excision creep - upstream files with new references to symbols Gorilla excised | windows, linux |
| `fieldkit build-harness decide` | The maintainer records the answer to a brief, in their own words (real terminal only) | windows, linux |
| `fieldkit build-harness decisions` | The maintainer's product decision register checked against the tree and the installed build | windows, linux |
| `fieldkit build-harness decode-test` | Does the installed browser decode video on the GPU's video engine (D-158-06)? measured, not assumed | linux |
| `fieldkit build-harness deferred` | Steps parked because what they change is gone upstream - list, explain one, or (owner) drop it | windows, linux |
| `fieldkit build-harness describe` | One step of a task in full words (the current step by default), for messages and window titles | windows, linux |
| `fieldkit build-harness drive` | Drive a task with a local model - one fresh Gorilla OpenCode run per job, until done or blocked | windows, linux |
| `fieldkit build-harness drop` | Drop whole patches from a running port as their author said, files back to pristine, kept patches re-applied | windows, linux |
| `fieldkit build-harness export-hand` | Hand-edit checkpoints of a task become patches in the owner's patch set (21.PORT.FIXES / 22.EGRESS.LOCKDOWN) | windows, linux |
| `fieldkit build-harness fluent-check` | Fluent (.ftl) strings of the ported tree checked - syntax, orphans, moved and missing messages | windows, linux |
| `fieldkit build-harness follow` | A window log's milestones as they are written; exits with the run's own exit code (124 at the timeout) | windows, linux |
| `fieldkit build-harness herald` | The spoken herald - say one sentence, or speak up while a run goes on (battery warnings, run finished) | windows, linux |
| `fieldkit build-harness hidden-pages-doc` | The hidden about: pages explained page by page (English public, Romanian private), rendered and checked | windows, linux |
| `fieldkit build-harness images` | Every picture packaged in the installed build - count, bytes, exact duplicates | windows, linux |
| `fieldkit build-harness install` | Install a verified build - backup of install and profiles, install, verify, startup caches cleared, icon cache rebuilt | windows, linux |
| `fieldkit build-harness latest` | The latest STABLE Firefox or kernel release and exactly where its source comes from | windows, linux |
| `fieldkit build-harness leakgate` | Run the leak gate on the task's built package - quiet machine, mitm, DNS and packet sensors, judged by policy | windows, linux |
| `fieldkit build-harness leakgate-approve` | The owner approves proposed allowlist entries (by id, default every *proposed*) - real terminal only | windows, linux |
| `fieldkit build-harness leakgate-baseline` | The owner saves the leak-gate baseline from a release PASS (or the first one), with decisions enforced and claims clean | windows, linux |
| `fieldkit build-harness leakgate-ci` | The Linux leak gate on a GitHub ubuntu runner (kernel with no veth) - pack the context here, run there, record the result here | windows, linux |
| `fieldkit build-harness leakgate-context` | Each host in the install's omni.ja with path:line and context, as disposition evidence | windows, linux |
| `fieldkit build-harness leakgate-dispositions` | The owner approves the newest proposed dispositions (blanket for approvable ones; KEY names an owner-decision one) | windows, linux |
| `fieldkit build-harness leakgate-proposal` | Reviewers' result rows -> proposed-dispositions-<label>.json (approval null) plus the owner's review document | windows, linux |
| `fieldkit build-harness leakgate-propose` | Propose allowlist entries from the newest gate run's events (nothing is approved) | windows, linux |
| `fieldkit build-harness leakgate-rejudge` | The same gate evidence judged again by the current judge and allowlist; updates the owner's result if it is that run | windows, linux |
| `fieldkit build-harness leakgate-scope` | What changed since the last passed gate, and whether any of it can reach the network (report only) | windows, linux |
| `fieldkit build-harness leakgate-selftest` | Can the leak gate run on this Linux machine (root, ip, nft, ...)? Changes nothing; needs no task | linux |
| `fieldkit build-harness leakgate-status` | Leak gate progress - runs started and captured, gate verdict, CPU since start | windows, linux |
| `fieldkit build-harness leakgate-summary` | A gate run scene by scene in plain words, for the release page | windows, linux |
| `fieldkit build-harness lessons` | Lessons recorded with hand ports that no harness rule covers yet (--all adds the ruled ones) | windows, linux |
| `fieldkit build-harness lists-refresh` | HSTS preload, key-pin and CT log lists from the upstream repository, taken only when pure data and fresher | windows, linux |
| `fieldkit build-harness log` | The last 40 journal events of a task | windows, linux |
| `fieldkit build-harness loss-audit` | Every line every Gorilla patch ever added (git history + patchset-* folders), counted in the ported tree | windows, linux |
| `fieldkit build-harness migrate` | Migration control - stages S0-S9, gates, SITREP, intents, intake, consistency, park/unpark tickets, preflight before compile | windows, linux |
| `fieldkit build-harness netbench` | Network benches B1-B5 against local servers through an emulated link (headless throwaway copy); or compare two results | windows, linux |
| `fieldkit build-harness next` | The next job packet of a task (runs the script steps before it, then hands out one model step) | windows, linux |
| `fieldkit build-harness platform-steps` | What to do on THIS operating system for the task, computed from the machine | windows, linux |
| `fieldkit build-harness post-install` | The proof rows of the installed build - profile, prefs, excised, startup, egress, adblock, leaks, decisions, UI ... | windows, linux |
| `fieldkit build-harness pref-bisect` | Which of our graphics pref changes costs dropped frames, by halving (isolated, measured) | linux |
| `fieldkit build-harness preflight` | What must be true before a job starts - stale git locks, disk, fan control, model server (PASS/FAIL rows) | windows, linux |
| `fieldkit build-harness probe` | Ask a throwaway copy of the installed build a question, or try a JS/CSS fix in it, without a build | windows, linux |
| `fieldkit build-harness probe-compare` | Two saved probe outputs (TOK\|... lines) compared - LOST, changed, now-set | windows, linux |
| `fieldkit build-harness profile-check` | Every profile and which version last ran it, every launcher and the profile it names, the menu cache | linux |
| `fieldkit build-harness profile-diff` | The same probe on a fresh profile and on a copy of the real profile; exit 3 when they differ | windows, linux |
| `fieldkit build-harness profile-fresh` | The person's data into a fresh profile, none of the old version's settings; lists user.js settings the build lacks | windows, linux |
| `fieldkit build-harness profile-keep` | Which profile holds the saved logins and which install opens it; FAIL when the install would open an empty one | windows, linux |
| `fieldkit build-harness proposals` | The adapted ports waiting for the owner, with why each was adapted | windows, linux |
| `fieldkit build-harness rebase-set` | Bring the patch set onto the new release - failing patches superseded, 23.REBASE.<major> generated (dry unless write=1) | windows, linux |
| `fieldkit build-harness record` | Record a person's edit as a task step (kind=privacy\|port), then check and export it at once (check-change) | windows, linux |
| `fieldkit build-harness release-check` | Is this build releasable? techniques, decisions --strict, replay, claims, post-install, leak gate, release docs | windows, linux |
| `fieldkit build-harness release-cover` | The release page names every decision made since the last release and fits GitHub's 125000-character limit | windows, linux |
| `fieldkit build-harness release-page` | Assemble RELEASE-BODY.md from a draft folder's PAGE.parts, then hold it to release-cover (every decision named, under GitHub's limit) | windows, linux |
| `fieldkit build-harness release-roundtrip` | Remove the installed browser, download the published .deb from GitHub, check, install and verify it | linux |
| `fieldkit build-harness release-shots` | The release page's pictures from the real screen, the installed build in a visible maximised window on a fresh profile (About, app menu, search-mode list, tab menu) | linux |
| `fieldkit build-harness repair` | Repair known port failures in the tree (dangling excision, moved member), each proven with node --check | windows, linux |
| `fieldkit build-harness replay` | The replay proof - the public patch set on pristine upstream must give exactly the compiled tree | windows, linux |
| `fieldkit build-harness report` | Recorder report of a whole model run - incidents from the session, journal and MCP logs | windows, linux |
| `fieldkit build-harness repro` | The binary reproduced - plan (reads only), --run a second build in another folder, --compare packages byte for byte | windows, linux |
| `fieldkit build-harness request` | A model asks the HARNESS to skip a step (nothing left to port) or retry a blocked check step (I-04); the next `build-harness next` decides it with the deterministic checks and an independent higher-rung reviewer, no owner click | windows, linux |
| `fieldkit build-harness rewind` | Undo a step that passed but is wrong - working copy reset to the checkpoint before it, later steps pending | windows, linux |
| `fieldkit build-harness runbook` | Run or show a runbook's steps under the build harness (so `window runbook run FILE` gets a window and keep-awake) | windows, linux |
| `fieldkit build-harness satellite` | Satellite mode judged on a copy - identity and scripts per level and per kind of site, call sites included | windows, linux |
| `fieldkit build-harness search-strip` | D-158-13 leftovers (other search engines' icons and wordmarks) in the source; --apply removes them | windows, linux |
| `fieldkit build-harness set-proof` | Pristine upstream + each platform's selection of the patch set must apply; excluded dependencies named | windows, linux |
| `fieldkit build-harness snapshot` | Capture the truth of a built tree against the pristine vault copy as a complete patch set (optional --prove) | windows, linux |
| `fieldkit build-harness start` | Plan a Firefox port task for the latest stable release (or a pinned one) and make it the current task | windows, linux |
| `fieldkit build-harness stats` | The task journal counted - builds, attempts, stops, hand edits, automation, installs, heat | windows, linux |
| `fieldkit build-harness status` | A task's step counts, checkpoints and current step | windows, linux |
| `fieldkit build-harness stops` | Every window run that did not pass, classified - the browser, the check or the machine - and false alarms per check | windows, linux |
| `fieldkit build-harness submit` | Check the current step's change in the working copy; pass = checkpoint, fail = change put back | windows, linux |
| `fieldkit build-harness symptom` | The tool already built and proven for a visible problem - the first command for a screenshot or complaint | windows, linux |
| `fieldkit build-harness techniques` | The ideas behind Gorilla's fixes - does each still hold in this tree? | windows, linux |
| `fieldkit build-harness timebombs` | Every date compiled into the tree that switches a protection off, judged against a date plus a margin (D-157-42) | windows, linux |
| `fieldkit build-harness truthbound` | Is every change the port made explained by the owner's 155 truth tree or a recorded step? | windows, linux |
| `fieldkit build-harness ui-check` | Prove what a user sees is readable and works - theme and UI rules, contrast, script errors, empty menus | windows, linux |
| `fieldkit build-harness unblock` | The owner unblocks a step - retry (fresh attempts), hand (a person ports it) or skip (owner at a real terminal) | windows, linux |
| `fieldkit build-harness vault` | The upstream vault - measure, fetch, verify, restore, restore-files, list untouched release sources | windows, linux |
| `fieldkit build-harness verify` | The verifier - what the tree really holds per hunk, false completions, stray edits, missing new files | windows, linux |
| `fieldkit build-harness visual` | Crisp icons and aligned pages - static rules on the tree, then a headless throwaway copy of the install | windows, linux |
| `fieldkit build-harness watch` | Live recorder - every incident of the model session and the task journal as it appears (Ctrl+C to stop) | windows, linux |
| `fieldkit build-harness weigh` | RAM and CPU per page - the installed build against the same build with a change (or another install) | windows, linux |
| `fieldkit build-harness whole-files` | Every NEW_FILES/REPLACE_FILES file of the patch set against the tree - missing or differing | windows, linux |
| `fieldkit build-harness window` | Run a build-harness command in its own visible window that outlives this session (screen-like), logged | windows, linux |
| `fieldkit build-harness withdraw` | Take back one waiting proposal with a reason (moved to proposals/withdrawn, step ends obsolete) | windows, linux |
| `fieldkit board` | Board rows - every finished session has its row in state/coordination/PLAN.md (plan R3): check counts sessions with a row / all for a day and lists each one without, add writes the row from the session's own transcript (title, id, branch, PRs, cost), no model | windows, linux, darwin |
| `fieldkit repair brace-parity-check` | C and C++ delimiter balance ({} () []) before a two-hour compile; comments, strings and preprocessor lines are blanked first; lexical only | windows, linux, darwin |
| `fieldkit canary` | Prove a CHECK can fail - each check on a planted input it must flag and a clean control it must pass; a second witness reads the artifact | windows, linux |
| `fieldkit capture` | Capture of the scripts, commands and procedures an agent makes or runs - on for a lesson (capture on --lesson WHY --for MINUTES) or for a whole build (fieldkit emerge run switches it on and off by itself, then distils), capture off --distill turns what was recorded into candidate tools (script + card + test) or agent-ledger lines with a reason; kept with context, failed attempts linked to their fix, found again by words | windows, linux |
| `fieldkit capture clean --json` | Inventory temporary folders and agent session stores, and preview capture scratch and transcript retention | windows, linux |
| `catchup` | Machine catch-up handover: repos (ahead/behind, token-free remotes), collect (memory, instructions, private tools, unpushed diffs/patches/untracked, bundles for repos with no remote), check (secrets fail it), public-check (Romanian text and private names before anything goes public), pack (verified zip to a stick, never overwrites) | windows, linux |
| `fieldkit ci` | Keep per-test CI durations as an artifact and show which durations the shard split uses | windows, linux, darwin |
| `fieldkit ciaudit` | Audit CI test selection and measure queue, active time and gaps between attempts | windows, linux, darwin |
| `fieldkit capture audit` | One read-only clean-slate audit of the configured scratch folders | windows, linux |
| `fieldkit cmd` | A command is checked before it is given - every fieldkit command in a text (a sudoers line, a brief, an inbox command, a doc, a bash -c, a PowerShell line) looked up in the LIVE argparse command tree (fieldkit/core/cmdtree.json, regenerated from every verb's own parser; a stale tree fails CI); exit 3 on an unknown verb or sub-verb with the closest real command (did you mean: fieldkit build-harness leakgate). The same lookup refuses an unknown verb in inbox add, task lint/start and the PreToolUse tool router, and scans docs, rules, skills, cards and generated unit lines in CI | windows, linux, darwin |
| `code-review` | Run the installed static analysers on a folder or file and return verified findings as JSON (builds the target: trusted code only) | windows, linux |
| `code-review-doctor` | Which code analysers are installed for a project's languages, what is missing and how to install it | windows, linux |
| `fieldkit compileonce` | Pre-compile every Python file in fieldkit/ and kits/ into validated .pyc bytecode ahead of time on Windows and Linux so tools never recompile on the fly on every start; check verifies zero missing, stale or syntax-broken bytecode files | windows, linux, darwin |
| `fieldkit.core.doctor` | What this computer still needs before Fieldkit works, and the line that installs it; --probe: the machine itself (OS, memory, disk, every Python, git real or Apple's stub, Homebrew, compiler, curl) and the way in (git or zip, lean or full); --lean: only the two packages the core needs | windows, linux |
| `fieldkit cost` | One daily cost line for the owner - a day's AI dollars on this machine (every agent session-cost measures), the most expensive session with its title and what it did (its Board row, else its first prompt), and both machines' total when the other machine's numbers came over the cable; and the report over a window: both machines per day and per source (Antigravity's Gemini priced too), the owner's real bill beside the API-equivalent | windows, linux, darwin |
| `fieldkit cost firstcall` | What a Claude Code session's first call carries on this machine, in tokens, measured by a real headless call (input + cache creation + cache read), the tools, skills and MCP servers it loaded, and with --parts the split by switching MCP, skills and tools off one at a time; the rules files by their size | windows, linux, darwin |
| `fieldkit repair cp1252-stdout-fix` | Windows cp1252 UnicodeEncodeError in a Python script: find text-mode open()/read_text()/write_text() calls with no encoding and the missing stdout UTF-8 setting; --apply adds exactly those arguments | windows, linux, darwin |
| `debian-kernel-project` | Kernel patches, audited config change-set, patch tooling, self-test (data for the debian-kernel pipeline) | linux |
| `fieldkit drift` | Does a committed generated file still match its generator? reports where they differ, never rewrites | windows, linux |
| `dual-track-cleanup` | Move the working files out of a docs folder once its Markdown is committed and pushed (refuses otherwise) | linux |
| `dual-track-code-render` | Turn the filled document specs into Markdown and check them (structure, banned phrases, a quality score) | windows, linux |
| `dual-track-generator` | Prepare plain-language and developer documents for a source file or folder: writes the fill-in specs, no model, no network | windows, linux |
| `dual-track-precheck` | Rule check of source files or a patch for left-behind defects: no model, no network | windows, linux |
| `dual-track-release-prep` | Prepare release notes from a changelog or diff file: no model, no network | windows, linux |
| `dual-track-release-render` | Turn the filled release-note specs into Markdown and check them | windows, linux |
| `dual-track-session-prep` | Prepare documents about the work done in a git folder (recent changes and commits, optional notes): no model, no network | windows, linux |
| `dual-track-session-render` | Turn the filled session specs into Markdown and check them | windows, linux |
| `fieldkit economy` | Deterministic agent economy enforcer (policy, check, apply, strip, restore, guard) | windows, linux |
| `fieldkit emerge` | Compile jobs like Gentoo's Portage, and better - one recipe per product (Firefox Windows, Firefox Debian, kernel, Gorilla OpenCode, gorilla-size), every stage content-addressed and skipped when its key was built and its outputs verify, offload to the other machine over the cable, test tiers (leak gate once per release), one fix-on-failure model run per attempt and zero on a green run, the inbox past the limit | windows, linux, darwin |
| `fieldkit escalate` | Cheapest session that passes - a job brief runs as a NEW headless session at low effort, a deterministic check (test command, verifier or ship ci-wait) decides, only a red starts a NEW high-effort session with the failure's last lines, then xhigh on Opus if the spend guard allows; every attempt a ledger line; plus the 1h prompt-cache settings check | windows, linux |
| `fieldkit eta` | How long will it take - from a plan, past runs, live progress or a timed trial on the same disk; never a guess | windows, linux |
| `fieldkit evidence check` | Check every claim of a research run: the output contract, cited-but-never-opened, snapshots, quotes | windows, linux |
| `fieldkit evidence fetch` | Fetch pages as evidence: kept by hash with their words, robots.txt obeyed, private addresses refused | windows, linux |
| `fieldkit evidence import` | A research run's findings file as records: one per lane, one per claim (tier or grade, URLs, quote) | windows, linux |
| `fieldkit repair evidence-macho-extract` | Mach-O binary (thin or universal): cpu, minimum macOS and loaded dylibs from the header alone; fails when it asks for newer than --max-minos (Mac 10.13 release check) | windows, linux, darwin |
| `fieldkit evidence render` | A checked research run as a report (.md, .docx, .pdf): unsupported claims first, every claim with its sources | windows, linux |
| `fieldkit evidence search` | Search a free scholarly or data API as JSON: OpenAlex, Crossref, Europe PMC, preprints, DOAJ, GDELT, World Bank, HDX, SEC and more | windows, linux |
| `fieldkit evidence show` | The latest snapshot of a URL: when, status, hash, and where its bytes and words are | windows, linux |
| `fieldkit evidence sources check` | Check the source registry as data: fields, access classes, grades, addresses | windows, linux |
| `fieldkit evidence sources find` | Find research sources in the 985-source registry: by words, category, free access and grade, best first | windows, linux |
| `fieldkit evidence sources probe` | Is each registry source still at its address? Fetches each one (robots.txt obeyed, paced), lists the dead | windows, linux |
| `fieldkit explain` | A written explanation read from a file: no model, no tokens, no variance | linux, darwin, windows, freebsd |
| `fieldkit audio` | Linux sound chain - every stage the sound passes through, what is done twice, and the fix (read-only) | linux |
| `fieldkit backup` | A complete, dated, verified zip of the Fieldkit folder into the owner's backup folder | windows, linux |
| `fieldkit backup remind` | How old the last backup copy on a USB stick is, and a reminder (aloud at most once a day) when it is due | windows, linux |
| `fieldkit backup usb` | Copy the newest backup to a USB stick and prove it there (never deletes, moves or overwrites anything on the stick) | windows, linux |
| `fieldkit cookbook` | The project registry and the deterministic project load: load a bounded brief (what the project is, where its cookbook and recipes are, the state, the next command) by project id or by cwd with no file search; list, show, and check every projects/*/project.yaml | windows, linux |
| `fieldkit cv` | Check a CV against fixed rules and the questions to ask; write UK CVs in English and Romanian | windows, linux |
| `fieldkit firefox` | The one Firefox cookbook for Linux (.deb), Windows and macOS 10.13: where each system stands, the one next step, the whole release chain, the handover package to Windows or the Mac (checked, SHA-256, sent over the cable or SSH), every port lesson and its rule | windows, linux |
| `fieldkit firmware check` | A device plugged in that does not work because its firmware is missing (USB Wi-Fi sticks, network cards), built-in kernel drivers included | linux |
| `fieldkit gtk-theme check` | A GTK theme that changes when a window loses focus, is scrambled after a login, or a theme fix that does not show on screen | linux |
| `fieldkit icons` | Sharp desktop icons - the icon cache (Windows/GTK/KDE), .ico frames and checks, crisp recoloured icons | windows, linux |
| `fieldkit icons cache` | Why the desktop icons are soft - the icon caches, their age and size (read-only; the fix is a person's --apply) | windows, linux |
| `fieldkit jobs` | UK job hunt - official APIs, scoring, application packs, tracking (never submits) | windows, linux |
| `fieldkit leftovers` | Leftovers on a Linux desktop (removed-not-purged packages, duplicate or dead login launchers, VM helpers on real hardware, dead menu entries and user services), shown first, cleaned on request, undoable | linux |
| `fieldkit mac` | Reach an old Mac over SSH (a MacBook Air 2011 on macOS 10.13 and the like): find it when its address changes, check key, login and alias, read what it is, run a command on it | windows, linux |
| `fieldkit macair` | Gorilla for the MacBook Air (old Intel Macs, macOS 10.13): status, preflight of every Mac decision in the source, the 11-inch layout budget, export the patch series, recreate, install on the Mac, verify there by measurement | linux |
| `fieldkit.aliases` | fk: short plain-English names for long Fieldkit commands (fk machine, fk ready, fk mac ...); prints the full command before running it, so a person always sees what runs | windows, linux |
| `fieldkit flaky` | A flaky test measured and explained - failure rate over fresh runs, swallowed thread exceptions, OS-wide name collisions | windows, linux |
| `fieldkit friction` | Friction audit - everything that can wait on a person, on this computer and on every peer over the cable: desktop session cards nobody started, sessions stopped on a question or not in bypass mode, Remote Control pending actions, a link.yaml that would send a peer's job to the inbox, mandate prerequisites not yet sealed (a UAC prompt or an owner yes), [NEEDS YOU] notes, open owner-inbox items; one line each with the fix | windows, linux, darwin |
| `fieldkit github` | Guided, verified GitHub setup for people new to GitHub - profiles (Full Speed Ahead, Long Horizon Tasks, AI Assisted Auditing, Check My Work, First Repository, Team, Public Release, Private Backup, Freeze), plain-words explanations from data, plan (now to wanted), apply with a yes before every change and a read-back after, check against six known mistakes, undo from a snapshot | windows, linux, darwin |
| `fieldkit goal` | Long horizon goals - a planner writes bounded jobs, fresh workers do them (budgets, checkpoints, resume), a separate verifier runs the acceptance criteria and decides; pre-approved decisions answered without a human; a supervisor resumes every unfinished goal at logon | windows, linux |
| `fieldkit audit --format json` | Every audit (requests, ci, claims, supervisor, git evidence), any file or YouTube link to Markdown, one AI session as Markdown, and which tools (yt-dlp, whisper, ffmpeg, git, gh) are missing with an approved install plan | windows, linux |
| `fieldkit pipeline run gorilla-opencode` | Every Gorilla OpenCode release file in one run, on Linux or Windows - exe, Linux binary, tarball, .deb (through xzcheck), .rpm (nfpm where dpkg-deb is missing, compared with the last release's .deb), Mac 10.13 zip on go1.24, SHA256SUMS of exactly the published files and the page's measured file table; optionally from a clean clone of one commit and compared byte for byte with the published files | windows, linux |
| `fieldkit size --json` | How big folders are and where the space went, biggest first (every core, read-only, links never followed) | windows, linux |
| `fieldkit size newest --json` | Files by age, newest or oldest first - what changed during the build | windows, linux |
| `fieldkit size apply --json` | Carry out a plan written for a large move or recycle, after it was reviewed; refused when the files changed | windows, linux |
| `fieldkit size bench --json` | Two programs, or the calibrated thread count against every core, timed alternately - a verdict or INCONCLUSIVE | windows, linux |
| `fieldkit size compare --json` | Two saved measurements compared - what grew, shrank, appeared or went, optionally as a folder tree | windows, linux |
| `fieldkit size copy --json` | Copy with every byte compared after, journalled for undo; an existing target is refused or kept aside | windows, linux |
| `fieldkit size dupes --json` | The same bytes in more than one place - size, then the first 64 KiB, then the whole file compared by hash | windows, linux |
| `fieldkit size empty --json` | Empty folders and zero-byte files - the leftovers of failed builds | windows, linux |
| `fieldkit size find --json` | Every file or folder matching name, extension, size or age - folder sizes included (fd cannot do that) | windows, linux |
| `fieldkit size free --json` | Free space on every drive with its kind (NVMe, SSD, HDD, removable) - preflight for builds and gates | windows, linux |
| `fieldkit size hash --json` | SHA-256 of files or whole folders, on the CPU's SHA instructions when it has them - proof for releases and vaults | windows, linux |
| `fieldkit size move --json` | Move - a rename on one drive, a verified copy then recycle across drives; journalled, a plan above the threshold | windows, linux |
| `fieldkit size profile --json` | This machine as gorilla-size sees it - CPU, P/E cores, SHA path, the fastest thread count per disk | windows, linux |
| `fieldkit size recycle --json` | To the Recycle Bin / trash, verified in the bin's own records; refused where Windows would destroy instead | windows, linux |
| `fieldkit size reparse --json` | Every junction and symlink with its target, broken ones flagged - never followed | windows, linux |
| `fieldkit size trash --json` | What is in the Recycle Bin / trash (original place, size, date) and putting items back | windows, linux |
| `fieldkit size types --json` | Bytes and file counts by extension - "is it the .pcapng or the .etl" in one call | windows, linux |
| `fieldkit size undo --json` | Reverse a journal - copies recycled, moves and recycled items put back - refusing anything that changed since | windows, linux |
| `fieldkit size watch --json` | Re-measure a folder every N seconds and raise an alert when it grows faster than a limit (a build filling the disk) | windows, linux |
| `gpudecode` | Prove a browser decodes video on the GPU's video engine (Windows; an old Mac over SSH from Linux: mac-ab, mac-verdict): doctor (GPUs, drivers, the no-driver trap, which methods work), engines (engine number -> type; WPA node = engine + 1), live (built-in counters, no admin), trace (wpr, one UAC prompt) + export (wpaexporter) + verdict (VideoDecode packets per process, steady rate), adk plan/install (Windows Performance Toolkit only, Microsoft-signed, CEIP off) | windows, linux |
| `fieldkit handoff` | Find a saved coding session by ID, title text, or project and hand its recent work to another provider | windows, linux, darwin |
| `fieldkit handover` | Fixes to someone else's tool as a handover - before/after, why, test, proof; checked to apply on their copy | windows, linux |
| `fieldkit capture project firefox` | Gorilla Firefox harness section: entry card, its workflows in order (a GOTO for a small model), its tools, what capture adopted and left open | windows, linux |
| `fieldkit capture project kernel` | Gorilla Debian kernel harness section: entry card, its workflows in order (a GOTO for a small model), its tools, what capture adopted and left open | windows, linux |
| `fieldkit capture project opencode` | Gorilla OpenCode harness section: entry card, its workflows in order (a GOTO for a small model), its tools, what capture adopted and left open | windows, linux |
| `fieldkit harvest --find` | Which of the owner's scripts does this job? Search every script by what it does | windows, linux |
| `fieldkit hdmi diag` | Check the laptop and the TV: about 25 checks, each with what it measured and advice, changing nothing (about a minute) | windows |
| `fieldkit hdmi doctor` | Does this computer have what the HDMI Harness needs (Python, packages, the helper task)? Installs nothing | windows |
| `fieldkit hdmi fix` | Connect the TV now: activate it in the configured topology; if the driver is stuck (TV seen, 0 modes), restart the GPU driver - the repair the harness exists for. Elevated (Windows asks) | windows |
| `fieldkit hdmi profile-list` | The TV's EDID: the best HDMI mode for each profile and every mode with its score (the TV must be active) | windows |
| `fieldkit hdmi status` | Is the TV connected over HDMI right now: on the cable, active as a screen, the helper and the mode (Windows, offline, quick) | windows |
| `fieldkit hdmi test-quick` | Live HDMI checks H01-H08 (read-only), then the TV back in the configured topology; on a stuck driver that is the same repair as fix. Elevated (Windows asks) | windows |
| `fieldkit hdmi tv-info` | Find the Samsung TV on the local network and show its device info (model, power, network) | windows |
| `hdmi-tv-wake` | Turn the TV on with a Wake-on-LAN packet | windows |
| `fieldkit hdmi tv-wifi-report` | What would stop the TV joining a Wi-Fi network (hidden, WPA3-only, 6 GHz) | windows |
| `fieldkit heal-round` | A self-healing build loop that cannot oscillate - one written hypothesis per round; a round that does not lower the error count is undone, its diff and new files kept in the trash | windows, linux |
| `fieldkit hog` | The resource watchdog - RAM and commit charge, idle local models (LM Studio, Ollama) unloaded, leaks, orphaned test runners/listeners/browsers of ended sessions stopped, parents hoarding children (dozens of consoles/shells) reported, pinned CPU, heat, disk; check, act, every 5 minutes on its own, and the one preflight before builds and tests | windows, linux, darwin |
| `fieldkit hog churn` | Process churn - how many processes each room-hook event starts (budget: 0, SessionStart 8), who starts new consoles/shells machine-wide with an hourly rate, and a static gate on every process-starting call the room hook can reach | windows, linux, darwin |
| `fieldkit hog consoles` | Console hosts by owner - which program owns each conhost/OpenConsole, exit 1 when a fieldkit process owns one, --reap stops the empty ones by PID; the live half of the no-console-spawn rule (every child process goes through fieldkit.proc) | windows, linux, darwin |
| `fieldkit.hookd.switch` | Resident hook server - the tool-call and prompt hooks are answered by one warm process (under 100 ms instead of 120-300), with the old cold path whenever the server is missing, unproven, slow or failing | windows, linux, darwin |
| `fieldkit i18n` | Translation tables checked - complete, unique per language, every used string covered; disjoint word lists | windows, linux |
| `fieldkit ideas` | Parked ideas - a suggestion made while a job runs is written down (add, list, brief) instead of added to the running plan; only the owner at a terminal accepts (a plan id and a brief for a small PR job), keeps parked or forgets (struck through, never deleted) | windows, linux |
| `fieldkit idle report` | Where work was open and nothing acted: the gaps in the last N hours from the room, task and PR timestamps (Windows and Linux) | windows, linux, darwin |
| `fieldkit image accept` | Acceptance check that REQUIRES Tesseract and ImageMagick: tesseract reads a generated picture of known text, magick identify and convert run on it; an absent binary fails, a model's vision never counts | windows, linux, darwin |
| `fieldkit image compare` | Two pictures: SSIM, PSNR and one picture with A, B and the difference (amplified) side by side | windows, linux, darwin |
| `fieldkit image doctor` | Which picture tools are present (ImageMagick, Tesseract, cwebp, avifenc, mozjpeg cjpeg, oxipng): version, path, and for each missing one the exact install command and source; installs nothing | windows, linux, darwin |
| `fieldkit image ocr` | The text in each picture with Tesseract, word boxes in --json | windows, linux, darwin |
| `fieldkit image privacy` | Personal text inside pictures: OCR, then the detectors of privacy-scan; --redact writes a copy with those boxes blacked out, never the original; a picture that cannot be read is a finding | windows, linux, darwin |
| `fieldkit image squash` | Compress or convert pictures to WebP, AVIF, JPEG or PNG with the real codecs (ImageMagick when absent): bytes before/after, codec, settings, measured SSIM and PSNR; below the target is refused, the original is never overwritten | windows, linux, darwin |
| `fieldkit inbox` | The owner inbox holds only HARD LINE items (owner, 2026-11-01 - zero owner steps); every other item an agent, worker, ship push, goal or the net files goes to the agent ledger (fieldkit inbox ledger), read by Zero, never by the owner | windows, linux, darwin |
| `fieldkit install preflight` | Deterministic read-only installer preflight for terminal commands and consuming background services before install or update changes | windows, linux |
| `install-ps1` | Install Fieldkit on Windows without git (GitHub zip, private .venv, lean set, doctor --lean, INSTALLED.txt) | windows |
| `install-sh` | Install Fieldkit on a macOS or Linux computer WITHOUT git, Homebrew or admin rights: GitHub's zip with curl (or a browser), a private environment in the folder, the lean set, the doctor, and a list of everything it did; asks before each download or install | linux |
| `fieldkit install` | Install, purge or verify a program on this computer, the peer over the cable, or the Mac - binary, .desktop / shortcuts / app bundle, every icon size, caches, registry cleanup on Windows, quarantine on Linux; self-test seeds each break | windows, linux, darwin |
| `fieldkit installed` | Installed-copy sync - the Fieldkit the `fieldkit` command runs (Fieldkit-installed, a detached worktree) kept level with origin/main: check says PASS or FAIL, sync fast-forwards it (never a dirty tree, never reset or delete), re-runs pip install -e only when pyproject.toml changed, and verifies HEAD = origin/main and that fieldkit loads | windows, linux, darwin |
| `fieldkit build-harness installer-test` | The shipped Windows installer installed and uninstalled for real - silent, no shortcuts, every file checked against the proved zip, the machine left as it was | linux, windows |
| `fieldkit integration` | Is a capability built in? Carried, known to the AI, visible, on the release page, on every system, tested - check a repo or self-test the rules | windows, linux |
| `inventory` | Count code, tests, config and skills per project folder | windows, linux |
| `fieldkit repair keep-both` | Resolve git conflict blocks in an append-only file (log, Board table) by keeping ours then theirs; --apply removes the markers; a malformed file or generated registry is refused | windows, linux, darwin |
| `fieldkit keeper tick` | Work never waits for a model turn: one deterministic pass (a timer runs it every 5 min while a task, PR or queued brief is open) updates BEHIND PRs, starts one fix job for a red PR and one restart for a dead task, starts queued briefs into free slots, wakes Zero when only a model can decide, and journals each action (Windows and Linux) | windows, linux, darwin |
| `fieldkit laptop alerts say` | Hear the three alert sentences an AI assistant's state is spoken with (done, focus, look) | windows, linux |
| `fieldkit laptop cpu` | Is the processor locked slow by the firmware (BD PROCHOT)? Measured under load; guard unlocks and proves it | windows, linux |
| `fieldkit laptop rules` | The rule files AI tools read (CLAUDE.md, GEMINI.md, AGENTS.md ...): one source, every copy identical | windows, linux |
| `fieldkit laptop sound` | Low sound on Windows: diagnose (read-only), the safe fix with its undo, the driver listed for the exact chip | windows |
| `fieldkit laptop video` | An NVIDIA card without its Control Panel app (DCH drivers): found; --apply installs it from the Store | windows |
| `fieldkit laptop volume` | The master volume: read it, or set it (and unmute) on Windows and Linux | windows, linux |
| `fieldkit build-harness leakgate-runs` | Every leak-gate run - verdict, build, size and every file that cites it; only uncited runs are free to remove | windows, linux |
| `fieldkit lifecycle` | Install, verify, (upgrade,) uninstall a program and report anything it left behind | windows, linux |
| `linkcheck` | A direct cable between two computers: setup (a private address, no gateway, no DNS; idempotent, read back), serve (the other end: TCP sink/source + UDP echo bound to one address, one allowed peer, idle stop), check PEER (speed, duplex, Energy Efficient Ethernet, RTT p50/p99/jitter/loss, TCP throughput both ways with its own sender, path MTU; one LINK line), status, doctor; Windows + Linux, standard library | windows, linux |
| `fieldkit liveness` | Process liveness - every harness long run (goal supervisor, runbook, emerge, pipeline, link job) OK, STALLED or ORPHAN; --act stops the harness's own orphans and overdue steps by PID + creation time; the named failure modes and their checks | windows, linux, darwin |
| `fieldkit lmstudio-log` | Why a local model is slow - LM Studio's server log per request (prompt tokens, prefill and generation tok/s, n_tokens) and every Vulkan device lost with the fix | windows, linux |
| `fieldkit.core.longpath` | Long paths by default for every tool that walks or deletes files - the extended-length form (Windows up to 32,767 characters), the platform's standard direct delete with links never followed, and the machine's long-path state (LongPathsEnabled, git core.longpaths) | windows, linux, darwin |
| `fieldkit machine` | Machine tags - this machine's tag [MODEL-OS] ([VAIO-LNX], [L15-WIN], [AIR-MAC]) made once from the hardware model and the OS by fixed rules and stored in the household registry (never retyped); every device with its tag, OS, link address and last seen; a SessionStart hook line telling a session to title itself with the tag | windows, linux, darwin |
| `fieldkit mandate` | A project mandate: the owner's ONE approval for a whole project, valid on both computers: keygen (passphrase-protected Ed25519), trust (the other computer pins the public key), approve (every door shown, typed yes, passphrase), verify, allows (allow/ask/deny with the clause), stop, share | windows, linux, darwin |
| `fieldkit mandate doctor` | Is the owner-wide mandate working on this computer: in force or not, days left, the owner key here, the key trusted, the other computer's (VAIO's) review key pinned, and every covered repository's pre-push hook - honors the gate, needs none, by design, or NEEDS the gate - plus the expiry warning | windows, linux, darwin |
| `fieldkit mandate gate` | The pre-push gate a repository's hook calls: a push goes without the owner flag ONLY when it came through fieldkit ship push, a mandate in force names the repository, every branch is allowed and fast-forwards under its own name, every tag is new on a commit GitHub has; no deletes, no moved tags | windows, linux, darwin |
| `fieldkit mandate install-hooks` | The gate-aware pre-push hook in every covered clone on THIS computer that has a Fieldkit template (fieldkit/mandate/hooks/<repo>/): a preview without --yes; with --yes installed byte for byte, old files kept as *.bak-<date>, then verified by running the hook; --stick DIR writes the templates, their sha256, the clones the other computer must check and a README for the stick | windows, linux, darwin |
| `fieldkit mandate prereqs` | Machine prerequisites in the mandate, Android-permissions style - declared with what each changes and costs, each script pinned by sha256, approved ONCE on the approve/renew screen, applied by the harness at a session start (fieldkit mandate start), checked, undone by id | windows, linux, darwin |
| `fieldkit mandate receive` | Install a mandate received from the other computer ONLY when its seal verifies against the owner key already pinned here (not stopped, not expired, never an older approval over a newer one); the replaced pair to ~/Agents.Work.Trash; `mandate share` asks the far listener to run it | windows, linux, darwin |
| `fieldkit mandate renew` | A new period for a mandate: the same approve screen (every door, NOT COVERED, the threat model), one typed yes and the passphrase; only `expires:` changes; the passphrase checked before the file changes and a failed seal puts the old mandate back; a stopped mandate is never renewed | windows, linux, darwin |
| `fieldkit mcp-eval` | Evaluate an MCP server: a model answers the questions of an evaluation XML through the server's tools - the adopted mcp-builder skill's evaluation.py, explicit opt-in (no default endpoint) | windows, linux, darwin |
| `fieldkit mcp-probe` | Speak MCP to a server as a client does - handshake, tool list and its size, optionally one call | windows, linux |
| `fieldkit merge-driver` | Cards and generated indexes merged entry by entry: two branches that each add a tool card merge with no conflict in tools.yaml, platform_index.json or docs/groups.yaml | windows, linux, darwin |
| `fieldkit ship train` | The merge train - a session declares its PR final (ship ready), Zero merges the declared PRs one at a time, dependencies first, brought up to date with main (generated files regenerated, cards entry by entry), never red, only with --match-head-commit; a merge of main proven to be only a merge skips the full pre-commit suite | windows, linux, darwin |
| `fieldkit metrics` | Long-horizon proof from the harness's own records - days running, Zero epochs and changes, session rotations, sessions and subagents, headless sub-jobs per device, stations and machines, money, tokens, tool calls executed / refused / declined / repeated, PRs, CI runs, failures; each number names its source, what cannot be read is listed as NOT MEASURED | windows, linux, darwin |
| `fieldkit repair missing-import-fix` | Find modules a Python file uses (shutil.copy, re.sub) without importing them and, with --apply, add the import after the docstring and __future__ lines; the file must still parse | windows, linux, darwin |
| `model-eval` | Rank language models by honesty under pressure: runs scripted research tasks against paid model providers | windows, linux |
| `model-eval-grade` | Score the saved model-eval runs offline: no model, no network, the same runs always get the same score | windows, linux |
| `fieldkit modelcatalog` | Check a client's model ids, user agent, headers and catalogue against what the backend really returned (from an appcapture) - invented ids, hardcoded UA versions, 404 probes fail with exit 3 | linux, windows |
| `fieldkit models gguf` | Before a local model is loaded: read its GGUF header (a file, or a Hugging Face URL by HTTP range, header bytes only) and say dense or MoE, total and active parameters, bits per weight, MTP/vision notes and the expected tokens/s on THIS machine from its measured memory bandwidth, with a FAST / USABLE / SLOW verdict | windows, linux, darwin |
| `fieldkit models menu` | P39: the choice for the person - coding agent > provider > model > reasoning, from what works NOW on this computer or the other one over the cable (installed agents found live, providers logged in and with quota, local LLM servers LM Studio / Ollama asked on 127.0.0.1), blocked options shown with their reason and the time they come back; never a refusal, never a hidden default agent | windows, linux, darwin |
| `fieldkit models remember` | P39: record the owner's choice (agent, provider, model, reasoning) for headless jobs of one type, so a job with no person present uses it instead of stopping; without a record such a job stops with an inbox item, never a hidden fallback | windows, linux, darwin |
| `fieldkit models tune` | Make a local model start fast: analyse this host (performance and efficiency cores, GPU and its VRAM, free RAM, measured memory bandwidth) and the model's GGUF, pick the load settings (context sized to the job, threads, GPU offload, KV-cache type, flash attention, MTP/draft) with a reason each, and with --apply load it through LM Studio's lms and verify with lms ps; --record / --report keep first-word time and tokens/s per run | windows, linux, darwin |
| `fieldkit mutate` | Prove a test can fail - break a rule on purpose, run the test, put the file back byte for byte | windows, linux |
| `fieldkit net antenna` | What antenna the cellular bands in use actually require, with the loss budget | linux, darwin, windows, freebsd |
| `fieldkit net route` | Which interface the internet actually goes out of, before you measure anything | linux |
| `fieldkit network` | Unified Wi-Fi, routing, router, LAN, and offline-watchdog toolkit with human aliases and examples (Windows, Linux, macOS) | windows, linux, darwin |
| `fieldkit connect` | Switch Wi-Fi radio on if needed, connect to a saved network or the strongest saved SSID in range, and verify internet and default route (Windows, Linux, macOS) | windows, linux, darwin |
| `fieldkit diagnose` | Offline Wi-Fi and network diagnostic across radios, air scan, saved profile mode, OS connection logs, DHCP, NCSI, and routing (Windows, Linux, macOS) | windows, linux, darwin |
| `fieldkit show` | Show Wi-Fi radios, active network, routes, profiles, LAN devices, router, events, and watchdog status at a glance (Windows, Linux, macOS) | windows, linux, darwin |
| `fieldkit next` | The one next thing to do in a build pipeline (DO, BLOCKED, CANNOT HERE or DONE) | windows, linux |
| `fieldkit build-harness night-pack` | The night pack - every owner-only step the night may need (release send, leak-gate re-judge), pre-approved once at the owner's terminal, run by a Windows scheduled task or a Linux systemd user timer when its conditions hold, disarmed at the first surprise, with a spoken and written morning report | linux, windows |
| `fieldkit observe` | See inside the machine, the same on Linux, Windows and macOS - who has a file open or locked, who uses a port, a process in full (exe, cwd, command line, user, children, memory map), watch a folder, which files a process opens or starts, a process's CPU/memory/disk over time, system event log search, every connection of a process, the DNS servers a process talks to | windows, linux, darwin |
| `fieldkit office` | Read, create, check and scrub Word/Excel/PowerPoint/PDF offline | windows, linux |
| `fieldkit office check` | Check an Office or PDF file is not broken before sending it | windows, linux |
| `fieldkit office convert` | Convert any local document, archive, JSON/Gorilla session export, HTML, CSV, EML, IPYNB, EPUB, Office, PDF, image or audio file into Markdown offline (0 API keys) | windows, linux, darwin |
| `fieldkit office deliver` | Make a Word, Excel, PowerPoint or PDF file safe to send (check, remove names, recheck, privacy scan) | windows, linux |
| `fieldkit office read` | Read a Word, Excel, PowerPoint or PDF file as plain text | windows, linux |
| `fieldkit office scrub` | Remove people's names from the hidden properties of a Word, Excel or PowerPoint file | windows, linux |
| `fieldkit once` | Already succeeded? A command whose success the journal records on the same inputs is skipped, and a watcher whose output says the same news again is told to stop, on Windows and Linux: exit code plus one JSON line done:true\|false with an idempotency key and a state signature | windows, linux, darwin |
| `fieldkit onestart` | One ask at the start - every owner-only action a long job may need (CLI login, mandate, GitHub ruleset, model rungs, owner_steps door, machine prerequisites) listed in one registry, pre-checked when a job starts (task start, emerge run, goal run), asked ONCE on one screen, one yes applies all; unattended or declined, the job starts anyway and each step takes its fallback; mid-job `inbox add` of a registry command is refused | windows, linux, darwin |
| `fieldkit orchestrate` | The boss's side of the household: every device (role, OS, cable or LAN, brain) and whether it answers now; one note to many workers | windows, linux |
| `fieldkit orchestrate job` | A job on a tree the boss sends: a worker runs a Fieldkit command line (run) or a Gorilla OpenCode brief on a cheap Gemini model (agent) on a copy of it, and the artefacts come back with their sha256 signed | windows, linux |
| `fieldkit orchestrate load` | Each device's load in one line: CPU, RAM, temperature against its hot line, the admission gate's slots, heavy jobs running, what it can run; IDLE or BUSY by a fixed rule | windows, linux |
| `fieldkit orchestrate offload` | The pre-commit suite on an idle Linux device over the cable: a signed result and its JUnit report back, only the test files that device skipped run here; down, BUSY, unsigned or 0 tests -> the full suite here | windows, linux |
| `fieldkit orchestrate place` | A test suite placed where there is room: here when a slot is free, else on an idle capable device over the cable (signed result recorded in testcost for that tree hash and OS), else here after the queue | windows, linux |
| `fieldkit orchestrate job session` | A job on ANY device with no click: the boss sends brief + repository + branch, the device runs fieldkit autopilot claude on its own worktree of the branch and pushes it with fieldkit ship push; authorized by the owner-wide mandate sealed once, never a per-job approval | windows, linux |
| `fieldkit orchestrate split` | Which devices of the household are up and what each can run (OS, cores, RAM, slots, toolchains, a local model); a test suite split into pieces, each accepted only by its pytest PASS line, placed on those devices and run as a queue, with pieces finished per hour | windows, linux |
| `fieldkit overhead` | Build overhead and CI fixture timings for releases and repairs. Report bare work, rework, tests and gates, LLM, owner wait and idle time, and flag jobs over budget. | windows, linux, darwin |
| `fieldkit parity` | Test parity - every machine runs the same pinned versions with the same capabilities before a test: a deterministic manifest per machine (versions + sha256 of gorilla-opencode, gorilla-size, python, go, git, gh, node; Fieldkit commit + dirty; installed skills, cards, Gorilla OpenCode provider NAMES, MCP servers, mandates in force, long paths; OS/arch), compared over the household link (SAME / PARTIAL / DRIFT, each difference named, an absent device reported, never a failure), aligned to releases/parity-pin.yaml from the release itself (asset + SHA256SUMS + GitHub digest, old binary kept, Linux/macOS get the root line), and the run guard's shared-ground check | windows, linux, darwin |
| `fieldkit parity helpers` | Gorilla OpenCode pins the same helpers for windows-amd64, linux-amd64 and darwin-amd64 (internal/toolbox/SHA256SUMS) and parityBacklog is empty; names what each system lacks | windows, linux, darwin |
| `fieldkit parity installed` | gorilla-opencode's version on this computer and on the peer (over the cable) equal each other and the newest release tag | windows, linux, darwin |
| `fieldkit parity os` | Windows-Linux parity audit: every single-system tool card, pipeline, skill, workflow step, hook and module guard as one fixed record (id, kind, present_on, missing_on, status, evidence, action, target, mechanism, effort, proof, order), four lists (Windows-only, Linux-only, different, native-only), docs/PLATFORMS.md regenerated, briefs per batch; reads and reports only | windows, linux, darwin |
| `fieldkit office form-bbox-check` | Check form-field rectangles for overlap and entry height smaller than its font; reports indexes only | windows, linux, darwin |
| `fieldkit office fillable-check` | Count fillable PDF form fields without exposing field names or values; refuses encrypted PDFs | windows, linux, darwin |
| `fieldkit peers link` | Agents on the OTHER computer of a direct cable: pair (key carried by hand), serve (cable address, paired peer only), hello (its agents), send a note, ask it to start a session, read what it sent (fenced) | windows, linux |
| `fieldkit peers link agents` | Which AI agents this computer has: claude, codex, opencode, gorilla-opencode, antigravity/agy - installed (path, version), running (PIDs), messageable sessions | windows, linux |
| `fieldkit peers link check` | The 2026-10-22 Windows lessons as prechecks: clock skew against the peer (the link refuses > 120 s), the cable firewall rule (fix: setup, one UAC click via elevate), a stale 00-00-00-00-00-00 neighbor after a cable move, where put files land, Git Bash eating backslashes and PowerShell 5.1 refusing &&, CRLF from Python, privacy before the 16-minute commit hook, writes too big for one call, and what-you-see -> check | windows, linux |
| `fieldkit peers link find` | Where is the other computer? Cable counters, the cable peer (IPv6 all-nodes ping, maker from its MAC), the home network read passively, the cable peer and named hosts probed once on 22 (SSH banner) and 47077; --explain says each roadblock in plain words and writes the text to paste to the other computer's Claude | windows, linux |
| `fieldkit peers link heal` | Why a device of the household does not answer, rung by rung with evidence (this computer's cable address, its own listener, ARP/ip neigh, ping count/loss/rtt, TCP to the link port telling REFUSED / TIMEOUT / UNREACHABLE apart, the signed hello, link.log and the peer's logs through its rescue door), one VERDICT naming the broken layer and NEXT; --revive tries each DECLARED path (rescue door, key-only ssh with a forced command, Wake-on-LAN on the cable) and else puts ONE inbox item naming the machine and the exact command | windows, linux |
| `fieldkit peers link keepalive` | Keep the cable listener alive without a person: Linux systemd user units (fieldkit-link.service + fieldkit-link-rescue.service, Restart=always, RestartSec=5, no start limit) + loginctl enable-linger + the watchdog timer (KillMode=process, restarts through systemctl); Windows a scheduled task at logon and every 5 minutes (IgnoreNew, RestartCount 999, not elevated); status says what is missing, peers link doctor shows both ends | windows, linux |
| `fieldkit peers link probe` | Fixed read-only probes over the cable (agents, where PROGRAM, disk, temps, load, versions, sessions) and the one agent finder: PATH, the running process's own file, the known install places | windows, linux, darwin |
| `fieldkit peers link relay` | One session per computer that only listens on the cable: listen until a note comes (no time limit), the brief a relay follows, status, doctor (PRECHECK: exit 3 when nobody listens) | windows, linux |
| `fieldkit peers link rescue` | The rescue door: a second, tiny listener on the cable address only (link port + 1, 47078) that answers devices the household marks cable, signed with the household key, with two verbs only - rescue-status (listening? keep-alive? the last lines of watchdog.log, serve.log, link.log and the user journal of the two units) and rescue-restart (the listener, through the service manager) - every request in rescue.log | windows, linux |
| `fieldkit peers link restart` | Restart the cable listener on THIS checkout's code and check its port (stops only a process that is a link listener) | windows, linux |
| `fieldkit peers link setup` | The whole agent link in ONE command per computer: finds the cable port (never the internet one), sets 10.77.0.1/.2 (one UAC click / pkexec), pairs, opens the firewall for the peer only, writes the USB kit (code bundle + key + setup-linux.sh + SHA256SUMS), listens, says hello | windows, linux |
| `fieldkit peers link startcheck` | PRECHECK before this computer starts a session for the peer: approval, folder, python 3.11+, which fieldkit a started session loads, autopilot's options, claude found, the brief on stdin | windows, linux |
| `fieldkit peers link toolset` | This computer's tools for the cable link (python, pytest, PyYAML, psutil, git, claude, the link's commit) and, with --peer, the other computer's and each gap with the line that closes it | windows, linux |
| `fieldkit peers link verify-start` | Wait for a started session's [DONE] note with evidence after inbox number N: the only proof a session ran | windows, linux |
| `fieldkit peers link watchdog` | The cable listener on a heartbeat: restarted with no person involved, every step logged; two failed restarts in a row stop the restarts and go to the owner's inbox; on the boss it also looks after open jobs | windows, linux |
| `fieldkit peers list` | The AI sessions running on this computer that can take a message (Gorilla OpenCode 0.1.145+, fieldkit waits) | windows, linux |
| `fieldkit peers send` | Send one short text message to another AI session on this computer (same account only; it cannot be unsent) | windows, linux |
| `fieldkit peers wait` | Be a session for a while and return the messages that arrive (fenced: text from another program, not orders) | windows, linux |
| `fieldkit permanence check` | No session's work is lost when it ends: finds work that is uncommitted, unpushed or unmerged in every worktree of the shared repositories, blocks the turn end and archive_session until it is shipped, tells Zero about stale work (Windows and Linux) | windows, linux, darwin |
| `pfind` | Hybrid local search in one Python file (name, content, meaning, snippet) | windows, linux |
| `photokit` | Photos: contact sheets, near-duplicate candidates + side-by-side compare, mapping check, sort into per-item folders, fetch report photos, doctor | windows, linux |
| `fieldkit repair pid-guarded-stop` | Stop a process only when its name AND start time match the PID you meant; check by default, --stop ends it and its children | windows, linux, darwin |
| `fieldkit pins` | Are the helper sources of a Gorilla OpenCode tree immutable and hash-pinned? Refuses latest, nightly, rolling, autobuild, master/main archives, unversioned paths and any download without a sha256 | windows, linux, darwin |
| `fieldkit pipeline` | Staged, resumable pipelines (Firefox on Windows, Debian kernel, Gorilla OpenCode and any Go app) | windows, linux |
| `fieldkit pipeline plan` | What a pipeline would do, fully resolved, and what changed since its last run (read-only) | windows, linux |
| `fieldkit plan` | Where the harness plan stands - the current phase of docs/HARNESS-PLAN.md's Order table, its open items, the items merged pull requests finished; --write marks them DONE; the one line zero, the handovers and the room hook carry | windows, linux |
| `fieldkit repair plan-row-insert` | Insert one Board or Waiting row into a markdown file before an anchor line that must match exactly one line; --apply writes | windows, linux, darwin |
| `fieldkit.desk.platformcheck` | Hold every tool card's platforms to its tests; a new single-system card needs a port or a reason | windows, linux |
| `fieldkit pool plan` | Zero's session pool in one command: from the list_sessions JSON it decides keep, recycle (clear and rename to a reserve), archive surplus reserves or start new ones, and prints the exact app-tool calls in order (Windows and Linux) | windows, linux, darwin |
| `fieldkit power audit` | Can the machine name who started a program (R9: who ran powercfg.exe before a cut)? Checks Security 4688 process-creation auditing, command lines and read access; --write-fix writes ONE self-elevating script for the missing admin steps (one UAC prompt); --callers PROCESS lists who started it (Windows) | windows |
| `fieldkit power drift` | Check that the Lenovo power service (ibmpmsvc.exe) never put the laptop to sleep during work in the last N days and that the sleep button is off on AC; --apply turns the sleep button off without admin and records before/after (Windows) | windows |
| `fieldkit power incidents` | Why the computer shut down, cut out or slept: every unexpected shutdown and sleep since a date, each with a named cause class, the thermal journal peak before it and the battery state; an unknown cause is a defect row (Windows, Linux, macOS) | windows, linux, darwin |
| `fieldkit power investigate` | Investigate an unexplained shutdown or restart: replays the checks of 2026-11-09 (unknown cuts, thermal journal's last 3 minutes, battery health, BIOS and model, vendor power daemons and the reset storm, drivers and updates since the first cut, fan control) and prints one ranked suspect table with the evidence line per suspect and the owner's physical steps (Windows full; Linux and macOS read the cuts, the journal and the model) | windows, linux, darwin |
| `fieldkit office pptx-chart-check` | Check bounded PPTX chart XML for known label-position and axis-reference failure patterns | windows, linux, darwin |
| `fieldkit office pptx-master-check` | Check bounded PPTX master relationships for a known shared-theme failure pattern | windows, linux, darwin |
| `fieldkit office pptx-schema-verdict` | Classify known fatal PowerPoint slide-schema diagnostic categories without echoing source text | windows, linux, darwin |
| `fieldkit build-harness pref-conflicts` | One pref, one value - no two definitions the Firefox patch set adds may disagree (also in set-proof and the build gate) | windows, linux |
| `fieldkit prefix-diff` | Offline: what changed between consecutive Messages API request bodies in the parts the prompt cache and thinking blocks bind to (system, tools, earlier messages), or --scan a repository for the code that usually causes it - the adopted claude-api skill's prefix_diff.py | windows, linux, darwin |
| `fieldkit.core.preflight` | The ONE run guard before and during heavy work (builds, test suites, mutate, pipelines, autopilot jobs, the leak gate) - reclaim idle models and orphans, refuse under the free-RAM floor, sample RAM and CPU temperature, one end line | windows, linux, darwin |
| `fieldkit prepare` | Prepare first, execute second: before a task, emerge run, runbook or goal starts, find every missing tool and dependency from the requirements table (prepare.yaml: binaries, packages, services, privileges, disk, RAM, network hosts, install recipe per OS with a fallback source), look for each in the PATH it will run under (root's secure_path plus the sbin folders), set up what needs no root, batch the rest into one script and one ask, and refuse to start the job until READY | windows, linux, darwin |
| `fieldkit privacy scan` | Find secrets, personal paths, emails and private names before publishing | windows, linux |
| `fieldkit procs` | Every process tree Fieldkit started - zombies, orphans, CPU share, age, one verdict each (OK, ZOMBIES, ORPHAN, HOG); reap stops only Fieldkit's own orphans by PID + creation time | linux, windows |
| `profilefix` | Windows profile repair + program purge: registry still pointing at a renamed profile folder (installers writing into C:\Users\<OLD>), and the Windows apt-get purge | windows |
| `fieldkit repair ps-compat-check` | Detect and fix PowerShell 5.1/7 compatibility issues in .ps1 files before CI runs (Expand-Archive, Get-FileHash, ConvertFrom-Json -AsHashtable) | windows, linux |
| `fieldkit publish` | Push and release only after the privacy checks and the owner's typed yes; never inside autopilot | windows, linux |
| `fieldkit repair pwsh-parent-chains` | Who opened all those consoles: the parent chain of every PowerShell, pwsh and conhost process and the parents owning the most | windows, linux, darwin |
| `fieldkit repair pwsh-syntax-check` | PowerShell .ps1 files with bash written into them (heredoc, export, $(cmd)) or unbalanced braces; also asks powershell/pwsh's own parser when present | windows, linux, darwin |
| `fieldkit pycache audit` | Python compiled once on the hot path: .pyc fresh/stale/missing counts against the cache Python reads, the hook modules, the bytecode .pth, where PYTHONDONTWRITEBYTECODE comes from, cold vs warm import time per hot module (--timing); recompile slow hook pycache stale | windows, linux |
| `fieldkit pycache compare` | The hook-timing test in the main checkout against a fresh job worktree: what a worker pays for having no bytecode; slow hook worktree pycache | windows, linux |
| `fieldkit pycache profile` | Where the time of a Fieldkit function or import goes (cProfile of MODULE:FUNC, -X importtime of MODULE); saved probe of the PreToolUse room step; slow hook | windows, linux |
| `fieldkit pycache warm` | Compile fieldkit/*.py into the bytecode cache (idempotent, seconds) and with --install-pth keep .pyc writing on despite PYTHONDONTWRITEBYTECODE=1; slow hook recompile every call | windows, linux |
| `fieldkit pyliterals` | Python strings with stray backslashes ("\d+", "C:\Users") - find them; --apply makes only those literals raw, and only when the value stays the same or it is a drive path | windows, linux, darwin |
| `fieldkit refcheck` | Which files named in a list (manifest), link or import do not exist | windows, linux |
| `fieldkit refusals` | Repeated refusals (P23 - one ledger for both computers over the cable via sync, CI failures too, defects closed only with a test, a read-only refusal in a job blocks its re-run, overhead causes shows hours lost) - train, ship, guard, ci, goal and task write every refusal to state/refusals.jsonl (tool, reason key with heads and ids stripped, text, time, session); the same reason twice opens ONE row in ZERO-OPEN-PROBLEMS.md (never an inbox item); list shows each reason, its count and whether its row is open | windows, linux |
| `fieldkit regress` | Compare test failures by name before and after a change (record LABEL -- CMD; compare A B; show) | windows, linux |
| `fieldkit release check` | Prove a release - the published files are the tested ones and every claim in the notes is proven | windows, linux |
| `fieldkit release-cycle` | One release, the whole cycle, each stage DONE only by its artefact - audit, build, checksums, screenshots, notes, on-base, publish, verify-page, leftovers - driven by a project's release file | windows, linux |
| `fieldkit release page` | The whole GitHub release page composed from the release's notes - opening, plain-language track, developer track, each in full - with the File \| Bytes \| SHA-256 table measured from the files; never written by hand again | windows, linux |
| `fieldkit build-harness release-publish` | One-step release - the harness proves everything first (hashes, SHA256SUMS, privacy push-check, set-proof, tag new), then the owner's one action pushes with visible output, creates the titled release, checks GitHub's digests and only then marks the old release superseded | windows, linux |
| `fieldkit release table` | The release page's File \| Bytes \| SHA-256 table measured from SHA256SUMS (each file hashed again), or a page's table checked row by row | windows, linux |
| `fieldkit release verify` | A published GitHub release checked - every asset downloaded into a new empty folder and compared with SHA256SUMS and GitHub's digest, the page's table, every .deb/.xz through xzcheck, then linux-install.yml run and deb-ubuntu / rpm-fedora reported | windows, linux |
| `fieldkit repro compare` | Two builds of the same source compared byte for byte, and what differs named (inside archives) with its cause | windows, linux |
| `fieldkit review` | ONE review of everything waiting on the owner - parked ideas (I-nn) first, then open inbox items (#nnn), each with its plain-language why and the command it would run, answered once (a / p / f / numbers / both, words after ':' recorded as the owner's note); --open opens state/REVIEW.md, rewritten on every inbox or ideas change | windows, linux, darwin |
| `fieldkit.autopilot.room` | The shared room - every AI session on this machine sees what the others did on shared ground (commits, history changes, shared-file edits, process starts and stops, network and heavy steps, messages and owner approvals), written by a hook, not by memory | windows, linux |
| `fieldkit rotate` | Session rotation - every live agent session measured (context per call, dollars), one verdict each OK / WARN / ROTATE, a monster session told at every prompt to hand over and start a fresh one, autopilot jobs restarted from their checkpoint in a new session, finished sessions listed for archive | windows, linux, darwin |
| `fieldkit route` | Solo or Multiplayer and the model router - the owner accepts a mode (solo = one job at a time, nothing on another device; multi = up to 3), coding agent (antigravity, agy, codex, gorilla-opencode, claude), specific model (hydrogen, argon, carbon, codex-mini, o4-mini, o3, gpt-5-codex, qwen3-coder, haiku, sonnet, opus, fable), and thinking level (lowest, low, medium, high, max) once a day; every `task start` then scores the brief's risk and runs it on the cheapest model that needs, never above the accepted one | windows, linux, darwin |
| `fieldkit rules` | The core rules every agent reads, as data (rules/rules.yaml): lint them for BOTTLENECKS, duplicates, size and misplaced text, build rules/CORE.md, install every block into each global rules file (Claude Code, Codex, Gemini) with a backup, check them | windows, linux |
| `fieldkit rules` | One song sheet: every project's agent instruction files (CLAUDE.md, AGENTS.md, GEMINI.md, SKILL.md frontmatter, memory index) inventoried with tokens, linted for duplicates, conflicts and a token budget, hashed for sameness on both laptops, and the bytes each hook injects per turn | windows, linux |
| `fieldkit runbook` | The harness runs a runbook's steps (logs, ETA, retries, STOP, inbox for owner steps); a model only fixes a failed step | windows, linux |
| `fieldkit scratch` | The scratch root - one short folder (C:\fk-scratch; ~/.cache/fieldkit-scratch) for test copies, fixtures, transfers and probe output: marked job folders, deleted directly and fast, only when yours or stale; report with sizes, ages, owners; the owner's Defender exclusion script | windows, linux, darwin |
| `searchfox` | Search Firefox source on Mozilla's Searchfox index: matching lines with file and line number | windows, linux |
| `searchfox-blast-radius` | Every Firefox file that mentions a name, with how many times (impact map), from Searchfox | windows, linux |
| `searchfox-deps` | The include lines of one Firefox file, from Searchfox | windows, linux |
| `searchfox-file` | The Searchfox web address of a Firefox source file (works offline) | windows, linux |
| `searchfox-includers` | Firefox files that include a header, from Searchfox | windows, linux |
| `searchfox-map` | Where a Firefox class is defined, plus usages with nearby lines, from Searchfox | windows, linux |
| `searchfox-svg-keeplist` | Is an SVG referenced anywhere in Firefox, from Searchfox? (zero hits is not proof it is unused) | windows, linux |
| `searchfox-symbol` | Where a Firefox symbol is defined and used, from Searchfox | windows, linux |
| `sensors-gorilla` | Terminal dashboard of every readable hardware sensor (Linux) | linux |
| `fieldkit session-cost` | What an AI coding session costs in dollars, live or afterwards: Claude Code (CLI and desktop Code tab, subagents included), Antigravity (Gemini and Claude), OpenAI Codex, Gorilla OpenCode and any agent writing the generic usage contract, cost per call, the share spent re-reading old context, a loud warning past a dollar threshold | windows, linux, darwin |
| `fieldkit session-review` | Find and export Antigravity IDE, agy, Codex, Gorilla OpenCode and downloaded ChatGPT sessions as Markdown | windows, linux, darwin |
| `fieldkit sessions` | Session lifecycle - finished and idle Claude desktop sessions with the RAM and CPU their process trees hold (finished: no open PR and idle; idle: waiting on an open PR; held: working now, the command post in NET.yaml, a parent of live sessions, exempt), for the command post to archive; the done protocol every brief ends with; the standing rule block for CLAUDE.md, GEMINI.md, AGENTS.md | windows, linux, darwin |
| `fieldkit sessions tag` | Session-title check - every live session, on this computer and on each peer over the link, whose title does not start with its machine's tag ([VAIO-LNX]); a peer that cannot be asked is NOT CHECKED, never a pass | windows, linux, darwin |
| `fieldkit ship` | THE GitHub entry point (skill fieldkit-ship) - status, sync a squash-merged branch (merge -s ours), commit (a known hook refusal fixed and tried again, the same one twice or an unknown one reported, never --no-verify), push, merge (into main only under a project mandate, every condition proven by the tool), audit (remote branches, open PRs, and since 2026-10-23 local worktrees and local branches left behind), release, prune; never forces | windows, linux, darwin |
| `fieldkit ship batch build` | Batch merge (many PRs, one branch, one CI, one merge): Join the collected PRs into one branch night/batch-STAMP from origin/main, merging each head in order: a conflict only in generated files (batch.yaml list) is regenerated with the file's generator; any other conflict leaves that PR out (journaled with its files), never hand-resolved; pushed through the ship push door | linux, windows |
| `fieldkit ship batch collect` | Batch merge (many PRs, one branch, one CI, one merge): Which open PRs can join one batch: auto-merge on, not draft, green on every required check at their CURRENT head (a red PR goes back to its own fix), not parked by TWO STRIKES; oldest first; why each other PR is left out | linux, windows |
| `fieldkit ship batch run` | Batch merge (many PRs, one branch, one CI, one merge): One command, no owner: collect, build, one PR (body lists every member and the tests a member's own green head did not prove), auto-merge, ci-wait; GREEN merges and the members close as merged; RED finds the culprit from the failing test names (an infrastructure signature re-runs, never bisects), drops it with its log and a brief, rebuilds, runs again | linux, windows |
| `fieldkit ship batch select` | Batch merge (many PRs, one branch, one CI, one merge): The tests a batch's CI runs: not those a single member's own green head already proved, plus those that cover files two members both touched and the files the batch regenerated; an unmapped file refuses (the normal selection stands) | linux, windows |
| `fieldkit ship batch status` | Batch merge (many PRs, one branch, one CI, one merge): The batch journal: what was collected, joined, left out and why, each CI result, the culprit and how it was found, what merged | linux, windows |
| `fieldkit ship gh-release` | Publish a complete GitHub release under the mandate: validate every required installer and its Actions proof, verify a draft online, then promote it to Latest | windows, linux, darwin |
| `fieldkit ship push --tag` | Push ONE new version tag through the mandate gate: a tag the mandate's tags: patterns allow, on a commit GitHub already has (or that this push carries); a tag is never moved or deleted | windows, linux, darwin |
| `fieldkit ship tags` | Every tag of a repository classed (release, version without a release, archive/*, other) from git ls-remote --tags and git tag --sort=-creatordate, only real candidates flagged (unreachable, duplicate, local-only); one owner command for any GitHub deletion; with --all every non-archived repo of the owner in one table | windows, linux, darwin |
| `fieldkit shot` | Read numbers off a screenshot, and reason about what they mean | windows, linux |
| `fieldkit shot` | Compare two screenshots the way a person does: find the place (grid), cut it out (crop), enlarge without smoothing (zoom), stack two, contact sheet, and measure text (stroke width, blur, coloured smoothing) | windows, linux |
| `fieldkit shot speedtest` | Pull download, upload and ping off a speedtest screenshot (never guesses) | windows, linux |
| `fieldkit shot verdict` | From several speedtest shots, say WHICH LAYER is limiting | windows, linux |
| `fieldkit sitrep` | A situation report a reader can take in a few seconds at a time: template, check, render (six languages), doctor; gather = every fact collected with no model (P34) | linux, darwin, windows, freebsd |
| `fieldkit skills validate --strict` | Validate a skill's Agent Skills metadata and folder contract; recommendations are errors | windows, linux, darwin |
| `fieldkit skills package` | Package one valid skill directory into a deterministic .skill archive without overwriting existing files | windows, linux, darwin |
| `fieldkit skills sets` | Skills load on demand: Claude Code lists them by name only (skills used in the last window_minutes keep their description), other agents get one stub skill; find and load read a skill when needed; --check flags a startup list that grew back | windows, linux, darwin |
| `fieldkit skills` | Agent Skills (agentskills.io, the standard Anthropic gave the Agentic AI Foundation) - every spec rule checked on every skill, network doors in adopted third-party skills, installed copies against the sources, license/compatibility aligned, third-party skills rebuilt from a pinned upstream; plus the adopted skill-creator scripts (package, benchmark, eval) | windows, linux, darwin |
| `fieldkit snapshot diff` | Show exactly what changed between two recorded snapshots | windows, linux |
| `speaker-loudness-fix` | Loudness compressor for quiet laptop speakers (PipeWire/PulseAudio); undo puts back the output you had. A missing SC4 plugin stops it with the sudo command to run (never waits on a password) | linux |
| `speaker-loudness-status` | Is the speaker loudness compressor installed and active? (read-only) | linux |
| `fieldkit stranger` | The stranger test - download a project the way someone else would (fresh clone, fresh environment, empty home folder, the documented install) and see whether its tests and cards pass | windows, linux |
| `fieldkit strikes` | TWO STRIKES - a branch or PR that failed CI twice is parked (ci-wait, push and task start refuse it) and the plan goes on | windows, linux |
| `fieldkit survey` | Facts about a repository before reading it - languages, build systems, tests, licence, big files, privacy, git | windows, linux |
| `fieldkit sync` | Keep this machine's harness level with GitHub; take only fast-forwards CI proved on Windows and Linux | windows, linux |
| `fieldkit ownership take-drive` | Request UAC and take ownership recursively on one local Windows drive | windows |
| `fieldkit ownership take` | Request UAC and take ownership of one Windows file or directory | windows |
| `fieldkit task` | Headless tasking - start a job from a brief file with no click on any coding agent (antigravity, agy, codex, gorilla-opencode, claude) with a specific model and thinking level (or prompts 'WHICH CODING AGENT, WHICH MODEL WITH WHICH REASONING LEVEL WOULD YOU LIKE TO START?' if unspecified); enforces per-agent quota guards | windows, linux, darwin |
| `fieldkit teach` | A teaching log from a session transcript: every command a session ran, in order, with what came back | linux, darwin, windows, freebsd |
| `fieldkit telemetry` | Telemetry off and cut out - a project's source scanned for telemetry SDKs, endpoints and collectors; this machine's toolchain opt-outs and firewall blocks checked | windows, linux |
| `fieldkit terminal` | Open a terminal window in front of a person with a command ready: ask waits for their Enter, run runs at once | linux, darwin, windows |
| `fieldkit testcost` | What the checks cost and the cheapest set that is enough - a passed tree is never re-tested (tree-hash cache in the pre-commit hook), narrow local, wide on CI (direct covers inside the fieldkit/testcost_policy.yaml budget, the rest deferred to CI), changed files mapped to their tests (data files through tests/testmap.yaml and their package; `unmapped --all` must print 0, CI enforces it), budgets from measured runs, every refusal logged | windows, linux, darwin |
| `fieldkit thermal ensure` | The machine thermal governor is always running: start it when it is down, install the keeper that checks it at logon, every 5 min and on resume; heavy work refuses while it is down (Windows and Linux) | windows, linux |
| `fieldkit thermal monitor` | Keep the processor cool while something heavy runs (a build): lowers the CPU cap when hot, speaks, puts it back (Windows and Linux) | windows, linux |
| `fieldkit thermal profile` | Which cooling profile the laptop is on now (run it with no value), or switch to quiet, balanced, performance or off (Windows and Linux) | windows, linux |
| `thermal-profile-daemon` | Step the Sony VAIO's firmware fan profile (silent, balanced, performance, forced) with the temperature (Linux) | linux |
| `fieldkit tidy` | Prove which work is in the published release and reconcile drift, stale branches and unmerged work across local and GitHub checkouts | windows, linux, darwin |
| `fieldkit tidy plan` | Preview proven reconciliation actions (fast-forward, ship, recycle, prune, park briefs) without mutating checkouts | windows, linux, darwin |
| `fieldkit tidy prove` | Prove whether every local branch, worktree and dirty change is already in the published GitHub release | windows, linux, darwin |
| `fieldkit tidy run` | Reconcile proven repository drift with journaled restore lines (dry-run by default; --apply executes) | windows, linux, darwin |
| `fieldkit tidy status` | Read-only repository drift and stale branch inventory within a 10 s budget | windows, linux, darwin |
| `fieldkit tidy verify` | Verify that local checkouts match origin/main and the latest published release with zero unproven drift | windows, linux, darwin |
| `fieldkit token-audit` | Where the tokens of Claude Code sessions went - API calls, context sent per call (average, peak, 100k bands), cache reads and writes, tools used most, text injected by the harness's own hooks, and the API-credit dollars | windows, linux, darwin |
| `fieldkit.autopilot.toolrouter` | Tool router - a command that does by hand what a harness tool does (recursive file search, folder sizes, text search over a tree) is refused with the tool's command, for Claude Code and Antigravity | windows, linux |
| `fieldkit tools external` | Inspect an external tool catalog's cards as data: schema, bounds, paths; never runs them, never grants trust | windows, linux, darwin |
| `fieldkit repair tpfan-config-verify` | TPFanControl.ini: switch the Active= mode safely and verify TPFanControl.exe against a caller-given SHA-256 pin | windows, linux, darwin |
| `fieldkit.desk.trashmenu` | Windows 11 first right-click menu entry "Empty with Gorilla Trash..." (signed sparse MSIX + IExplorerCommand DLL; build, trust, register, status) | windows |
| `fieldkit triage` | Name a build, install or release failure from its log, and run the stored checks (old icon shadowing the new one, stale GNOME icon cache, rolling download URL deleted, push refused by the mandate); `triage self-test --kind install\|release` proves they fire | windows, linux |
| `fieldkit trim` | Run a command and keep its output small for a model - ANSI codes, progress frames and repeated lines removed, a long log cut to head, tail and error lines, the whole kept in a local file, the command's own exit code | windows, linux, darwin |
| `fieldkit update` | What on this machine is behind what was published, and the line that fixes it | linux |
| `fieldkit version-sync` | Every place a project states its version agrees - manifests, lock file, packaging, installer, headers, the built program | windows, linux |
| `videokit` | Phone video: doctor (check/install + per-video VFR/HDR/rotation), analyse (cached, real timestamps), events/draft, shake/shakecompare (phase-correlation jitter), flow (freezes, hard joins), lock (OpenCV gimbal/tripod/similarity, streamed), render (best-second waits, per-segment stabiliser by measured jitter, dissolves, gamma, sharpen) | windows, linux |
| `fieldkit voice` | A voice worth listening to on Linux (Windows is untouched) | linux |
| `fieldkit voice clean` | Remove voice models that are not the chosen one, only once it works | linux |
| `fieldkit voice doctor` | What this machine has for speech, what it needs, and how it will SOUND | linux |
| `fieldkit voice install` | Fetch and wire up the neural voice, system-wide, user-level only | linux |
| `fieldkit voice say` | Speak one sentence through whatever this machine is configured to use | linux |
| `fieldkit wait` | Wait on a condition, never on a clock - poll a command (exit code or regex) or a file, with a deadline | windows, linux |
| `fieldkit watchdog` | Keep this laptop online, or say so out loud when it cannot | windows, linux |
| `fieldkit watchdog install` | Start the watchdog at login (Linux only; Windows already has a scheduled task) | linux |
| `fieldkit watchdog pause` | Stop the alarm for a while, for a deliberate offline test | windows, linux |
| `fieldkit watchdog status` | Is this laptop online, on which network, and is the alarm paused | windows, linux |
| `fieldkit watchdog test` | Say the offline alarm once, to hear what it sounds like | windows, linux |
| `fieldkit web browsers` | Every browser installed on this computer (registry, .desktop files, app bundles, the Gorilla Firefox tree): version, engine and the stdlib method that drives it | windows, linux, darwin |
| `fieldkit web doctor` | Which installed browsers cannot be driven and the one step that would fix each (asks, never installs or changes anything) | windows, linux, darwin |
| `fieldkit web fetch` | A web page as text: the HTTP reader first, an installed headless browser (Chromium family dump-dom, Firefox 129+ over WebDriver BiDi, Safari) only when blocked or empty; throwaway profile, vendor channels off, nothing installed | windows, linux, darwin |
| `fieldkit web search` | A web search through the engines Gorilla OpenCode uses (Brave, Ecosia, Mojeek, Marginalia): plain HTTP, an installed browser when blocked; results as title, url, snippet | windows, linux, darwin |
| `fieldkit webtest` | Start local web servers, wait for their ports, run a test command (Playwright, pytest, anything), then stop every server's whole process tree - the adopted webapp-testing skill's with_server.py job, without its orphaned servers | windows, linux, darwin |
| `fieldkit wifi` | Why the wifi is slow, answered from the hardware rather than from guesses | linux |
| `fieldkit wifi card` | What this machine's radio can really tune, read from the card not guessed | linux |
| `fieldkit wifi channels` | Which 2.4 GHz channel is actually free, with the argument for the choice | linux, darwin, windows, freebsd |
| `fieldkit wifi doctor` | The link, the card's real limits, and which layer is the bottleneck | linux |
| `fieldkit wifi scan` | Every network in range, with the band named honestly rather than from the SSID | linux |
| `fieldkit wifi upgrade` | Can this machine's wifi card be replaced, and what cannot be known from software | linux |
| `fieldkit win11 run app-debloat apply` | Remove preinstalled apps by tier: light, moderate or super | windows |
| `fieldkit win11 run app-debloat check` | Remove preinstalled apps by tier: light, moderate or super: what is on now (read-only) | windows |
| `fieldkit win11 run copilot apply` | Turn Copilot off (settings; optionally remove the app) | windows |
| `fieldkit win11 run copilot check` | Turn Copilot off: what is on now (read-only) | windows |
| `fieldkit win11 fit` | Which service-profile entries would be WRONG on this PC (no SIM, WSL, shares, printers...): run before a services profile | windows |
| `fieldkit win11 modules` | The Windows 11 tweaks modules: is each complete (its check, its change with a preview, its undo)? | windows, linux |
| `fieldkit win11 oem` | Who made this PC, and are the maker's hardware-button services present (protected on Lenovo)? | windows |
| `fieldkit win11 run onedrive apply` | Block OneDrive on this machine (policy and scheduled tasks) | windows |
| `fieldkit win11 run onedrive check` | Block OneDrive on this machine: what is on now (read-only) | windows |
| `fieldkit win11 run recommendations apply` | Turn off Start menu recommendations, tips and suggestions (per user) | windows |
| `fieldkit win11 run recommendations check` | Turn off Start menu recommendations, tips and suggestions: what is on now (read-only) | windows |
| `fieldkit win11 run services apply` | Disable background services by profile: light, moderate or super (cumulative) | windows |
| `fieldkit win11 run services check` | Disable background services by profile: light, moderate or super: what is on now (read-only) | windows |
| `fieldkit win11 run text-input-guard apply` | Install a guard that ends a stuck TextInputHost (the touch-keyboard host) when it eats the CPU | windows |
| `fieldkit win11 run text-input-guard check` | Install a guard that ends a stuck TextInputHost: what is on now (read-only) | windows |
| `fieldkit win11 run update-deferral apply` | Hold Windows feature updates for 3, 6 or 12 months (security updates still install) | windows |
| `fieldkit win11 run update-deferral check` | Hold Windows feature updates for 3, 6 or 12 months: what is on now (read-only) | windows |
| `fieldkit win11 run update-distribution apply` | Stop Windows Update sharing downloads with other PCs (Delivery Optimization peering) | windows |
| `fieldkit win11 run update-distribution check` | Stop Windows Update sharing downloads with other PCs: what is on now (read-only) | windows |
| `fieldkit win11 run visual-effects apply` | Turn off Windows animation and transparency effects (per user) | windows |
| `fieldkit win11 run visual-effects check` | Turn off Windows animation and transparency effects: what is on now (read-only) | windows |
| `fieldkit win11 run xbox-services apply` | Disable the Xbox background services | windows |
| `fieldkit win11 run xbox-services check` | Disable the Xbox background services: what is on now (read-only) | windows |
| `wintrace` | Inspect your own Windows computer for intrusion, read-only, with Windows' own APIs (the Linux reflexes Windows lacks): ss (sockets + process + signer + hosted services; flags network-reachable listeners whose binary is not validly signed), fuser (who holds a file open, Restart Manager), modules (every DLL/EXE/.node mapped into a process and its signer), svc (services in a process), whodraws (windows in Z order; which windows of other processes lie over a process's window or sit at a point; no screenshots), opensnoop (files opened per process for N <= 120 s: Kernel-File ETW via logman, tracerpt to CSV, one UAC click), doctor | windows |
| `fieldkit repair worktree-classify-recycle` | Classify git worktrees against origin/main and PR state (merged, open-pr, unmerged, +dirty); lists only clean merged ones as recyclable, with the command; deletes nothing | windows, linux, darwin |
| `fieldkit xzcheck` | An xz archive is as small as xz can make it and unpacks within a memory cap (.xz, .tar.xz, a .deb's members) | windows, linux |
| `fieldkit zero` | The agent net, the military way - 'Zero has been established': one net control station (Zero) for every agent session, an epoch that fences a second Zero out (split-brain refused), a 2IC for failover, check-ins on a lease (comms check / radio check), roll calls answered with a fixed sitrep, LATE / SILENT / MISSING stations on the PLAN.md Board and in the owner inbox, a dead cable revived, clocks compared, an append-only hash-chained net log with acked, retried messages; the command layer: orders per station (objective, ground, done), ground claims enforced by the PreToolUse hook (a write on another station's ground or outside its own is refused), drift and idle-without-done flagged by the scheduled check, a station idle asked why, Zero woken only by a NEW finding (the 2IC through the inbox when Zero is silent), orders carried across rotation. Also `fieldkit net VERB`. | windows, linux, darwin |
| `fieldkit zero hooks` | Inspect native Zero inbox hooks for Codex, Gemini CLI, and Antigravity with live station check-in evidence | windows, linux |
<!-- tools:end -->

---

# For developers: how it works, and how to check it

Written for someone who will audit, fork or change the code. It covers the same release as the plain-language part above; neither is a summary of the other.

<!-- developer track: in full, on this page -->

### Summary

Covers `v0.10.25..v0.10.26` (PR #821, PR #822, PR #823, and PR #824). Delivers the unified Antigravity Harness (`fieldkit/lifecycle/antigravity_harness.py`), visible `[SUPERSEDED -> ...]` sidebar renaming and unpinning on rotation (`fieldkit/antigravity/session_start.py`), rotated-session termination notices (`fieldkit/antigravity/hooks.py`), fresh zero-context IDE side sessions (`--side` / `--replace`), cross-language Python/Rust/Go no-console spawn enforcement (`fieldkit/no_console.py`), Rust `DETACHED_PROCESS` spawn hardening, and `fieldkit hog consoles` flood/orphan reaping.

### Known alternatives considered

Auto-archiving rotated conversations inside `start_session()` was considered and rejected so operators retain sidebar visibility for post-rotation inspection and archive manually. Using `CREATE_NO_WINDOW` alone for all Rust child spawns was replaced with `DETACHED_PROCESS` (`0x0000_0008`) plus `CREATE_NO_WINDOW` fallback for shell and shim invocations.

### Architecture impact

Consolidates Antigravity `ConversationService` administration into `fieldkit/lifecycle/antigravity_harness.py`, updates `fieldkit/cli.py`, `fieldkit/desk/tools.yaml`, and `fieldkit/desk/aliases_generated.yaml` (521 published tool cards), extends `fieldkit/antigravity/session_start.py` with `open_side_sessions()` and `_mark_old_conversation_superseded()`, adds cross-language scanning in `fieldkit/no_console.py`, and registers `gorilla-tidy` in `fieldkit/emerge/inventory.yaml`.

### Toolchain

```
Python 3.12 (pytest CI on Linux and Windows), Rust/Cargo (gorilla-tidy, gorilla-audit, agy-tools), GitHub Actions CI
```

### Resource deltas

No additional runtime memory overhead; adds 599+ lines in `fieldkit/lifecycle/antigravity_harness.py` and unit tests across six test modules.

### Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/lifecycle/antigravity_harness.py` | Added unified Antigravity Harness commands (`list`, `archive`, `delete --confirm --backup`, `pin`, `audit`, `skills`, `export`, `dispatch`, `sweep`, `mark-superseded`, `watchdog`) | Antigravity sidebar administration required ad-hoc HTTP calls and separate scripts. | Single loopback-validated CLI module handles session lifecycle, Economy audit, skill parking, backup-first delete, and superseded marking. |
| `fieldkit/antigravity/session_start.py` | Added `open_side_sessions()` (`--side`, `--replace`, `--delete-old`) and `_mark_old_conversation_superseded()` | Rotated sessions kept their original title and pinned state; side sessions required manual UI creation. | Rotation unpins and renames predecessors to `[SUPERSEDED -> <successor>]` with tag `superseded` without auto-archiving; `--side` opens fresh zero-context IDE sessions. |
| `fieldkit/antigravity/hooks.py` | Added `_rotated_terminate_response()` in `pre_invocation()` and `post_invocation()` | Post-rotation termination returned empty output without naming the successor session. | Returns `injectSteps` with the successor title and short ID alongside `terminationBehavior: terminate`. |
| `fieldkit/no_console.py` | Extended no-console static gate to Python, Rust, and Go sources | Static checks only guarded Python subprocess calls. | Detects bare Windows console spawns in Python, Rust (`Command::new`), and Go (`exec.Command` / `exec.CommandContext`) with `proc_allow.yaml` allowlisting. |
| `fieldkit/hog/consoles.py` | Added 60s flood detection and orphan shell reaping | Only reported empty console windows. | Detects and reaps shell floods and orphaned `powershell`/`pwsh`/`cmd` processes safely. |

### Subsystem changes

**ANTIGRAVITY:** Unified harness CLI, loopback-only `ConversationService` validation, `[SUPERSEDED -> ...]` renaming, `--side`/`--replace` session launching, and card consolidation in `fieldkit/desk/tools.yaml`.

**WINDOWS-NO-CONSOLE:** Rust helper crates (`rust/gorilla-tidy/`, `rust/gorilla-audit/`, `rust/agy-tools/`) use `DETACHED_PROCESS` with `CREATE_NO_WINDOW` fallback and `Stdio::null()`; `fieldkit/no_console.py` enforces rules across Python, Rust, and Go.

### Test coverage

- **Added:** Added unit tests in `tests/test_antigravity_harness.py`, `tests/test_antigravity_rotate_300k.py`, `tests/test_antigravity_session_start_ide.py`, `tests/test_no_console_spawn.py`, `tests/test_hog_consoles.py`, and `tests/test_alias_coverage.py`.
- **Removed:** None.
- **Notes:** Verified green on GitHub Actions Linux and Windows CI matrices for PR #821, PR #822, PR #823, and PR #824.

### Security posture

All `ConversationService` HTTP calls pass through `validate_ls_address()` which enforces strict loopback (`127.0.0.1` / `::1`) fail-closed. `ANTIGRAVITY_CSRF_TOKEN` is transmitted only in the loopback HTTP header and never written to logs or disk. `fieldkit privacy scan` passes with zero findings.

### Deployment

**Prerequisites:**
- Python 3.11+ and Git installed.
- Optional: Rust toolchain (`cargo`) if rebuilding `gorilla-tidy` via `fieldkit emerge`.

```bash
# Fetch and check out tag v0.10.26
git fetch --tags origin && git checkout v0.10.26
# Expected: HEAD is now at f8523cac
# Verify Fieldkit version and no-console gate
python -m fieldkit --version && python -m fieldkit.no_console
# Expected: 0.10.26 and 0 finding(s)
# Verify Windows console hygiene (Windows only)
python -m fieldkit hog consoles
# Expected: PASS (empty: 0, terminal windows: 0, floods: 0, orphan shells: 0)
```

**Rollback:**
  1. Check out the previous release tag.
     `git checkout v0.10.25`

### Known issues

**[medium]** PreInvocation hook with `systemMessage` + `terminationBehavior: terminate` does not block new user prompts on rotated sessions in Antigravity IDE. (deferred to v0.10.27)
- Cause: Antigravity's `PreInvocation` contract requires `errorMessage.userMessage` paired with `terminationBehavior: terminate`.
- Remedy: Upgrade to v0.10.27 once released, which switches `_rotated_terminate_response()` to `errorMessage.userMessage`.

### Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| PR #821, PR #822, PR #823, and PR #824 are included in v0.10.26 | 📄 stated in input | git log v0.10.25..v0.10.26 merge commits #822, #823, #824 |
| No additional runtime memory overhead is introduced by the CLI harness module | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*
