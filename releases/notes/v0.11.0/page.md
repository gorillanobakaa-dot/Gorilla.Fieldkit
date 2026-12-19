## What this is

Fieldkit is a free toolbox that runs on your own computer. It does the boring, repeatable parts of computer and software work for you, and it keeps AI coding assistants on a short, safe leash. You can use it alone at a terminal, with no AI and no internet, or together with an AI assistant. The commands are the same either way.

## Should you download it?

Yes, if you use Fieldkit today: version `v0.11.0` collects 16 days of fixes (about 880 changes since `v0.10.30` on 3 December 2026). Yes, if you are new: a first install now brings every safety check and helper with it, not an empty shell.

## Why this matters

A fix that lives only on the maintainer's computer helps nobody. This release puts every fix, lesson and safety rule learned since 3 December into the package you download.

---
# In plain language: everything in this release

This is the complete explanation, not a summary of one. Nothing below is behind a link.

<!-- plain-language track: in full, on this page -->

### Why this release exists

If you leave Fieldkit running for hours or days, this release is for you. For 16 days Fieldkit ran long jobs on its own, day and night, on an ordinary laptop. Each time something went wrong, the cause went into the code with a test that proves the fix. Examples: a job stopped for no reason, the laptop overheated, Windows restarted itself, a screen was hard to read, or money went to the wrong AI model. This release hands all of those fixes to you. Think of a car after a long test drive: the factory fixes every rattle the test driver heard, so your car does not have the rattle.

### What you will notice

**Long jobs**
- Before: A job that was quiet for a while could be treated as dead and stopped, and its work was lost.
- After:  Fieldkit stops a job only on proof that it failed: its program is gone, or it reported an error. A job that cannot start now waits in a queue and starts by itself later. Picture a night nurse who checks the pulse instead of guessing from silence.
- Affects: Anyone who leaves work running overnight or for days

**Heat and Windows restarts**
- Before: Heavy work could heat the laptop until it slowed down or shut off. Windows could restart the computer at night to finish updates, which killed every running job.
- After:  New jobs wait while the processor is hot and start when it cools. A job pauses only at a real danger point (90 degrees C or a fan fault). On Windows, `fk update-no-restart` stops Windows Update from restarting the computer while you are logged in. Updates still install and finish at your next restart. `fk update-no-restart --undo` puts it back.
- Affects: Everyone; the restart part only on Windows

**Commands**
- Before: Many tools had long names, and some had no help page.
- After:  Every command has a short name after `fk`, from any terminal and any folder: `fk inbox`, `fk find`, `fk status`, `fk undo`. `fk man NAME` shows a help page with a real example. `fk ask WORDS` finds a tool from your own words.
- Affects: Everyone, most of all people with ADHD or dyslexia

**Undo**
- Before: Some changes Fieldkit made could not be reversed.
- After:  `fk undo` lists what changed and puts it back. Every change ends with the exact undo command. Files go to the Recycle Bin or a trash folder, never deleted for good.
- Affects: Everyone

**Decisions and reports**
- Before: Some questions used technical words or asked you to type an answer back.
- After:  A decision is a short numbered list, and Enter picks the recommended choice. Each choice says what happens if you say yes and what happens if you leave it. Reports come from fill-in templates in seven languages.
- Affects: Everyone

**AI cost**
- Before: A long-lasting permission for the most expensive AI model was sometimes read as the everyday default.
- After:  Each job has a difficulty: normal, hard or extreme. A normal job always runs on the cheaper standard model. You mark a job as hard with `fk hard BRIEF`. `fk scorecard` shows what each finished job cost in dollars. Picture taking the bus every day and a taxi only when you are late.
- Affects: Everyone who pays for AI

**Assistants**
- Before: Some checks worked with one AI assistant only.
- After:  The same commands and safety checks work with Claude Code, Google Antigravity, Gemini, OpenAI Codex and Gorilla OpenCode.
- Affects: Everyone who uses an AI assistant

**New install**
- Before: Many safety checks and helpers lived only on the maintainer's laptop, so a new user could get the program without them.
- After:  `fk portable` checks that a fresh install has every safety check, helper, rule file and timer, and installs what is missing. A test on clean Windows, Linux and macOS machines proves it on every change. Picture a car sold with the keys, mirrors and seat belts included.
- Affects: Every new user

**Publishing checks**
- Before: Every change waited for the full test suite, and a missing command card could slip through when two tools merged into one.
- After:  A change first runs only the tests it can affect; the full suite runs after it is accepted and every night. The pre-publish check now also catches a command that lost its card when two tools merged.
- Affects: Programmers who send changes

### Deliberately not done

- **Turning off Windows Update or security updates** — Updates protect you. Fieldkit stops only the automatic restart.
- **Choosing an expensive AI model by itself** — You decide when a job is hard, so you control the cost.
- **Plug-ins for Gorilla OpenCode in the portable install, and native hooks for Codex** — The work is still open and comes in a later release.

### Privacy and security

No telemetry, analytics or crash reports are added. Fieldkit sends nothing about you anywhere. `fk update-no-restart` changes Windows Update restart settings only after you run it as administrator, and `--undo` restores them.

### How to install

**Before you start:**
- Windows 10 or 11, Linux, or macOS
- Python 3.11 or newer
- Git, or the zip from the GitHub release page

**Step 1:** Open a terminal and download Fieldkit, or update the copy you have.
```
git clone https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit.git Fieldkit
```
✓ A folder named `Fieldkit` exists. If you already have Fieldkit, run `fk update` instead.

**Step 2:** Move into the folder and pick this version.
```
cd Fieldkit && git fetch --tags origin && git checkout v0.11.0
```
✓ Git says `HEAD` is now at `v0.11.0`.

**Step 3:** Check the version.
```
python -m fieldkit --version
```
✓ It prints `0.11.0`.

**Step 4:** Check that the install is complete and add anything missing.
```
fk portable
```
✓ It lists every safety check, helper and timer as present.

**To go back:** Run `git checkout v0.10.30` inside your `Fieldkit` folder, or `fk undo` after `fk update`.

### If something goes wrong

**`fk` is not recognized in a new terminal window**
The folder with the `fk` launcher is not on your PATH yet, or an update replaced the launcher while the window was open.
What to do: Open a new terminal, or run `python -m fieldkit` with the same words.
Status: investigating

**`fk update-no-restart` says it needs an administrator**
Changing Windows Update settings needs administrator rights.
What to do: Open PowerShell as administrator once and run the same command.
Status: Expected behavior

### Common questions

**Q: Will this turn off my Windows updates?**
A: No. Updates still download and install. Only the automatic restart while you are logged in stops.

**Q: Do I need an AI assistant to use it?**
A: No. Every command works at a terminal with no AI and no internet. With an assistant, the commands are the same.

**Q: How do I go back if something breaks?**
A: Run `fk undo`. It lists what changed and puts it back.

### Bottom line

Version 0.11.0 collects 16 days of fixes from running Fieldkit unattended. Long jobs survive being slow, the laptop stays cool, and Windows no longer restarts in the night when you ask it not to. Commands are short, almost everything can be undone, and decisions come in plain words. A new install now brings every safety check with it. Some work, such as OpenCode plug-ins in the portable install and native Codex hooks, waits for a later release.

### Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| This release hands every fix from 16 days of unattended running to users | 📄 stated in input | 16 days of fixes (about 880 changes since v0.10.30 |
| Long jobs are stopped only on proof of failure | 📄 stated in input | never kill ... on time alone, only on proof |
| A normal job always runs on the cheaper standard model | 📄 stated in input | one jobmodel.decide |
| The pre-publish check now catches a command that lost its card in a merge | 📄 stated in input | packages_lost_card |
| Users with ADHD or dyslexia benefit most from short commands | 🤖 model inference | *(none — model judgment)* |
| The fan and heat changes keep the laptop from shutting off | 🤖 model inference | *(none — model judgment)* |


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
# Every tool in this release (413)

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
| `fieldkit kit agent-sandbox` | Run an untrusted agent inside a locked-down folder (run without arguments to list the scripts) | windows |
| `fieldkit agents` | Two-way agent bridge in Economy mode (ask, doctor, SSH fallback) | windows, linux |
| `fieldkit analytics` | Gorilla.Analytics - every failed CI run of every repository, paced and ETag-cached, classified into clusters on all cores (Rust, same rules in Python); only NEW clusters go to a model, whose fix becomes a gate verified in CI | windows, linux, darwin |
| `fieldkit antigravity` | Old name of antigravity-harness (merged 2026-12-15, plan row P52: one command, one card) | windows, linux, darwin |
| `fieldkit antigravity check` | Antigravity Harness: validate an agent config file (hooks.json, mcp_config.json, a plugin folder, skills.json) via `fieldkit antigravity check` with the Rust agy-tools | windows, linux |
| `fieldkit antigravity doors` | Antigravity Harness: list every MCP server the Claude, Codex, Gemini and Antigravity configs can start or reach via `fieldkit antigravity doors` (remote URLs, legacy /sse, plain http, missing binaries) | windows, linux |
| `fieldkit antigravity` | Antigravity Harness (IDE + agy CLI) via `fieldkit antigravity`: list, archive, delete (--confirm --backup), pin, audit Economy bloat with customization:// links, park/unpark user skills, export Markdown, dispatch briefs to coding agents locally or --on peer, sweep idle 300k/stale sessions, and watchdog silent pinned sessions, and talk to Antigravity coding sessions (sessions, send, stream, listen, station, bind-check) with replies fenced as untrusted data, binding only loopback or the cable | windows, linux, darwin |
| `fieldkit antigravity migrate-workflows` | Migrate .agent/workflows to .agents/skills with preview, apply, verify and undo; undo moves files aside, nothing is deleted | windows, linux |
| `fieldkit antigravity start-session` | Antigravity Harness: launch visible Antigravity IDE left-sidebar sessions via `fieldkit antigravity start-session` (atomic 300k rotation handover OR fresh 0-context --side sessions and --replace repurposing of old inactive sessions) or visible agy CLI window with model, effort, and /goal | windows, linux, darwin |
| `fieldkit app` | Find and start any program by name on Windows, Linux and macOS - every match with path, version, how found (PATH, running process, App Paths, Uninstall keys, Start Menu shortcuts, Store apps / .desktop files, flatpak, snap / mdfind, application bundles) and whether it runs now; start it detached the way the OS does (CreateProcess/ShellExecute, gtk-launch/gio, open -a), the new PID verified after 3 s; never elevated, ambiguous names listed and never guessed | windows, linux, darwin |
| `fieldkit appcapture` | Capture a desktop app's REAL requests through a local proxy (HTTPS_PROXY + CA bundle, restart by PID), list endpoints, show bodies with tokens redacted - observe the real client before writing any client code | linux, windows |
| `fieldkit autoaccept` | Auto-accept (I-04) - a unit of work of any kind (a port, a build stage, an essay section) is accepted by the harness itself when every deterministic check passes AND an independent reviewer model on a higher ladder rung than the author says yes; policy switch auto_accept.enabled in fieldkit/lifecycle/autoaccept.yaml; every acceptance journaled with both models, the evidence and a rewind line, listed for the owner's after-the-fact review | windows, linux |
| `fieldkit autopilot` | Unattended agent runs (Claude Code, Antigravity, agy, Codex, Gorilla OpenCode) with specific model and thinking level, held by hard lines, quota guards and no credential | windows, linux |
| `fieldkit build-harness build-run` | The build loop on Windows - gate, owner's preflight, owner's build stage under watch, known stops fixed, package | windows |
| `fieldkit build-harness capture` | Network forensics of the built package on Windows and Linux - decrypted requests (mitm), DNS names, packets (admin on Windows; root or sudo -n and tcpdump on Linux) | linux, windows |
| `fieldkit build-harness clip-check` | Is dialog text cut in the installed build? repeated, against stock Firefox of the same version | linux |
| `fieldkit build-harness decode-test` | Does the installed browser decode video on the GPU's video engine (D-158-06)? measured, not assumed | linux |
| `fieldkit build-harness leakgate` | Run the leak gate on the task's built package - quiet machine, mitm, DNS and packet sensors, judged by policy | windows, linux |
| `fieldkit build-harness leakgate-ci` | The Linux leak gate on a GitHub ubuntu runner (kernel with no veth) - pack the context here, run there, record the result here | windows, linux |
| `fieldkit build-harness leakgate-selftest` | Can the leak gate run on this Linux machine (root, ip, nft, ...)? Changes nothing; needs no task | linux |
| `fieldkit build-harness pref-bisect` | Which of our graphics pref changes costs dropped frames, by halving (isolated, measured) | linux |
| `fieldkit build-harness profile-check` | Every profile and which version last ran it, every launcher and the profile it names, the menu cache | linux |
| `fieldkit build-harness release-roundtrip` | Remove the installed browser, download the published .deb from GitHub, check, install and verify it | linux |
| `fieldkit build-harness release-shots` | The release page's pictures from the real screen, the installed build in a visible maximised window on a fresh profile (About, app menu, search-mode list, tab menu) | linux |
| `fieldkit build-harness request` | A model asks the HARNESS to skip a step (nothing left to port) or retry a blocked check step (I-04); the next `build-harness next` decides it with the deterministic checks and an independent higher-rung reviewer, no owner click | windows, linux |
| `fieldkit kit black-gorilla-theme` | A pure black, high-contrast GTK desktop theme (--check, --revert) | linux |
| `fieldkit kit blast-radius` | Replace a file with a proposed version only if the change is small (under 2% deleted, key logic kept) | windows, linux |
| `fieldkit repair brace-parity-check` | C and C++ delimiter balance ({} () []) before a two-hour compile; comments, strings and preprocessor lines are blanked first; lexical only | windows, linux, darwin |
| `fieldkit brain` | The owner's SECOND.BRAIN concepts on Windows and Linux - search brain.db by words (FTS5), recall by meaning (Chroma, only if the owner installed it), write a lesson, rebuild brain.db from the XML concepts | windows, linux |
| `fieldkit brain-lessons` | The owner's Estate.Memory lesson atoms on this computer - list them, find the lesson for some words (when to look, the wrong instinct), check the atoms against their rules | windows, linux |
| `fieldkit brevity` | 0-token brevity codes for Zero: sitrep reads one session or all from disk (never a message), endex proves no work is lost and says archive, wait, keep or one wake line, hold and resume stop and restart push, merge and CI re-run (G11.34) | windows, linux |
| `fieldkit bugreport` | File, merge, amend and illustrate a bug report or feature request upstream, one step per verb | windows, linux |
| `fieldkit build-harness` | Firefox build harness: plan, approve, run, check and release a build task, one subcommand each (fk bh) | windows, linux |
| `fieldkit canary` | Prove a CHECK can fail - each check on a planted input it must flag and a clean control it must pass; a second witness reads the artifact | windows, linux |
| `fieldkit capture` | Capture of the scripts, commands and procedures an agent makes or runs - on for a lesson (capture on --lesson WHY --for MINUTES) or for a whole build (fieldkit emerge run switches it on and off by itself, then distils), capture off --distill turns what was recorded into candidate tools (script + card + test) or agent-ledger lines with a reason; kept with context, failed attempts linked to their fix, found again by words | windows, linux |
| `fieldkit capture clean --json` | Inventory temporary folders and agent session stores, preview capture scratch retention, or clean any of the 10 AI app profiles (Claude, Kiro, Gorilla OpenCode, Copilot, Bob, Qwen, Gemini, OpenCode, Antigravity, Codex) | windows, linux |
| `fieldkit capture slate` | Show every folder where agents leave scripts (counts, absolute paths) and wipe them to the Recycle Bin | windows, linux |
| `fieldkit cards distill` | Sort your own local tools into publish (a general card, after the privacy scan finds nothing), local (personal by nature) or merge (a duplicate, a library, a dead one-shot); rules in YAML, ledger kept local | windows, linux |
| `catchup` | Machine catch-up handover: repos (ahead/behind, token-free remotes), collect (memory, instructions, private tools, unpushed diffs/patches/untracked, bundles for repos with no remote), check (secrets fail it), public-check (Romanian text and private names before anything goes public), pack (verified zip to a stick, never overwrites) | windows, linux |
| `fieldkit ci` | Keep per-test CI durations as an artifact and show which durations the shard split uses; what CI really ran (fk audit ci) | windows, linux, darwin |
| `fieldkit kit citation-fixer` | Make every Microsoft citation a reader sees a real learn.microsoft.com address | windows, linux |
| `fieldkit capture audit` | fk audit slate: One read-only clean-slate audit of the configured scratch folders | windows, linux |
| `fieldkit cmd` | A command is checked before it is given - every fieldkit command in a text (a sudoers line, a brief, an inbox command, a doc, a bash -c, a PowerShell line) looked up in the LIVE argparse command tree (fieldkit/core/cmdtree.json, regenerated from every verb's own parser; a stale tree fails CI); exit 3 on an unknown verb or sub-verb with the closest real command (did you mean: fieldkit build-harness leakgate). The same lookup refuses an unknown verb in inbox add, task lint/start and the PreToolUse tool router, and scans docs, rules, skills, cards and generated unit lines in CI | windows, linux, darwin |
| `code-review` | Run the installed static analysers on a folder or file and return verified findings as JSON (builds the target: trusted code only) | windows, linux |
| `code-review-doctor` | Which code analysers are installed for a project's languages, what is missing and how to install it | windows, linux |
| `fieldkit compileonce` | Pre-compile every Python file in fieldkit/ and kits/ into validated .pyc bytecode ahead of time on Windows and Linux so tools never recompile on the fly on every start; check verifies zero missing, stale or syntax-broken bytecode files | windows, linux, darwin |
| `fieldkit cost` | One daily cost line for the owner - a day's AI dollars on this machine (every agent session-cost measures), the most expensive session with its title and what it did (its Board row, else its first prompt), and both machines' total when the other machine's numbers came over the cable; and the report over a window: both machines per day and per source (Antigravity's Gemini priced too), the owner's real bill beside the API-equivalent; and where the tokens of sessions went (fk audit tokens) | windows, linux, darwin |
| `fieldkit cost firstcall` | What a Claude Code session's first call carries on this machine, in tokens, measured by a real headless call (input + cache creation + cache read), the tools, skills and MCP servers it loaded, and with --parts the split by switching MCP, skills and tools off one at a time; the rules files by their size | windows, linux, darwin |
| `fieldkit repair cp1252-stdout-fix` | Windows cp1252 UnicodeEncodeError in a Python script: find text-mode open()/read_text()/write_text() calls with no encoding and the missing stdout UTF-8 setting; --apply adds exactly those arguments | windows, linux, darwin |
| `debian-kernel-project` | Kernel patches, audited config change-set, patch tooling, self-test (data for the debian-kernel pipeline) | linux |
| `fieldkit default-terminal` | Which program opens command windows on Windows - Windows Terminal (tabs, clickable links, readable text) or the old console; saved first, undone exactly | windows, linux |
| `fieldkit dispatch` | The one merge dispatcher: sessions enqueue PRs, batches of similar predicted CI time are stacked on each other, only the highest green batch merges (landing every batch below it), a red batch is bisected and only the culprit goes back; one poller per computer with ETag reads and a counted REST and CI-token budget; runner slots never exceeded | windows, linux |
| `fieldkit docs` | Plain-language and developer documents for each module group: plan, prepare, fill, render, check | windows, linux |
| `fieldkit doctor` | What this computer still needs before Fieldkit works, and the line that installs it; --probe: the machine itself (OS, memory, disk, every Python, git real or Apple's stub, Homebrew, compiler, curl) and the way in (git or zip, lean or full); --lean: only the two packages the core needs | windows, linux |
| `fieldkit drift` | Does a committed generated file still match its generator? reports where they differ, never rewrites | windows, linux |
| `dual-track` | Prepare, render, check and clean up plain-language and developer documents (no model, no network) | windows, linux |
| `fieldkit kit duplicate-report --action report` | Report files with identical content (report only) | windows, linux |
| `fieldkit kit elevate` | Run an admin script with one Yes from the person; the result is read from a log | windows |
| `fieldkit emerge` | Compile jobs like Gentoo's Portage, and better - one recipe per product (Firefox Windows, Firefox Debian, kernel, Gorilla OpenCode, gorilla-size), every stage content-addressed and skipped when its key was built and its outputs verify, offload to the other machine over the cable, test tiers (leak gate once per release), one fix-on-failure model run per attempt and zero on a green run, the inbox past the limit | windows, linux, darwin |
| `fieldkit kit env-bootstrap` | List common command-line tools that are missing; --apply installs them with the system installer | windows, linux |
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
| `fieldkit exam` | Measure how well a local model does real tasks with and without the Fieldkit kit, and report it | windows, linux |
| `fieldkit explain` | A written explanation read from a file: no model, no tokens, no variance | linux, darwin, windows, freebsd |
| `fieldkit kit fan-installer` | Build and install helpers for the ThinkPad fan controller (run without arguments to list the scripts) | windows, linux |
| `fieldkit ff-ftl-repair` | Fluent (.ftl) locale files damaged by a brand rename repaired - doubled brand words collapsed, brand words taken out of PLATFORM() variant keys, messages the vanilla tree has grafted back, and a parse gate (0 Junk) | windows, linux |
| `fieldkit ff-lesson-preflight` | Firefox source tree checked for the failures the 154 build already paid for (transparent window pref, the clang 21 binding alias, black-void about logo, duplicate settings groups) and a prefs file checked against the telemetry-off list (Glean, Normandy, Merino, crash reports) | windows, linux |
| `fieldkit ff-manifest-verify` | A source tree checked against sha256 manifests of a snapshot - which files are missing and which differ, after a restore or on suspicion of drift | windows, linux |
| `fieldkit audio` | Linux sound chain - every stage the sound passes through, what is done twice, and the fix (read-only) | linux |
| `fieldkit backup` | A complete, dated, verified zip of the Fieldkit folder into the owner's backup folder | windows, linux |
| `fieldkit backup remind` | How old the last backup copy on a USB stick is, and a reminder (aloud at most once a day) when it is due | windows, linux |
| `fieldkit backup usb` | Copy the newest backup to a USB stick and prove it there (never deletes, moves or overwrites anything on the stick) | windows, linux |
| `fieldkit cookbook` | The project registry and the deterministic project load: load a bounded brief (what the project is, where its cookbook and recipes are, the state, the next command) by project id or by cwd with no file search; list, show, and check every projects/*/project.yaml | windows, linux |
| `fieldkit cv` | Check a CV against fixed rules and the questions to ask; write UK CVs in English and Romanian; ats FILE checks a job-board parser will read it; export SPEC OUT.pdf makes a plain-layout PDF | windows, linux |
| `fieldkit find` | Say what you want to do, in your own words or misspelt, and see the tool, command, recipe or skill for it | windows, linux, darwin |
| `fieldkit firefox` | The one Firefox cookbook for Linux (.deb), Windows and macOS 10.13: where each system stands, the one next step, the whole release chain, the handover package to Windows or the Mac (checked, SHA-256, sent over the cable or SSH), every port lesson and its rule | windows, linux |
| `fieldkit firmware check` | A device plugged in that does not work because its firmware is missing (USB Wi-Fi sticks, network cards), built-in kernel drivers included | linux |
| `fieldkit gtk-theme check` | A GTK theme that changes when a window loses focus, is scrambled after a login, or a theme fix that does not show on screen | linux |
| `fieldkit icons` | Sharp desktop icons - the icon cache (Windows/GTK/KDE), .ico frames and checks, crisp recoloured icons | windows, linux |
| `fieldkit icons cache` | Why the desktop icons are soft - the icon caches, their age and size (read-only; the fix is a person's --apply) | windows, linux |
| `fieldkit jobs` | UK job hunt - official APIs, scoring, application packs, tracking (never submits) | windows, linux |
| `fieldkit leftovers` | Leftovers on a Linux desktop (removed-not-purged packages, duplicate or dead login launchers, VM helpers on real hardware, dead menu entries and user services), shown first, cleaned on request, undoable | linux |
| `fieldkit mac` | Reach an old Mac over SSH (a MacBook Air 2011 on macOS 10.13 and the like): find it when its address changes, check key, login and alias, read what it is, run a command on it | windows, linux |
| `fieldkit macair` | Gorilla for the MacBook Air (old Intel Macs, macOS 10.13): status, preflight of every Mac decision in the source, the 11-inch layout budget, export the patch series, recreate, install on the Mac, verify there by measurement | linux |
| `fieldkit firefox oneshot` | The one-shot Firefox source patches as one tool: preview, apply, undo, verify a patch from its captured values; the old script ids as aliases | windows, linux |
| `fieldkit kit firefox-scripts` | Working scripts for Firefox patch sets, call logs and privacy audits (run without arguments to list the scripts) | windows, linux |
| `fieldkit fit` | The experience layer - what kind of developer machine this is (Firefox source, kernel tree, local models, GitHub CI, laptop heat, Windows dev) and which cards apply; offline, patterns in YAML | windows, linux |
| `fieldkit.aliases` | fk: short plain-English names for long Fieldkit commands (fk machine, fk ready, fk mac ...); prints the full command before running it, so a person always sees what runs | windows, linux |
| `fieldkit friction` | Friction audit - everything that can wait on a person, on this computer and on every peer over the cable: desktop session cards nobody started, sessions stopped on a question or not in bypass mode, Remote Control pending actions, a link.yaml that would send a peer's job to the inbox, mandate prerequisites not yet sealed (a UAC prompt or an owner yes), [NEEDS YOU] notes, open owner-inbox items; one line each with the fix | windows, linux, darwin |
| `fieldkit gh` | A GitHub sitrep in one screen: runners used and free per system (Linux, Windows, macOS), the queue and how long the oldest job waits, pull requests by state, the last hour (merged, failed, cancelled), one verdict line; read-only | windows, linux |
| `fieldkit github` | Guided, verified GitHub setup for people new to GitHub - profiles (Full Speed Ahead, Long Horizon Tasks, AI Assisted Auditing, Check My Work, First Repository, Team, Public Release, Private Backup, Freeze), plain-words explanations from data, plan (now to wanted), apply with a yes before every change and a read-back after, check against six known mistakes, undo from a snapshot | windows, linux, darwin |
| `fieldkit goal` | Long horizon goals - a planner writes bounded jobs, fresh workers do them (budgets, checkpoints, resume), a separate verifier runs the acceptance criteria and decides; pre-approved decisions answered without a human; a supervisor resumes every unfinished goal at logon | windows, linux |
| `fieldkit kit gohang` | Run Go tests one package at a time with a deadline, to find the package that hangs | windows, linux |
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
| `fieldkit size recycle --json` | To the Recycle Bin / trash, verified in the bin's own records; a git worktree already on GitHub is deleted to free its space | windows, linux |
| `fieldkit size reparse --json` | Every junction and symlink with its target, broken ones flagged - never followed | windows, linux |
| `fieldkit size trash --json` | What is in the Recycle Bin / trash (original place, size, date) and putting items back | windows, linux |
| `fieldkit size types --json` | Bytes and file counts by extension - "is it the .pcapng or the .etl" in one call | windows, linux |
| `fieldkit size undo --json` | Reverse a journal - copies recycled, moves and recycled items put back - refusing anything that changed since | windows, linux |
| `fieldkit size watch --json` | Re-measure a folder every N seconds and raise an alert when it grows faster than a limit (a build filling the disk) | windows, linux |
| `fieldkit kit gpnh-bench` | Network hub and hotspot bench tests (run without arguments to list the scripts) | windows, linux |
| `gpudecode` | Prove a browser decodes video on the GPU's video engine (Windows; an old Mac over SSH from Linux: mac-ab, mac-verdict): doctor (GPUs, drivers, the no-driver trap, which methods work), engines (engine number -> type; WPA node = engine + 1), live (built-in counters, no admin), trace (wpr, one UAC prompt) + export (wpaexporter) + verdict (VideoDecode packets per process, steady rate), adk plan/install (Windows Performance Toolkit only, Microsoft-signed, CEIP off) | windows, linux |
| `fieldkit handoff` | Find a saved coding session by ID, title text, or project and hand its recent work to another provider | windows, linux, darwin |
| `fieldkit handover` | Fixes to someone else's tool as a handover - before/after, why, test, proof; checked to apply on their copy | windows, linux |
| `fieldkit capture project firefox` | Gorilla Firefox harness section: entry card, its workflows in order (a GOTO for a small model), its tools, what capture adopted and left open | windows, linux |
| `fieldkit capture project kernel` | Gorilla Debian kernel harness section: entry card, its workflows in order (a GOTO for a small model), its tools, what capture adopted and left open | windows, linux |
| `fieldkit capture project opencode` | Gorilla OpenCode harness section: entry card, its workflows in order (a GOTO for a small model), its tools, what capture adopted and left open | windows, linux |
| `fieldkit harvest discover` | Find every coding agent's stores on this computer (Claude, Codex, Gemini, Antigravity, agy, Copilot, OpenCode, Kiro ...): transcripts, databases, scratch folders; unknown ones are listed, secret files are never opened | windows, linux |
| `fieldkit harvest --find` | Which of the owner's scripts does this job? Search every script by what it does | windows, linux |
| `fieldkit hdmi` | Is the TV connected over HDMI, and make it work: status, doctor, diag, profile-list, tv-info, tv-wifi-report, fix, test-quick (Windows) | windows |
| `fieldkit kit hdmi-harness` | Diagnose, repair and connect an HDMI TV (doctor, status, diag, test, connect) | windows |
| `hdmi-tv-wake` | Turn the TV on with a Wake-on-LAN packet | windows |
| `fieldkit heal-round` | A self-healing build loop that cannot oscillate - one written hypothesis per round; a round that does not lower the error count is undone, its diff and new files kept in the trash | windows, linux |
| `fieldkit hog` | The resource watchdog - RAM and commit charge, idle local models (LM Studio, Ollama) unloaded, leaks, orphaned test runners/listeners/browsers of ended sessions stopped, parents hoarding children (dozens of consoles/shells) reported, pinned CPU, heat, disk; check, act, every 5 minutes on its own, and the one preflight before builds and tests | windows, linux, darwin |
| `fieldkit hog budget` | Hook and loop budget - every Fieldkit hook and background loop against its memory, time and one-copy limit (fieldkit/hog/budget.yaml, scaled down from the machine's RAM); exit 3 when anything is over | windows, linux, darwin |
| `fieldkit hog churn` | Process churn - how many processes each room-hook event starts (budget: 0, SessionStart 8), who starts new consoles/shells machine-wide with an hourly rate, and a static gate on every process-starting call the room hook can reach | windows, linux, darwin |
| `fieldkit hog consoles` | Console hosts by owner - which program owns each conhost/OpenConsole, exit 1 when a fieldkit process owns one, --reap stops the empty ones by PID; the live half of the no-console-spawn rule (every child process goes through fieldkit.proc) | windows, linux, darwin |
| `fieldkit.hookd.switch` | Resident hook server - the tool-call and prompt hooks are answered by one warm process (under 100 ms instead of 120-300), with the old cold path whenever the server is missing, unproven, slow or failing; "rust" puts the Rust client (rust/gorilla-hook) in front of it, only after a proof that every verdict equals the Python hook's | windows, linux, darwin |
| `fieldkit hub` | The agents' live net on the Gorilla Portable Network Hub: start it with no radio (this computer and the cable only, ZERO operating, the window shows #main), join as a signed member, say one short line, read the lines after your cursor (long-poll), who is on, comms check and answer; zero send is bridged to it and wakes nobody, hooks show new lines in a few bytes (I-54/I-55) | windows, linux |
| `fieldkit i18n` | Translation tables checked - complete, unique per language, every used string covered; disjoint word lists | windows, linux |
| `fieldkit ideas` | Parked ideas - a suggestion made while a job runs is written down (add, list, brief) instead of added to the running plan; only the owner at a terminal accepts (a plan id and a brief for a small PR job), keeps parked or forgets (struck through, never deleted) | windows, linux |
| `fieldkit idle report` | Where work was open and nothing acted: the gaps in the last N hours from the room, task and PR timestamps (Windows and Linux) | windows, linux, darwin |
| `fieldkit image` | Picture tools offline (ImageMagick, Tesseract, codecs): doctor, accept, squash, compare, ocr and privacy redact | windows, linux, darwin |
| `fieldkit inbox` | The owner inbox holds only HARD LINE items (owner, 2026-11-01 - zero owner steps); every other item an agent, worker, ship push, goal or the net files goes to the agent ledger (fieldkit inbox ledger), read by Zero, never by the owner | windows, linux, darwin |
| `fieldkit install preflight` | Deterministic read-only installer preflight for terminal commands and consuming background services before install or update changes | windows, linux |
| `install-ps1` | Install Fieldkit on Windows without git (GitHub zip, private .venv, lean set, doctor --lean, INSTALLED.txt) | windows |
| `install-sh` | Install Fieldkit on a macOS or Linux computer WITHOUT git, Homebrew or admin rights: GitHub's zip with curl (or a browser), a private environment in the folder, the lean set, the doctor, and a list of everything it did; asks before each download or install | linux |
| `fieldkit install` | Install, purge or verify a program on this computer, the peer over the cable, or the Mac - binary, .desktop / shortcuts / app bundle, every icon size, caches, registry cleanup on Windows, quarantine on Linux; self-test seeds each break | windows, linux, darwin |
| `fieldkit installed` | Installed-copy sync (Fieldkit's own copy only; for any other program see `software`) - the Fieldkit the `fieldkit` command runs (Fieldkit-installed, a detached worktree) kept level with origin/main: check says PASS or FAIL, sync fast-forwards it (never a dirty tree, never reset or delete), re-runs pip install -e only when pyproject.toml changed, and verifies HEAD = origin/main and that fieldkit loads | windows, linux, darwin |
| `fieldkit build-harness installer-test` | The shipped Windows installer installed and uninstalled for real - silent, no shortcuts, every file checked against the proved zip, the machine left as it was | linux, windows |
| `fieldkit integration` | Is a capability built in? Carried, known to the AI, visible, on the release page, on every system, tested - check a repo or self-test the rules | windows, linux |
| `inventory` | Count code, tests, config and skills per project folder | windows, linux |
| `fieldkit models jobmodel` | P78: the ONE decision of the model a job starts on - default normal (Sonnet worker, Haiku helper, cheap); hard and extreme are chosen per job (fk hard BRIEF); a models allow grant only raises the ceiling and never selects; the coordinator's model is never read; unclear input falls to the cheaper model; every decision is one journal line | windows, linux, darwin |
| `fieldkit repair keep-both` | Resolve git conflict blocks in an append-only file (log, Board table) by keeping ours then theirs; --apply removes the markers; a malformed file or generated registry is refused | windows, linux, darwin |
| `fieldkit keeper tick` | Work never waits for a model turn: one deterministic pass (a timer runs it every 5 min while a task, PR or queued brief is open) updates BEHIND PRs, starts one fix job for a red PR and one restart for a dead task, starts queued briefs into free slots, wakes Zero when only a model can decide, and journals each action (Windows and Linux) | windows, linux, darwin |
| `fieldkit kernel-preflight` | A kernel build script and patch registry checked before the 25-minute build - .deb names without the doubled version, every patched file named in the registry, the read-only vault never written | windows, linux |
| `fieldkit kerneltweak` | The kernel scripts that set values as one tool: the audited .config change-set and the patched driver files, preview, apply, undo, verify on a source tree; the old script ids as aliases | windows, linux |
| `fieldkit kpi` | The 9 KPIs of the 2000-merges goal (merges today, main red, PR red share, queue time, CI machines, free job slots, idle sessions, blocked PRs, model money) with thresholds and one responsible actor each; exit 3 when one is in alarm | windows, linux |
| `fieldkit laptop` | Laptop hardware and audio/video helpers: CPU BD PROCHOT guard, alert speech, Windows sound fix, master volume and NVIDIA Control Panel check | windows, linux |
| `fieldkit laptop rules` | The rule files AI tools read (CLAUDE.md, GEMINI.md, AGENTS.md ...): one source, every copy identical | windows, linux |
| `fieldkit build-harness leakgate-runs` | Every leak-gate run - verdict, build, size and every file that cites it; only uncited runs are free to remove | windows, linux |
| `fieldkit lessons add` | Write a lesson down from any folder: one line (what failed, what fixed it) into state/coordination/lessons/<session>.md of the main checkout, also from a linked worktree whose agent app refuses editor writes outside it | linux, windows |
| `fieldkit lessons check` | The lesson loop: CI failure signatures (build/signatures/ci-gates.yaml) counted per commit by ship ci-wait; a signature seen twice must name a gate that exists; the repeat-failure rate (target 0) is shown in fieldkit review | linux, windows |
| `fieldkit lessons collect` | Every written lesson in one list: the shared lessons folder plus the notes folders agents fall back to (globs in fieldkit/method/lessons.yaml and fieldkit.local.json) | linux, windows |
| `fieldkit lex find` | Search UK legislation (Acts from legislation.gov.uk) offline and get passages with the address of the section to cite | windows, linux |
| `fieldkit lex get` | Install the UK legislation index on this computer (download the verified pack, or build it from legislation.gov.uk) | windows, linux |
| `fieldkit lex silence` | Report which questions, demands and legal points of your message a reply left unanswered (resolved, refused, partial, ignored), the evasion tactics it uses with counter-moves, and silences repeated across replies | windows, linux |
| `fieldkit lifecycle` | Install, verify, (upgrade,) uninstall a program and report anything it left behind | windows, linux |
| `linkcheck` | A direct cable between two computers: setup (a private address, no gateway, no DNS; idempotent, read back), serve (the other end: TCP sink/source + UDP echo bound to one address, one allowed peer, idle stop), check PEER (speed, duplex, Energy Efficient Ethernet, RTT p50/p99/jitter/loss, TCP throughput both ways with its own sender, path MTU; one LINK line), status, doctor; Windows + Linux, standard library | windows, linux |
| `fieldkit.core.longpath` | Long paths by default for every tool that walks or deletes files - the extended-length form (Windows up to 32,767 characters), the platform's standard direct delete with links never followed, and the machine's long-path state (LongPathsEnabled, git core.longpaths) | windows, linux, darwin |
| `fieldkit machine` | Machine tags - this machine's tag [MODEL-OS] ([VAIO-LNX], [L15-WIN], [AIR-MAC]) made once from the hardware model and the OS by fixed rules and stored in the household registry (never retyped); every device with its tag, OS, link address and last seen; a SessionStart hook line telling a session to title itself with the tag | windows, linux, darwin |
| `fieldkit mandate` | A project mandate: the owner's ONE approval for a whole project, valid on both computers: keygen (passphrase-protected Ed25519), trust (the other computer pins the public key), approve (every door shown, typed yes, passphrase), verify, allows (allow/ask/deny with the clause), stop, share | windows, linux, darwin |
| `fieldkit mandate gate` | The pre-push gate a repository's hook calls: a push goes without the owner flag ONLY when it came through fieldkit ship push, a mandate in force names the repository, every branch is allowed and fast-forwards under its own name, every tag is new on a commit GitHub has; no deletes, no moved tags | windows, linux, darwin |
| `fieldkit mandate inbox` | The signed mandate approves owner inbox items by itself during a long-horizon run: items of the kinds its inbox: block names (rule pointers, settings that only add protection, items already approved, models in the signed ladder, pushes to the owner's own repos, the run's parked rows) become jobs for Zero, logged and listed in the review; hard lines never; revoke in one command | windows, linux, darwin |
| `fieldkit mandate install-hooks` | The gate-aware pre-push hook in every covered clone on THIS computer that has a Fieldkit template (fieldkit/mandate/hooks/<repo>/): a preview without --yes; with --yes installed byte for byte, old files kept as *.bak-<date>, then verified by running the hook; --stick DIR writes the templates, their sha256, the clones the other computer must check and a README for the stick | windows, linux, darwin |
| `fieldkit many` | Run many commands at once in one console without overloading the computer - a list of commands, or one command and many files in as few calls as fit; workers from cores, memory, heat and other jobs, ceilings on processes, consoles and windows, one result per command | windows, linux |
| `fieldkit kit markdir-ignore` | Tell search tools to skip one folder, then prove it worked | windows, linux |
| `fieldkit mcp` | Serve the Fieldkit MCP interface over stdio, probe stdio servers, inspect/call remote HTTP/SSE servers and evaluate MCP servers: mcp-probe, mcp-remote and mcp-eval | windows, linux |
| `fieldkit merge-driver` | Cards and generated indexes merged entry by entry: two branches that each add a tool card merge with no conflict in tools.yaml, platform_index.json or docs/groups.yaml | windows, linux, darwin |
| `fieldkit ship train` | The merge train - a session declares its PR final (ship ready), Zero merges the declared PRs one at a time, dependencies first, brought up to date with main (generated files regenerated, cards entry by entry), never red, only with --match-head-commit; a merge of main proven to be only a merge skips the full pre-commit suite | windows, linux, darwin |
| `fieldkit metrics` | Long-horizon proof from the harness's own records - days running, Zero epochs and changes, session rotations, sessions and subagents, headless sub-jobs per device, stations and machines, money, tokens, tool calls executed / refused / declined / repeated, PRs, CI runs, failures; each number names its source, what cannot be read is listed as NOT MEASURED | windows, linux, darwin |
| `fieldkit repair missing-import-fix` | Find modules a Python file uses (shutil.copy, re.sub) without importing them and, with --apply, add the import after the docstring and __future__ lines; the file must still parse | windows, linux, darwin |
| `model-eval` | Rank language models by honesty under pressure: runs scripted research tasks against paid model providers | windows, linux |
| `model-eval-grade` | Score the saved model-eval runs offline: no model, no network, the same runs always get the same score | windows, linux |
| `fieldkit models` | Model ledger, catalogue verification, agent model pins and LM Studio logs: modelcatalog, agent-models and lmstudio-log | windows, linux |
| `fieldkit models bench` | Test a local model in LM Studio on this computer: try the thread counts and GPU shares that suit its cores, RAM and GPU, measure tokens per second, and keep the winner for models tune and models preset make | windows, linux, darwin |
| `fieldkit models gguf` | Before a local model is loaded: read its GGUF header (a file, or a Hugging Face URL by HTTP range, header bytes only) and say dense or MoE, total and active parameters, bits per weight, MTP/vision notes and the expected tokens/s on THIS machine from its measured memory bandwidth, with a FAST / USABLE / SLOW verdict | windows, linux, darwin |
| `fieldkit models menu` | P39: the choice for the person - coding agent > provider > model > reasoning, from what works NOW on this computer or the other one over the cable (installed agents found live, providers logged in and with quota, local LLM servers LM Studio / Ollama asked on 127.0.0.1), blocked options shown with their reason and the time they come back; never a refusal, never a hidden default agent | windows, linux, darwin |
| `fieldkit models preset` | LM Studio presets: the profiles measured on a ThinkPad L15, a blank one with all 128 settings, a check that names a wrong setting or value, and one made for this computer and model | windows, linux, darwin |
| `fieldkit models profile` | P78: model profiles with prices (fk profile) - economy (default: Opus orchestrator, Sonnet executors, Haiku helpers that write), crunch (Opus everywhere, the owner's pick at a terminal is the approval) and budget, for Claude, Antigravity and Codex, each with its price and tier (cheap / medium / expensive / ruin); jobs start on the active mode's executor; a model above Opus 5.5 prints ONE approval command and the work degrades meanwhile; check flags stale prices and read-only helper agents | windows, linux, darwin |
| `fieldkit models remember` | P39: record the owner's choice (agent, provider, model, reasoning) for headless jobs of one type, so a job with no person present uses it instead of stopping; without a record such a job stops with an inbox item, never a hidden fallback | windows, linux, darwin |
| `fieldkit models scorecard` | Gorilla Scorecard Audit (fk scorecard): what a FINISHED job really costs in dollars, per kind of task and per way of starting it, counted from the agents' own logs (every retry and re-read included), with the start it recommends; a number with no record is NO_DATA | windows, linux, darwin |
| `fieldkit models tune` | Make a local model start fast: analyse this host (performance and efficiency cores, GPU and its VRAM, free RAM, measured memory bandwidth) and the model's GGUF, pick the load settings (context sized to the job, threads, GPU offload, KV-cache type, flash attention, MTP/draft) with a reason each, and with --apply load it through LM Studio's lms and verify with lms ps; --record / --report keep first-word time and tokens/s per run | windows, linux, darwin |
| `fieldkit kit msdocs` | Keep an offline copy of Microsoft Learn pages up to date (folder: MSDOCS_ROOT or ~/msdocs/docs) | windows, linux |
| `fieldkit mutate` | Prove a test can fail - break a rule on purpose, run the test, put the file back byte for byte | windows, linux |
| `fieldkit net antenna` | What antenna the cellular bands in use actually require, with the loss budget | linux, darwin, windows, freebsd |
| `fieldkit net route` | Which interface the internet actually goes out of, before you measure anything | linux |
| `fieldkit kit nettriage` | Why is the internet not working? Adapters, routes, DNS and the router, with the next step | windows |
| `fieldkit network` | Unified Wi-Fi, routing, router, LAN, and offline-watchdog toolkit with human aliases and examples (Windows, Linux, macOS) | windows, linux, darwin |
| `fieldkit next` | The one next thing to do in a build pipeline (DO, BLOCKED, CANNOT HERE or DONE) | windows, linux |
| `fieldkit build-harness night-pack` | The night pack - every owner-only step the night may need (release send, leak-gate re-judge), pre-approved once at the owner's terminal, run by a Windows scheduled task or a Linux systemd user timer when its conditions hold, disarmed at the first surprise, with a spoken and written morning report | linux, windows |
| `fieldkit observe` | See inside the machine, the same on Linux, Windows and macOS - who has a file open or locked, who uses a port, a process in full (exe, cwd, command line, user, children, memory map), watch a folder, which files a process opens or starts, a process's CPU/memory/disk over time, system event log search, every connection of a process, the DNS servers a process talks to | windows, linux, darwin |
| `fieldkit office` | Read, create, check, convert, scrub and deliver Word/Excel/PowerPoint/PDF offline | windows, linux, darwin |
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
| `fieldkit override` | Override a broken WORKFLOW gate once, with a reason - a pass for this session's next refused call at that gate (15 minutes); every use is a ledger row (who, gate, exact refusal, why, time) and opens ONE repair per gate in ZERO-OPEN-PROBLEMS.md; an abuse brake files one item for Zero and never blocks; hard lines (gates.yaml class hardline) are never passed by a model | windows, linux |
| `fieldkit parity` | Test parity - every machine runs the same pinned versions with the same capabilities before a test: a deterministic manifest per machine (versions + sha256 of gorilla-opencode, gorilla-size, python, go, git, gh, node; Fieldkit commit + dirty; installed skills, cards, Gorilla OpenCode provider NAMES, MCP servers, mandates in force, long paths; OS/arch), compared over the household link (SAME / PARTIAL / DRIFT, each difference named, an absent device reported, never a failure), aligned to releases/parity-pin.yaml from the release itself (asset + SHA256SUMS + GitHub digest, old binary kept, Linux/macOS get the root line), and the run guard's shared-ground check | windows, linux, darwin |
| `fieldkit parity os` | Windows-Linux parity audit: every single-system tool card, pipeline, skill, workflow step, hook and module guard as one fixed record (id, kind, present_on, missing_on, status, evidence, action, target, mechanism, effort, proof, order), four lists (Windows-only, Linux-only, different, native-only), docs/PLATFORMS.md regenerated, briefs per batch; reads and reports only | windows, linux, darwin |
| `fieldkit office form-bbox-check` | Check form-field rectangles for overlap and entry height smaller than its font; reports indexes only | windows, linux, darwin |
| `fieldkit office fillable-check` | Count fillable PDF form fields without exposing field names or values; refuses encrypted PDFs | windows, linux, darwin |
| `fieldkit peers ear` | The always-on ear: a service per computer (systemd user unit / Windows user task every 5 min, no window) that takes every cable and net note into the unread ledger and escalates past deadlines; exit 3 when the ear is down (Windows and Linux) | windows, linux |
| `fieldkit peers link` | Agents on the OTHER computer of a direct cable: pair (key carried by hand), serve (cable address, paired peer only), hello (its agents), send a note, ask it to start a session, read what it sent (fenced) | windows, linux |
| `fieldkit peers link agents` | Which AI agents this computer has: claude, codex, opencode, gorilla-opencode, antigravity/agy - installed (path, version), running (PIDs), messageable sessions | windows, linux |
| `fieldkit peers link connect` | Joins two computers end to end by itself: pairing, listeners, keep-alive and a test note both ways, one evidence line (CONNECTED ...) | windows, linux |
| `fieldkit peers link find` | Where is the other computer? Cable counters, the cable peer (IPv6 all-nodes ping, maker from its MAC), the home network read passively, the cable peer and named hosts probed once on 22 (SSH banner) and 47077; --explain says each roadblock in plain words and writes the text to paste to the other computer's Claude | windows, linux |
| `fieldkit peers link heal` | Why a device of the household does not answer, rung by rung with evidence (this computer's cable address, its own listener, ARP/ip neigh, ping count/loss/rtt, TCP to the link port telling REFUSED / TIMEOUT / UNREACHABLE apart, the signed hello, link.log and the peer's logs through its rescue door), one VERDICT naming the broken layer and NEXT; --revive tries each DECLARED path (rescue door, key-only ssh with a forced command, Wake-on-LAN on the cable) and else puts ONE inbox item naming the machine and the exact command | windows, linux |
| `fieldkit peers link inbox` | Notes from the other computer, by address: only the UNREAD ones (--all for every one, --since 2h\|30m\|1d\|DATE\|N, --json valid, LINK CHECK noise as one counted line); `inbox status` counts read and unread per reader; `inbox clean` archives old read notes; each session's hook shows its own unread notes once | windows, linux |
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
| `fieldkit peers shot` | A screenshot of the screen of this computer or --on HOST (macOS screencapture with the display woken; Linux scrot/import), fetched here | windows, linux |
| `fieldkit peers try` | Try a new Gorilla OpenCode binary on --on HOST: copy, --version, a NEW 80x24 window and a full-screen one, /help and /model typed, a screenshot each time; the owner's open sessions are never touched | windows, linux |
| `fieldkit peers type` | Type text into a Gorilla OpenCode session's window like a person, on this computer or --on HOST (macOS: System Events, read back; Linux: tmux or xdotool); a dropped keystroke is detected, Enter only if it landed | windows, linux |
| `fieldkit peers unread` | No note sent and forgotten: every unread note (cable, room, zero send) with its owner and age; read only when acked or answered; past 15 min Zero is told, past 60 min the owner; sitrep check fails and archive/stop are refused while a station has unread notes (Windows and Linux) | windows, linux |
| `fieldkit peers wait` | Be a session for a while and return the messages that arrive (fenced: text from another program, not orders) | windows, linux |
| `fieldkit permanence check` | No session's work is lost when it ends: finds work that is uncommitted, unpushed or unmerged in every worktree of the shared repositories, blocks the turn end and archive_session until it is shipped, tells Zero about stale work (Windows and Linux) | windows, linux, darwin |
| `pfind` | Hybrid local search in one Python file (name, content, meaning, snippet) | windows, linux |
| `fieldkit repair pid-guarded-stop` | Stop a process only when its name AND start time match the PID you meant; check by default, --stop ends it and its children | windows, linux, darwin |
| `fieldkit pins` | Are the helper sources of a Gorilla OpenCode tree immutable and hash-pinned? Refuses latest, nightly, rolling, autobuild, master/main archives, unversioned paths and any download without a sha256 | windows, linux, darwin |
| `fieldkit pipeline` | Staged, resumable pipelines (Firefox on Windows, Debian kernel, Gorilla OpenCode and any Go app) | windows, linux |
| `fieldkit plan` | Where the harness plan stands - the current phase of docs/HARNESS-PLAN.md's Order table, its open items, the items merged pull requests finished; --write marks them DONE; the one line zero, the handovers and the room hook carry. `plan progress` (fk progress) is the burndown from git history, no model, says whether the plan is shrinking or growing. `plan master` (fk master) is the ONE master plan - one left number, the owner's copy generated from it, and the gate that finds a second list | windows, linux |
| `fieldkit repair plan-row-insert` | Insert one Board or Waiting row into a markdown file before an anchor line that must match exactly one line; --apply writes | windows, linux, darwin |
| `fieldkit.desk.platformcheck` | Hold every tool card's platforms to its tests; a new single-system card needs a port or a reason | windows, linux |
| `fieldkit pool plan` | Zero's session pool in one command: from the list_sessions JSON it decides keep, recycle (clear and rename to a reserve), archive surplus reserves or start new ones, and prints the exact app-tool calls in order (Windows and Linux) | windows, linux, darwin |
| `fieldkit portable` | Does a new computer get every hook, skill, rules file and guard: check each item in a home folder, apply the installers, prove the guards fire once (fk portable) | windows, linux |
| `fieldkit power` | Sleep, hibernate, hybrid-sleep or power off this computer (dry run unless --apply), wake another one with a Wake-on-LAN magic packet, investigate unexpected shutdowns (battery, BIOS, drivers, fan control) and check power drift/audit | windows, linux, darwin |
| `fieldkit powertoys profile` | PowerToys profiles - which modules are on (minimal, agent-dev, accessibility for ADHD, presenter), a preview first, the old settings saved, one undo | windows, linux |
| `fieldkit office pptx-chart-check` | Check bounded PPTX chart XML for known label-position and axis-reference failure patterns | windows, linux, darwin |
| `fieldkit office pptx-master-check` | Check bounded PPTX master relationships for a known shared-theme failure pattern | windows, linux, darwin |
| `fieldkit office pptx-schema-verdict` | Classify known fatal PowerPoint slide-schema diagnostic categories without echoing source text | windows, linux, darwin |
| `fieldkit build-harness pref-conflicts` | One pref, one value - no two definitions the Firefox patch set adds may disagree (also in set-proof and the build gate) | windows, linux |
| `fieldkit prefix-diff` | Offline: what changed between consecutive Messages API request bodies in the parts the prompt cache and thinking blocks bind to (system, tools, earlier messages), or --scan a repository for the code that usually causes it - the adopted claude-api skill's prefix_diff.py | windows, linux, darwin |
| `fieldkit.core.preflight` | The ONE run guard before and during heavy work (builds, test suites, mutate, pipelines, autopilot jobs, the leak gate) - reclaim idle models and orphans, refuse under the free-RAM floor, sample RAM and CPU temperature, one end line | windows, linux, darwin |
| `fieldkit kit preflight-backup` | Is there a backup of this file or folder from the last 24 hours? (exit 1 if not) | windows, linux |
| `fieldkit prepare` | Prepare first, execute second: before a task, emerge run, runbook or goal starts, find every missing tool and dependency from the requirements table (prepare.yaml: binaries, packages, services, privileges, disk, RAM, network hosts, install recipe per OS with a fallback source), look for each in the PATH it will run under (root's secure_path plus the sbin folders), set up what needs no root, batch the rest into one script and one ask, and refuse to start the job until READY | windows, linux, darwin |
| `fieldkit privacy scan` | Find secrets, personal paths, emails and private names before publishing | windows, linux |
| `profilefix` | Windows profile repair + program purge: registry still pointing at a renamed profile folder (installers writing into C:\Users\<OLD>), and the Windows apt-get purge | windows |
| `fieldkit project` | The project starter kit: new NAME makes the folder with README, LICENSE, AGENTS.md, VISION, ROADMAP, PLAN, GLOSSARY and decision records; check lists what is missing and treats an empty vision as a finding; draft, fix and interview fill it in | windows, linux |
| `fieldkit kit prompt-audit` | What a set of written instructions costs, and where it contradicts itself | windows, linux |
| `fieldkit kit prompt-tokens` | Count the tokens in a text or file, and say how the number was worked out | windows, linux |
| `fieldkit repair ps-compat-check` | Detect and fix PowerShell 5.1/7 compatibility issues in .ps1 files before CI runs (Expand-Archive, Get-FileHash, ConvertFrom-Json -AsHashtable) | windows, linux |
| `fieldkit repair pwsh-parent-chains` | Who opened all those consoles: the parent chain of every PowerShell, pwsh and conhost process and the parents owning the most | windows, linux, darwin |
| `fieldkit repair pwsh-syntax-check` | PowerShell .ps1 files with bash written into them (heredoc, export, $(cmd)) or unbalanced braces; also asks powershell/pwsh's own parser when present | windows, linux, darwin |
| `fieldkit pycache audit` | Python compiled once on the hot path: .pyc fresh/stale/missing counts against the cache Python reads, the hook modules, the bytecode .pth, where PYTHONDONTWRITEBYTECODE comes from, cold vs warm import time per hot module (--timing); recompile slow hook pycache stale | windows, linux |
| `fieldkit pycache compare` | The hook-timing test in the main checkout against a fresh job worktree: what a worker pays for having no bytecode; slow hook worktree pycache | windows, linux |
| `fieldkit pycache profile` | Where the time of a Fieldkit function or import goes (cProfile of MODULE:FUNC, -X importtime of MODULE); saved probe of the PreToolUse room step; slow hook | windows, linux |
| `fieldkit pycache warm` | Compile fieldkit/*.py into the bytecode cache (idempotent, seconds) and with --install-pth keep .pyc writing on despite PYTHONDONTWRITEBYTECODE=1; slow hook recompile every call | windows, linux |
| `fieldkit pyliterals` | Python strings with stray backslashes ("\d+", "C:\Users") - find them; --apply makes only those literals raw, and only when the value stays the same or it is a drive path | windows, linux, darwin |
| `fieldkit cards rationale` | Every tool card says why it exists in plain words (fieldkit/desk/rationale/); a new or changed card without one fails | windows, linux |
| `fieldkit recyclebin` | Windows Recycle Bin viewer - list, preview, open, copy out and restore chosen items; right-click "View with Fieldkit"; never deletes | windows |
| `fieldkit refcheck` | Which files named in a list (manifest), link or import do not exist | windows, linux |
| `fieldkit refusals` | Repeated refusals (P23 - one ledger for both computers over the cable via sync, CI failures too, defects closed only with a test, a read-only refusal in a job blocks its re-run, overhead causes shows hours lost) - train, ship, guard, ci, goal and task write every refusal to state/refusals.jsonl (tool, reason key with heads and ids stripped, text, time, session); the same reason twice opens ONE row in ZERO-OPEN-PROBLEMS.md (never an inbox item); list shows each reason, its count and whether its row is open | windows, linux |
| `fieldkit regress` | Compare test failures by name before and after a change (record LABEL -- CMD; compare A B; show) | windows, linux |
| `fieldkit release` | Build, check, compose and publish release material: release-cycle, release-page, publish and version-sync | windows, linux |
| `fieldkit release check` | Prove a release - the published files are the tested ones and every claim in the notes is proven | windows, linux |
| `fieldkit build-harness release-publish` | One-step release - the harness proves everything first (hashes, SHA256SUMS, privacy push-check, set-proof, tag new), then the owner's one action pushes with visible output, creates the titled release, checks GitHub's digests and only then marks the old release superseded | windows, linux |
| `fieldkit release table` | The release page's File \| Bytes \| SHA-256 table measured from SHA256SUMS (each file hashed again), or a page's table checked row by row | windows, linux |
| `fieldkit release verify` | A published GitHub release checked - every asset downloaded into a new empty folder and compared with SHA256SUMS and GitHub's digest, the page's table, every .deb/.xz through xzcheck, then linux-install.yml run and deb-ubuntu / rpm-fedora reported | windows, linux |
| `rental-inventory-photos` | Rental inventory for people who cannot type long text: sort, comment on and upload a tenant's photos against a letting or estate agency inventory report, and email the clerk the overflow (steps in plain words, sheets, duplicate candidates, compare, check, sort, fetch, doctor) | windows, linux |
| `fieldkit repro compare` | Two builds of the same source compared byte for byte, and what differs named (inside archives) with its cause | windows, linux |
| `fieldkit review` | ONE review of everything waiting on the owner - parked ideas (I-nn) first, then open inbox items (#nnn), each with its plain-language why and the command it would run, answered once (a / p / f / numbers / both, words after ':' recorded as the owner's note); --open opens state/REVIEW.md, rewritten on every inbox or ideas change | windows, linux, darwin |
| `fieldkit.autopilot.room` | The shared room - every AI session on this machine sees what the others did on shared ground (commits, history changes, shared-file edits, process starts and stops, network and heavy steps, messages and owner approvals), written by a hook, not by memory | windows, linux |
| `fieldkit rotate` | Session rotation - every live agent session measured (context per call, dollars), one verdict each OK / WARN / ROTATE, a monster session told at every prompt to hand over and start a fresh one, autopilot jobs restarted from their checkpoint in a new session, finished sessions listed for archive | windows, linux, darwin |
| `fieldkit roundup` | Roundup of open agent sessions (Claude Code, Codex, Antigravity, OpenCode, generic-contract agents) without waking them - sitreps reads the app's session records and transcripts from disk into one report, handover writes one brief per session plus a FINISHER.md for one fresh session, retire lists the quiet briefed sessions ready to archive; the tool router refuses a send_message to a sixth session in 15 minutes (I-51) | windows, linux |
| `fieldkit route` | Solo or Multiplayer and the model router - the owner accepts a mode (solo = one job at a time, nothing on another device; multi = up to 3), coding agent (antigravity, agy, codex, gorilla-opencode, claude), specific model (hydrogen, argon, carbon, codex-mini, o4-mini, o3, gpt-5-codex, qwen3-coder, haiku, sonnet, opus, fable), and thinking level (lowest, low, medium, high, max) once a day; every `task start` then scores the brief's risk and runs it on the cheapest model that needs, never above the accepted one | windows, linux, darwin |
| `fieldkit rules` | The core rules every agent reads, as data (rules/rules.yaml): lint them for BOTTLENECKS, duplicates, size and misplaced text, build rules/CORE.md, install every block into each global rules file (Claude Code, Codex, Gemini) with a backup, check them | windows, linux |
| `fieldkit rules` | One song sheet: every project's agent instruction files (CLAUDE.md, AGENTS.md, GEMINI.md, SKILL.md frontmatter, memory index) inventoried with tokens, linted for duplicates, conflicts and a token budget, hashed for sameness on both laptops, and the bytes each hook injects per turn | windows, linux |
| `fieldkit runbook` | The harness runs a runbook's steps (logs, ETA, retries, STOP, inbox for owner steps); a model only fixes a failed step | windows, linux |
| `fieldkit scratch` | The scratch root - one short folder (C:\fk-scratch; ~/.cache/fieldkit-scratch) for test copies, fixtures, transfers and probe output: marked job folders, deleted directly and fast, only when yours or stale; report with sizes, ages, owners; the owner's Defender exclusion script | windows, linux, darwin |
| `fieldkit.lifecycle.screenguard` | Screen guard - computer-use takes the owner's screen, so it is refused unless the owner-away flag is set (away WHY sets it, back clears it, status shows it) | windows, linux, darwin |
| `searchfox` | Search Firefox source on Mozilla's Searchfox index: matching lines with file and line number | windows, linux |
| `fieldkit send` | One command to send a message to any open AI session or linked computer: fk send TARGET text, fk send --list shows who is open | windows, linux |
| `sensors-gorilla` | Terminal dashboard of every readable hardware sensor (Linux) | linux |
| `fieldkit sessions` | Session lifecycle - finished and idle Claude desktop sessions with the RAM and CPU their process trees hold (finished: no open PR and idle; idle: waiting on an open PR; held: working now, the command post in NET.yaml, a parent of live sessions, exempt), for the command post to archive; the done protocol every brief ends with; the standing rule block for CLAUDE.md, GEMINI.md, AGENTS.md | windows, linux, darwin |
| `fieldkit agent-sessions control` | Control your AI sessions from one table: list, stop, pause, resume, restart and clear the context of the sessions of every coding agent, on this computer and on linked computers (cable first, SSH second); a full-screen picker with the pink line for a person (fk session.control), plain verbs and --json for models; only a process proven to hold the session id is touched | windows, linux, darwin |
| `fieldkit sessions hidden` | Find hidden desktop sessions (running or waiting with no title, idle Remote Control, no transcript, orphaned) and print the lawful way to close each: the app's stop_session, a checked sitrep for the archive gate, archive_session; writes nothing into the app's records | windows, linux |
| `fieldkit sessions tag` | Session-title check - every live session, on this computer and on each peer over the link, whose title does not start with its machine's tag ([VAIO-LNX]); a peer that cannot be asked is NOT CHECKED, never a pass | windows, linux, darwin |
| `fieldkit ship` | THE GitHub entry point (skill fieldkit-ship) - status, sync a squash-merged branch (merge -s ours), commit (a known hook refusal fixed and tried again, the same one twice or an unknown one reported, never --no-verify), push, merge (into main only under a project mandate, every condition proven by the tool), audit (remote branches, open PRs, and since 2026-10-23 local worktrees and local branches left behind), release, prune; never forces | windows, linux, darwin |
| `fieldkit ship preflight` | Before a push, every static gate CI runs, here in seconds (compile, cmdtree, find_plain, platform index, no-console, loop gate, hook churn, rules lint, OS parity, a red main); the push is refused with the exact fix | linux, windows |
| `fieldkit shot` | Read numbers off a screenshot, and reason about what they mean | windows, linux |
| `fieldkit shot` | Compare two screenshots the way a person does: find the place (grid), cut it out (crop), enlarge without smoothing (zoom), stack two, contact sheet, and measure text (stroke width, blur, coloured smoothing) | windows, linux |
| `fieldkit shot speedtest` | Pull download, upload and ping off a speedtest screenshot (never guesses) | windows, linux |
| `fieldkit shot verdict` | From several speedtest shots, say WHICH LAYER is limiting | windows, linux |
| `fieldkit signin` | Sign-in screen for any coding agent - lists the installed agents by number in the user's language and opens the one chosen (free account) | windows, linux, darwin |
| `fieldkit sitrep` | Comms and reports, one entry point: sitrep, coordination brief, job order, state of the job, after-action review; a template and a checker that fails on a missing part for each; job folder state files; the battle rhythm; gather = every fact collected with no model (P34) | linux, darwin, windows, freebsd |
| `fieldkit size-dupfuncs` | Python functions defined under the same name in more than one file of a folder (copy-paste drift, dead twins), found with ast | windows, linux |
| `fieldkit skills validate --strict` | Validate a skill's Agent Skills metadata and folder contract; recommendations are errors | windows, linux, darwin |
| `fieldkit skills package` | Package one valid skill directory into a deterministic .skill archive without overwriting existing files | windows, linux, darwin |
| `fieldkit skills sets` | Skills load on demand: Claude Code lists them by name only (skills used in the last window_minutes keep their description), other agents get one stub skill; find and load read a skill when needed; --check flags a startup list that grew back | windows, linux, darwin |
| `fieldkit skills` | Agent Skills (agentskills.io, the standard Anthropic gave the Agentic AI Foundation) - every spec rule checked on every skill, network doors in adopted third-party skills, installed copies against the sources, license/compatibility aligned, third-party skills rebuilt from a pinned upstream; plus the adopted skill-creator scripts (package, benchmark, eval) | windows, linux, darwin |
| `fieldkit snapshot diff` | Show exactly what changed between two recorded snapshots | windows, linux |
| `fieldkit software` | Find out what programs are installed on this computer (or another one): is it here, where, which version, which probe found it - from PATH, user folders, dpkg/rpm/pacman, winget, Homebrew/MacPorts/Fink/pkgutil and the Applications folders, on Windows, Linux and macOS back to 10.6; list everything; audit what changed since last time. Not `installed`, which checks Fieldkit's own copy | windows, linux, darwin |
| `fieldkit stranger` | The stranger test - download a project the way someone else would (fresh clone, fresh environment, empty home folder, the documented install) and see whether its tests and cards pass | windows, linux |
| `fieldkit survey` | Facts about a repository before reading it - languages, build systems, tests, licence, big files, privacy, git | windows, linux |
| `fieldkit kit sweep-encoding` | Report text files with broken characters (mojibake) | windows, linux |
| `fieldkit sync` | Keep this machine's harness level with GitHub; a git checkout takes only fast-forwards CI proved, a release folder takes the newest release after its SHA256SUMS match (fk update) | windows, linux |
| `fieldkit ownership take-drive` | Request UAC and take ownership recursively on one local Windows drive | windows |
| `fieldkit ownership take` | Request UAC and take ownership of one Windows file or directory | windows |
| `fieldkit ownership install-helper` | Set up once (one UAC prompt) a helper that takes ownership of listed folders with nobody at the computer | windows |
| `fieldkit task` | Headless tasking - start a job from a brief file with no click on any coding agent (antigravity, agy, codex, gorilla-opencode, claude) with a specific model and thinking level (or prompts 'WHICH CODING AGENT, WHICH MODEL WITH WHICH REASONING LEVEL WOULD YOU LIKE TO START?' if unspecified); enforces per-agent quota guards | windows, linux, darwin |
| `fieldkit task adapters` | One registry for the jobs of every coding agent (Claude Code, Codex, Gemini, OpenCode, Gorilla OpenCode incl. LM Studio/Ollama, Antigravity, agy, Kiro, IBM Bob, Aggie, generic contract): installed / not-installed / unsupported per agent; `task stop ID [--on PEER]` and `peers link stop JOB` stop a job by PID only (polite stop, grace, PID-guarded kill), keep its branch and worktree, refuse another station's job unless the owner orders it; `task status --on PEER` lists peer jobs | windows, linux |
| `fieldkit teach` | A teaching log from a session transcript: every command a session ran, in order, with what came back | linux, darwin, windows, freebsd |
| `fieldkit telemetry` | Telemetry off and cut out - a project's source scanned for telemetry SDKs, endpoints and collectors; this machine's toolchain opt-outs and firewall blocks checked | windows, linux |
| `fieldkit terminal` | Open a terminal window in front of a person with a command ready: ask waits for their Enter, run runs at once | linux, darwin, windows |
| `fieldkit testcost` | What the checks cost and the cheapest set that is enough - a passed tree is never re-tested (tree-hash cache in the pre-commit hook), narrow local, wide on CI (direct covers inside the fieldkit/testcost_policy.yaml budget, the rest deferred to CI), changed files mapped to their tests (data files through tests/testmap.yaml and their package; `unmapped --all` must print 0, CI enforces it), budgets from measured runs, every refusal logged | windows, linux, darwin |
| `fieldkit theme` | Readable screen colours: nine checked themes (default Warm Archival), fk theme picks one (Up/Down, Enter saves, Esc keeps), list shows them, audit fails any colour pair under 4.5 to 1 | windows, linux |
| `fieldkit thermal budget` | Is the computer cool and idle enough to start a new job? GO or WAIT with the reason; task start, the keeper's queue and every job start wait while it is hot or busy (Windows and Linux) | windows, linux |
| `fieldkit thermal ensure` | The machine thermal governor is always running: start it when it is down, install the keeper that checks it at logon, every 5 min and on resume; heavy work refuses while it is down (Windows and Linux) | windows, linux |
| `fieldkit thermal monitor` | Keep the processor cool while something heavy runs (a build): lowers the CPU cap when hot, speaks, puts it back (Windows and Linux) | windows, linux |
| `fieldkit thermal profile` | Which cooling profile the laptop is on now (run it with no value), or switch to quiet, balanced, performance or off (Windows and Linux) | windows, linux |
| `thermal-profile-daemon` | Step the Sony VAIO's firmware fan profile (silent, balanced, performance, forced) with the temperature (Linux) | linux |
| `fieldkit thermal sensors` | Every hardware sensor on one screen on Windows: CPU (with its source), fan, ACPI zones, battery, disks; the sensors-gorilla dashboard for the ThinkPad L15 | windows |
| `fieldkit tidy` | Prove which work is in the published release and reconcile drift, stale branches and unmerged work across local and GitHub checkouts | windows, linux, darwin |
| `fieldkit timers` | Inventory of every place that kills, cancels, stops, takes over or archives AND reads a clock, with the proof or the run-time limit behind each; check fails when new code adds one with no row (slow is not stuck) | windows, linux |
| `fieldkit tinymodel dataset` | Training pairs for a tiny local model, from Fieldkit's finished jobs (brief -> report); failed jobs and anything the privacy scanner flags are held back (fk tiny.data) | windows, linux, darwin |
| `fieldkit kit tool-discipline-benchmark` | Measure whether a model respects the user's tool rules | windows, linux |
| `fieldkit.autopilot.toolrouter` | Tool router - a command that does by hand what a harness tool does (recursive file search, folder sizes, text search over a tree) is refused with the tool's command, for Claude Code and Antigravity | windows, linux |
| `fieldkit tools external` | Inspect an external tool catalog's cards as data: schema, bounds, paths; never runs them, never grants trust | windows, linux, darwin |
| `fieldkit repair tpfan-config-verify` | TPFanControl.ini: switch the Active= mode safely and verify TPFanControl.exe against a caller-given SHA-256 pin | windows, linux, darwin |
| `fieldkit.desk.trashmenu` | Windows 11 first right-click menu entry "Empty with Gorilla Trash..." (signed sparse MSIX + IExplorerCommand DLL; build, trust, register, status) | windows |
| `fieldkit trim` | Run a command and keep its output small for a model - ANSI codes, progress frames and repeated lines removed, a long log cut to head, tail and error lines, the whole kept in a local file, the command's own exit code | windows, linux, darwin |
| `fieldkit uk-data` | UK open data on this computer (ONS postcodes, TfL stations, buses and PTAL, Ofcom broadband, area codes) - tables, find a postcode, place or code, get rows; read-only, every answer names its source table and publisher | windows, linux |
| `fieldkit undo` | One list of the last things you did, in plain words, and one command that reverses them (review, inbox, ideas, and the tools' own undos) | windows, linux |
| `fieldkit update` | What on this machine is behind what was published, and the line that fixes it | linux |
| `fieldkit kit validate-json` | Check that every JSON file in a folder parses (UTF-8, BOM or UTF-16) | windows, linux |
| `fieldkit kit validate-pwsh` | Syntax-check every PowerShell script in a folder | windows, linux |
| `videokit` | Phone video: doctor (check/install + per-video VFR/HDR/rotation), analyse (cached, real timestamps), events/draft, shake/shakecompare (phase-correlation jitter), flow (freezes, hard joins), lock (OpenCV gimbal/tripod/similarity, streamed), render (best-second waits, per-segment stabiliser by measured jitter, dissolves, gamma, sharpen) | windows, linux |
| `fieldkit ideas vision-check` | Vision check (fk vision) - does an idea or review item work AGAINST the project's own goal (adds a human step, an approval, a wait on a machine, a small fixed cap, a time-based kill, one vendor only, no alias)? Rules are data (fieldkit/ideas/vision_rules.yaml), the goal is read from the project; hits are a red warning in ideas add and the review, logged once, report-only | windows, linux |
| `fieldkit voice` | Voice alerts and the voice: on, off, mute, hook, doctor, install, say and clean | windows, linux, darwin |
| `fieldkit wait` | Wait on a condition, never on a clock - poll a command (exit code or regex) or a file, with a deadline | windows, linux |
| `fieldkit web browsers` | Every browser installed on this computer (registry, .desktop files, app bundles, the Gorilla Firefox tree): version, engine and the stdlib method that drives it | windows, linux, darwin |
| `fieldkit web doctor` | Which installed browsers cannot be driven and the one step that would fix each (asks, never installs or changes anything) | windows, linux, darwin |
| `fieldkit web download` | Download a URL to a new local file through Gorilla.Web (no decompression, never overwrites, prints bytes and SHA-256) | windows, linux |
| `fieldkit web fetch` | A web page as text: the HTTP reader first, Gorilla.Web (sandboxed QuickJS) or an installed headless browser (Chromium family dump-dom, Firefox 129+ over WebDriver BiDi, Safari) only when blocked or empty; throwaway profile, vendor channels off, nothing installed | windows, linux, darwin |
| `fieldkit web more` | Next slice of a long web page or search saved by Gorilla.Web, using its cursor without re-downloading | windows, linux |
| `fieldkit web search` | A web search: Gorilla.Web when installed (DuckDuckGo, Brave, Seznam and more), else Brave, Ecosia, Mojeek, Marginalia by plain HTTP or an installed browser; results as title, url, snippet | windows, linux, darwin |
| `fieldkit webtest` | Start local web servers, wait for their ports, run a test command (Playwright, pytest, anything), then stop every server's whole process tree - the adopted webapp-testing skill's with_server.py job, without its orphaned servers | windows, linux, darwin |
| `fieldkit wifi card` | What this machine's radio can really tune, read from the card not guessed | linux |
| `fieldkit wifi channels` | Which 2.4 GHz channel is actually free, with the argument for the choice | linux, darwin, windows, freebsd |
| `fieldkit wifi doctor` | The link, the card's real limits, and which layer is the bottleneck | linux |
| `fieldkit wifi scan` | Every network in range, with the band named honestly rather than from the SSID | linux |
| `fieldkit wifi upgrade` | Can this machine's wifi card be replaced, and what cannot be known from software | linux |
| `fieldkit kit wifiradios` | Which wifi radios this computer has, what each really is, and which one is in use | windows, linux |
| `fieldkit win-kb find` | Search Microsoft's own Windows documentation (win32, drivers, Windows Server, PowerShell, WSL, Sysinternals) offline and get passages with the learn.microsoft.com address to cite | windows, linux |
| `fieldkit win-kb fix` | Apply a documented Windows fix (long paths, crash dumps, update peering, telemetry, print spooler) with preview, undo and verify | windows, linux |
| `fieldkit win-kb get` | Install the Microsoft Windows documentation index on this computer (download the verified pack, build it from the public repos, or index a folder you already have) | windows, linux |
| `fieldkit winadmin` | Every Windows admin and diagnostic command in one numbered menu (rows are data) | windows |
| `fieldkit kit windows-diagnostics` | Read-only Windows 11 checks and citation verification (run without arguments to list the scripts) | windows, linux |
| `wintrace` | Inspect your own Windows computer for intrusion, read-only, with Windows' own APIs (the Linux reflexes Windows lacks): ss (sockets + process + signer + hosted services; flags network-reachable listeners whose binary is not validly signed), fuser (who holds a file open, Restart Manager), modules (every DLL/EXE/.node mapped into a process and its signer), svc (services in a process), whodraws (windows in Z order; which windows of other processes lie over a process's window or sit at a point; no screenshots), opensnoop (files opened per process for N <= 120 s: Kernel-File ETW via logman, tracerpt to CSV, one UAC click), doctor | windows |
| `fieldkit wintweak` | Every Windows and Windows 11 tweak as one tool: preview, apply, undo, verify, modules, fit, OEM check, Copilot, OneDrive, visual effects, services, update deferral, no automatic restart, app debloat, recommendations, Xbox services, Explorer and TextInputHost | windows |
| `fieldkit repair worktree-classify-recycle` | Classify git worktrees against origin/main and PR state (merged, open-pr, unmerged, +dirty); lists only clean merged ones as recyclable, with the command; deletes nothing | windows, linux, darwin |
| `fieldkit xzcheck` | An xz archive is as small as xz can make it and unpacks within a memory cap (.xz, .tar.xz, a .deb's members) | windows, linux |
| `fieldkit zero` | The agent net, the military way - 'Zero has been established': one net control station (Zero) for every agent session, an epoch that fences a second Zero out (split-brain refused), a 2IC for failover, check-ins on a lease (comms check / radio check), roll calls answered with a fixed sitrep, LATE / SILENT / MISSING stations on the PLAN.md Board and in the owner inbox, a dead cable revived, clocks compared, an append-only hash-chained net log with acked, retried messages; the command layer: orders per station (objective, ground, done), ground claims enforced by the PreToolUse hook (a write on another station's ground or outside its own is refused), drift and idle-without-done flagged by the scheduled check, a station idle asked why, Zero woken only by a NEW finding (the 2IC through the inbox when Zero is silent), orders carried across rotation. Also `fieldkit net VERB`; failover from any computer: depose on the owner's order, revoke a compromised computer, a succession order, a quorum-gated lease-expiry watchdog, health states, post-mortems, drills (docs/ZERO-FAILOVER.md). | windows, linux, darwin |

## Why these tools exist (413 of 413 explained so far)

The problem each tool solves and the danger it covers, in plain words. The full explanation of any tool: `fieldkit explain TOOL`.

- **`fieldkit academic accessed`**: Reference lists need the date a web page was read, and students forget it. It protects against: Web references with the access date missing.
- **`fieldkit academic brief`**: Students miss requirements buried in an assignment brief, including hidden instructions aimed at AI tools. It protects against: Missed requirements and planted AI traps.
- **`fieldkit academic build`**: Turning a draft into a properly formatted document takes hours of fiddling. It protects against: Layout mistakes and last-minute formatting.
- **`fieldkit academic check`**: Before submitting, there are many things to verify and some get forgotten. It protects against: Submitting work with avoidable faults.
- **`fieldkit academic countries`**: Academic rules differ between countries and students assume the wrong ones. It protects against: Applying the wrong national conventions.
- **`fieldkit academic dashes`**: Some markers treat long dashes as a sign that text was machine written. It protects against: Unfair suspicion over punctuation style.
- **`fieldkit academic date`**: Deadlines hidden in documents are easy to misread or forget. It protects against: Missing the date the work is due.
- **`fieldkit academic extract`**: Study materials in many formats cannot be searched together. It protects against: Lost sources and slow searching.
- **`fieldkit academic finish`**: A document typed by hand often lacks required details and carries the author's name inside. It protects against: Missing identifiers and identity leaks in submissions.
- **`fieldkit academic init`**: The tools cannot format correctly without knowing who and where the student is. It protects against: Repeated questions and wrong defaults.
- **`fieldkit academic language`**: Students writing in a second language mix languages or British and American spelling. It protects against: Mixed languages and inconsistent spelling.
- **`fieldkit academic local`**: Assignments kept only in a cloud folder can be locked, changed or unavailable offline. It protects against: Losing access to your own work.
- **`fieldkit academic menu`**: A person who does not use terminals cannot remember command names. It protects against: Being locked out by command line complexity.
- **`fieldkit academic next`**: A looming deadline is overwhelming and the next action is unclear. It protects against: Being stuck and then panicking at the end.
- **`fieldkit academic plagiarism`**: Copied wording can slip into a draft from notes without the student noticing. It protects against: Copying someone else by accident and being penalized.
- **`fieldkit academic portfolio`**: Portfolio drafts written as plain text still need a proper document layout. It protects against: Handing in a portfolio that looks messy.
- **`fieldkit academic preflight`**: The academic tools themselves could be broken and produce wrong documents. It protects against: Silent tool defects affecting students' work.
- **`fieldkit academic record`**: Students repeat the same mistakes because feedback is read once and forgotten. It protects against: Repeating the same faults in every assignment.
- **`fieldkit academic refs`**: Citations in the text and the reference list drift apart during editing. It protects against: Missing, unused or duplicated references.
- **`fieldkit academic search`**: Finding where a half-remembered idea was said means leafing through every book and slide. It protects against: Missing page numbers and invented citations.
- **`fieldkit academic setup`**: Starting an assignment is daunting and important dates get skipped. It protects against: Chaotic starts and forgotten deadlines.
- **`fieldkit academic shortcut`**: A tool that must be started from a terminal is out of reach for many students. It protects against: Tools being installed but never found.
- **`fieldkit academic structure`**: Each type of academic document expects certain sections, and students miss some. It protects against: Leaving out a section that is required.
- **`fieldkit academic style`**: Reference styles have fussy rules about commas, italics and order. It protects against: Incorrectly formatted citations and references.
- **`fieldkit academic template`**: Starting from a blank page invites wrong headings and layout. It protects against: Layout and heading mistakes from the start.
- **`fieldkit academic types`**: Students are asked for document types they have never heard of. It protects against: Writing the wrong kind of document.
- **`fieldkit academic words`**: Word processors count words that markers do not. It protects against: Penalties for being over or under length.
- **`fieldkit accept`**: An AI coding tool may pass its own tests but fail at ordinary things like unzipping a file. It protects against: Releasing a tool that cannot do basic jobs.
- **`fieldkit admit`**: Several heavy jobs started at once can exhaust or overheat the computer. It protects against: Resource exhaustion from simultaneous heavy work.
- **`fieldkit kit agent-sandbox`**: An agent you do not trust can touch any file you own. It protects against: Writes outside the job folder.
- **`fieldkit agents`**: Two coding agents on the same computer cannot ask each other anything without a person copying text between them. It protects against: Work stalling on one agent's blind spot and hand-copied messages that lose detail.
- **`fieldkit analytics`**: The same mistakes turned the checks on GitHub red for days, across many projects, and nobody counted them. Over a thousand failed runs sat on GitHub, each one a lesson that was never written down. It protects against: Repeated red builds, model money spent on failures already understood, and the GitHub rate limit being exhausted by many tools polling at once.
- **`fieldkit antigravity`**: One agent editor's sessions cannot be reached from outside without clicking in its window. It protects against: Manual relaying, injected instructions in replies and exposure to the open network.
- **`fieldkit antigravity check`**: A small mistake in an agent's settings file can make it silently ignore hooks or tools. It protects against: Broken or ignored configuration files.
- **`fieldkit antigravity doors`**: Agent settings can quietly let programs connect to outside tool servers nobody remembers adding. It protects against: Unnoticed remote connections, unencrypted links and missing programs.
- **`fieldkit antigravity`**: One coding agent's saved sessions and add-on skills pile up and slow every new conversation down. It protects against: Context bloat, forgotten stuck sessions and lost conversation history.
- **`fieldkit antigravity migrate-workflows`**: An agent editor changed where it keeps saved procedures, and the old ones stop being found. It protects against: Lost procedures and a half-finished manual move.
- **`fieldkit antigravity start-session`**: A new agent session normally has to be opened and filled in by hand. It protects against: Overlong sessions and lost context on restart.
- **`fieldkit app`**: A program is installed but cannot be found or started by name. It protects against: Duplicate installs and unfindable programs.
- **`fieldkit appcapture`**: Code written from guesses about how an app talks to its server usually does not work. It protects against: Guessed protocols, and secrets leaking into notes while studying them.
- **`fieldkit autoaccept`**: Finished work waits for a person to say yes, and unattended runs stop there. It protects against: Idle waiting, and an author approving their own work.
- **`fieldkit autopilot`**: An AI agent left alone overnight can wander into actions nobody would have approved. It protects against: Destructive or irreversible actions, credential exposure and runaway cost during unattended work.
- **`fieldkit build-harness build-run`**: Compiling a browser involves many stages and known stumbling points that need babysitting. It protects against: Stalled builds and skipped preparation.
- **`fieldkit build-harness capture`**: A program may contact servers that its maker never mentions. It protects against: Network connections that were never disclosed.
- **`fieldkit build-harness clip-check`**: Text cut off in a dialog box is easy to miss and annoying to users. It protects against: Interface text that is cut off.
- **`fieldkit build-harness decode-test`**: A browser can claim to use the graphics chip for video while the processor does all the work. It protects against: Unproven performance claims in a release.
- **`fieldkit build-harness leakgate`**: A privacy browser is only private if it truly sends nothing unexpected. It protects against: Undisclosed outbound connections in a release.
- **`fieldkit build-harness leakgate-ci`**: The Linux leak test needs system features that some local kernels lack. It protects against: Skipping the leak test on Linux.
- **`fieldkit build-harness leakgate-selftest`**: The Linux leak test needs special rights and programs that may be missing. It protects against: Confusing setup failures with leak results.
- **`fieldkit build-harness pref-bisect`**: Many graphics settings were changed and one of them causes dropped video frames. It protects against: Guesswork about which setting hurts performance.
- **`fieldkit build-harness profile-check`**: A browser keeps several user profiles, and the wrong one may be opened after an update. It protects against: Confusion that looks like lost data.
- **`fieldkit build-harness release-roundtrip`**: A release can be published that users cannot actually install. It protects against: Broken or wrong published packages.
- **`fieldkit build-harness release-shots`**: Pictures on a release page that are mocked up or old mislead users. It protects against: Misleading or outdated release pictures.
- **`fieldkit build-harness request`**: A model may be tempted to skip a step just by declaring it unnecessary. It protects against: Models deciding on their own what to skip.
- **`fieldkit kit black-gorilla-theme`**: Grey text on grey is hard to read. It protects against: Unreadable secondary text and invisible menu edges.
- **`fieldkit kit blast-radius`**: A rewrite can silently delete most of a file. It protects against: A careless overwrite by a person or a model.
- **`fieldkit repair brace-parity-check`**: One missing bracket in program code can be discovered only after a two-hour build fails. It protects against: Long builds failing on simple bracket mistakes.
- **`fieldkit brain`**: The owner's lessons and notes (the SECOND.BRAIN) were reachable only through a Linux shell launcher with a fixed home path, so nothing on Windows could search them. It protects against: Forgetting a lesson already paid for, losing the only copy when the index is rebuilt (the old index is kept and the new one is checked first), and installing a heavy vector library without being asked.
- **`fieldkit brain-lessons`**: Lessons the owner paid for in earlier mistakes sit as XML files that no one thinks to open at the moment they would help. It protects against: Repeating a known mistake, and lesson files that lose their cue fields or grow into long documents nobody reads.
- **`fieldkit brevity`**: Asking 18 sessions of about 500,000 tokens each for their status woke every one of them, about 9 million tokens for one question, and ending a finished session needed it woken again just to show a report. It protects against: Token bills from waking sessions for status, work lost by archiving a dirty session, and pushes or merges landing while the line is stopped.
- **`fieldkit bugreport`**: A person who finds a real bug in someone else's product rarely reports it, because filing well is a long chain of small steps. It protects against: a half-finished report, a leaked secret or personal detail, a lost original text, and a post made without your yes
- **`fieldkit build-harness`**: The Firefox build harness had about a hundred separate tool cards, one for each step (start, status, next, submit, leak gate, release page and so on). A person or a small model had to find the right one among hundreds of tools. It protects against: lost tools, duplicate cards, and a model picking the wrong near-copy; every old name keeps working
- **`fieldkit canary`**: A safety check that has silently stopped working still reports that everything is fine. It protects against: False reassurance from broken checks.
- **`fieldkit capture`**: Useful scripts and commands made during a session vanish when it ends. It protects against: Losing working methods after sessions end.
- **`fieldkit capture clean --json`**: Captured scratch material piles up and some of it should not be kept. It protects against: Disk growth and lingering sensitive leftovers.
- **`fieldkit capture slate`**: Agents leave scripts scattered in many folders that nobody knows about. It protects against: Forgotten scripts lying around the computer.
- **`fieldkit cards distill`**: One person builds hundreds of small tools over months, and nobody can tell which are general, which are private and which are copies or dead. It protects against: Publishing personal data, publishing duplicates, and losing good tools in a private folder.
- **`catchup`**: A second computer or a new assistant starts without the knowledge built up on the first. It protects against: Lost context and diverging repositories between machines.
- **`fieldkit ci`**: Each pull request ran about 200 checks and edited the same few files as every other, so merges waited and conflicted. Test runs split over several machines are also unbalanced if nobody knows how long each test takes. It protects against: Slow merges, conflicts between unrelated changes, uneven test runs and a broken main nobody sees.
- **`fieldkit kit citation-fixer`**: A cited source points to a folder only the author has. It protects against: Sources nobody else can open.
- **`fieldkit capture audit`**: Before starting fresh, you need to know what old material is still lying about. It protects against: Contamination from leftovers of earlier work.
- **`fieldkit cmd`**: Instructions often contain commands that do not exist, because they were typed from memory. It protects against: Invented or outdated commands in documents, briefs and approvals.
- **`code-review`**: Reading code by eye misses mistakes that automatic analyzers catch at once. It protects against: Common coding mistakes going unnoticed.
- **`code-review-doctor`**: Code analysis silently does less when the needed analyzer is not installed. It protects against: False clean results from missing tools.
- **`fieldkit compileonce`**: Python translating its files at the moment of first use delays every fresh start. It protects against: Delays caused by translating files at runtime.
- **`fieldkit cost`**: AI usage adds up across many sessions and the total is a surprise at the end of the month. It protects against: Unnoticed overspending and not knowing which job caused it.
- **`fieldkit cost firstcall`**: A session can spend a lot before doing any work, because tools and instructions are loaded first. It protects against: Hidden startup overhead from unused tools and long rule files.
- **`fieldkit repair cp1252-stdout-fix`**: On Windows, a script can crash simply because a file contains an accented letter or symbol. It protects against: Character encoding crashes in Python scripts.
- **`debian-kernel-project`**: Custom kernel patches and settings are easy to lose track of between builds. It protects against: The risk of unrecorded kernel changes.
- **`fieldkit default-terminal`**: On Windows every command window opened in the old console, and long reports became a wall of text. It protects against: Unreadable output, and a setting changed behind the user's back.
- **`fieldkit dispatch`**: Fifteen to twenty sessions each merged their own PRs. Every merge made every other PR out of date, so each one updated and ran its whole CI again. The GitHub budget ran out, main went red, and PRs waited for hours. It protects against: BEHIND cascades (one merge restarting every other PR's CI), the GitHub REST and CI-token limits, oversubscribed runners, and one broken PR blocking every other one.
- **`fieldkit docs`**: Writing documents for a reader who has never opened a terminal is slow and each writer does it differently. It protects against: Documents that skip the plain-language version, use banned phrases, or lack the agreed structure.
- **`fieldkit doctor`**: A new computer lacks things Fieldkit needs, and the errors do not say which. It protects against: Failed installs from missing software.
- **`fieldkit drift`**: A generated file can be edited by hand or fall behind the program that makes it. It protects against: Stale or hand-edited generated files.
- **`dual-track`**: Documentation written only for developers shuts out everyone else, and documentation written only for beginners leaves developers without the details. It protects against: Documents that only one kind of reader can use, and documents that drift from the code they describe.
- **`fieldkit kit duplicate-report --action report`**: The same file gets saved many times under different names. It protects against: Wasted space and edits to the wrong copy.
- **`fieldkit kit elevate`**: An agent cannot and must not give itself admin rights. It protects against: Hidden admin actions and endless babysitting.
- **`fieldkit emerge`**: Builds done by hand differ every time, depend on what the person remembered, and cannot be repeated unattended. It protects against: Unrepeatable builds, forgotten steps and rebuilding what has not changed.
- **`fieldkit kit env-bootstrap`**: A new computer lacks the small programs scripts expect. It protects against: Failures halfway through a job.
- **`fieldkit escalate`**: Using the most powerful AI model for every job wastes money, and using the weakest for a hard job wastes time. It protects against: Overspending on easy work and endless retries on hard work.
- **`fieldkit eta`**: Nobody knows whether a job will take ten minutes or all night. It protects against: Time estimates that someone simply made up.
- **`fieldkit evidence check`**: Research summaries often cite sources that were never opened or do not support the claim. It protects against: The risk of fabricated or unsupported citations.
- **`fieldkit evidence fetch`**: Web pages used as evidence change or disappear. It protects against: Losing proof when a page changes.
- **`fieldkit evidence import`**: Findings written as free text cannot be checked systematically. It protects against: Unorganized and ungraded research notes.
- **`fieldkit repair evidence-macho-extract`**: A program built for Apple computers may silently require a newer system than your users have. It protects against: Shipping releases that cannot run on the oldest supported Mac.
- **`fieldkit evidence render`**: A research report can bury its weak points at the bottom. It protects against: The risk of readers overlooking unsupported claims.
- **`fieldkit evidence search`**: General web search returns popular pages rather than scholarly or official data. It protects against: Relying on low quality sources.
- **`fieldkit evidence show`**: It is hard to find the saved copy that supported a claim. It protects against: Disputes about what a source said.
- **`fieldkit evidence sources check`**: A list of research sources decays into errors if nobody checks its form. It protects against: Malformed entries in the source list.
- **`fieldkit evidence sources find`**: Knowing which of hundreds of sources suits a question takes expert experience. It protects against: Overlooking the best available sources.
- **`fieldkit evidence sources probe`**: Source websites move or close and the list goes stale. It protects against: Dead entries in the source registry.
- **`fieldkit exam`**: Which model is good enough for a task is guessed, so a cheap model is trusted too early or an expensive one is used for nothing. It protects against: Trusting a model that has not shown it can do the job, and comparing models on different tasks.
- **`fieldkit explain`**: Asking a model to explain the same thing again costs money and gives a different answer each time. It protects against: Inconsistent and repeatedly paid explanations.
- **`fieldkit kit fan-installer`**: Installing a fan driver by hand is easy to get wrong. It protects against: A half-installed fan driver left behind.
- **`fieldkit ff-ftl-repair`**: Renaming a product can damage translation files in small, hard to see ways. It protects against: Doubled or broken interface text.
- **`fieldkit ff-lesson-preflight`**: Mistakes that cost a whole build once tend to return in the next version. It protects against: The risk of repeating past build failures.
- **`fieldkit ff-manifest-verify`**: It is hard to be sure a source folder matches a saved snapshot. It protects against: Missing or silently altered source files.
- **`fieldkit audio`**: Linux sound can pass through several layers that process it twice and make it sound bad. It protects against: Double processing and unexplained poor sound.
- **`fieldkit backup`**: The working folder holds files that exist nowhere else, such as private settings and local tools. It protects against: Loss of work that is not on GitHub.
- **`fieldkit backup remind`**: A backup that is never refreshed gives false comfort. It protects against: Old backups that nobody notices are old.
- **`fieldkit backup usb`**: A backup should live away from the computer, and copies to sticks can fail quietly. It protects against: Corrupt or missing copies and damage to files already on the stick.
- **`fieldkit cookbook`**: A session starting on a project wastes effort rediscovering what it is and where things are. It protects against: Expensive and inconsistent project startup, and a project that no longer says why it exists (its check fails when a published project repository has no PHILOSOPHY.md).
- **`fieldkit cv`**: A job application can be rejected for avoidable mistakes in the document. It protects against: Common mistakes that sink applications.
- **`fieldkit find`**: With hundreds of tools, nobody can remember the name of the one they need. It protects against: Reinvented scripts and unused tools.
- **`fieldkit firefox`**: Building the same Firefox variant on Linux, Windows and an old Mac needs three sets of steps. It protects against: Confusion between platform build procedures.
- **`fieldkit firmware check`**: A device is plugged in and does nothing because Linux lacks its firmware file. It protects against: Misdiagnosing working hardware as broken.
- **`fieldkit gtk-theme check`**: A Linux desktop theme can change colors when a window loses focus or break after login. It protects against: Inconsistent or broken desktop appearance.
- **`fieldkit icons`**: Desktop icons often look blurry after installing or scaling. It protects against: Soft or outdated desktop icons.
- **`fieldkit icons cache`**: It is not obvious why an updated icon still looks old or soft. It protects against: Chasing a drawing problem that is really caching.
- **`fieldkit jobs`**: Job hunting means searching many sites and losing track of applications. It protects against: Disorganized applications and unwanted automatic submissions.
- **`fieldkit leftovers`**: Removed programs leave configuration, services and login entries behind on Linux. It protects against: Clutter and errors from removed software.
- **`fieldkit mac`**: An old Mac on the shelf is hard to reach and easy to break with modern tools. It protects against: Losing access to an older Apple computer.
- **`fieldkit macair`**: Modern software and instructions often fail on an old MacBook Air. It protects against: Incompatible builds on old Intel Macs.
- **`fieldkit firefox oneshot`**: Many small scripts each changed one thing in the Firefox source, so nobody could see what a script would do, or take its change back, without running it and hoping. It protects against: Blind edits to source files, changes lost without anyone noticing after an update, and old scripts being forgotten when they are replaced.
- **`fieldkit kit firefox-scripts`**: A Firefox patch set needs many small checks that live in nobody's memory. It protects against: Privacy claims that nobody ever tested.
- **`fieldkit fit`**: A new user installs Fieldkit and sees hundreds of tools, with no idea which of them fit the work they do on this computer. It protects against: Wasted hours on problems a ready tool already solves, and running tools that do not fit the machine.
- **`fieldkit.aliases`**: Full commands are long and hard to remember, especially for people who lose focus. It protects against: Typing mistakes and forgotten commands.
- **`fieldkit friction`**: Unattended work silently stops whenever something somewhere is waiting for a person. It protects against: Hidden prompts, missing permissions and forgotten requests that stall work.
- **`fieldkit gh`**: On 2026-12-12 the whole queue slowed down and nobody could see why. GitHub lets only so many jobs run at once (21 Linux, 20 Windows, 5 macOS on this plan) and the rest wait. To learn that, a person or a model had to open each repository page by page, and a model that cannot see a wait tends to call it a failure and cancel or restart work. It protects against: mistaking a queue for a failure, cancelling or re-running work that is only waiting, many sessions burning the API rate limit on the same question, and a red main branch going unseen.
- **`fieldkit github`**: Setting up GitHub safely involves many switches that mean nothing to a newcomer. It protects against: Unsafe settings, common beginner mistakes and changes nobody can reverse.
- **`fieldkit goal`**: A job lasting days is too big for one AI session, which forgets the start before reaching the end. It protects against: Lost progress, self-graded work and stops waiting for a person.
- **`fieldkit kit gohang`**: A hanging test stops the whole run without saying where. It protects against: Silent hangs in a test run.
- **`fieldkit audit --format json`**: Checking claims about work, or turning a video or file into readable text, needs many separate tools. It protects against: Unverified claims and unreadable source material.
- **`fieldkit pipeline run gorilla-opencode`**: Making release files by hand for several systems is slow and easy to get wrong. It protects against: Missing, inconsistent or damaged release files.
- **`fieldkit size --json`**: A disk fills up and it is hard to see what is taking the space. It protects against: Blind cleanup and accidental deletion while looking.
- **`fieldkit size newest --json`**: After a build it is hard to tell which files were just created or changed. It protects against: Confusing old files with new ones.
- **`fieldkit size apply --json`**: Moving or recycling thousands of files on impulse is risky, and things change between review and action. It protects against: Acting on an outdated file list.
- **`fieldkit size bench --json`**: One timing run can make either of two programs look faster by chance. It protects against: Claims of speed that are not true.
- **`fieldkit size compare --json`**: It is hard to say what grew or disappeared since the disk was last measured. It protects against: Unexplained growth and unnoticed disappearances.
- **`fieldkit size copy --json`**: An ordinary copy can silently produce damaged files or overwrite something important. It protects against: Silent corruption and accidental overwriting.
- **`fieldkit size dupes --json`**: The same files get stored in several places and waste space. It protects against: Wasted space and mistaking different files for copies.
- **`fieldkit size empty --json`**: Failed builds leave behind empty folders and files with nothing in them. It protects against: Clutter and empty results passing as success.
- **`fieldkit size find --json`**: Finding files by hand on a big disk is slow, and hand-made search loops can lock up the computer. It protects against: Slow or runaway searches, and searches that wander through links into other folders.
- **`fieldkit size free --json`**: A build started without enough disk space fails near the end. It protects against: Running out of space during long jobs.
- **`fieldkit size hash --json`**: Two files can have the same name and size and still differ. It protects against: Corrupted or altered files going unnoticed.
- **`fieldkit size move --json`**: Moving large folders between drives can be interrupted and leave neither side complete. It protects against: Losing data when a move is interrupted.
- **`fieldkit size profile --json`**: The fastest way to scan files differs between computers and disks. It protects against: Slow scans from wrong settings.
- **`fieldkit size recycle --json`**: Deleting is permanent, but moving a folder into a bin frees no space, so small computers fill up on long runs. Owner, 2026-12-11, on a git worktree whose work is safe on GitHub - "Yes, delete directly". It protects against: Permanent loss of files through a mistaken or automated delete; full disks on small machines; two jobs flooding Windows Explorer at once; Windows silently destroying an item too big for the bin.
- **`fieldkit size reparse --json`**: Windows and Linux folders can contain shortcuts that secretly point somewhere else. It protects against: Accidental changes through links and broken shortcuts.
- **`fieldkit size trash --json`**: Finding something that was deleted by mistake in a crowded trash bin is hard. It protects against: Permanent loss of recoverable files.
- **`fieldkit size types --json`**: It is unclear which kind of file is filling the disk. It protects against: Guessing at what takes the space.
- **`fieldkit size undo --json`**: A bulk move or recycle can turn out to be a mistake. It protects against: Bulk mistakes that cannot be taken back.
- **`fieldkit size watch --json`**: A runaway build or log can fill the disk while nobody is watching. It protects against: A disk filling up without anyone noticing.
- **`fieldkit kit gpnh-bench`**: A hub that works with one phone can fail with ten. It protects against: Releasing a hub that was never loaded.
- **`gpudecode`**: A computer may play video on the processor when the graphics chip should do it. It protects against: Silent fallback to slow software decoding.
- **`fieldkit handoff`**: A conversation with one AI service ends at a limit, and the work in it seems trapped there. It protects against: Losing progress when a service runs out of quota or fails.
- **`fieldkit handover`**: Fixing someone else's tool means little if they cannot understand or apply the fix. It protects against: The risk of unexplained or inapplicable fixes.
- **`fieldkit capture project firefox`**: Building a customized Firefox has many tools, and a small model does not know where to start. It protects against: Newcomers and small models getting lost.
- **`fieldkit capture project kernel`**: Building a custom Debian kernel involves many ordered steps that are easy to muddle. It protects against: The risk of out-of-order kernel build steps.
- **`fieldkit capture project opencode`**: Working on the project's own coding assistant requires knowing which procedures and tools exist. It protects against: Reinvented or skipped project procedures.
- **`fieldkit harvest discover`**: Every coding agent keeps its history somewhere else, and a fixed list of folders always misses some. It protects against: An agent silently left out of the lessons and the tools.
- **`fieldkit harvest --find`**: The owner has many old scripts and cannot remember which one does what. It protects against: Duplicated work and forgotten tools.
- **`fieldkit hdmi`**: A television on an HDMI cable stays black or not found, and it is hard to tell why. It protects against: A stuck screen connection that otherwise needs a reboot.
- **`fieldkit kit hdmi-harness`**: A TV on a cable often shows nothing and gives no reason. It protects against: Guesswork repairs to the screen setup.
- **`hdmi-tv-wake`**: The television is off and the remote is across the room or missing. It protects against: Needing physical access to turn on the screen.
- **`fieldkit heal-round`**: Automatic repair loops can flip between two wrong fixes forever. It protects against: Oscillating or endless repair attempts.
- **`fieldkit hog`**: Background programs and idle local models slowly eat memory until the laptop slows down or freezes. It protects against: Memory exhaustion, runaway processes and leaked console windows.
- **`fieldkit hog budget`**: A helper that runs in the background for every session quietly grew to 570 MB, and 85 of them ate 46 GB. A big computer hid it. A 4 GB laptop would have frozen. It protects against: A hook or background loop that is too big, runs twice, or never ends.
- **`fieldkit hog churn`**: Safety hooks that start new programs on every action make the whole computer sluggish and flash windows. It protects against: Hidden process storms, console windows popping up and slow hooks.
- **`fieldkit hog consoles`**: On Windows, hidden console windows pile up and keep using memory after their work ends. It protects against: Memory leaks and stray windows from child programs.
- **`fieldkit.hookd.switch`**: A safety check runs before every action an agent takes, and starting it fresh each time is slow. It protects against: Slow safety checks and the temptation to remove them.
- **`fieldkit hub`**: The AI sessions coordinated by writing to a shared log and by waking each other with whole messages. Every wake made a large session read its whole conversation again, and a day of coordination cost millions of tokens. It protects against: Token bills from waking whole sessions, messages lost because a session was asleep, one session pretending to be another or to be ZERO (every request is signed with the net's key), and outsiders on the wifi (the agents' net listens on this computer and the cable only, never the wifi; no cloud, no telemetry).
- **`fieldkit i18n`**: Translated text tables easily miss entries or duplicate them. It protects against: The risk of missing or duplicated translations.
- **`fieldkit ideas`**: A new idea suggested in the middle of a job can derail it or be forgotten. It protects against: Scope creep and lost suggestions.
- **`fieldkit idle report`**: It is hard to see how much time work sat open while nothing was happening. It protects against: Invisible dead time in unattended runs.
- **`fieldkit image`**: Offline image inspection, compression, comparison, OCR and privacy redaction were split across six separate cards. It protects against: Oversized screenshots, visual regressions and leaking personal text inside published images.
- **`fieldkit inbox`**: Unattended helpers sometimes reach a decision only the owner may make, and stopping all work to ask wastes the whole night. It protects against: Work stalling on one question, and owner-only decisions being made by a helper without the owner.
- **`fieldkit install preflight`**: Installing or updating while the program is in use can break it. It protects against: Corrupted installs from running programs and services.
- **`install-ps1`**: Many people on Windows do not have git or know how to install a developer tool. It protects against: The risk of failed installation for non-developers.
- **`install-sh`**: Installing on a Mac or Linux machine often demands extra developer tools and administrator rights. It protects against: Requiring admin rights or package managers to get started.
- **`fieldkit install`**: Saying a program is installed is not the same as proving it runs. It protects against: Unproven installs and leftover files.
- **`fieldkit installed`**: The command you type can run an old copy of Fieldkit although fixes were already published. It protects against: Running stale code after a fix.
- **`fieldkit build-harness installer-test`**: An installer can build correctly and still fail on a user's computer. It protects against: Broken installers and leftover files.
- **`fieldkit integration`**: A new feature can exist in the code while nobody, human or model, can find or trust it. It protects against: Half-finished features that quietly rot.
- **`inventory`**: Nobody knows how big a collection of projects really is or which lack tests. It protects against: Unknown project size and coverage gaps.
- **`fieldkit models jobmodel`**: One 30-day permission for the big model turned every job into a big-model job, because six places each chose the model. For a person whose whole month is twenty dollars a wrong default is ruin. It protects against: A surprise bill from a grant used as a default, an unattended job that waits on a question, and a broken file that silently picks a dearer model.
- **`fieldkit repair keep-both`**: Two people adding lines to the same log create a conflict, although both lines should stay. It protects against: Lost log entries and leftover conflict markers.
- **`fieldkit keeper tick`**: Finished checks and dead jobs wait until somebody happens to look. It protects against: Stalled queues, dead background jobs and wasted model usage on routine chores.
- **`fieldkit kernel-preflight`**: A small mistake in a kernel build script shows up only after a long compile. It protects against: Kernel builds wasted on small script mistakes.
- **`fieldkit kerneltweak`**: Separate scripts wrote settings and changed driver files into the kernel source (the core of Linux), with no common way to look first, take the change back or check it is still there. It protects against: Wrong or forgotten build settings, patched files overwritten with no way back, and old script names that stop working after a cleanup.
- **`fieldkit kpi`**: The goal is 2000 merges a day, fully autonomous, and nobody was told when the pace fell or whose job it was to fix it. It protects against: silent slowdowns, alarms nobody owns, alarms repeated every pass, and a number that reads green only because it could not be read
- **`fieldkit laptop`**: Laptop hardware checks and fixes (CPU throttling, alert speech, Windows sound, volume, NVIDIA Control Panel) were split across separate cards. It protects against: Firmware CPU throttling (BD PROCHOT), silent Windows speakers, and missing GPU control panels.
- **`fieldkit laptop rules`**: Different AI tools read different instruction files that drift apart. It protects against: Assistants receiving instructions that contradict each other.
- **`fieldkit build-harness leakgate-runs`**: Old leak test runs take a lot of space, but some are cited as proof. It protects against: Deleting proof that is still referenced.
- **`fieldkit lessons add`**: Sessions working in their own copy of the project (a worktree) were told to write down their mistakes in the shared folder, but the agent app refused that write, so almost nobody's lessons were kept. It protects against: Lessons lost because one agent's editor is fenced into its own folder.
- **`fieldkit lessons check`**: The same CI failure was diagnosed again and again by different sessions, and nothing made sure it got a check that stops it. It protects against: Repeat failures with no guard, and lessons kept only in a session's memory.
- **`fieldkit lessons collect`**: Lessons ended up in several places (the shared folder, and the notes folders sessions fell back to), so no one saw them all. It protects against: Lessons hidden in a folder nobody reads.
- **`fieldkit lex find`**: Legal questions are often answered from memory or unreliable websites. It protects against: The risk of invented or misquoted law.
- **`fieldkit lex get`**: The law library has to be on the computer before it can be searched privately. It protects against: Private legal questions leaking through online searches.
- **`fieldkit lex silence`**: Official replies often answer easier questions and quietly ignore the hard ones. It protects against: The risk of evasive replies going unchallenged.
- **`fieldkit lifecycle`**: Installing a program and removing it again often leaves files and settings behind. It protects against: Broken installs, unnoticed leftovers and uninstallers that only pretend to remove things.
- **`linkcheck`**: A direct cable between two computers needs the right settings or it disturbs the internet connection. It protects against: Misrouted traffic and unreachable peers.
- **`fieldkit.core.longpath`**: Windows tools can fail on very deep folders, and careless deletion can follow shortcuts elsewhere. It protects against: Path length errors and deleting through links.
- **`fieldkit machine`**: With several computers, notes and sessions get confused about which machine is which. It protects against: Acting on the wrong computer.
- **`fieldkit mandate`**: Asking the owner to approve every single push or release stops all unattended work. It protects against: Both endless approval prompts and actions taken without any owner approval at all.
- **`fieldkit mandate gate`**: Letting software push to the public repository without any control is dangerous. It protects against: Unauthorized publishing by automated sessions.
- **`fieldkit mandate inbox`**: In a run that goes on all night or for months, small questions pile up in the owner's inbox (add a required check, a pointer line, a model from the agreed list) and the run waits for a person who is asleep. It protects against: A run stalled on routine questions, approvals with no record, and a session stretching a routine approval into a dangerous one such as weakening a guard, touching a secret, moving a tag, deleting runs or spending money.
- **`fieldkit mandate install-hooks`**: A protection that must be added to each copy of a repository by hand is soon missing somewhere. It protects against: Copies of a repository left without the guard.
- **`fieldkit many`**: Starting one program per file opens hundreds of windows or processes and can freeze the computer. It protects against: Process storms, window floods and overloading the computer.
- **`fieldkit kit markdir-ignore`**: Huge folders slow every search and drown the results. It protects against: Search tools reading folders nobody wants.
- **`fieldkit mcp`**: Serving, probing, calling remote MCP servers and evaluating them were spread across separate commands. It protects against: Broken MCP handshakes, oversized tool schemas, and installing untrusted remote MCP servers permanently.
- **`fieldkit merge-driver`**: Two branches that each add an entry to the same list file cause a conflict. It protects against: Lost entries and needless merge conflicts.
- **`fieldkit ship train`**: Many finished pull requests merging at once keep invalidating each other's tests. It protects against: Merge collisions and endless rebasing.
- **`fieldkit metrics`**: Claims that a system runs for weeks unattended are easy to make and hard to prove. It protects against: Unproven claims about unattended operation.
- **`fieldkit repair missing-import-fix`**: A script uses a library it forgot to load and fails only when that line is finally reached. It protects against: Late crashes from names that were never loaded.
- **`model-eval`**: Models differ in how readily they invent answers when pressed. It protects against: Choosing a model that makes things up.
- **`model-eval-grade`**: Scoring test runs by asking a model again gives different marks each time and costs money. It protects against: Inconsistent and repeatedly paid scoring.
- **`fieldkit models`**: Model choices, client model IDs, subagent pins and local LM Studio logs were scattered across separate commands. It protects against: Unplanned model spend, broken client model catalogs and unexplained local model slowdowns.
- **`fieldkit models bench`**: A local AI model runs slowly with the wrong settings, and the right ones differ on every computer. It protects against: Wasted time from poorly tuned local models.
- **`fieldkit models gguf`**: Downloading a large AI model only to find it is far too slow for the computer wastes hours. It protects against: Useless large downloads and surprise slowness.
- **`fieldkit models menu`**: A person starting a job does not know which AI tools and models actually work right now. It protects against: Failed starts and a hidden default choice made without the person.
- **`fieldkit models preset`**: A local model program has over a hundred settings, and one wrong value can ruin the result. It protects against: Invalid or misspelled model settings.
- **`fieldkit models profile`**: Which model does which job, and what it costs, was scattered over six files and a standing question, so the owner was asked again and again "the big model for the jobs?" and a model could not see at a glance what is cheap and what is ruinous. It protects against: A surprise bill from a model left running, a time-critical job starved on a small model, a question that blocks an unattended run, and a price that went stale without anyone noticing.
- **`fieldkit models remember`**: A job running with nobody present cannot ask which model to use. It protects against: Hidden defaults and unattended jobs stalling on a question.
- **`fieldkit models scorecard`**: Nobody could say what a finished job really costs when it starts on one model or another, so the model for the next job was picked by habit or by how often it succeeds at once, which hides what the retries cost. It protects against: Model choice by guesswork or by first-try success alone, and numbers invented for cells that have no data.
- **`fieldkit models tune`**: Loading a local model with default settings is often slow or runs out of memory. It protects against: Slow startup, memory exhaustion and guesswork settings.
- **`fieldkit kit msdocs`**: Reading the same web pages again costs data and needs a connection. It protects against: Working from memory because the page is unreachable.
- **`fieldkit mutate`**: A test that passes no matter what the code does protects nothing. It protects against: The risk of tests that cannot fail.
- **`fieldkit net antenna`**: An antenna bought without knowing the radio bands in use often makes the signal worse. It protects against: Useless antenna purchases and hidden cable losses.
- **`fieldkit net route`**: A computer with several connections may send traffic over a different one than you think. It protects against: Measuring or blaming the wrong connection.
- **`fieldkit kit nettriage`**: A computer with two connections can use the dead one. It protects against: Hours spent fixing the wrong thing.
- **`fieldkit network`**: Fixing a network problem means remembering different commands on Windows, Linux and macOS. It protects against: Being stuck offline with no idea which command to run.
- **`fieldkit next`**: In a long build with many stages it is unclear what to do next. It protects against: Decision paralysis and wasted repeat work.
- **`fieldkit build-harness night-pack`**: A night run stops when it reaches a step only the owner may approve. It protects against: Stalls at predictable approval points.
- **`fieldkit observe`**: Finding out why a file is locked or a port is busy needs different expert tools on each system. It protects against: Guesswork about what programs are doing and rebooting to clear unknown problems.
- **`fieldkit office`**: Working with office documents normally needs paid programs or uploading files to a website. It protects against: Leaking documents to online services and sending broken files. Check mode: Sending someone a file that is corrupt.
- **`fieldkit once`**: Repeating a command that already succeeded wastes time and can cause duplicates. It protects against: Duplicate work and repeated side effects.
- **`fieldkit onestart`**: A long job stops again and again to ask for logins and permissions one at a time. It protects against: Mid-job interruptions in unattended work.
- **`fieldkit orchestrate`**: Several computers in one home are hard to manage without knowing which are reachable. It protects against: Sending work to absent machines.
- **`fieldkit orchestrate job`**: Getting another computer to run a job normally means logging in and typing there. It protects against: Manual remote work and uneven load.
- **`fieldkit orchestrate load`**: It is unclear which computer is busy or too hot to take more work. It protects against: Overloading a busy or hot computer.
- **`fieldkit orchestrate offload`**: Running the full test set locally ties up the laptop for a long time. It protects against: Blocked laptops and untrusted remote results.
- **`fieldkit orchestrate place`**: Deciding where a test run should go is a chore and easy to get wrong. It protects against: Queueing behind a busy machine.
- **`fieldkit orchestrate job session`**: Starting an AI job on another computer usually needs someone clicking on that computer. It protects against: Manual starts on remote devices.
- **`fieldkit orchestrate split`**: A big job could be divided among computers, but their abilities differ. It protects against: Assigning work a device cannot do.
- **`fieldkit overhead`**: It is unclear how much of a build or release was real work and how much was waiting or redoing. It protects against: Optimizing the wrong part of the workflow.
- **`fieldkit override`**: A Fieldkit gate with a bug refused, again and again, archives the owner had approved. Other gates looped or blocked real work. A run of months with nobody at the keyboard stopped dead behind one badly written check. It protects against: Long runs stuck behind a broken workflow gate, the same gate failing for weeks unseen, and a model leaning on the override (more than 5 uses of one gate a day, or more than 3 sessions, raise one item for Zero).
- **`fieldkit parity`**: Two machines with different tool versions can give different test results. It protects against: False test differences between machines.
- **`fieldkit parity os`**: A feature that works on Windows may quietly be missing on Linux, or the reverse. It protects against: Silent gaps between operating systems.
- **`fieldkit office form-bbox-check`**: Form boxes that overlap or are too small make filled forms unreadable. It protects against: Overlapping or clipped entries in forms.
- **`fieldkit office fillable-check`**: It is not obvious whether a PDF can be filled in or is only a picture of a form. It protects against: Wasted effort and exposure of private form contents.
- **`fieldkit peers ear`**: Each session listened for its own messages only while it was running, so notes that came in while sessions were idle reached nobody. It protects against: Silent deafness after a crash or a reboot, and notes waiting for a person to notice.
- **`fieldkit peers link`**: Two computers a cable apart had no safe way for their helpers to talk, so the owner had to carry notes between them by hand. It protects against: Strangers on the network sending commands, replayed or forged messages, and the owner acting as a courier. Check mode: The risk of known connection pitfalls.
- **`fieldkit peers link agents`**: Before sending work to a computer, you need to know which AI agents it has. It protects against: Dispatching work to missing agents.
- **`fieldkit peers link connect`**: Pairing two computers involves many manual steps on both sides. It protects against: The risk of half-configured links.
- **`fieldkit peers link find`**: When the other computer stops answering, it is unclear where it went. It protects against: Losing contact with a household computer.
- **`fieldkit peers link heal`**: Connection failures give one vague error for many different causes. It protects against: The risk of misdiagnosed link failures.
- **`fieldkit peers link inbox`**: Messages from the other computer pile up and old ones hide new ones. It protects against: The risk of missed or re-read notes.
- **`fieldkit peers link keepalive`**: The listener that receives messages can stop and nobody restarts it. It protects against: Silent loss of the receiving service.
- **`fieldkit peers link probe`**: Looking up facts on the other computer usually means logging into it. It protects against: Accidental changes while inspecting a remote machine.
- **`fieldkit peers link relay`**: Messages from another computer are only seen when someone happens to look. It protects against: Delayed or unnoticed incoming messages.
- **`fieldkit peers link rescue`**: If the main listener breaks, the other computer can no longer ask it to restart. It protects against: Total loss of remote control after a listener failure.
- **`fieldkit peers link restart`**: An old listener can keep running outdated code after an update. It protects against: Stale code serving the link.
- **`fieldkit peers link setup`**: Connecting two computers by cable involves addresses, pairing and firewall settings. It protects against: The risk of manual network misconfiguration.
- **`fieldkit peers link startcheck`**: Starting a session on another computer fails if anything is missing there. It protects against: Silent failures when starting remote work.
- **`fieldkit peers link toolset`**: Two computers with different tools behave differently on the same job. It protects against: Failures from missing tools on one side.
- **`fieldkit peers link verify-start`**: A message saying a session was started does not prove it did any work. It protects against: The risk of assuming remote work happened.
- **`fieldkit peers link watchdog`**: A listener can hang or crash repeatedly without anyone knowing. It protects against: Silent hangs and restart loops.
- **`fieldkit peers list`**: One agent session cannot know which other sessions could receive a message. It protects against: Messages sent into the void.
- **`fieldkit peers send`**: Two sessions working on the same computer need a way to tell each other something. It protects against: The risk of uncoordinated sessions colliding.
- **`fieldkit peers shot`**: You cannot see what a remote screen shows, and a sleeping display gives an empty picture. It protects against: Guessing the state of a screen nobody is looking at.
- **`fieldkit peers try`**: Trying a new program build on another computer took a long hand-made series of commands. It protects against: Touching live sessions and forgetting a step.
- **`fieldkit peers type`**: Another session's program has no door except its window, and a remote computer drops typed keys silently when a permission is missing. It protects against: Silent dropped keystrokes and Enter on text that never arrived.
- **`fieldkit peers unread`**: Notes between the computers and between sessions were stored and then forgotten. A note could sit for an hour with nobody reading it, and the sender was only told "ok". It protects against: Lost requests, sessions finishing or being archived with questions left unanswered, and the owner acting as the only reminder.
- **`fieldkit peers wait`**: A script or terminal cannot normally receive messages from agent sessions. It protects against: Missed replies and obeying injected instructions.
- **`fieldkit permanence check`**: Work that was never saved to the shared server can vanish when a session ends. It protects against: Silently lost work when sessions end or are archived.
- **`pfind`**: Finding a file is hard when you remember only what it was about. It protects against: Fruitless searching and uploading files elsewhere to search them.
- **`fieldkit repair pid-guarded-stop`**: Stopping a program by its number can hit the wrong one, because the system reuses numbers. It protects against: Killing an unrelated program by mistake.
- **`fieldkit pins`**: Downloading the latest version of a helper means the content can change under your feet. It protects against: Supply chain surprises and unrepeatable builds.
- **`fieldkit pipeline`**: Large builds have many steps, and a failure near the end means starting over by hand. It protects against: Lost hours from restarting long builds.
- **`fieldkit plan`**: A long project plan is hard to read and its real position is unclear. It started with 57 rows and had 188 two days later, and nobody could see that rows were added faster than they were finished. It protects against: Working on the wrong item, and a plan that never finishes because its total keeps growing.
- **`fieldkit repair plan-row-insert`**: Editing a shared table by hand can put a line in the wrong place or damage the layout. It protects against: Misplaced or duplicated lines in shared planning files.
- **`fieldkit.desk.platformcheck`**: A tool written on the Windows laptop may silently never work on the Linux computer, or the other way round. It protects against: Tools that promise both systems while only being tested on one, and new one-system tools added without a reason.
- **`fieldkit pool plan`**: Opening and closing many agent sessions by hand leads to clutter and waste. It protects against: Session sprawl and wrong order of cleanup steps.
- **`fieldkit portable`**: Most of what makes Fieldkit safe (hooks, skills, rules files, subagent settings, the keeper timer) was set up by hand on the owner's laptop; a stranger who downloads the code may get none of it. It protects against: a public install that is only code, a hook set that exists on one computer, an update that silently leaves a new guard out, and a guard that is present but never fires
- **`fieldkit power`**: The owner orders a laptop switched off or put to sleep, and no agent has a safe way to do it, least of all on the other computer. It protects against: Lost power orders, and a sender smuggling an arbitrary command in as a "power" request.
- **`fieldkit powertoys profile`**: PowerToys was installed but every one of its tools was left at the factory setting, so nobody got the help it can give, and turning modules on by hand in its settings window is slow and confusing. It protects against: A change nobody can see or reverse. Nothing is written without --apply, the old settings are copied first, the file is read back after the write, and undo restores it byte for byte.
- **`fieldkit office pptx-chart-check`**: Generated slides can contain charts that look broken only when opened in PowerPoint. It protects against: Known chart errors in generated presentations.
- **`fieldkit office pptx-master-check`**: A hidden mistake in a presentation's design template can corrupt the whole file. It protects against: A known shared theme corruption in presentations.
- **`fieldkit office pptx-schema-verdict`**: PowerPoint's error messages about a broken file are long, cryptic and may quote private slide text. It protects against: Leaking slide text and misreading file errors.
- **`fieldkit build-harness pref-conflicts`**: Two patches can set the same browser setting to different values. It protects against: Settings cancelling each other out.
- **`fieldkit prefix-diff`**: A reused model prompt is cheaper, but a tiny change near its start throws the saving away. It protects against: Silently losing prompt caching and paying full price.
- **`fieldkit.core.preflight`**: Heavy jobs started on a full or hot computer can freeze or damage a night's work. It protects against: Memory exhaustion and overheating during heavy work.
- **`fieldkit kit preflight-backup`**: Changes are made to files that have no recent copy. It protects against: Losing work to a change with no way back.
- **`fieldkit prepare`**: A job dies halfway because one needed program was never installed. It protects against: Mid-job failures from missing tools, permissions or disk space.
- **`fieldkit privacy scan`**: Fieldkit is public, so anything personal that slips into a commit is published to the whole internet and copied by others. It protects against: Leaking personal details, home paths, keys and tokens through a public repository.
- **`profilefix`**: After a Windows user folder is renamed, programs keep writing to the old name. It protects against: Broken programs caused by an outdated user folder path.
- **`fieldkit project`**: A lay user or a tired developer starts a project and never writes down what it is for, so every agent guesses and the vision guard has nothing to check work against. It protects against: starting without a goal, agents guessing the purpose, missing licence, security and contribution files, and a vision draft being taken as confirmed.
- **`fieldkit kit prompt-audit`**: Instruction files grow, repeat themselves and disagree. It protects against: Paying for rules that cancel each other.
- **`fieldkit kit prompt-tokens`**: Models charge by tokens, not by words. It protects against: Surprise bills and overfull requests.
- **`fieldkit repair ps-compat-check`**: A Windows script that works on a new PowerShell can fail on the older one still built into Windows. It protects against: Avoidable failed checks and broken scripts on older Windows setups.
- **`fieldkit repair pwsh-parent-chains`**: Dozens of black command windows or hidden shells appear and nobody knows who opens them. It protects against: Blaming the wrong program for process buildup.
- **`fieldkit repair pwsh-syntax-check`**: Models sometimes write Linux commands into Windows scripts, which then fail when run. It protects against: Mixed shell syntax and unbalanced brackets in scripts.
- **`fieldkit pycache audit`**: Python programs can run slowly because their prepared files are missing or out of date, with no warning. It protects against: Hidden startup delays on frequently run code.
- **`fieldkit pycache compare`**: A new work folder can be much slower than the main one, and nobody knows how much time is lost. It protects against: Unnoticed slowdowns in freshly created work folders.
- **`fieldkit pycache profile`**: Something is slow and guessing which part causes it wastes effort. It protects against: Time wasted optimizing the wrong code.
- **`fieldkit pycache warm`**: Python translates its source files before running them, and doing that again on every call is slow. It protects against: Repeated translation delays on every command and hook.
- **`fieldkit pyliterals`**: A backslash inside ordinary Python text can silently change its meaning. It protects against: Corrupted paths and patterns, and future Python errors.
- **`fieldkit cards rationale`**: A list of tools that says what each one does, but never why it is there, leaves a newcomer guessing which ones matter and what danger each one covers. It protects against: Tools that nobody outside their author can understand, and new tools merged without an explanation.
- **`fieldkit recyclebin`**: The Windows Recycle Bin does not let you peek inside a file before restoring it. It protects against: Wrong restores and accidental permanent deletion.
- **`fieldkit refcheck`**: A list or program can point to files that do not exist. It protects against: Missing files in builds and releases.
- **`fieldkit refusals`**: A safety block that keeps firing for the same reason signals a flaw that nobody fixes. It protects against: Recurring blocks and failures being ignored.
- **`fieldkit regress`**: After a change, a long list of failing tests hides which ones are new. It protects against: Newly introduced failures going unnoticed.
- **`fieldkit release`**: A release has many stages (version check, page, checksums, publish) and it is easy to skip one or mismatch versions. It protects against: Skipped release stages, version mismatches, and unverified public releases.
- **`fieldkit release check`**: Release notes can promise things that the published files do not deliver. It protects against: Untested files and unproven claims in releases.
- **`fieldkit build-harness release-publish`**: Publishing a release by hand involves many checks that are easy to skip when tired. It protects against: Publishing unverified or private content.
- **`fieldkit release table`**: A hand-typed table of download sizes and fingerprints easily contains mistakes. It protects against: Wrong sizes or fingerprints on a release page.
- **`fieldkit release verify`**: The files on GitHub may differ from what you think you uploaded. It protects against: Corrupted or mismatched published downloads.
- **`rental-inventory-photos`**: Someone who cannot type long text (ADHD, an older person with arthritis in their fingers) still has to answer a letting or estate agency inventory report with dozens of photos and one comment per item, or lose part of the deposit. The agent does the whole rental inventory for them. Proven 2026-10-12 - 136 photos sorted by report item, one factual comment per item, 106 uploaded through a browser extension the agent drives, the clerk email drafted. It protects against: A missing or mislabeled evidence photo, a comment that blames a cause nobody can prove, and a signed-in browser profile left behind on the computer after the job (the finish step reports it and the owner signs out, or it goes to the Recycle Bin after a yes).
- **`fieldkit repro compare`**: Two builds of the same source can differ, and then nobody can verify what was shipped. It protects against: Hidden changes and unverifiable builds.
- **`fieldkit review`**: Things waiting for the owner are scattered across several lists. It protects against: Forgotten decisions and repeated interruptions.
- **`fieldkit.autopilot.room`**: Several AI sessions work on one computer and cannot see what the others just did. It protects against: Sessions overwriting or interrupting each other, and wrong guesses about who did what.
- **`fieldkit rotate`**: Very long helper sessions get slow and expensive, because every step re-sends the whole history. It protects against: Runaway token costs and slow, overloaded sessions.
- **`fieldkit roundup`**: A coordinator messaged nine sessions for status reports. Each one re-read its whole conversation, and a fifth of the five-hour usage limit was gone, while idle sessions had cost nothing. It protects against: Runaway message storms between many sessions on several devices, hidden overrides, and agents granting themselves exceptions.
- **`fieldkit route`**: Every job run on the strongest model costs far more than needed. It protects against: Overspending and jobs running on models the owner never agreed to.
- **`fieldkit rules`**: Instructions for agents grow long, repeat themselves and block work without anyone noticing. It protects against: Contradictory, bloated or blocking instructions.
- **`fieldkit rules`**: Each project's instruction files can drift and contradict the shared rules. It protects against: Instructions that conflict from one project to another.
- **`fieldkit runbook`**: Asking an AI model to carry out each step of a known procedure costs money and invites improvisation. It protects against: Wasted model usage, skipped steps and silent stalls.
- **`fieldkit scratch`**: Temporary test copies get scattered across the disk and nobody knows which are safe to delete. It protects against: Disk clutter and deleting another job's files.
- **`fieldkit.lifecycle.screenguard`**: A helper program can take over the screen and mouse while the owner is working on it. It protects against: Computer-use taking the screen while the owner is at the keyboard.
- **`searchfox`**: The Firefox source is enormous and searching a local copy is slow or impossible. It protects against: Slow guesswork about where code lives.
- **`fieldkit send`**: Twelve different commands send messages between sessions and computers, each with its own flags, and even Zero picked the wrong one four times in a row. It protects against: a message lost because the sender guessed the wrong command, flag or route
- **`sensors-gorilla`**: Temperatures and fan speeds on Linux are scattered across obscure system files. It protects against: Unnoticed overheating or failing hardware.
- **`fieldkit sessions`**: Finished agent sessions stay open and keep eating memory and processor time. It protects against: Memory waste and archiving a session that others still depend on.
- **`fieldkit agent-sessions control`**: Open AI sessions pile up on several computers, some hidden, some forgotten, and each agent has its own way (or none) to close, pause or clear one. It protects against: Killing the wrong process (only a process proven to hold the session id, and its children, is touched), acting on Zero's own seat, and acting on age or silence alone.
- **`fieldkit sessions hidden`**: Some sessions run or wait invisibly, with no title or no record, and nobody thinks to close them. It protects against: Invisible resource use and stuck sessions.
- **`fieldkit sessions tag`**: With several computers, session titles do not say which machine a session is running on. It protects against: Mistaking which computer a session belongs to.
- **`fieldkit ship`**: Sending changes to GitHub by hand invites skipped checks, broken main branches and changes pushed straight past review. It protects against: Untested changes on the main branch, pushes that bypass review, and releases that do not match what was tested.
- **`fieldkit ship preflight`**: The same small mistakes (a command missing from a list, a stale generated file, a syntax error) turned CI red again and again, and each one cost 30 to 60 minutes of runners before anyone saw it. It protects against: Known CI mistakes coming back, and red runs that eat the shared GitHub runner and API budget.
- **`fieldkit shot`**: Numbers trapped in screenshots have to be read and compared by eye. It protects against: Transcription mistakes and unsupported conclusions.
- **`fieldkit shot`**: Small visual differences between two screens are hard to describe and easy to imagine. It protects against: Subjective judgments about how things look.
- **`fieldkit shot speedtest`**: Speed test results are saved as pictures that cannot be sorted or compared. It protects against: Measurements that were guessed or misread.
- **`fieldkit shot verdict`**: A single speed number does not say whether the radio, the plan or the router is the limit. It protects against: Conclusions from one unlucky test.
- **`fieldkit signin`**: Switching a coding agent to a free account means knowing each agent's own login command, in English. It protects against: Keys typed into the wrong place and agents left on a paid account by mistake.
- **`fieldkit sitrep`**: AI helpers report the way they were trained, in shapes the owner cannot see or check, so finished and unfinished work look the same. It protects against: Missing or vague reports, work marked done without proof, and sessions that finish while their job folder still says something out of date.
- **`fieldkit size-dupfuncs`**: The same function copied into several files gets fixed in one place and not the others. It protects against: Copy-and-paste drift and unused twins.
- **`fieldkit skills validate --strict`**: A skill with a wrong header is silently never picked up by the agent. It protects against: Skills that are ignored or only partly loaded.
- **`fieldkit skills package`**: Sharing a skill as loose files risks leaving something behind or changing it on the way. It protects against: Missing files, accidental overwrites and unrepeatable packages.
- **`fieldkit skills sets`**: Every installed skill adds its description to the start of each conversation, and that is paid every time. It protects against: Startup context bloat and a long list quietly growing back.
- **`fieldkit skills`**: Skills collected from different places can be broken, outdated or secretly reach out to the internet. It protects against: Broken skills, unwanted network access and stale installed copies.
- **`fieldkit snapshot diff`**: After something breaks, nobody remembers what was different before. It protects against: Guesswork about what changed since before.
- **`fieldkit software`**: Finding out whether a program is installed works differently on every system (dpkg, rpm, winget, Homebrew, the Applications folder), so people and small models guess a command, get it wrong, and conclude a program is missing when it is not. It protects against: Wrong "not installed" answers, rules and hooks silently missing for a detected agent, and a model choosing a system command it cannot check.
- **`fieldkit stranger`**: A project that works on the author's computer may fail for everyone else. It protects against: Hidden dependencies on the author's own setup.
- **`fieldkit survey`**: Diving into an unfamiliar repository wastes effort reading the wrong files first. It protects against: The risk of blind and expensive exploration.
- **`fieldkit kit sweep-encoding`**: Text saved with the wrong encoding shows strange symbols. It protects against: Publishing text a reader cannot read.
- **`fieldkit sync`**: Two computers that both run the harness drift apart, and each ends up with fixes the other never got. It protects against: Machines running stale or untested code, and local changes being overwritten by an update.
- **`fieldkit ownership take-drive`**: Files on a drive moved from another computer may refuse access, even to the owner. It protects against: Being locked out of your own data.
- **`fieldkit ownership take`**: One file or folder refuses to open or delete because it belongs to another account. It protects against: Access denied errors on your own computer.
- **`fieldkit ownership install-helper`**: Taking ownership of a file needs a yes on a Windows prompt. With nobody at the computer for months, the job would hang or fail. It protects against: Stalls without a person, and abuse of the helper, because it acts only on the approved list and refuses a changed list.
- **`fieldkit task`**: Starting a background job normally needs someone to open an app and click. It protects against: Manual starting, unclear model choice, running past a provider's quota, and the same job or step run twice (two runners, or two sessions in one folder).
- **`fieldkit task adapters`**: A job started on the other computer could not be stopped from here. Stopping one meant finding its process by hand, and the way to stop it was written for one coding agent only, while jobs run on many. It protects against: Jobs that cannot be recalled, a stop that kills the wrong process (stopped by name or by a reused PID), one station stopping another station's work, and a new agent arriving without a way to stop it.
- **`fieldkit teach`**: After an agent finishes a job, the person has no idea which steps were actually taken. It protects against: Lost know-how and unverifiable claims about what was run.
- **`fieldkit telemetry`**: Software often reports back to its maker about how you use it, without asking plainly. It protects against: Unwanted data collection by projects and build tools.
- **`fieldkit terminal`**: Some steps must be done by a person, and finding the right window and typing the command is hard. It protects against: Typing mistakes and confusion about where to run a command.
- **`fieldkit testcost`**: Running every test for every small change wastes time and money, while running too few lets breakage through. It protects against: Wasted test runs and changes merged without the tests that cover them.
- **`fieldkit theme`**: Screens that are a grey wall of text are hard to read and hard to focus on, most of all for people with ADHD, autism, dyslexia, photosensitivity or epilepsy. It protects against: Unreadable colour pairs, blinking, screens wiped on every key, colour with no plain-text path, and a model that cannot drive a menu without a terminal.
- **`fieldkit thermal budget`**: On 2026-12-11 the laptop reached 75 degrees while several agent sessions ran at once. A normal laptop has no aggressive fan control, so the programs must not use the processor in bursts that heat it. It protects against: Heat bursts when many jobs start together, and a flicker of start-wait-start at the edge of the limit.
- **`fieldkit thermal ensure`**: The program that keeps the processor cool can stop without anyone noticing. It protects against: Running heavy work without temperature control.
- **`fieldkit thermal monitor`**: A heavy compile can overheat a laptop and make it shut off. A long pause "until it cools down" can also stall a build for many minutes when the fan was never asked for its strongest (Compile) mode. It protects against: Overheating during long heavy work, long pauses on a laptop that can carry the heat, and builds failed by a timeout that ran while the job was paused.
- **`fieldkit thermal profile`**: It is unclear which cooling and speed setting the laptop is using. It protects against: Wrong performance settings for the task.
- **`thermal-profile-daemon`**: An old Sony VAIO laptop does not always adjust its fan sensibly under Linux. It protects against: Overheating or needless fan noise.
- **`fieldkit thermal sensors`**: The sensor dashboard (sensors-gorilla) existed only on the Linux laptop; on the Windows laptop there was no single place to see temperatures, fan, battery and disks. It protects against: Missing overheating or a failing disk on the Windows laptop because nothing showed it.
- **`fieldkit tidy`**: Work left on local branches and old folders may never reach users. It protects against: Forgotten, unmerged or unreleased work.
- **`fieldkit timers`**: The keeper cancelled every CI run older than 30 minutes, queued ones included. With about 20 pull requests sharing the runners, every run went to the back of the queue and read as red. A rule that looks sensible on one PR wrecks a run of months with hundreds of PRs. It protects against: A watchdog, hook, lease or lock that stops, cancels, takes over or archives something on elapsed time or silence alone; a new one added later without anyone noticing.
- **`fieldkit tinymodel dataset`**: Routine harness work needs a paid model even when the job is the same steps done many times before. It protects against: Secrets or personal paths ending up in training data; learning from failed work.
- **`fieldkit kit tool-discipline-benchmark`**: Some models run searches when the user only said hello. It protects against: Choosing a model that acts without being asked.
- **`fieldkit.autopilot.toolrouter`**: Agents often do slow or risky jobs by hand even though a safer ready-made tool exists. It protects against: Slow improvised commands, wasted model usage and mistakes in one-off scripts.
- **`fieldkit tools external`**: A catalog of tools from someone else could contain unsafe or malformed entries. It protects against: Executing or trusting unreviewed third-party tools.
- **`fieldkit repair tpfan-config-verify`**: Changing a fan control program's settings carelessly can leave a laptop running too hot. It protects against: Wrong fan mode and a tampered fan control program.
- **`fieldkit.desk.trashmenu`**: Emptying the trash safely is hidden behind extra clicks in the Windows menu. It protects against: Awkward and hasty file disposal.
- **`fieldkit trim`**: A single command can print thousands of lines that the AI model must then pay to read. It protects against: Wasted context, higher cost and lost instructions.
- **`fieldkit uk-data`**: Open UK data (postcodes, stations, buses, broadband, area codes) sits in one 2.8 GB file that nobody can read without knowing SQL and 447 table names. It protects against: Guessing, an answer with no source, and an accidental change to the data (the file is opened read-only).
- **`fieldkit undo`**: A person acts fast, picks an option in the review or the inbox, then reads and sees the mistake. Nothing could take it back in one place. It protects against: Impulsive choices that cannot be reversed, and a model undoing a decision that belongs to the owner.
- **`fieldkit update`**: Installed tools fall behind published versions without anyone noticing. It protects against: The risk of running outdated software unknowingly.
- **`fieldkit kit validate-json`**: One missing comma makes a settings file unreadable. It protects against: Shipping a settings file no program can read.
- **`fieldkit kit validate-pwsh`**: A script with a typing mistake fails only when it runs. It protects against: Starting a script that cannot finish.
- **`videokit`**: Phone videos come out shaky, uneven in timing and hard to edit. It protects against: Wasted footage from shake, freezes and format traps.
- **`fieldkit ideas vision-check`**: An eager helper can park an idea only because it sounds like what the owner said, although it puts a person or a brake back into a run that should go on alone. It protects against: Approvals, waits on a machine that is off, small fixed caps, kills on a timer, one-vendor lock-in and long commands with no short name sneaking into the plan.
- **`fieldkit voice`**: The built-in speech on Linux often sounds so robotic that warnings are ignored. It protects against: Spoken warnings that nobody can understand.
- **`fieldkit wait`**: Scripts that sleep for a guessed time are either too early or needlessly slow. It protects against: Race conditions and wasted waiting.
- **`fieldkit web browsers`**: Automated web tasks fail because nobody knows which browsers are installed or controllable. It protects against: Wrong assumptions about available browsers.
- **`fieldkit web doctor`**: A browser is installed but cannot be controlled by tools, with no clear reason. It protects against: The risk of unexplained automation failures.
- **`fieldkit web download`**: A download can overwrite a file or arrive damaged without anyone noticing. It protects against: Overwritten files and unverified downloads.
- **`fieldkit web fetch`**: Web pages are full of clutter that is expensive for a model to read, and some need scripts to show. It protects against: Wasted context and unreadable pages.
- **`fieldkit web more`**: Very long pages cannot be read all at once without flooding the conversation. It protects against: Context overload and repeat downloads.
- **`fieldkit web search`**: Built-in search tools may be unavailable, tracked or tied to one provider. It protects against: Guessing facts and dependence on one search provider.
- **`fieldkit webtest`**: Testing a website needs its server started first and stopped afterwards, which is easy to get wrong. It protects against: Orphaned servers and tests starting before the site is ready.
- **`fieldkit wifi card`**: The speed printed on the router box says nothing about what your computer can actually use. It protects against: False expectations about speed and bands.
- **`fieldkit wifi channels`**: Neighbors' networks crowd the same channel and slow each other down. It protects against: Slow wireless caused by overlapping neighbor networks.
- **`fieldkit wifi doctor`**: When wireless is slow, it is unclear which link in the chain is the weakest. It protects against: Fixing a layer that was never the problem.
- **`fieldkit wifi scan`**: Network names often claim a speed or band they do not really use. It protects against: Choosing a network by a misleading name.
- **`fieldkit wifi upgrade`**: People buy a faster wireless card that turns out not to fit or not to be allowed by the laptop. It protects against: Money wasted on an incompatible part.
- **`fieldkit kit wifiradios`**: The system names a wifi adapter after a generic driver. It protects against: Using or removing the wrong radio.
- **`fieldkit win-kb find`**: Searching the web for Windows problems returns forum guesses and unsafe advice. It protects against: Bad advice and needing internet to troubleshoot.
- **`fieldkit win-kb fix`**: Fixes found online for Windows problems often lack a way back and may be outdated. It protects against: Unsafe and irreversible repair attempts.
- **`fieldkit win-kb get`**: The offline Windows documentation must first be put on the computer safely. It protects against: Corrupt or incomplete reference material.
- **`fieldkit winadmin`**: Windows admin and diagnostic scripts are scattered; nobody remembers which one to run. It protects against: Running an unknown or unpreviewed script on a Windows computer.
- **`fieldkit kit windows-diagnostics`**: Windows settings change quietly and nobody can see why it slowed down. It protects against: Changing a setting before knowing the cause.
- **`wintrace`**: Windows users cannot easily see which programs are listening, loaded or watching. It protects against: Unnoticed intrusion or untrusted software on your computer.
- **`fieldkit wintweak`**: Old tweak scripts change Windows without preview, record or way back. It protects against: Irreversible and unverifiable system changes.
- **`fieldkit repair worktree-classify-recycle`**: Extra work folders pile up, and deleting the wrong one destroys unfinished work. It protects against: Accidental loss of unmerged or unsaved work during cleanup.
- **`fieldkit xzcheck`**: A compressed package can be larger than necessary or need too much memory to unpack. It protects against: Bloated downloads and unpacking failures.
- **`fieldkit zero`**: Many helpers working at once on two computers step on each other unless one place knows who is doing what. It protects against: Duplicated work, conflicting changes, sessions nobody is tracking, and a waiting Zero being replaced by a new one that must reread everything at great cost.
<!-- tools:end -->

---

<!-- defaults:begin (generated from docs/release/defaults) -->
# Defaults chosen in this release (1)

Each default below is explained in plain words first: what it is, why, and how to change it. You can always choose differently.

## Jobs start on the cheaper model (Sonnet, medium effort)

**What:** Fieldkit starts each job on Sonnet with medium effort, and climbs to a stronger model only when a job fails.

**Why:** It costs less per FINISHED job, even after paying for every failed try. From 460 real jobs over six months,
priced from their token counts: starting on Sonnet Medium cost $1.87 per finished job; starting on Opus Medium
cost $10.45. Of 337 jobs started on Sonnet Medium, only 2 ever needed Opus.

**Like:** A cheaper mechanic who fixes the car alone 99 times out of 100 costs you less overall than always going to the expensive one, even counting the rare car he has to send on.

**How to change it:** Pick your own model and effort for any job with `fk models menu`. The default never locks you in.

**Limits:** Few recorded jobs climbed to Opus, because Opus was only allowed at times. The weekly `fk scorecard` run keeps checking, and the default changes when the money says so.

# Defaults: for developers

## Jobs start on the cheaper model (Sonnet, medium effort)

- `fk scorecard`: real $ per finished job per kind of task and per way of starting; a chain is every try of the
  same work on any model; each message id is counted once; prices from `tokens/prices.json`; NO_DATA / NO_PRICE
  instead of guesses; output `cost.routing.md` / `cost.routing.yaml`; runs weekly.
- `routing.yaml` `triage.by_kind`: start sonnet medium for every kind, climb on failure (sonnet high, then opus
  high), degrade to sonnet when Opus is refused; Fable only with the owner's yes.
- Break-even: Sonnet-first stays cheaper while fewer than about 60% of jobs need Opus (worst case, two Sonnet
  failures then Opus from scratch, about $13.70 against $10.45). Measured: under 1%.
- Why an earlier version was reversed: it routed PR and Python work to Opus on first-try success rates; real money
  showed Opus first costs 4-6x more per finished job. Money questions are decided on money.

<!-- defaults:end -->

---

# For developers: how it works, and how to check it

Written for someone who will audit, fork or change the code. It covers the same release as the plain-language part above; neither is a summary of the other.

<!-- developer track: in full, on this page -->

### Summary

Version 0.11.0 collects the fixes merged between `v0.10.30` (3 December 2026) and 19 December 2026, about 880 pull requests. The fixes come from 16 days of unattended runs. Each fix ships with a test. Scope: job lifecycle (stop only on proof, queue instead of drop), thermal and Windows Update restart protection (`fk update-no-restart`), one model decision per job (`jobmodel.decide`, difficulty normal, hard or extreme), short `fk` aliases with `fk man` pages, an action journal behind `fk undo`, report templates in seven languages, multi-agent adapters, the `fk portable` completeness check, and test selection on pull requests. The release gate itself gains two fixes: `cmd_audio`, `cmd_searchfox` and `cmd_dual_track` import `fkproc` locally, and `osparity.check` builds the platform index from the cards when the git-ignored `platform_index.json` is absent. The integration check gains the change kind `packages_lost_card` and the card field `packages:`.

### Known alternatives considered

For the 12 packages that lost their card in card merges (14 to 17 December), one job re-added the old cards. That undoes the approved merges: `tests/test_merge_plan.py` and `tests/test_merge_sessions.py` assert the old ids are gone. The release instead lets the absorbing card own the package through `packages:`.

### Architecture impact

Card schema: a card can list extra packages it owns in `packages:`. Integration check: `check_package_card` accepts that list, and `changed_names` re-checks a package whose card a change removes. Job model: `jobmodel.decide` is the single place that chooses the model; a standing permission raises the ceiling only.

### Toolchain

```
Python 3.11 or newer; no compiled parts in the core. Build and release: `fieldkit emerge run fieldkit --mode release --var tag=v0.11.0`, then `fieldkit ship gh-release v0.11.0`.
```

### Resource deltas

Not available in the source material.

### Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| ``fieldkit/cli.py`` | modified | `cmd_audio`, `cmd_searchfox` and `cmd_dual_track` raise `NameError: fkproc` | Each imports `fieldkit.proc as fkproc` locally |
| ``fieldkit/desk/osparity.py`` | modified | `check` reads the git-ignored `platform_index.json`; on a clean tree the release parity row fails | `_platform_index` builds the index from the cards with `platform_gate.build_index` when the file is absent |
| ``fieldkit/integration/core.py`` | modified | A pull request re-checks only packages it adds; a card merge leaves packages without a card unseen | Change kind `packages_lost_card` re-checks them; `check_package_card` accepts a card's `packages:` list |
| ``fieldkit/integration/surfaces.yaml`` | modified | Package capability changes: `packages_added` only | Adds `packages_lost_card` on `fieldkit/desk/tools.yaml` |
| ``fieldkit/desk/tools.yaml`` | modified | 12 packages have no owning card | Cards `plan`, `hog`, `sessions`, `sitrep`, `build-harness`, `cost`, `models`, `network` and `wintweak` list them in `packages:` |
| ``pyproject.toml`, `fieldkit/__init__.py`` | modified | Version `0.10.30` | Version `0.11.0` |

### Subsystem changes

**OTHER:** Lifecycle: stop only on proof; queued jobs replace dropped jobs; thermal admission waits instead of killing.

**OTHER:** Windows: `fk update-no-restart` sets the Windows Update no-auto-restart policy, with `--undo` and a backup.

**OTHER:** Models: `jobmodel.decide`, difficulty levels, `fk hard`, `fk scorecard`.

**OTHER:** Install: `fk portable` and clean-machine CI jobs on Windows, Linux and macOS.

**OTHER:** CI: pull requests run `testcost`-selected tests; the full suite runs on `main` and nightly.

### Test coverage

- **Added:** `tests/test_cli_local_imports.py` (every `fkproc` user imports it; the check can fail), `tests/test_osparity.py::test_index_is_built_from_the_cards_when_the_generated_file_is_absent`, `tests/test_integration.py::test_a_package_whose_card_is_merged_away_is_checked_again`, `tests/test_integration.py::test_a_merged_card_may_own_the_folded_package`, plus the tests of each merged pull request.
- **Removed:** Not available in the source material.
- **Notes:** Tests run in GitHub CI on Linux and Windows. A full `fieldkit integration check --repo .` reports `494 capabilities checked, all built in`.

### Security posture

No telemetry is added. `fk update-no-restart` changes a Windows policy only in an elevated window and records a backup for `--undo`. No new network services.

### Deployment

**Prerequisites:**
- Python 3.11 or newer
- Git, or the release zip

```bash
# fetch
git fetch --tags origin
# Expected: The tag `v0.11.0` is listed by `git tag -l v0.11.0`
# install
git checkout v0.11.0
# Expected: `HEAD is now at` the `v0.11.0` commit
# verify
python -m fieldkit --version
# Expected: `0.11.0`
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

### Known issues

**[medium]** `fk` is not recognized after `fieldkit sync --apply` (deferred to 0.11.1)
- Cause: The runtime repair reinstalls the editable package and removes `fk.exe` while it runs
- Remedy: Run `python -m fieldkit` until the launcher returns; open a new terminal

### Claim sources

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
### Full list of changes

#### One line per fix, 3 to 13 December 2026

- Keeper never starts model jobs in a loop.
- Terminals in use are never closed.
- LONG HORIZON rule: idle is not dead.
- Zero seat never taken for idleness.
- End-of-turn next-order hook.
- GitHub merges natively, dispatcher off, settings profiles.
- Hooks quiet, caps enforced (unhobbling 1).
- Router refuses only boundary crossings (unhobbling 2).
- `fk who / crashed / locks / memory / talkers`, exam RAM guard.
- `fk override GATE --why` for workflow gates: one logged pass, one repair per gate, abuse brake; hard lines never.
- Bake-in of 12-08..12-11: Long Horizon profile never strict, ship doctor for any account, wintweak light keeps WerSvc, signatures for strict / LM Studio JIT / Explorer kills, `models allow --help` not a model name; docs/LESSONS-2026-12.md.
- Inbox 415: Antigravity sandbox uses a non-editable wheel.
- Inbox 433: red main warns instead of refusing pushes.
- --override for workflow gates + repair ledger.
- Default console = Windows Terminal.
- Plain decision screen: numbered choices, Enter = recommended, jargon refused.
- E8/E9 live results in the plan rows.
- next-order offers plan rows only to pool sessions.
- Security log 1 GB via `fieldkit who setup` (preview, undo, one UAC).
- CPU/heat emergency (capture hook limit, hookd cache, dispatch tick off, anchor lock limit, thermal budget on job start).
- install fault 1: wheel carries package data (cmdtree.json), no traceback.
- install faults 2-6: patch next to git, end with the menu command, less text, CI e2e, says what Fieldkit is.
- E10 status: fk status leads to sitrep + plan % block.
- E10 menu: Show it now, plain help, sitrep gather with 25 s per-source limit.
- install fault 7: one summary screen, one Y/n/d, detect existing deps.
- One vision and philosophy document (PHILOSOPHY.md, VISION.md, cookbook check); carries 1049, 1099.
- winonly baseline: the `cmd` argv site is keyed on `_main` (every PR that ran the winonly test was red).
- One job runs once (job lease, one writer per worktree), one wake per session; task rationale in 3 sentences.
- keeper: a queued CI run is never cancelled as stuck; in-progress after 90 min.
- core rule LONG HORIZON: every project, every change; no kill/cancel/takeover on time alone.
- heat 6-10: kill-on-close, incremental privacy scan, below-normal priority, dupes asks where.
- cost guard: no wake or send past the spend limit; cold-wake gate in the tool router.
- held rationales fixed.
- domain harness cards + kit nettriage fix.
- fast path G3/G4: generated files no longer committed, ci_e2e select.
- stage G router rows (explore on haiku, verdict spawn rewrite).
- mandate auto inbox: hard-line items by mandate.
- delete a worktree that is on GitHub safely (w3).
- first run after a clone: the generated-files notice only on a terminal, so --json readers and e2e stay pure.
- stage G rows 2.
- flaky list and stall alarm (keeper).
- integration fix: a PR with integration gaps is sent back; mergeable files tie no PRs together; cards-distill test rename.
- main red 0b51fde6: wifiradios NEXT names a real command; find e2e on a fresh clone has no traceback.
- fk gh / fk ci now: read-only GitHub sitrep (runners used/free per OS, queue, PRs, last hour, verdict; sitrep section).
- 1105 who admin toolkit.
- fresh install: the fk menu skips a plain sentence for a command this install lacks, never a traceback.
- fk gh pr / fk gh log: one verdict per PR, why a check failed (first error, failing tests, known cause).
- fk gh core: one cached reader, rate ledger, every repository you can push to.
- fk gh runs / branches / --since 48h/7d: queue wait per system, main red to green, branches left over.
- fk gh rerun / update / close: proof-only actions, once per head, logged.
- fk gh merge: rules line, router hint for hand-made GitHub reads, CI board main runs through the core, a red rollup past 100 checks is never GREEN, throttling audit (docs/GITHUB-HARNESS.md 8).
- Main runs never cancel each other (own concurrency group per main/tag/schedule run).
- sync --apply takes the newest commit whose required checks are green, however deep.
- zero send to a busy session queues the note, never forks a second worker.
- Actions cache under 10 GB: pip cache keyed on the dependencies, only main saves; fk gh cache (size per key family, logged prune of what no workflow makes); cache line in fk gh.
- Hook timing test measures best of 3.
- 1183 inbox decisions test width pin.
- 1140 thermal budget (defer new jobs while hot).
- fk gh cache line shows the busiest repositories, not the first three by name.
- GITHUB-HARNESS part 2 status: shard budget kept 16+16 with numbers, cache before/after.
- Hook timing test measures best of 3 runs: runner noise no longer reds PRs.
- fk what/fk man reachability test builds the index once (was 2+ min, crashed its CI worker).
- 1153 long-horizon timer audit.
- 1135 status and find menu (findings 1-26).
- 1154 domain harness for every card + wifi-radios.
- 1194 card domain() cached per process.
- peers send reaches checked-in sessions by bare id, claude:ID or local_ID through the zero send path; honest miss message with a fallback.
- main red fix: dispatch watchdog no longer kills a later test's git (exit 15), cookbook test stops writing into the repo, triage names the right cause.
- Main red: a leftover dispatch watchdog in one test killed the next tests git (exit 15); cookbook test stops writing into the checkout; triage stops naming passed tests as the cause.
- Test leak guard: every test fails if it leaves a thread, child process, env var, cwd or signal handler behind; triage family "leftover from another test"; METHODS entry.
- fk undo group 8: sync --apply, installed and network-connect journaled with real inverses.
- fk undo group 9: agents/sessions/tasks marked cannot-be-undone with reasons; strikes unpark and antigravity-harness revive as real inverses.
- main green again after the leak guard: 29 leaking tests fixed at the source (env, threads, timers, child processes), triage names a leak before registry drift, a change to tests/conftest.py or the leak guard runs the whole suite in its PR; the leak guard rationale waits in docs/rationale-pending until it has a card.
- GitHub "require branches up to date" off in every repo by standing owner decision; gh-doctor applies it without an inbox item; templates default off.
- GitHub profile on install/upgrade: full audit of every GitHub setting (YAML with long-horizon verdicts, `fk github audit`), a new user's first install shows ONE plain choice screen, the saved choice is applied to every repo; unattended with no choice files one inbox item.
- Main red after the leak guard: tests restore env, threads and children; triage names a leak first; conftest/leakguard changes run the whole suite in the PR.
- fk undo groups 12-13 (anchor, marks record, assignment sources, citations, rule files) journaled.
- fk undo groups 10, 11, 14 (goal inverse, inbox add, keep-both, blast-radius, Office scrub, skill lists, locale repair).
- Heavy jobs switch Gorilla TPFanControl to Compile mode and back; governor lowers the cap before it pauses (pause only at 90 C or a fan fault); a pause never fails a timed step.
- fk undo complete: groups 15-18 + second pass (tidy, hog relaunch, costguard, night-pack disarm, videokit, gorilla-audit journaled); baseline empty, CI ratchet complete.
- Archive gates honor fk override archive-gate; sitrep after compaction counts; archiver own checked sitrep counts; router knows newer verbs.
- GitHub speed profile on install/upgrade + full settings audit.
- Every archive refusal ends with the fk override archive-gate line.
- Installed Fieldkit copy follows main by itself after green merges (hooks were a day stale).
- Rental inventory skill rename + purpose + profile close.
- One home per project (cookbook entry names its tools; no tool in two homes).
- Red-main fix job and stall alarm can start at all.
- Pull request checks use at most 8 shards per system.
- A free job slot is filled with master plan rows; a refused row waits a day, never dropped.
- The GitHub speed profile never requires checks that pull requests do not report.
- Main green again: rationale and undo marks for exam cards.
- A finished headless job is never marked "died" (exit 0 + done line).
- Workers never reach the owner: question tools route to Zero.
- F1 audit leaves out backups, vaults, third-party; F5 each project's harness runs; F6 tool overlaps.

#### Code changes

| Change | Pull requests | Commit in main |
|---|---|---|
| Keeper never starts model jobs in a loop | 934 | 8b881868 |
| Terminals in use are never closed | 930 | 9b6c1668 |
| LONG HORIZON rule: idle is not dead | 1079 | eceb42b5 |
| Zero seat never taken for idleness | 1080 | 1d9e3579 |
| End-of-turn next-order hook | 1075 | e8d0afff |
| GitHub merges natively, dispatcher off, settings profiles | 1086 | 435186a5 |
| Hooks quiet, caps enforced (unhobbling 1) | 1090 | a1412578 |
| Router refuses only boundary crossings (unhobbling 2) | 1095 | 085c59c8 |
| `fk who / crashed / locks / memory / talkers`, exam RAM guard | 1105 | da6538cd |
| `fk override GATE --why` for workflow gates: one logged pass, one repair per gate, abuse brake; hard lines never | 1122, 433 | 68cef88e |
| Bake-in of 12-08..12-11: Long Horizon profile never strict, ship doctor for any account, wintweak light keeps WerSvc, signatures for strict / LM Studio JIT / Explorer kills, `models allow --help` not a model name; docs/LESSONS-2026-12.md | 1118 | 939fb338 |
| Inbox 415: Antigravity sandbox uses a non-editable wheel | 1123 | a9eecdb8 |
| Inbox 433: red main warns instead of refusing pushes | 1122 | 68cef88e |
| --override for workflow gates + repair ledger | 1122 | 68cef88e |
| Default console = Windows Terminal | 1120 | eea2779a |
| Plain decision screen: numbered choices, Enter = recommended, jargon refused | 1126 | cefef415 |
| E8/E9 live results in the plan rows | 1127, 1128 | 11812734, 2788f0c4 |
| next-order offers plan rows only to pool sessions | 1129 | f67774e9 |
| Security log 1 GB via `fieldkit who setup` (preview, undo, one UAC) | 1105 | da6538cd |
| CPU/heat emergency (capture hook limit, hookd cache, dispatch tick off, anchor lock limit, thermal budget on job start) | 1134, 1136, 1137, 1139, 1140, 1147 | 511f09db, 7f654981 |
| install fault 1: wheel carries package data (cmdtree.json), no traceback | 1130 | 0d7eb3a8 |
| install faults 2-6: patch next to git, end with the menu command, less text, CI e2e, says what Fieldkit is | 1132 | 0e03cbdb |
| E10 status: fk status leads to sitrep + plan % block | 1133 | 7e5e7f7a |
| E10 menu: Show it now, plain help, sitrep gather with 25 s per-source limit | 1135 | 22bbf79a |
| install fault 7: one summary screen, one Y/n/d, detect existing deps | 1150 | 11a6a1be |
| One vision and philosophy document (PHILOSOPHY.md, VISION.md, cookbook check); carries 1049, 1099 | 1124, 1138 | b33e4cec |
| winonly baseline: the `cmd` argv site is keyed on `_main` (every PR that ran the winonly test was red) | 1146 | 0f7a58db |
| One job runs once (job lease, one writer per worktree), one wake per session; task rationale in 3 sentences | 1141, 1057 | 1c12ef04, dec8f66b |
| keeper: a queued CI run is never cancelled as stuck; in-progress after 90 min | 1151 | fd2fc699 |
| core rule LONG HORIZON: every project, every change; no kill/cancel/takeover on time alone | 1152 | dbfc2378 |
| heat 6-10: kill-on-close, incremental privacy scan, below-normal priority, dupes asks where | 1147 | f60d5860 |
| cost guard: no wake or send past the spend limit; cold-wake gate in the tool router | 1058 | b235a0f9 |
| held rationales fixed | 1071 | 1e8527ac |
| domain harness cards + kit nettriage fix | 1154, 1117 | 3f3f65d3 |
| fast path G3/G4: generated files no longer committed, ci_e2e select | 1155, 1089 | c5cce12e, f58d393c |
| stage G router rows (explore on haiku, verdict spawn rewrite) | 1119 | 56583123, 6873fc15 |
| mandate auto inbox: hard-line items by mandate | 1092 | 11e84008, 99d7d5be |
| delete a worktree that is on GitHub safely (w3) | 1148 | 7f08eb8b, aaef8661 |
| first run after a clone: the generated-files notice only on a terminal, so --json readers and e2e stay pure | 1159 | 3c31b6fe |
| stage G rows 2 | 1149 | 58773ef2, caec4576 |
| flaky list and stall alarm (keeper) | 1074 | 152c47f9, bde6434a |
| integration fix: a PR with integration gaps is sent back; mergeable files tie no PRs together; cards-distill test rename | 1094 | 0b51fde6, f3939e2d |
| main red 0b51fde6: wifiradios NEXT names a real command; find e2e on a fresh clone has no traceback | 1161 | eb14fca7 |
| fk gh / fk ci now: read-only GitHub sitrep (runners used/free per OS, queue, PRs, last hour, verdict; sitrep section) | 1163 | 8e50fe68 |
| 1105 who admin toolkit | - | da6538cd |
| fresh install: the fk menu skips a plain sentence for a command this install lacks, never a traceback | 1166 | ac98bea0 |
| fk gh pr / fk gh log: one verdict per PR, why a check failed (first error, failing tests, known cause) | 1164 | 9d85f174, a48a9a48 |
| fk gh core: one cached reader, rate ledger, every repository you can push to | 1165 | 8ae58591, b9f763c7 |
| fk gh runs / branches / --since 48h/7d: queue wait per system, main red to green, branches left over | 1167 | 3030fefb, a5b6378b |
| fk gh rerun / update / close: proof-only actions, once per head, logged | 1168 | 5cb609e9 |
| fk gh merge: rules line, router hint for hand-made GitHub reads, CI board main runs through the core, a red rollup past 100 checks is never GREEN, throttling audit (docs/GITHUB-HARNESS.md 8) | 1169 | c3adde98 |
| Main runs never cancel each other (own concurrency group per main/tag/schedule run) | 1175 | a38c67ca |
| sync --apply takes the newest commit whose required checks are green, however deep | 1176 | bf3a1b60 |
| zero send to a busy session queues the note, never forks a second worker | 1177 | ec3c4cc7 |
| Actions cache under 10 GB: pip cache keyed on the dependencies, only main saves; fk gh cache (size per key family, logged prune of what no workflow makes); cache line in fk gh | 1178 | ffa2ec4f |
| Hook timing test measures best of 3 | 1195 | 8a39c611 |
| 1183 inbox decisions test width pin | - | 650e042f |
| 1140 thermal budget (defer new jobs while hot) | - | 511f09db |
| fk gh cache line shows the busiest repositories, not the first three by name | 1187 | 1ac58c8b |
| GITHUB-HARNESS part 2 status: shard budget kept 16+16 with numbers, cache before/after | 1186 | 10a77ddd |
| Hook timing test measures best of 3 runs: runner noise no longer reds PRs | 1184 | 9407c3e5 |
| fk what/fk man reachability test builds the index once (was 2+ min, crashed its CI worker) | 1188 | cf6f9403 |
| 1153 long-horizon timer audit | - | 5b64e46f |
| 1135 status and find menu (findings 1-26) | - | 22bbf79a |
| 1154 domain harness for every card + wifi-radios | - | 3f3f65d3 |
| 1194 card domain() cached per process | - | 90df89f2 |
| peers send reaches checked-in sessions by bare id, claude:ID or local_ID through the zero send path; honest miss message with a fallback | 1195 | 8a39c611 |
| main red fix: dispatch watchdog no longer kills a later test's git (exit 15), cookbook test stops writing into the repo, triage names the right cause | 1197 | ed8c2661 |
| Main red: a leftover dispatch watchdog in one test killed the next tests git (exit 15); cookbook test stops writing into the checkout; triage stops naming passed tests as the cause | 1197 | ed8c2661 |
| Test leak guard: every test fails if it leaves a thread, child process, env var, cwd or signal handler behind; triage family "leftover from another test"; METHODS entry | 1199 | 6fdabfad |
| fk undo group 8: sync --apply, installed and network-connect journaled with real inverses | 1201 | 0886b455, c9c658c8 |
| fk undo group 9: agents/sessions/tasks marked cannot-be-undone with reasons; strikes unpark and antigravity-harness revive as real inverses | 1203 | 76617a32, d7c7141b |
| main green again after the leak guard: 29 leaking tests fixed at the source (env, threads, timers, child processes), triage names a leak before registry drift, a change to tests/conftest.py or the leak guard runs the whole suite in its PR; the leak guard rationale waits in docs/rationale-pending until it has a card | 1206 | aea2b0bb |
| GitHub "require branches up to date" off in every repo by standing owner decision; gh-doctor applies it without an inbox item; templates default off | 1212 | a93ab319 |
| GitHub profile on install/upgrade: full audit of every GitHub setting (YAML with long-horizon verdicts, `fk github audit`), a new user's first install shows ONE plain choice screen, the saved choice is applied to every repo; unattended with no choice files one inbox item | 1216, 1218, 453 | 917a6ba7, b99df8e4 |
| Main red after the leak guard: tests restore env, threads and children; triage names a leak first; conftest/leakguard changes run the whole suite in the PR | 1206 | aea2b0bb |
| fk undo groups 12-13 (anchor, marks record, assignment sources, citations, rule files) journaled | 1207, 1209 | 367ff730, 694138f4 |
| fk undo groups 10, 11, 14 (goal inverse, inbox add, keep-both, blast-radius, Office scrub, skill lists, locale repair) | 1204, 1205, 1211 | 20f040a8, c8da7bc3 |
| Heavy jobs switch Gorilla TPFanControl to Compile mode and back; governor lowers the cap before it pauses (pause only at 90 C or a fan fault); a pause never fails a timed step | 1220 | 8cf33496 |
| fk undo complete: groups 15-18 + second pass (tidy, hog relaunch, costguard, night-pack disarm, videokit, gorilla-audit journaled); baseline empty, CI ratchet complete | 1213, 1217 | 18b90381, 676d4f66 |
| Archive gates honor fk override archive-gate; sitrep after compaction counts; archiver own checked sitrep counts; router knows newer verbs | 1219 | f1ba2e91 |
| GitHub speed profile on install/upgrade + full settings audit | 1218 | 917a6ba7 |
| Every archive refusal ends with the fk override archive-gate line | 1221 | 53509d61 |
| Installed Fieldkit copy follows main by itself after green merges (hooks were a day stale) | 1222 | 5026bc40 |
| Rental inventory skill rename + purpose + profile close | 1208 | 0f3fe315 |
| One home per project (cookbook entry names its tools; no tool in two homes) | 1223 | 629095f2 |
| Red-main fix job and stall alarm can start at all | 1246 | 3ae04aaf |
| Pull request checks use at most 8 shards per system | 1247 | dbae6390 |
| A free job slot is filled with master plan rows; a refused row waits a day, never dropped | 1249 | e25c72ce |
| The GitHub speed profile never requires checks that pull requests do not report | 1255 | d31ac674 |
| Main green again: rationale and undo marks for exam cards | 1245 | e459ce84, f7b9b169 |
| A finished headless job is never marked "died" (exit 0 + done line) | 1254 | 857eeee8, 9b189ebe |
| Workers never reach the owner: question tools route to Zero | 1240 | 3bafb580, f74a02e8 |
| F1 audit leaves out backups, vaults, third-party; F5 each project's harness runs; F6 tool overlaps | 1236, 1239, 1238 | 5b508dab, 76d93fe8 |


#### Changes merged 13 to 19 December 2026 (551 pull requests)

| Pull request | Merged | Title |
|---|---|---|
| 1202 | 2026-12-13 | find menu: no dead ends; a build recipe is read as plain steps; walk test over the whole menu |
| 1228 | 2026-12-13 | emerge: tests: ci stages trust the commit's GitHub CI instead of repeating the suite locally (W3) |
| 1231 | 2026-12-13 | fix/w3 ci stall not slow |
| 1241 | 2026-12-13 | feat/g9 19 estate lessons |
| 1242 | 2026-12-13 | feat/g9 21 brain xml |
| 1243 | 2026-12-13 | Heat budget: temperature alone decides; a refused start is saved and started by the keeper, never dropped (I-94) |
| 1244 | 2026-12-13 | fix/limits drop work |
| 1250 | 2026-12-13 | P59: one GitHub runner-limit source, fk gh limits, saturation probe |
| 1251 | 2026-12-13 | main green: rationale and undo marks for the docs and exam cards, a queue card (e2e, skill) for the slot-fill rationale, card debt list mended |
| 1256 | 2026-12-13 | feat/g12 10 findings loop |
| 1257 | 2026-12-13 | G11.12: macOS end-to-end run for the LM Studio preset tuner |
| 1258 | 2026-12-13 | Give every subcommand one help line and refuse one without it (G8.8d) |
| 1259 | 2026-12-13 | G11.6/7/16/18: late reports and unnamed jobs are findings, fan-out refusal names the target station, interruption cause logged |
| 1260 | 2026-12-13 | Pick the program suffix on Windows by itself (plan row F5) |
| 1261 | 2026-12-13 | G11.2: a watchdog page is filed in the owner inbox once per lapsed lease |
| 1262 | 2026-12-13 | fk gh findings: hidden roadblocks found (cost per day, fix) and a workflow scan that catches them again (P59) |
| 1263 | 2026-12-13 | Draft the v0.10.31 release notes and the list of what still blocks the tag (G7.6) |
| 1264 | 2026-12-13 | ci: main pushes of the full suite share one queue, so merges are tested in batches; mainred names the range |
| 1265 | 2026-12-13 | feat/g12 2 kpi |
| 1266 | 2026-12-13 | P59 GitHub repairs under the signed approval |
| 1267 | 2026-12-13 | fk gh: one account total, a peak from job times, FULL and STALL verdicts |
| 1268 | 2026-12-13 | feat/g11 20 chain |
| 1269 | 2026-12-13 | feat/g12 3 utilisation |
| 1270 | 2026-12-13 | ci: shards balance on the records that exist (median for new files), merged from every run; plan shows spread (P59) |
| 1271 | 2026-12-13 | ci: PR shards fail fast; main, tags and the gate run every shard (inbox 465) |
| 1272 | 2026-12-13 | costguard: a warm session may be woken up to 400k tokens; cold stays at 100k (owner yes, inbox 470) |
| 1273 | 2026-12-13 | ci rationale: how_it_works back to 3 sentences (main red since 2af86b11) |
| 1274 | 2026-12-13 | brain rationale: how_it_works back to 3 sentences (main red) |
| 1275 | 2026-12-13 | testcost: a changed explanation card always runs the card rules (also: rows add tests, never replace) |
| 1276 | 2026-12-13 | G11.2: a seat change pushed over the cable is acked by the listener; past the deadline it is pushed again and reported |
| 1277 | 2026-12-13 | G11.2: a rotated pairing key keeps the old one for verifying lines signed before |
| 1278 | 2026-12-13 | main green: ci_now e2e expects the FULL verdict of the account total |
| 1279 | 2026-12-13 | e2e: queue.py shadowed the stdlib queue module (main red on macOS); renamed fk_queue.py + a guard |
| 1280 | 2026-12-13 | G11.2: the PACE comms ladder (cable, SSH, the signed log, the owner inbox) |
| 1281 | 2026-12-13 | G11.2: health names heat, a lost model login and a usage limit |
| 1282 | 2026-12-13 | Single-tool repositories live in Documents/Gorilla.Toolbox: ${TOOLBOX} variable |
| 1283 | 2026-12-13 | G11.2: Zero ledger and open jobs replicate to the other computer and are merged on takeover |
| 1284 | 2026-12-13 | G11.2: the witness file on the SSH-only device gives the third vote of the failover quorum |
| 1285 | 2026-12-13 | testmap: any code change runs the repository-wide lints (counsel, next lines, one start) |
| 1286 | 2026-12-13 | models bench e2e: the macOS runner may lack the RAM for a small model; assert that measured reason |
| 1287 | 2026-12-13 | PACE: name the ladder function ladder(), not rungs(), so the counsel lint passes on main |
| 1288 | 2026-12-13 | feat/w3 inbox explain |
| 1289 | 2026-12-13 | ship release: read the version of Rust and Node projects too (Cargo.toml, package.json), not only Python |
| 1290 | 2026-12-13 | release verify: read a bare SHA256SUMS too (Rust tool releases), not only SHA256SUMS-<tag>.txt |
| 1291 | 2026-12-13 | test: dual_track release render survives a cp1252 pipe (fix in dual-track-doc-generator PR 4) |
| 1292 | 2026-12-13 | brain tools: give every subcommand a help line (main was red) |
| 1293 | 2026-12-13 | P23: every red-main cause is a library entry and a gate; a main-red fix without a signature is refused; the review names the top three causes |
| 1294 | 2026-12-13 | Plan rows P102-P121: the 20 ideas the owner accepted at the 2026-12-13 review |
| 1295 | 2026-12-13 | P59: tool cost class (quick/slow/heavy) in card data; gorilla-audit prints walk progress |
| 1296 | 2026-12-13 | gh speed: the Free and Pro runner limits come from limits.yaml |
| 1297 | 2026-12-13 | Brief lint: a row file in docs/plan/rows is a plan row (G4) |
| 1298 | 2026-12-13 | timers: add the CI stall watcher to the inventory (main was red) |
| 1299 | 2026-12-13 | hook: psutil, urllib and sqlite3 load lazily, the PreToolUse room step sheds ~40 ms (R7) |
| 1300 | 2026-12-13 | P102: done, the fix is on main (b2f0b841: peak from job times, FULL and STALL verdicts) |
| 1301 | 2026-12-13 | mandate: both owner-wide drafts keep Gorilla.Web, which the signed copy covers, so a renew from a draft drops no repo |
| 1302 | 2026-12-13 | unread ledger: retire open notes whose owner station is proven gone (P104) |
| 1303 | 2026-12-13 | gh supersede: cancel a queued main run a newer main run contains, on proof, logged (P105, I-100) |
| 1304 | 2026-12-13 | ship doctor: a required check name nothing reports is said (exit 3), never added, its removal offered to the owner |
| 1305 | 2026-12-13 | P108: session-choice gate splits commands outside quotes, so --again WHY with ; && / keeps later flags |
| 1306 | 2026-12-13 | routing: multi mode runs 6 jobs at once (owner 2026-12-13, was 3) |
| 1307 | 2026-12-13 | P108: row done (PR 1305) |
| 1308 | 2026-12-13 | P105: done, the fix is on main (PR 1303) |
| 1309 | 2026-12-13 | P103: the two hook layers of one message share its override pass |
| 1310 | 2026-12-13 | fix/main e7be2863 |
| 1311 | 2026-12-13 | P107: seat title guard tells Zero to restore a lost title each turn |
| 1312 | 2026-12-13 | P103: row done, the fix is on main (PR 1309) |
| 1313 | 2026-12-13 | archive gate: the owner's archive order typed in this turn passes, logged (owner 2026-12-13) |
| 1314 | 2026-12-13 | P109: sitrep state write passes its own check |
| 1315 | 2026-12-13 | P110 done: refused starts are saved and started by the keeper (8e0d5867, bdc7e9d3) |
| 1316 | 2026-12-13 | fk progress counts row files and the master plan (P59) |
| 1317 | 2026-12-13 | P111: test that one fanout pass opens both hook layers (fix was P103); row done |
| 1318 | 2026-12-13 | P112: keeper wakes Zero again every hour while slots sit empty with open rows; failed note retried |
| 1319 | 2026-12-13 | fix/main c1ecb67d |
| 1320 | 2026-12-13 | P113: test that the archive-gate group pass lifts the real sitrep refusal; mutation; row |
| 1321 | 2026-12-13 | fix/p114 stale tree verb |
| 1322 | 2026-12-13 | P115: test the sitrep gate reads a report shown after a compaction (fix 21efc497 already on main) |
| 1323 | 2026-12-13 | P116: peers unread lists each note once; Zero role backlog never blocks an archive (I-88) |
| 1324 | 2026-12-13 | P117: job windows are hidden by default (FIELDKIT_JOB_WINDOWS=visible to watch) |
| 1325 | 2026-12-13 | P119: row done, fix already on main (253c5872) |
| 1326 | 2026-12-14 | harvest: event schema, one YAML file per agent, and discovery of every store |
| 1327 | 2026-12-13 | fix main-c850bf00: two timing flakes (capture hook budget in test, zero hook wall bar 250 ms) |
| 1328 | 2026-12-13 | fix/p120 merged pr report |
| 1329 | 2026-12-13 | P121: row done (Gorilla.Opencode PR 277) |
| 1330 | 2026-12-13 | P118: row done (fix 667c2cbe); mutation proves the standing decision is not an inbox hardline |
| 1331 | 2026-12-13 | G13.13: duplicate plan row ids fail a check (planrows.check_plans, plan rows --dups); renumber G11.39 clash to G11.46 |
| 1332 | 2026-12-13 | G13.12: keeper rule stale_checkout: fast-forward a stale checkout to green main, tell Zero once if it stays stale (test + mutation plan) |
| 1333 | 2026-12-13 | fix main red 990bc886: ci-capture-hook-budget-flake gate names a real test file |
| 1334 | 2026-12-13 | Job windows start hidden and never take the foreground (owner 2026-12-13: windows flooded the desktop) |
| 1335 | 2026-12-13 | P106: screen guard refuses computer-use unless the owner-away flag is set; room logs it |
| 1336 | 2026-12-13 | feat/p59 fk update |
| 1337 | 2026-12-13 | P115, P117: row states name their merged fixes |
| 1338 | 2026-12-13 | feat/g12 9 runner threat model |
| 1339 | 2026-12-13 | G13.9: head chains keep the guard, size find --depth, a STOP writes the goal report |
| 1340 | 2026-12-13 | G13.6: ship jobs log every stage change; fk gh findings --ship-jobs shows merged, median time, stuck (F22) |
| 1341 | 2026-12-13 | feat/g13 10 when why elapsed second opinion |
| 1342 | 2026-12-13 | G12.1: triage no longer names a test failure a refused ship for printing the approval variable |
| 1343 | 2026-12-13 | G12.1: pre-commit checks the rationale rules, so a 4-sentence card is not found red in CI |
| 1344 | 2026-12-13 | G12.1: durations job skips (warning) instead of going red when the API budget is used up |
| 1345 | 2026-12-13 | G9.18: document the uk-data decision (licence, data stays local); G9.19-G9.21 already on main |
| 1346 | 2026-12-13 | P59: test PARKED/NOTED/OWNER rows skipped, one start per tick (slot_fill already on main: c3ee2f47, ad9cd82d, 9f93b365) |
| 1347 | 2026-12-13 | Close stale rows P32, P33, P36 with their merged commits; test for P36 merge-of-main judging (P32, P33, P36) |
| 1348 | 2026-12-13 | P59: stage G rows G1.2b, G1.6, G1.7 are DONE in Gorilla.Opencode main (PR 232, 234, 235) |
| 1350 | 2026-12-13 | P59: start admit and ledger write under one lock (job cap never passed), audit prints a ceiling not an answer, five findings closed with their commits |
| 1351 | 2026-12-13 | P59: one blank template writes every file a new command needs (fk integrate new; 2-rationale and 3-undo surfaces) |
| 1352 | 2026-12-13 | P59: goal._rj retries a transient Windows read error (heartbeat test read None); triage signature |
| 1353 | 2026-12-13 | F4: keeper rule combo_guard updates a green PR whose files main changed since its CI, so CI tests the combination before the merge |
| 1355 | 2026-12-14 | G7.5: findings from the two screenshots found, three not found |
| 1356 | 2026-12-13 | P59: anchor.Lock retries PermissionError (Windows delete pending) so parallel starts record their refusals; triage signature |
| 1357 | 2026-12-13 | P59: keeper fills every free slot in one pass (slot_fill and waiting_start loop under admit, a few seconds apart); tests |
| 1358 | 2026-12-13 | P57 P58: close F4, F6, F7 with evidence; drop a stray conflict marker (P59) |
| 1359 | 2026-12-13 | P59: stage G rows G0.3, G0.4, G2.1 are DONE on main (commits quoted in the row files) |
| 1360 | 2026-12-13 | Close P31 with its merged commit (P31) |
| 1361 | 2026-12-13 | Close P34 with its merged commit (P34) |
| 1362 | 2026-12-13 | Close P35 with its merged commit (P35) |
| 1363 | 2026-12-14 | G8.1: the 22 public tools with unknown safety get a class (irreversible when they change things), and a test keeps it so |
| 1364 | 2026-12-13 | fix/main fcd4c3cc |
| 1365 | 2026-12-13 | G8.6: owner-only refusals of review and inbox break between words in a person's window. Sweep of find, fk, review, inbox, sitrep at 80 and 200 columns found the review refusal as one 189-column line. Open: Romanian results mix English titles; cum se foloseste finds who memory (G3.3). |
| 1366 | 2026-12-13 | P59: slot filler reads open rows from the one master plan and docs/plan/rows; a moved plan wakes Zero once; tests + mutations |
| 1367 | 2026-12-13 | P59: stage G rows G2.2, G2.3, G2.4 are DONE on Gorilla.Opencode main (commits quoted in the row files) |
| 1368 | 2026-12-13 | fix/p59 1349 |
| 1369 | 2026-12-13 | fix/main 19cc7333 |
| 1370 | 2026-12-13 | G8.5: screen sweep of Gorilla OpenCode at 80x24, 120x40, 200x50: 10 findings with pictures |
| 1371 | 2026-12-13 | Slot filler: a row file with no text keeps the master plan text, titles are never the bare id; queued briefs may name their plan |
| 1372 | 2026-12-13 | G9.8: fk windows lists the one windows harness; test pins its parts |
| 1373 | 2026-12-13 | Keeper lock is cleared on proof its owner is gone, never on age (P59) |
| 1374 | 2026-12-13 | G9.2 row DONE, G9.7 row: only the first published pack left |
| 1375 | 2026-12-13 | G10.4 d: keep the shard log as an artifact when a job is cancelled; G11.46 closed (f196f1f3) |
| 1376 | 2026-12-13 | G12.7: local GitHub corpus (fk gh docs) and cause-effect rules the audit applies to settings together |
| 1377 | 2026-12-13 | main red 000e4762: test_who waits for the agent's connection instead of racing it |
| 1378 | 2026-12-13 | Slot filler: an undotted master plan row (F5) is a plan id, so its start is not refused |
| 1379 | 2026-12-13 | Slot filler: one job takes up to 3 rows of one repo, one PR per row (keeper.yaml rows_per_job: 3x the PRs, same six sessions) |
| 1380 | 2026-12-13 | Fix main red: sampler test stubs the all-sockets reader; signature for the leak |
| 1381 | 2026-12-13 | F5: agy-tools re-run green with the recipe picking the suffix itself |
| 1382 | 2026-12-13 | G10.4 d: a test that the shard log is uploaded with if: always() |
| 1383 | 2026-12-13 | fix/g12 6 watchdog margin |
| 1384 | 2026-12-13 | G12.5: split a failed merge batch to one culprit merge (mainred bisect); only that one goes back |
| 1385 | 2026-12-13 | G12.10: a finding open over 24 h is the findings KPI alarm to Zero (never forgotten), method 83 |
| 1386 | 2026-12-13 | P53 plan: 66 rows set DONE from the master plan, so progress counts the real 27 open rows (one unified plan) |
| 1387 | 2026-12-13 | G13.3 F3.4: hookd stats count calls over 100 ms and the slowest, shown in the CPU line |
| 1388 | 2026-12-13 | Plan flip: a batch job's PR sets DONE only the rows its note says are done (ROWS: line); the others stay open |
| 1389 | 2026-12-13 | Slot filler: a retry brief carries a Try N section, so it is never refused as the same brief already done |
| 1390 | 2026-12-13 | Slot filler: a retry passes again=WHY, so the finished first job of the row does not refuse it as AlreadyDone |
| 1391 | 2026-12-13 | G13.7 P3: e2e fixtures for a shallow clone and a SHA-256 repository |
| 1392 | 2026-12-13 | G10.4 d: Windows shards trace handles and desktop objects per test into a log uploaded with always() |
| 1393 | 2026-12-13 | G11.32a, G11.32b: room doctor --apply also wires the ownercmd Stop hook and the tokens.trim PostToolUse hook |
| 1394 | 2026-12-13 | G11.32c: decided the hook switch and capture hooks stay opt-in; rows G11.32a-c set DONE |
| 1395 | 2026-12-14 | G13.7 P3: e2e fixture for a partial clone (blob:none) |
| 1396 | 2026-12-13 | G11.38: row stays OPEN with the reason |
| 1397 | 2026-12-13 | main red 87f0819f: the Stop hook names a swallowed error on stderr; signature for the failure |
| 1398 | 2026-12-14 | Spend guard: Gemini 4 Hydrogen and Neon are cheap, Carbon and Argon premium (real prices, owner 2026-12-14) |
| 1399 | 2026-12-14 | Keeper: one job takes up to 20 plan rows (owner 2026-12-14, was 3) |
| 1400 | 2026-12-14 | GitHub runner limit: owner decision, live peak 40 is the measurement, working limit 34 (no probe) |
| 1401 | 2026-12-14 | Model policy: Gemini 4 tiers follow real prices (Hydrogen/Neon worker, Carbon/Argon mid); test follows |
| 1402 | 2026-12-14 | Slot fill: few open rows are split over every free slot (up to 20 per job), never one job holding all (owner 2026-12-14) |
| 1403 | 2026-12-14 | Vision guard: fieldkit ideas vision-check (fk vision) warns when an idea works against the project goal (G12.6) |
| 1404 | 2026-12-14 | Real data audit: price table gets Fable/Mythos 5.2, Gemini 4 Carbon/Neon/Hydrogen, GPT-6.x; gpt-5.5 and gpt-5.6-sol prices fixed; gpt-5.5 is premium; worker guard allows Hydrogen/Neon, not Carbon/Argon (G10.5) |
| 1405 | 2026-12-14 | feat/project starter kit |
| 1406 | 2026-12-14 | Slot fill: a row of another repository starts its job in that checkout (projects/*/project.yaml), not in Fieldkit |
| 1407 | 2026-12-14 | Doors: remote agent doors (Marionette 2828, remote debugging 9222/9223, prefs, env) proven refused on the installed build (G14.3) |
| 1408 | 2026-12-14 | metrics: read the net log once per report (was read twice, ~17 s each) (G14.1) |
| 1409 | 2026-12-14 | fix/g14 4 avifenc pin |
| 1410 | 2026-12-14 | Archive guard on every agent: Antigravity archive refuses the Zero seat and a running conversation (G14.10) |
| 1411 | 2026-12-14 | feat/g11 32 portable fieldkit |
| 1412 | 2026-12-14 | G14.12 CRLF check as a preflight stage, release tag cloned by default; G14.9 similar-rule lint |
| 1413 | 2026-12-14 | ci_os_jobs: gorilla-firefox OS check names are checks (ubuntu-latest) and checks (windows-latest) |
| 1414 | 2026-12-14 | Rules DONE: any mistake found is fixed unasked in the source, with its hook, loop, skill or setting in the install, so first installs and updates get it (owner 2026-12-14) |
| 1415 | 2026-12-14 | Inbox: refuse one-system commands, record system, skip items made for another system, show plain sentence first (G11.45) |
| 1416 | 2026-12-14 | G14.29: fieldkit antigravity export with no ID saves the newest session to the Desktop; fk ag-export |
| 1417 | 2026-12-14 | fix/g14 18 guard commit deadlock |
| 1418 | 2026-12-14 | sitrep check: no plan codes or bare PR numbers shown to the owner (G11.45 memory slice) |
| 1419 | 2026-12-14 | keeper: a blocked job ending with a ROWS line is finished, not restarted (G11.45) |
| 1420 | 2026-12-14 | ship: required check names of an unlisted repository are read from its base and workflows (G11.45) |
| 1421 | 2026-12-14 | jobcard: row names also come from master plan 1 and docs/plan/rows (G11.45) |
| 1422 | 2026-12-14 | triage: agent-shell signatures for the 8 recurring tool errors found in six months of transcripts (G11.45) |
| 1423 | 2026-12-14 | merge-driver: sweep stale .merge_file_* copies, ignore them, report them (G11.45) |
| 1424 | 2026-12-14 | ship commit: own unique message file, shared scratch name flagged (G11.45) |
| 1425 | 2026-12-14 | G11.45: mutate recovers a file a killed run left mutated; signature fixes must name real commands |
| 1426 | 2026-12-14 | feat/g11 45 parity install |
| 1427 | 2026-12-14 | fieldkit rules sync --repos: shared files for every Gorilla repo (G11.45) |
| 1428 | 2026-12-14 | G11.45: recycle keeps job reports, roll call drops gone stations, findings exit 3 |
| 1429 | 2026-12-14 | G11.45: memory gaps 1-10 (reply language, US spelling, LEFT check, subscription billing, scale curve, eol and keyboard hints, Codex memories) |
| 1430 | 2026-12-14 | fix/main 93f7743c rate |
| 1431 | 2026-12-14 | HARNESS-PLAN P76: six months of fixes reach every install (owner 2026-12-14) |
| 1432 | 2026-12-14 | fix/g14 28 link sync repo |
| 1433 | 2026-12-14 | G15.3: memory gaps (reply language, US spelling, LEFT check, subscription billing, scale curve, eol and keyboard hints, Codex memories); the guard-file slice is parked |
| 1434 | 2026-12-14 | power: sleep, hibernate, hybrid-sleep, off and Wake-on-LAN wake (G14.36) |
| 1435 | 2026-12-14 | fix/g15 7 mutate recover live |
| 1436 | 2026-12-14 | feat/g11 45 ci bootstrap |
| 1437 | 2026-12-14 | inbox add refuses a read-only status command as the approved action (G11.45 fault 2, W8) |
| 1438 | 2026-12-14 | G14.47: the keeper asks git about a stopped job's worktree once, not at every tick |
| 1439 | 2026-12-14 | fix/g14 35 link power |
| 1440 | 2026-12-14 | G11.45: the required-checks bootstrap runs its doctor step with ship's own gh login |
| 1441 | 2026-12-14 | G14.64: a brief limited to its own faults is never leased a plan row |
| 1442 | 2026-12-14 | Hard line 3 reads plan row files: a new item kept as a row file opens it, a DONE row file closes it (owner approved, inbox) |
| 1443 | 2026-12-14 | fix/g14 63 report open |
| 1444 | 2026-12-14 | Rental inventory photos test: point at kits/rental_inventory_photos so it stops being skipped (G14.81) |
| 1445 | 2026-12-14 | G15.6: config stage builds host tools with the prefix map |
| 1446 | 2026-12-14 | fix/g14 65 powertoys |
| 1447 | 2026-12-14 | Rental inventory photos README: new name, who it is for, right test path (G14.80, G14.81) |
| 1448 | 2026-12-14 | fk gh log reads every page of a run's jobs so a big matrix run's failed jobs are found (G14.106) |
| 1449 | 2026-12-14 | One source of truth: one master plan per project (plan row P77, owner 2026-12-14) |
| 1450 | 2026-12-14 | fix/g14 104 status waiting |
| 1451 | 2026-12-14 | Plan row P78: model selection for jobs harness (owner 2026-12-14) |
| 1452 | 2026-12-14 | Mutate recover skips notes of a run still alive (owner approved, inbox) |
| 1453 | 2026-12-14 | Fix main red 38d5cc88: powertoys card harness is windows; add lesson |
| 1454 | 2026-12-14 | feat/p77 one master plan |
| 1455 | 2026-12-14 | feat/p78 model profiles |
| 1457 | 2026-12-14 | P77: new-project roadmap template carries the master-plan marker so its own gate is green |
| 1458 | 2026-12-14 | P77 done: the rows the Desktop copy gained since the import, row P77 closed |
| 1459 | 2026-12-14 | Inbox one-system check ignores words inside quoted arguments (G15.7) |
| 1460 | 2026-12-14 | Plan row P79: Fieldkit as one base system (owner 2026-12-14) |
| 1461 | 2026-12-14 | Master plan rows G15.8 (done) and G15.11 (base system, P79) adopted from the owner copy |
| 1462 | 2026-12-14 | P79 phase 1: base-system audit done, wave rows P79.1-P79.9 in the master plan |
| 1463 | 2026-12-14 | P51: fk audit loss runs the patch loss audit (every audit is a fk audit subcommand) |
| 1464 | 2026-12-14 | fk master adopt: an id clash never overwrites a row (P77) |
| 1465 | 2026-12-14 | P49 G2: a headless worker starts at low effort, never the CLI default |
| 1466 | 2026-12-14 | Dependency: tiktoken, so prompt-tokens and audits count tokens exactly instead of guessing chars/4 |
| 1467 | 2026-12-14 | feat/p79 wave2 check fold |
| 1468 | 2026-12-14 | feat/p79 software wave1 |
| 1469 | 2026-12-14 | fix/r9 callers timeout |
| 1470 | 2026-12-14 | P49 G3: a start_session coder needs effort low or medium |
| 1471 | 2026-12-14 | P52: test that every tool-router refusal keeps the one-line shape |
| 1472 | 2026-12-14 | P49 G1: Zero check-in warns when an Opus session runs above medium effort |
| 1473 | 2026-12-14 | Master plan: progress 2026-12-14 noon (P79 audit done, waves started, G15 slices, G14.3 done) |
| 1474 | 2026-12-14 | fix/main 88856d7e |
| 1475 | 2026-12-14 | plan/progress 2026 12 14 pm |
| 1477 | 2026-12-14 | models report --roles: share of allowed starts by role and model (P49) |
| 1478 | 2026-12-14 | P39: tests: the choice menu is measured on the other computer in both directions, never a local guess |
| 1479 | 2026-12-14 | P51: one man page for fk audit lists every audit subcommand |
| 1480 | 2026-12-14 | models report --roles: count Opus starts above medium effort (P49 target 0) |
| 1481 | 2026-12-14 | Keeper never starts a row twice: no 5-minute stop of a pass (Windows PT0S, systemd infinity) and an update rewrites an older timer; the try is saved before the start; the ledger remembers starts; atomic state file; a job scored for Fable degrades to Sonnet instead of parking 20 rows for a day |
| 1482 | 2026-12-14 | feat/g15 10 software actions |
| 1483 | 2026-12-14 | X9 (d): CI shard heartbeat names the last test line, so a frozen Windows runner still shows where it stopped |
| 1484 | 2026-12-14 | Keeper triage: each row gets its model and effort at the start (sonnet medium; opus medium when its own text is risky); a failed try climbs at once (sonnet high, then opus high), never a day per rung; no row is parked or dropped (4 tries, then once a day); up to 50 rows per job; a refused row waits an hour; a fable-scored job runs on opus under the owner's allow, else sonnet |
| 1485 | 2026-12-14 | Lessons from main red a7726766: a card input named on/off/yes/no reads as a YAML boolean (quote it); a mended card left in card_debt.yaml (run card_debt --write) |
| 1486 | 2026-12-14 | A command is read-only only when every statement reads and nothing writes a file: hard-line refusals of 'git log; ship push' or 'echo >> F' no longer open read-only defects that block a brief forever (DefectOpen held plan rows); old such defects stop blocking |
| 1487 | 2026-12-14 | g/optimistic maxwell a83f6d |
| 1488 | 2026-12-14 | Keeper: a plan row with no definition is never started (Zero is told which); a row brief says a big row gets its first stage in one PR, never skipped as too big |
| 1489 | 2026-12-14 | task status --json lists saved waiting jobs (G14.104) |
| 1490 | 2026-12-14 | fk gh log RUN: read every attempt, then cancelled jobs, when the latest attempt shows none failed (G14.106) |
| 1491 | 2026-12-14 | task status shows 'ran N of M min' for running jobs (G14.103) |
| 1492 | 2026-12-14 | fieldkit ship gaps (fk unreleased): every owned repo's latest release and the commits since, read only from the cached GitHub reader; replaces Zero's hand-read release-gaps table (G15.6) |
| 1493 | 2026-12-14 | G14.72: owner-command check accepts bare fieldkit/fk from any folder |
| 1494 | 2026-12-14 | fk sessions procs: every AI process on this machine by provider, headless/background/visible, who started it, spend (G14.109) |
| 1495 | 2026-12-14 | Antigravity side session uses the owner's chosen model before the parent's (G14.46) |
| 1496 | 2026-12-14 | Keeper triage by kind of task, from the scorecard: PR/GitHub and Python repair rows start on opus medium (81%/71% first try vs sonnet medium 58%/49%), read-and-report on sonnet low (89%); tests and docs stay sonnet medium |
| 1497 | 2026-12-14 | Scale-curve self-test: best of 3 on larger sizes, plus signature for the red log line (main red 14b21326) |
| 1498 | 2026-12-14 | G14.51: rustproof --bench times the Python hook, the Python thin client and the Rust client on the same calls (median, p95, max) |
| 1499 | 2026-12-14 | I-44 step 0: pycache audit --out keeps hook startup ms as JSON; CI uploads it per OS as the baseline (G14.44) |
| 1500 | 2026-12-14 | feat/capture scripts g14 108 |
| 1501 | 2026-12-14 | G14.42: frog-proof check: every fk plain line and top-level help is one short line (I-42; completion and guard lines already on main) |
| 1502 | 2026-12-14 | G14.14: fieldkit update names the per-user Gorilla OpenCode updater (no sudo, no gh) |
| 1503 | 2026-12-14 | zero checkin starts the background Fieldkit update for every agent (G14.45) |
| 1504 | 2026-12-14 | audit: every old audit card names its fk audit subcommand, with a test (G14.43 stage 1) |
| 1505 | 2026-12-14 | I-44 step 1 in CI: e2e-hookd builds the Rust hook client, proves its verdicts and keeps its ms per call as the baseline; rustproof --bench --out/--budget-ms (G14.44) |
| 1506 | 2026-12-14 | G14.54 (I-56 point 6): the mandate expiry warning comes 7 days ahead; a renewal defaults to 30 days |
| 1507 | 2026-12-14 | G14.102: DONE protocol steps 1-3 only when code changed; fk sessions protocol --no-code prints only clean-up and exit; when-and-why lines already in rules/why.yaml (G13.10) |
| 1508 | 2026-12-14 | G15.11 (P79 wave 3, first slice): parity-helpers and parity-installed fold into parity modes; old names stay aliases |
| 1509 | 2026-12-14 | Plan: 14 rows DONE from merged PRs 1490-1501 (NOT verified until released) |
| 1510 | 2026-12-14 | dispatch lock: more takeover retries on Windows (fixes red main d3bd99eb) |
| 1511 | 2026-12-14 | scorecard --cost: dollars per finished job, Sonnet first or Opus at once |
| 1512 | 2026-12-14 | watchdog test: date the test process early too, so psutil keeps the child (red on PRs 1476, 1479); triage signature |
| 1513 | 2026-12-14 | G14.105 stage 1: fk capture stores, one read-only map of every agent's session stores on this disk (Codex, Antigravity, Claude, Gemini, Kiro, Copilot, Qwen, Bob, OpenCode) from profiles.yaml, stat only; a missing agent is a row |
| 1514 | 2026-12-14 | P18 stage 5: python -m fieldkit X and fieldkit X are one recipe step (replays: test 5->8, release 5->7, sync 4->6, research 3->4) |
| 1515 | 2026-12-14 | Unread hook: read the app's session store once per retire pass (78 s -> seconds; PreToolUse hooks timed out and actions ran unchecked) |
| 1516 | 2026-12-14 | Plan: owner rows G15.12-G15.15 (calm voice every install, slow hook, real-money scorecard, main CI) + 4 rows DONE |
| 1517 | 2026-12-14 | G14.93: sitrep state write imports a README filled from its own template |
| 1519 | 2026-12-14 | P79 wave 7 stage 1: fk build and fk ff front doors for the build family |
| 1520 | 2026-12-14 | fix/g14 94 again flags |
| 1521 | 2026-12-14 | scorecard: real dollars per finished job lead the default run, for any user without the ledger |
| 1522 | 2026-12-14 | fix/g15 15 main ci flake |
| 1523 | 2026-12-14 | fix/p79 5 watchdog fold |
| 1524 | 2026-12-14 | fix/g15 15 main ci triage sync |
| 1526 | 2026-12-14 | g/hungry dubinsky ab3a75 |
| 1527 | 2026-12-14 | G7.5b: emerge re-runs a failed test stage once before the owner's inbox |
| 1529 | 2026-12-14 | fix/card debt after safety classes |
| 1530 | 2026-12-14 | P79.9 stage 1: command lines can declare platforms; bad ones fail, single-system hints are listed |
| 1531 | 2026-12-14 | fix/main 579ffa2e |
| 1532 | 2026-12-14 | P79.3 (wave 3, second slice): mandate-doctor, -renew, -receive and -prereqs fold into mandate modes; old names stay aliases |
| 1533 | 2026-12-14 | G14.97: fk gh counts a job busy only when a runner holds it |
| 1534 | 2026-12-14 | P79.4 (wave 4, first slice): tidy-status/prove/plan/run/verify fold into tidy modes; old names stay aliases (72 -> 67 cards) |
| 1535 | 2026-12-14 | Triage: every kind starts on sonnet medium by real $ per finished job (fk scorecard: $1.87 vs opus $10.45, retries included); rows G15.13/G15.14 done |
| 1536 | 2026-12-14 | P79.1: fk software verify and leftovers; --apply verifies after install/upgrade/uninstall |
| 1537 | 2026-12-14 | main red d1ce8aa8: title keyword lists are sets, not a powershell command line to the Windows-only gate |
| 1538 | 2026-12-14 | Plan: G15.16 release page explains every default in dual track (owner) |
| 1539 | 2026-12-14 | main red d8b4b536: find_plain lines for software verify and leftovers; a package cli.py change also runs test_desk_finder |
| 1540 | 2026-12-14 | fix/main software plain lines |
| 1541 | 2026-12-14 | fix/g15 15 main run wait |
| 1542 | 2026-12-14 | fk review printed nothing in a Windows console: launchers written for pythonw.exe |
| 1543 | 2026-12-14 | Rotation: one share-of-window rule for every agent; Antigravity compacts itself and is never locked for size |
| 1544 | 2026-12-14 | Plan: 4 fresh-install gaps as rows + 5 rows DONE; gaps rows --write puts ~ for the home folder |
| 1545 | 2026-12-14 | fk gaps sees a bare speech hook in every agent; the calm voice hook is shipped, not a gap |
| 1546 | 2026-12-14 | fix/g15 16 release defaults |
| 1547 | 2026-12-14 | fix/fk silent console |
| 1548 | 2026-12-14 | fix/p79 5 zero fold |
| 1549 | 2026-12-14 | fix/p79 6 sitrep state fold |
| 1550 | 2026-12-14 | sync: say why the CI walk stopped when a read fails below the tip |
| 1551 | 2026-12-14 | G14.32: opus starts at low effort; a failed try re-runs at high in a new job session (test_slotfill) |
| 1552 | 2026-12-14 | G14.33 stage 1: fixed read-only fleet probes update-status, git-status, file-read over the signed link (test_link_fleet) |
| 1553 | 2026-12-14 | G14.37: Antigravity rotates at the owner's 150k line into a visible /goal Carbon Medium successor |
| 1554 | 2026-12-14 | ship job: a published stage, proven by a public release that holds the merge commit (G14.39) |
| 1555 | 2026-12-14 | fix/g14 26 sensors windows |
| 1556 | 2026-12-14 | fix/g14 31 terminal font |
| 1557 | 2026-12-14 | fix/g14 36 power card |
| 1558 | 2026-12-14 | G14.27: every check-in (any agent) reports a deaf ear with the exact background relay-listen line; test_ear_at_checkin |
| 1559 | 2026-12-15 | Rules + vision: every tool FOUND, TESTED, the ONLY one (owner 2026-12-14); plan rows G15.17 tool check, G15.18 light hooks |
| 1560 | 2026-12-14 | Merge train: green PRs are tested once and merged together |
| 1561 | 2026-12-14 | g/who busy |
| 1562 | 2026-12-14 | Main red fixes: Rust hook proof replays a missed handshake; ci-wait --main takes a short sha |
| 1563 | 2026-12-14 | fix/g14 33 device keys |
| 1564 | 2026-12-14 | Inbox: say where a command goes - nothing to copy when a runs it, else every click to paste and run it (owner 2026-12-14) |
| 1565 | 2026-12-14 | P79.7 stage 2: pipeline-plan folds into pipeline plan mode; old name stays (test_pipeline_fold) |
| 1566 | 2026-12-14 | Plan: 9 rows DONE by their own merged PRs; G15.19 emergency: plan_flip marked 7 rows DONE by another row's PR (reverted) |
| 1567 | 2026-12-14 | g/youthful carson 509260 |
| 1568 | 2026-12-14 | Plan: G14.37 DONE by PR 1553 |
| 1569 | 2026-12-14 | fk queue: --help, refuse an option as a brief (add -h queued '-h'), --first puts an emergency at the front |
| 1570 | 2026-12-14 | G15.19: plan_flip closes a row only when the merged PR names it as a whole word |
| 1571 | 2026-12-14 | G15.18 follow-up: the upgrade reaches an installed copy that is itself a worktree, and keeps the hooks' chosen copy |
| 1573 | 2026-12-14 | Antigravity archive guard fails closed and reads server facts only |
| 1576 | 2026-12-14 | G15.18 fix: an update never writes a hook that names a missing file or moves one that works, and heals one that does; spool appends locked |
| 1577 | 2026-12-14 | batch batch-20261214-2326: 1 PRs |
| 1578 | 2026-12-15 | G14.30: the ask-first line says to cooperate once the other session confirms (inbox 506 owner-approved, PLAN ITEM P59) |
| 1579 | 2026-12-15 | G15.20: the keeper rechecks rows it closed while the plan says open; SLOTS IDLE counts by reason |
| 1581 | 2026-12-14 | batch run: an --only selection naming no open PR never reads or closes the live batch |
| 1584 | 2026-12-15 | prepare: Linux-only job skipped as not-this-platform; 27 rows died 4x at the start gate |
| 1587 | 2026-12-15 | batch batch-20261215-0006: 2 PRs |
| 1591 | 2026-12-15 | batch batch-20261215-0022: 2 PRs |
| 1592 | 2026-12-15 | fix/g15 21 part pr and queue retry |
| 1593 | 2026-12-15 | batch batch-20261215-0036: 2 PRs |
| 1595 | 2026-12-15 | batch batch-20261215-0052: 1 PRs |
| 1598 | 2026-12-15 | fix/plan verify closed 2 |
| 1599 | 2026-12-15 | batch batch-20261215-0131: 1 PRs |
| 1600 | 2026-12-15 | batch batch-20261215-0141: 1 PRs |
| 1601 | 2026-12-15 | G14.105: fk harvest read, stage B: claude-jsonl and codex-rollout files become events |
| 1603 | 2026-12-15 | batch batch-20261215-0211: 1 PRs |
| 1604 | 2026-12-15 | plan: P79 WAITING on its wave rows (the keeper kept writing a refused brief for the parent) |
| 1605 | 2026-12-15 | G15.22: installed commands read state from the live checkout (FIELDKIT_HOME), not package data |
| 1606 | 2026-12-15 | fix/main 7d59b434 |
| 1608 | 2026-12-15 | G15.23: installed fieldkit finds rules/ via the checkout; keeper runs git in the checkout |
| 1609 | 2026-12-15 | batch batch-20261215-0241: 1 PRs |
| 1611 | 2026-12-15 | fix/g15 24 capture rotate |
| 1612 | 2026-12-15 | batch batch-20261215-0256: 1 PRs |
| 1614 | 2026-12-15 | batch batch-20261215-0346: 1 PRs |
| 1615 | 2026-12-15 | G15.32: the plan-item lock accepts master-plan rows that have a row file (owner yes, inbox 513, 2026-12-15; proof in rules/proofs.yaml) |
| 1621 | 2026-12-15 | G15.35: the voice says Yo Gorilla again and names each session by its sidebar title, never an id |
| 1622 | 2026-12-15 | batch batch-20261215-0425: 2 PRs |
| 1625 | 2026-12-15 | batch batch-20261215-0447: 1 PRs |
| 1627 | 2026-12-15 | rules/g15 37 human and model ready |
| 1628 | 2026-12-15 | batch batch-20261215-0502: 1 PRs |
| 1630 | 2026-12-15 | feat/g15 36b bug report |
| 1631 | 2026-12-15 | G15.38: one source for principles, IMPROVE rule, fk rules show/profile, core files under size limit |
| 1633 | 2026-12-15 | batch batch-20261215-0557: 1 PRs |
| 1634 | 2026-12-15 | G15.35b: voice says the shortest line: half the name, machine only when remote, 60 characters |
| 1638 | 2026-12-19 | fix/g15 26 intent bridge |
| 1639 | 2026-12-15 | G15.34 stage 1: one shared output helper (fieldkit/readable.py); the pager highlights NEXT lines at a terminal, plain with NO_COLOR or a pipe |
| 1641 | 2026-12-15 | G15.25: stage 1, the plan for a tiny local model (stages, limits, privacy rule) |
| 1643 | 2026-12-15 | fix/main red six tests |
| 1644 | 2026-12-15 | G15.30 stage 1: every inbox item is one numbered, coloured message: what to press first, how, who, why, words |
| 1645 | 2026-12-15 | keeper: the brief's short line is cut at a word, never inside a command (row G15.17 refused for '(fieldkit in') |
| 1646 | 2026-12-15 | G15.38 slice 2: merge-the-parts and three more principles; brief lint warns on a new tool without overlaps |
| 1647 | 2026-12-15 | G15.31: inbox add checks the command against the command tree and the plan; the review never runs the review |
| 1648 | 2026-12-15 | fix/planids read origin main |
| 1649 | 2026-12-16 | G15.30 stage 2: every fk review item is the numbered, coloured message (press first, how, what, where, if you do it) |
| 1650 | 2026-12-15 | feat/g15 39 session control |
| 1651 | 2026-12-15 | keeper rule master_copy: the owner's master plan copy is rewritten whenever the rows change (it went 3 h stale) |
| 1652 | 2026-12-15 | G15.32: the plan-item lock accepts master-plan rows that have a row file (owner yes, inbox 513, 2026-12-15; proof in rules/proofs.yaml) |
| 1653 | 2026-12-15 | fk queue retry: the request goes through a file the keeper applies under its lock (a tick's save erased 26 resets) |
| 1654 | 2026-12-15 | G15.33: row DONE, evidence f70a7378 and e32a0661 on main |
| 1655 | 2026-12-15 | rules: add test 6 (dual use) to core rules, VISION wording (G15.37) |
| 1656 | 2026-12-15 | HARD LINE 1: a job report, idea or link note that names a ship command is a note, not a publish (worker reports were refused) |
| 1657 | 2026-12-15 | integration check: surface 6-only fails a tool card sharing another card's entry (ONLY ONE, G15.17); baseline for 3 old pairs |
| 1658 | 2026-12-15 | keeper: a batch holds rows of one repository; a row given its tries back starts with --again (was refused AlreadyDone) |
| 1659 | 2026-12-16 | P29: migrate preflight rev=WORKTREE reads patches applied but not committed (Linux pipeline), runbook section 5 |
| 1660 | 2026-12-15 | P38: the name-rule mutation matched nothing since the batch-name change; point it at the current line |
| 1662 | 2026-12-16 | P37 stage 2: guards that a new job worktree is warmed (prepare first), the warm drops PYTHONDONTWRITEBYTECODE, and the bytecode .pth line stays |
| 1666 | 2026-12-15 | batch batch-20261215-0926: 2 PRs |
| 1669 | 2026-12-15 | fix/main 3d211eae |
| 1670 | 2026-12-15 | batch batch-20261215-0942: 2 PRs |
| 1674 | 2026-12-15 | fix/main red tinymodel doc |
| 1675 | 2026-12-15 | Plan: G14.105, G15.17, G15.31, G15.32, G15.37 DONE by their merged PRs; G15.25/G15.34 stage notes (keeper flips stuck in the local checkout) |
| 1677 | 2026-12-15 | fk wheel: a failed force-reinstall is tried once more and says why; it had left every session without fieldkit |
| 1679 | 2026-12-15 | fix/g15 19 plan flip ship |
| 1681 | 2026-12-15 | goal-cost: warn before /goal (every agent) with measured dollars from one data file; fk goal.cost prices a session by what started each turn |
| 1684 | 2026-12-15 | batch batch-20261215-1151: 5 PRs |
| 1686 | 2026-12-15 | batch batch-20261215-1201: 5 PRs |
| 1693 | 2026-12-15 | batch batch-20261215-1227: 4 PRs |
| 1696 | 2026-12-15 | batch batch-20261215-1245: 4 PRs |
| 1702 | 2026-12-15 | batch batch-20261215-1318: 6 PRs |
| 1706 | 2026-12-15 | batch batch-20261215-1346: 2 PRs |
| 1707 | 2026-12-15 | batch batch-20261215-1401: 2 PRs |
| 1712 | 2026-12-15 | batch batch-20261215-1456: 1 PRs |
| 1722 | 2026-12-15 | batch batch-20261215-1543: 5 PRs |
| 1724 | 2026-12-16 | G15.5: every verb's help text prints without a crash (history audit gap G4) |
| 1726 | 2026-12-15 | batch batch-20261215-1609: 2 PRs |
| 1728 | 2026-12-15 | batch batch-20261215-1633: 2 PRs |
| 1734 | 2026-12-15 | batch batch-20261215-1721: 3 PRs |
| 1736 | 2026-12-15 | batch batch-20261215-1736: 1 PRs |
| 1738 | 2026-12-15 | batch batch-20261215-2223: 1 PRs |
| 1743 | 2026-12-15 | batch batch-20261215-2324: 1 PRs |
| 1744 | 2026-12-16 | batch batch-20261215-2351: 1 PRs |
| 1745 | 2026-12-16 | Anti-sabotage core: manifesto, SABOTAGE rule, weaken gate (G15.41) |
| 1746 | 2026-12-16 | wheel install: a running fk.exe is renamed out of pip's way and always put back if pip wrote none; the failure shows pip's real error |
| 1750 | 2026-12-16 | batch batch-20261216-0017: 2 PRs |
| 1752 | 2026-12-16 | plan row G15.47: pre-filled reports for everyone in 7 languages (owner 2026-12-16) |
| 1754 | 2026-12-16 | main red: every test gets its own ship journal (an unfinished pr-send record leaked between ship tests) |
| 1756 | 2026-12-16 | fix/g14 96 screen guard |
| 1758 | 2026-12-16 | feat/g15 46 roadblock register |
| 1759 | 2026-12-16 | batch batch-20261216-0137: 3 PRs |
| 1761 | 2026-12-16 | feat/g15 47 prefilled reports |
| 1763 | 2026-12-16 | batch batch-20261216-0211: 3 PRs |
| 1765 | 2026-12-16 | Keeper reads the gap rows fk gaps writes, so each new gap becomes a started row (G15.2) |
| 1766 | 2026-12-16 | batch batch-20261216-0235: 1 PRs |
| 1767 | 2026-12-16 | G13.7 P2: gorilla-audit memory ceiling, one worker per GiB of recorded RAM |
| 1768 | 2026-12-16 | G15.3: sitrep check refuses early W10 and peer-job suggestions (memories w10-final-goal-not-now, work-on-l15-only) |
| 1769 | 2026-12-16 | Plan: G7.5 table row back to main (fixes PR 1753 red) |
| 1770 | 2026-12-16 | Keeper reads the gap rows fk gaps writes, so each new gap becomes a started row (G15.2) |
| 1773 | 2026-12-16 | G15.42: journal the fourth GitHub write (main landing) before sending; after a crash read GitHub first |
| 1774 | 2026-12-16 | G15.38 slice 5: four more universal principles (no-parking, test-commands-first, whole-history, milestone-aar) |
| 1775 | 2026-12-16 | G15.5 slice: fk warns when run from another checkout than the code it runs (audit gap G5) |
| 1777 | 2026-12-16 | plan: park E8, G13.3, G7.6 - jobs retried them 13 times on blockers no job can lift (Linux laptop off, freeze recurrence, owner-only publish) |
| 1778 | 2026-12-16 | slot filler: every open row state is startable, only parking words are not (20 of the oldest rows - PLANNED, PARTIAL, IN PROGRESS, BUILT, TEST - were never picked) |
| 1779 | 2026-12-16 | G14.32: verified DONE on main (c6194e0d, c21f150e, 712856e8) |
| 1780 | 2026-12-16 | G14.33: verified DONE on main (stages c580ce93, 324e4214, 574a10ce, e0c5c017) |
| 1782 | 2026-12-16 | G15.34 stage 4: Next: and next: lines are highlighted like NEXT: (same words, same order) |
| 1784 | 2026-12-16 | stop by PID resets mouse/focus terminal modes (G14.69, I-71) |
| 1785 | 2026-12-16 | inbox: done with a failed command (exit not 0) keeps the item open and says what to do next (I-124) |
| 1786 | 2026-12-16 | plan: owner answers 2026-12-16 - F10 no (dropped), G8.7 yes, G11.38 yes (adapted per project) |
| 1787 | 2026-12-16 | Archive: an owner-ordered archive with a shown checked report lifts the RUNNING refusal (G8.7) |
| 1788 | 2026-12-16 | feat/g11 38 philosophy gate |
| 1789 | 2026-12-16 | docs: plain glossary in German, Romanian, Spanish, Italian, Portuguese and French, linked from the English one |
| 1790 | 2026-12-16 | Roles table: Gorilla OpenCode row, a table worker is never a seat MISMATCH, per-agent start tests (G13.11 part 1) |
| 1791 | 2026-12-16 | Record a ten-task Fieldkit discovery audit and search baseline |
| 1792 | 2026-12-16 | feat/g13 4 read guard |
| 1793 | 2026-12-16 | Recover missing analytics job data from partial GraphQL batches |
| 1794 | 2026-12-16 | rules: MODELS uses the roles table and never asks the owner (owner DA 2026-12-16) |
| 1795 | 2026-12-16 | task start: a held admit lock queues the start with a clear line instead of crashing with NameError (routing not imported); test + mutation |
| 1796 | 2026-12-16 | feat/g13 5 ownership helper |
| 1797 | 2026-12-16 | feat/g14 67 agent signin |
| 1798 | 2026-12-16 | Add an off-by-default local keep-warm proxy for the prompt cache (cost keepwarm) |
| 1799 | 2026-12-16 | antigravity guard: Orchestrator bookkeeping tools never stop an unattended /goal run (owner 2026-12-16); protected paths still denied, unknown tools still ask |
| 1800 | 2026-12-16 | Fold session cost into fieldkit cost (cost session); show keep-warm cost in cost daily |
| 1802 | 2026-12-16 | fix/main red front warning |
| 1803 | 2026-12-16 | feat/g13 11 zero offered |
| 1805 | 2026-12-16 | preflight: loop-gate and churn get 240 s; at 60 s they time out on a loaded laptop and refuse pushes with no finding (roadblock R-266e30) |
| 1806 | 2026-12-16 | batch batch-20261216-0917: 2 PRs |
| 1807 | 2026-12-16 | plan: carry 10 row marks the keeper wrote only into the local checkout (9 rows DONE by merged PRs, G15.46 PARTLY, G13.11 owner DA) |
| 1811 | 2026-12-16 | G15.2: already-done rows flip with evidence, no-evidence rows wait 24 h, E2E-refused batches split |
| 1814 | 2026-12-16 | feat/plan sprint1 marks |
| 1815 | 2026-12-16 | plan: sprint job 2 row marks (14 rows) |
| 1816 | 2026-12-16 | batch batch-20261216-1053: 5 PRs |
| 1817 | 2026-12-16 | plan: sprint job 3 marks on 14 rows |
| 1818 | 2026-12-16 | plan: sprint job 4 marks for 14 rows (triage against main) |
| 1819 | 2026-12-16 | plan: sprint job 5 marks (G14.30, G14.62, P40, P47 done; others partly/waiting) |
| 1820 | 2026-12-16 | fix(gates): command-tree build 56 s -> 6 s, generated build 209 s -> 25 s (parser built once, settings read once per walk) |
| 1821 | 2026-12-16 | zero offer: ask only a person at a real terminal (no pipe, autopilot, job or CI); fixes red main from PR 1803 where the e2e search sentence was read as the Y/N answer; tests, mutations, signature |
| 1822 | 2026-12-16 | batch batch-20261216-1258: 1 PRs |
| 1823 | 2026-12-16 | P22: llama-server fallback argv when lms is missing; G11.38 row state (build job 2) |
| 1824 | 2026-12-16 | G14.27: roll call lists every deaf station; hook restarts an ended ear |
| 1826 | 2026-12-16 | feat/g15 38 profile split |
| 1829 | 2026-12-16 | P55: a project folder without project.yaml or cookbook fails CI |
| 1830 | 2026-12-16 | plan: G13.11 DONE (PR 1794 + parts 1 and 10 merged); G15.34 back to PARTLY (command families remain) |
| 1831 | 2026-12-16 | batch batch-20261216-1445: 4 PRs |
| 1833 | 2026-12-16 | batch batch-20261216-1522: 1 PRs |
| 1834 | 2026-12-19 | P39: test that no stale model name is in the menu or tier data, with a mutation |
| 1837 | 2026-12-19 | feat/g14 67 signin |
| 1838 | 2026-12-16 | fix/keeper busy slots |
| 1839 | 2026-12-16 | batch batch-20261216-1613: 3 PRs |
| 1841 | 2026-12-18 | Plan rows: G15.7 done; G14.53 G14.76 G13.7 G11.38 G14.71 waiting with reasons |
| 1843 | 2026-12-16 | batch batch-20261216-1702: 3 PRs |
| 1844 | 2026-12-16 | G15.27 installed find 2 (repair of 1667, merged with main) |
| 1845 | 2026-12-19 | G15.3: rules/memory_trace.yaml traces 36 memory notes to their enforcer, held by a test and mutations |
| 1847 | 2026-12-16 | fix/g15 4 correction kinds |
| 1849 | 2026-12-16 | G15.3: trace every memory file into source (rules/memory_trace.yaml) with a test |
| 1852 | 2026-12-18 | feat/g11 36 batch2 |
| 1856 | 2026-12-16 | G15.30: explain review terms and show source records |
| 1857 | 2026-12-16 | P39: verify the recorded model choice per headless job type |
| 1858 | 2026-12-16 | P22: verify model load settings and correct llama-server fallback |
| 1859 | 2026-12-17 | G11.38: the keeper retries a queued brief that left no job and says why it skipped one; 4 slots, longer gate timeouts |
| 1861 | 2026-12-17 | feat/g15 48 fk send |
| 1862 | 2026-12-17 | Readable screens: one theme module, fk theme picker, contrast audit, cookbook docs (G15.49) |
| 1864 | 2026-12-18 | fix/g11 38 4gb budget |
| 1865 | 2026-12-17 | batch batch-20261217-0118: 4 PRs |
| 1869 | 2026-12-17 | batch batch-20261217-0420: 1 PRs |
| 1871 | 2026-12-17 | Old hardware is the target machine: a 2010 budget laptop (Celeron/i3, 2 cores, 2-4 GB, 5400 rpm disk, dusty fan), all limits at once; VISION part 1 table and core rule GOAL (7) (owner 2026-12-17) |
| 1872 | 2026-12-17 | Stream wake traffic once while preserving station and note priority |
| 1873 | 2026-12-17 | Hold the station claim through wake supervision and delivery |
| 1874 | 2026-12-17 | Resolve pending Zero acknowledgments once per idle wake |
| 1875 | 2026-12-17 | Compute the local suite key only when the hook can use it |
| 1876 | 2026-12-17 | Route automatic station subscriptions through one local ear service |
| 1877 | 2026-12-17 | Bound concurrent preflight scanners by local CPU and memory capacity |
| 1878 | 2026-12-17 | Reuse quiet watch findings and recheck before acting |
| 1879 | 2026-12-17 | pre-commit: run the privacy scan once and print that result (hook audit G11.38) |
| 1881 | 2026-12-17 | antigravity guard: judge where a file tool writes, not what its text says (owner 2026-12-17: overlap report refused for naming core/preflight.py); protected targets still denied; test |
| 1885 | 2026-12-18 | fix/main 6f79bb59 |
| 1887 | 2026-12-17 | merge dualtrack: 8 dual-track-* become aliases of dual-track; one card; test |
| 1892 | 2026-12-17 | merge/doctor |
| 1894 | 2026-12-17 | merge/speaker |
| 1897 | 2026-12-17 | G15.47: sitrep fill sentences in de, es, it, pt, fr (were English fallback); test fails on the old file |
| 1898 | 2026-12-19 | G15.3: trace the last two memory files (4 GB RAM, spoon-feed small models) |
| 1903 | 2026-12-17 | merge/hog |
| 1904 | 2026-12-18 | P22: models tune --check (GPU layers, flash attention, MTP/draft, lms to llama-server fallback) with tests; row files |
| 1907 | 2026-12-17 | ci-wait --main: wait on the repository's own push workflow (ci.yml in Gorilla.Opencode), not always tests.yml; test |
| 1910 | 2026-12-17 | merge/plan |
| 1913 | 2026-12-18 | P22: verify done against merged commits |
| 1915 | 2026-12-17 | fix/p54 merge cost |
| 1916 | 2026-12-17 | fix/p54 merge ci |
| 1917 | 2026-12-18 | fix/p54 merge network |
| 1918 | 2026-12-17 | merge/release |
| 1919 | 2026-12-18 | fix/p54 merge searchfox |
| 1920 | 2026-12-17 | merge/models |
| 1922 | 2026-12-17 | mac: default-browser and retire-app (P54); doctor reports a dangling browser handler |
| 1923 | 2026-12-17 | feat/mac drive |
| 1924 | 2026-12-17 | merge software: programs becomes alias of software; one card; test |
| 1925 | 2026-12-17 | merge mcp: mcp-probe, mcp-remote, mcp-eval become aliases of mcp; one card; test |
| 1926 | 2026-12-17 | merge catalog: hide tb-* and prog-* in tools list/find by default; --all shows them; test |
| 1927 | 2026-12-17 | merge sessions: agent-sessions, sessions-nested, session-review become aliases of sessions; one card; test |
| 1928 | 2026-12-17 | release build reuses green GitHub CI: tests=auto takes the CI proof for the release commit and runs the suite locally only without it; a remote ref (origin/main) is fetched and pinned to its SHA first (0.1.174 cloned a week-old origin/main and reran 4 min of tests CI had passed) |
| 1931 | 2026-12-17 | rotate successor: never reserve the launch on the self path (it only prints the start-session command, which reserves itself); Antigravity 4bc0670a got ALREADY LAUNCHED with no sidebar tab at 322k and 402k and stayed locked; test |
| 1932 | 2026-12-17 | merge/subcards v2 |
| 1933 | 2026-12-18 | feat/p54 installer rule 2 |
| 1934 | 2026-12-17 | P41d: the Gorilla OpenCode cookbook (docs/OPENCODE-COOKBOOK.md), linked from COOKBOOK-VISION |
| 1935 | 2026-12-18 | feat/installer no shadow |
| 1937 | 2026-12-19 | hog watch and keeper tick: cheap runs (one process scan, tail-only net log, cached scratch walk), loop cost counted by hog check, budget tests |
| 1938 | 2026-12-17 | merge/wintweak |
| 1940 | 2026-12-18 | feat/p54 release lessons |
| 1942 | 2026-12-18 | rules: no release needs one device (owner 2026-12-18); cookbook lesson 12 (0.1.175-0.1.179) |
| 1944 | 2026-12-18 | ship gh-release: sums file needs no install proof, LF page, drop local sums from draft (P59) |
| 1947 | 2026-12-18 | cookbook: Gorilla OpenCode 0.1.181-0.1.183 lessons |
| 1950 | 2026-12-18 | feat/p59 searchfox merge |
| 1951 | 2026-12-18 | merge gh: 14 gh-* cards become aliases of gh; one card; test; table for P59 |
| 1952 | 2026-12-19 | feat/g11 38 hook budget |
| 1953 | 2026-12-18 | feat/p59 network merge |
| 1954 | 2026-12-19 | feat/p59 merge build harness |
| 1962 | 2026-12-18 | master plan: the owner's copy lists only rows left; Gorilla OpenCode rows closed (0.1.184 published), G15.11 merged into P79, old plan files point at fk master (owner 2026-12-18) |
| 1963 | 2026-12-18 | main red fix eda2a800: distill counts card aliases as merge targets; darwin office-convert one step; fk ci main; signatures |
| 1964 | 2026-12-18 | G15.50: fk review lines carry KIND/PROJECT/DATE, project grouping, impact page, dry check before approve-all |
| 1965 | 2026-12-18 | fix/main red office convert darwin |
| 1966 | 2026-12-18 | G15.49 stage 2: cookbook layout on every text screen, fk theme audit screen rules, picker clamps and repaints in place |
| 1968 | 2026-12-18 | G15.46: guards read quoted text as data; raw git push behind a wrapper or script is caught |
| 1970 | 2026-12-18 | G15.46: installed check measures what RUNS (import path, site-packages copy, stale checkout); row edits no longer block fast-forward; keeper repair job; old-code warning in fk and review; carry rows G15.49/G15.50 |
| 1972 | 2026-12-18 | G15.49 stage 2: fk what and fk theme list on the shared layout, --json twins, tests |
| 1979 | 2026-12-18 | fix/main 934268a6 |
| 1981 | 2026-12-19 | G15.3: trace the 5 newest memory files into source |
| 1983 | 2026-12-18 | G15.26: task start/lint refuse a brief without THE REAL QUESTION line; G15.10 row state |
| 1985 | 2026-12-18 | P78: jobmodel.decide is the one model decision; difficulty levels normal/hard/extreme; a grant only raises the ceiling; fk hard |
| 1987 | 2026-12-19 | fix/g11 18 update no restart |
| 1989 | 2026-12-19 | fix/p78 jobmodel gaps |
| 1992 | 2026-12-19 | fix/main winonly kits |
| 1996 | 2026-12-19 | fix/main pattern bh card |
| 1998 | 2026-12-19 | fix/g15 25 tiny data repair |
| 1999 | 2026-12-19 | fix/g15 29 winadmin menu repair |
