## What this is

Fieldkit is a free toolbox that runs on your own computer. It does the boring, repeatable parts of computer and software work for you, and it keeps AI coding assistants on a short, safe leash. You can use it alone at a terminal, with no AI and no internet, or together with an AI assistant. The commands are the same either way.

## Should you download it?

Yes, if you use Fieldkit today: version `v0.11.1` collects 16 days of fixes (about 880 changes since `v0.10.30` on 3 December 2026). Yes, if you are new: a first install now brings every safety check and helper with it, not an empty shell.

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
cd Fieldkit && git fetch --tags origin && git checkout v0.11.1
```
✓ Git says `HEAD` is now at `v0.11.1`.

**Step 3:** Check the version.
```
python -m fieldkit --version
```
✓ It prints `0.11.1`.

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

**Q: Where is version 0.11.0?**
A: It was never published. Its release page was too long for GitHub, so the same release comes out as 0.11.1 with a shorter page.

### Bottom line

Version 0.11.1 collects 16 days of fixes from running Fieldkit unattended. Long jobs survive being slow, the laptop stays cool, and Windows no longer restarts in the night when you ask it not to. Commands are short, almost everything can be undone, and decisions come in plain words. A new install now brings every safety check with it. Some work, such as OpenCode plug-ins in the portable install and native Codex hooks, waits for a later release.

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

Each line is one tool that is new or changed since v0.10.30 (132): the command you type, what it does, and the systems it runs on. This list is made from the tool cards, so nothing the release carries is left off it. The tools that did not change follow the table by name; `fieldkit explain TOOL` explains any of them.

| command | what it does | runs on |
|---|---|---|
| `fieldkit kit agent-sandbox` | Run an untrusted agent inside a locked-down folder (run without arguments to list the scripts) | windows |
| `fieldkit analytics` | Gorilla.Analytics - every failed CI run of every repository, paced and ETag-cached, classified into clusters on all cores (Rust, same rules in Python); only NEW clusters go to a model, whose fix becomes a gate verified in CI | windows, linux, darwin |
| `fieldkit antigravity` | Old name of antigravity-harness (merged 2026-12-15, plan row P52: one command, one card) | windows, linux, darwin |
| `fieldkit antigravity` | Antigravity Harness (IDE + agy CLI) via `fieldkit antigravity`: list, archive, delete (--confirm --backup), pin, audit Economy bloat with customization:// links, park/unpark user skills, export Markdown, dispatch briefs to coding agents locally or --on peer, sweep idle 300k/stale sessions, and watchdog silent pinned sessions, and talk to Antigravity coding sessions (sessions, send, stream, listen, station, bind-check) with replies fenced as untrusted data, binding only loopback or the cable | windows, linux, darwin |
| `fieldkit antigravity start-session` | Antigravity Harness: launch visible Antigravity IDE left-sidebar sessions via `fieldkit antigravity start-session` (atomic 300k rotation handover OR fresh 0-context --side sessions and --replace repurposing of old inactive sessions) or visible agy CLI window with model, effort, and /goal | windows, linux, darwin |
| `fieldkit kit black-gorilla-theme` | A pure black, high-contrast GTK desktop theme (--check, --revert) | linux |
| `fieldkit kit blast-radius` | Replace a file with a proposed version only if the change is small (under 2% deleted, key logic kept) | windows, linux |
| `fieldkit brain` | The owner's SECOND.BRAIN concepts on Windows and Linux - search brain.db by words (FTS5), recall by meaning (Chroma, only if the owner installed it), write a lesson, rebuild brain.db from the XML concepts | windows, linux |
| `fieldkit brain-lessons` | The owner's Estate.Memory lesson atoms on this computer - list them, find the lesson for some words (when to look, the wrong instinct), check the atoms against their rules | windows, linux |
| `fieldkit brevity` | 0-token brevity codes for Zero: sitrep reads one session or all from disk (never a message), endex proves no work is lost and says archive, wait, keep or one wake line, hold and resume stop and restart push, merge and CI re-run (G11.34) | windows, linux |
| `fieldkit bugreport` | File, merge, amend and illustrate a bug report or feature request upstream, one step per verb | windows, linux |
| `fieldkit build-harness` | Firefox build harness: plan, approve, run, check and release a build task, one subcommand each (fk bh) | windows, linux |
| `fieldkit capture clean --json` | Inventory temporary folders and agent session stores, preview capture scratch retention, or clean any of the 10 AI app profiles (Claude, Kiro, Gorilla OpenCode, Copilot, Bob, Qwen, Gemini, OpenCode, Antigravity, Codex) | windows, linux |
| `fieldkit capture slate` | Show every folder where agents leave scripts (counts, absolute paths) and wipe them to the Recycle Bin | windows, linux |
| `fieldkit cards distill` | Sort your own local tools into publish (a general card, after the privacy scan finds nothing), local (personal by nature) or merge (a duplicate, a library, a dead one-shot); rules in YAML, ledger kept local | windows, linux |
| `fieldkit ci` | Keep per-test CI durations as an artifact and show which durations the shard split uses; what CI really ran (fk audit ci) | windows, linux, darwin |
| `fieldkit kit citation-fixer` | Make every Microsoft citation a reader sees a real learn.microsoft.com address | windows, linux |
| `fieldkit capture audit` | fk audit slate: One read-only clean-slate audit of the configured scratch folders | windows, linux |
| `fieldkit cost` | One daily cost line for the owner - a day's AI dollars on this machine (every agent session-cost measures), the most expensive session with its title and what it did (its Board row, else its first prompt), and both machines' total when the other machine's numbers came over the cable; and the report over a window: both machines per day and per source (Antigravity's Gemini priced too), the owner's real bill beside the API-equivalent; and where the tokens of sessions went (fk audit tokens) | windows, linux, darwin |
| `debian-kernel-project` | Kernel patches, audited config change-set, patch tooling, self-test (data for the debian-kernel pipeline) | linux |
| `fieldkit default-terminal` | Which program opens command windows on Windows - Windows Terminal (tabs, clickable links, readable text) or the old console; saved first, undone exactly | windows, linux |
| `fieldkit dispatch` | The one merge dispatcher: sessions enqueue PRs, batches of similar predicted CI time are stacked on each other, only the highest green batch merges (landing every batch below it), a red batch is bisected and only the culprit goes back; one poller per computer with ETag reads and a counted REST and CI-token budget; runner slots never exceeded | windows, linux |
| `fieldkit docs` | Plain-language and developer documents for each module group: plan, prepare, fill, render, check | windows, linux |
| `fieldkit doctor` | What this computer still needs before Fieldkit works, and the line that installs it; --probe: the machine itself (OS, memory, disk, every Python, git real or Apple's stub, Homebrew, compiler, curl) and the way in (git or zip, lean or full); --lean: only the two packages the core needs | windows, linux |
| `dual-track` | Prepare, render, check and clean up plain-language and developer documents (no model, no network) | windows, linux |
| `fieldkit kit duplicate-report --action report` | Report files with identical content (report only) | windows, linux |
| `fieldkit kit elevate` | Run an admin script with one Yes from the person; the result is read from a log | windows |
| `fieldkit kit env-bootstrap` | List common command-line tools that are missing; --apply installs them with the system installer | windows, linux |
| `fieldkit exam` | Measure how well a local model does real tasks with and without the Fieldkit kit, and report it | windows, linux |
| `fieldkit kit fan-installer` | Build and install helpers for the ThinkPad fan controller (run without arguments to list the scripts) | windows, linux |
| `fieldkit ff-ftl-repair` | Fluent (.ftl) locale files damaged by a brand rename repaired - doubled brand words collapsed, brand words taken out of PLATFORM() variant keys, messages the vanilla tree has grafted back, and a parse gate (0 Junk) | windows, linux |
| `fieldkit ff-lesson-preflight` | Firefox source tree checked for the failures the 154 build already paid for (transparent window pref, the clang 21 binding alias, black-void about logo, duplicate settings groups) and a prefs file checked against the telemetry-off list (Glean, Normandy, Merino, crash reports) | windows, linux |
| `fieldkit ff-manifest-verify` | A source tree checked against sha256 manifests of a snapshot - which files are missing and which differ, after a restore or on suspicion of drift | windows, linux |
| `fieldkit cv` | Check a CV against fixed rules and the questions to ask; write UK CVs in English and Romanian; ats FILE checks a job-board parser will read it; export SPEC OUT.pdf makes a plain-layout PDF | windows, linux |
| `fieldkit find` | Say what you want to do, in your own words or misspelt, and see the tool, command, recipe or skill for it | windows, linux, darwin |
| `fieldkit firefox oneshot` | The one-shot Firefox source patches as one tool: preview, apply, undo, verify a patch from its captured values; the old script ids as aliases | windows, linux |
| `fieldkit kit firefox-scripts` | Working scripts for Firefox patch sets, call logs and privacy audits (run without arguments to list the scripts) | windows, linux |
| `fieldkit fit` | The experience layer - what kind of developer machine this is (Firefox source, kernel tree, local models, GitHub CI, laptop heat, Windows dev) and which cards apply; offline, patterns in YAML | windows, linux |
| `fieldkit gh` | A GitHub sitrep in one screen: runners used and free per system (Linux, Windows, macOS), the queue and how long the oldest job waits, pull requests by state, the last hour (merged, failed, cancelled), one verdict line; read-only | windows, linux |
| `fieldkit kit gohang` | Run Go tests one package at a time with a deadline, to find the package that hangs | windows, linux |
| `fieldkit size recycle --json` | To the Recycle Bin / trash, verified in the bin's own records; a git worktree already on GitHub is deleted to free its space | windows, linux |
| `fieldkit kit gpnh-bench` | Network hub and hotspot bench tests (run without arguments to list the scripts) | windows, linux |
| `fieldkit harvest discover` | Find every coding agent's stores on this computer (Claude, Codex, Gemini, Antigravity, agy, Copilot, OpenCode, Kiro ...): transcripts, databases, scratch folders; unknown ones are listed, secret files are never opened | windows, linux |
| `fieldkit hdmi` | Is the TV connected over HDMI, and make it work: status, doctor, diag, profile-list, tv-info, tv-wifi-report, fix, test-quick (Windows) | windows |
| `fieldkit kit hdmi-harness` | Diagnose, repair and connect an HDMI TV (doctor, status, diag, test, connect) | windows |
| `fieldkit hog budget` | Hook and loop budget - every Fieldkit hook and background loop against its memory, time and one-copy limit (fieldkit/hog/budget.yaml, scaled down from the machine's RAM); exit 3 when anything is over | windows, linux, darwin |
| `fieldkit.hookd.switch` | Resident hook server - the tool-call and prompt hooks are answered by one warm process (under 100 ms instead of 120-300), with the old cold path whenever the server is missing, unproven, slow or failing; "rust" puts the Rust client (rust/gorilla-hook) in front of it, only after a proof that every verdict equals the Python hook's | windows, linux, darwin |
| `fieldkit hub` | The agents' live net on the Gorilla Portable Network Hub: start it with no radio (this computer and the cable only, ZERO operating, the window shows #main), join as a signed member, say one short line, read the lines after your cursor (long-poll), who is on, comms check and answer; zero send is bridged to it and wakes nobody, hooks show new lines in a few bytes (I-54/I-55) | windows, linux |
| `fieldkit image` | Picture tools offline (ImageMagick, Tesseract, codecs): doctor, accept, squash, compare, ocr and privacy redact | windows, linux, darwin |
| `fieldkit installed` | Installed-copy sync (Fieldkit's own copy only; for any other program see `software`) - the Fieldkit the `fieldkit` command runs (Fieldkit-installed, a detached worktree) kept level with origin/main: check says PASS or FAIL, sync fast-forwards it (never a dirty tree, never reset or delete), re-runs pip install -e only when pyproject.toml changed, and verifies HEAD = origin/main and that fieldkit loads | windows, linux, darwin |
| `fieldkit models jobmodel` | P78: the ONE decision of the model a job starts on - default normal (Sonnet worker, Haiku helper, cheap); hard and extreme are chosen per job (fk hard BRIEF); a models allow grant only raises the ceiling and never selects; the coordinator's model is never read; unclear input falls to the cheaper model; every decision is one journal line | windows, linux, darwin |
| `fieldkit kernel-preflight` | A kernel build script and patch registry checked before the 25-minute build - .deb names without the doubled version, every patched file named in the registry, the read-only vault never written | windows, linux |
| `fieldkit kerneltweak` | The kernel scripts that set values as one tool: the audited .config change-set and the patched driver files, preview, apply, undo, verify on a source tree; the old script ids as aliases | windows, linux |
| `fieldkit kpi` | The 9 KPIs of the 2000-merges goal (merges today, main red, PR red share, queue time, CI machines, free job slots, idle sessions, blocked PRs, model money) with thresholds and one responsible actor each; exit 3 when one is in alarm | windows, linux |
| `fieldkit laptop` | Laptop hardware and audio/video helpers: CPU BD PROCHOT guard, alert speech, Windows sound fix, master volume and NVIDIA Control Panel check | windows, linux |
| `fieldkit lessons add` | Write a lesson down from any folder: one line (what failed, what fixed it) into state/coordination/lessons/<session>.md of the main checkout, also from a linked worktree whose agent app refuses editor writes outside it | linux, windows |
| `fieldkit lessons check` | The lesson loop: CI failure signatures (build/signatures/ci-gates.yaml) counted per commit by ship ci-wait; a signature seen twice must name a gate that exists; the repeat-failure rate (target 0) is shown in fieldkit review | linux, windows |
| `fieldkit lessons collect` | Every written lesson in one list: the shared lessons folder plus the notes folders agents fall back to (globs in fieldkit/method/lessons.yaml and fieldkit.local.json) | linux, windows |
| `fieldkit lex find` | Search UK legislation (Acts from legislation.gov.uk) offline and get passages with the address of the section to cite | windows, linux |
| `fieldkit lex get` | Install the UK legislation index on this computer (download the verified pack, or build it from legislation.gov.uk) | windows, linux |
| `fieldkit lex silence` | Report which questions, demands and legal points of your message a reply left unanswered (resolved, refused, partial, ignored), the evasion tactics it uses with counter-moves, and silences repeated across replies | windows, linux |
| `fieldkit mandate inbox` | The signed mandate approves owner inbox items by itself during a long-horizon run: items of the kinds its inbox: block names (rule pointers, settings that only add protection, items already approved, models in the signed ladder, pushes to the owner's own repos, the run's parked rows) become jobs for Zero, logged and listed in the review; hard lines never; revoke in one command | windows, linux, darwin |
| `fieldkit many` | Run many commands at once in one console without overloading the computer - a list of commands, or one command and many files in as few calls as fit; workers from cores, memory, heat and other jobs, ceilings on processes, consoles and windows, one result per command | windows, linux |
| `fieldkit kit markdir-ignore` | Tell search tools to skip one folder, then prove it worked | windows, linux |
| `fieldkit mcp` | Serve the Fieldkit MCP interface over stdio, probe stdio servers, inspect/call remote HTTP/SSE servers and evaluate MCP servers: mcp-probe, mcp-remote and mcp-eval | windows, linux |
| `fieldkit models` | Model ledger, catalogue verification, agent model pins and LM Studio logs: modelcatalog, agent-models and lmstudio-log | windows, linux |
| `fieldkit models bench` | Test a local model in LM Studio on this computer: try the thread counts and GPU shares that suit its cores, RAM and GPU, measure tokens per second, and keep the winner for models tune and models preset make | windows, linux, darwin |
| `fieldkit models preset` | LM Studio presets: the profiles measured on a ThinkPad L15, a blank one with all 128 settings, a check that names a wrong setting or value, and one made for this computer and model | windows, linux, darwin |
| `fieldkit models profile` | P78: model profiles with prices (fk profile) - economy (default: Opus orchestrator, Sonnet executors, Haiku helpers that write), crunch (Opus everywhere, the owner's pick at a terminal is the approval) and budget, for Claude, Antigravity and Codex, each with its price and tier (cheap / medium / expensive / ruin); jobs start on the active mode's executor; a model above Opus 5.5 prints ONE approval command and the work degrades meanwhile; check flags stale prices and read-only helper agents | windows, linux, darwin |
| `fieldkit models scorecard` | Gorilla Scorecard Audit (fk scorecard): what a FINISHED job really costs in dollars, per kind of task and per way of starting it, counted from the agents' own logs (every retry and re-read included), with the start it recommends; a number with no record is NO_DATA | windows, linux, darwin |
| `fieldkit kit msdocs` | Keep an offline copy of Microsoft Learn pages up to date (folder: MSDOCS_ROOT or ~/msdocs/docs) | windows, linux |
| `fieldkit kit nettriage` | Why is the internet not working? Adapters, routes, DNS and the router, with the next step | windows |
| `fieldkit office` | Read, create, check, convert, scrub and deliver Word/Excel/PowerPoint/PDF offline | windows, linux, darwin |
| `fieldkit override` | Override a broken WORKFLOW gate once, with a reason - a pass for this session's next refused call at that gate (15 minutes); every use is a ledger row (who, gate, exact refusal, why, time) and opens ONE repair per gate in ZERO-OPEN-PROBLEMS.md; an abuse brake files one item for Zero and never blocks; hard lines (gates.yaml class hardline) are never passed by a model | windows, linux |
| `fieldkit peers ear` | The always-on ear: a service per computer (systemd user unit / Windows user task every 5 min, no window) that takes every cable and net note into the unread ledger and escalates past deadlines; exit 3 when the ear is down (Windows and Linux) | windows, linux |
| `fieldkit peers link connect` | Joins two computers end to end by itself: pairing, listeners, keep-alive and a test note both ways, one evidence line (CONNECTED ...) | windows, linux |
| `fieldkit peers link inbox` | Notes from the other computer, by address: only the UNREAD ones (--all for every one, --since 2h\|30m\|1d\|DATE\|N, --json valid, LINK CHECK noise as one counted line); `inbox status` counts read and unread per reader; `inbox clean` archives old read notes; each session's hook shows its own unread notes once | windows, linux |
| `fieldkit peers shot` | A screenshot of the screen of this computer or --on HOST (macOS screencapture with the display woken; Linux scrot/import), fetched here | windows, linux |
| `fieldkit peers try` | Try a new Gorilla OpenCode binary on --on HOST: copy, --version, a NEW 80x24 window and a full-screen one, /help and /model typed, a screenshot each time; the owner's open sessions are never touched | windows, linux |
| `fieldkit peers type` | Type text into a Gorilla OpenCode session's window like a person, on this computer or --on HOST (macOS: System Events, read back; Linux: tmux or xdotool); a dropped keystroke is detected, Enter only if it landed | windows, linux |
| `fieldkit peers unread` | No note sent and forgotten: every unread note (cable, room, zero send) with its owner and age; read only when acked or answered; past 15 min Zero is told, past 60 min the owner; sitrep check fails and archive/stop are refused while a station has unread notes (Windows and Linux) | windows, linux |
| `fieldkit plan` | Where the harness plan stands - the current phase of docs/HARNESS-PLAN.md's Order table, its open items, the items merged pull requests finished; --write marks them DONE; the one line zero, the handovers and the room hook carry. `plan progress` (fk progress) is the burndown from git history, no model, says whether the plan is shrinking or growing. `plan master` (fk master) is the ONE master plan - one left number, the owner's copy generated from it, and the gate that finds a second list | windows, linux |
| `fieldkit portable` | Does a new computer get every hook, skill, rules file and guard: check each item in a home folder, apply the installers, prove the guards fire once (fk portable) | windows, linux |
| `fieldkit power` | Sleep, hibernate, hybrid-sleep or power off this computer (dry run unless --apply), wake another one with a Wake-on-LAN magic packet, investigate unexpected shutdowns (battery, BIOS, drivers, fan control) and check power drift/audit | windows, linux, darwin |
| `fieldkit powertoys profile` | PowerToys profiles - which modules are on (minimal, agent-dev, accessibility for ADHD, presenter), a preview first, the old settings saved, one undo | windows, linux |
| `fieldkit kit preflight-backup` | Is there a backup of this file or folder from the last 24 hours? (exit 1 if not) | windows, linux |
| `fieldkit project` | The project starter kit: new NAME makes the folder with README, LICENSE, AGENTS.md, VISION, ROADMAP, PLAN, GLOSSARY and decision records; check lists what is missing and treats an empty vision as a finding; draft, fix and interview fill it in | windows, linux |
| `fieldkit kit prompt-audit` | What a set of written instructions costs, and where it contradicts itself | windows, linux |
| `fieldkit kit prompt-tokens` | Count the tokens in a text or file, and say how the number was worked out | windows, linux |
| `fieldkit cards rationale` | Every tool card says why it exists in plain words (fieldkit/desk/rationale/); a new or changed card without one fails | windows, linux |
| `fieldkit recyclebin` | Windows Recycle Bin viewer - list, preview, open, copy out and restore chosen items; right-click "View with Fieldkit"; never deletes | windows |
| `fieldkit release` | Build, check, compose and publish release material: release-cycle, release-page, publish and version-sync | windows, linux |
| `rental-inventory-photos` | Rental inventory for people who cannot type long text: sort, comment on and upload a tenant's photos against a letting or estate agency inventory report, and email the clerk the overflow (steps in plain words, sheets, duplicate candidates, compare, check, sort, fetch, doctor) | windows, linux |
| `fieldkit roundup` | Roundup of open agent sessions (Claude Code, Codex, Antigravity, OpenCode, generic-contract agents) without waking them - sitreps reads the app's session records and transcripts from disk into one report, handover writes one brief per session plus a FINISHER.md for one fresh session, retire lists the quiet briefed sessions ready to archive; the tool router refuses a send_message to a sixth session in 15 minutes (I-51) | windows, linux |
| `fieldkit.lifecycle.screenguard` | Screen guard - computer-use takes the owner's screen, so it is refused unless the owner-away flag is set (away WHY sets it, back clears it, status shows it) | windows, linux, darwin |
| `fieldkit send` | One command to send a message to any open AI session or linked computer: fk send TARGET text, fk send --list shows who is open | windows, linux |
| `sensors-gorilla` | Terminal dashboard of every readable hardware sensor (Linux) | linux |
| `fieldkit agent-sessions control` | Control your AI sessions from one table: list, stop, pause, resume, restart and clear the context of the sessions of every coding agent, on this computer and on linked computers (cable first, SSH second); a full-screen picker with the pink line for a person (fk session.control), plain verbs and --json for models; only a process proven to hold the session id is touched | windows, linux, darwin |
| `fieldkit sessions hidden` | Find hidden desktop sessions (running or waiting with no title, idle Remote Control, no transcript, orphaned) and print the lawful way to close each: the app's stop_session, a checked sitrep for the archive gate, archive_session; writes nothing into the app's records | windows, linux |
| `fieldkit ship preflight` | Before a push, every static gate CI runs, here in seconds (compile, cmdtree, find_plain, platform index, no-console, loop gate, hook churn, rules lint, OS parity, a red main); the push is refused with the exact fix | linux, windows |
| `fieldkit signin` | Sign-in screen for any coding agent - lists the installed agents by number in the user's language and opens the one chosen (free account) | windows, linux, darwin |
| `fieldkit sitrep` | Comms and reports, one entry point: sitrep, coordination brief, job order, state of the job, after-action review; a template and a checker that fails on a missing part for each; job folder state files; the battle rhythm; gather = every fact collected with no model (P34) | linux, darwin, windows, freebsd |
| `fieldkit size-dupfuncs` | Python functions defined under the same name in more than one file of a folder (copy-paste drift, dead twins), found with ast | windows, linux |
| `fieldkit software` | Find out what programs are installed on this computer (or another one): is it here, where, which version, which probe found it - from PATH, user folders, dpkg/rpm/pacman, winget, Homebrew/MacPorts/Fink/pkgutil and the Applications folders, on Windows, Linux and macOS back to 10.6; list everything; audit what changed since last time. Not `installed`, which checks Fieldkit's own copy | windows, linux, darwin |
| `fieldkit kit sweep-encoding` | Report text files with broken characters (mojibake) | windows, linux |
| `fieldkit sync` | Keep this machine's harness level with GitHub; a git checkout takes only fast-forwards CI proved, a release folder takes the newest release after its SHA256SUMS match (fk update) | windows, linux |
| `fieldkit ownership install-helper` | Set up once (one UAC prompt) a helper that takes ownership of listed folders with nobody at the computer | windows |
| `fieldkit task adapters` | One registry for the jobs of every coding agent (Claude Code, Codex, Gemini, OpenCode, Gorilla OpenCode incl. LM Studio/Ollama, Antigravity, agy, Kiro, IBM Bob, Aggie, generic contract): installed / not-installed / unsupported per agent; `task stop ID [--on PEER]` and `peers link stop JOB` stop a job by PID only (polite stop, grace, PID-guarded kill), keep its branch and worktree, refuse another station's job unless the owner orders it; `task status --on PEER` lists peer jobs | windows, linux |
| `fieldkit theme` | Readable screen colours: nine checked themes (default Warm Archival), fk theme picks one (Up/Down, Enter saves, Esc keeps), list shows them, audit fails any colour pair under 4.5 to 1 | windows, linux |
| `fieldkit thermal budget` | Is the computer cool and idle enough to start a new job? GO or WAIT with the reason; task start, the keeper's queue and every job start wait while it is hot or busy (Windows and Linux) | windows, linux |
| `fieldkit thermal sensors` | Every hardware sensor on one screen on Windows: CPU (with its source), fan, ACPI zones, battery, disks; the sensors-gorilla dashboard for the ThinkPad L15 | windows |
| `fieldkit timers` | Inventory of every place that kills, cancels, stops, takes over or archives AND reads a clock, with the proof or the run-time limit behind each; check fails when new code adds one with no row (slow is not stuck) | windows, linux |
| `fieldkit tinymodel dataset` | Training pairs for a tiny local model, from Fieldkit's finished jobs (brief -> report); failed jobs and anything the privacy scanner flags are held back (fk tiny.data) | windows, linux, darwin |
| `fieldkit kit tool-discipline-benchmark` | Measure whether a model respects the user's tool rules | windows, linux |
| `fieldkit uk-data` | UK open data on this computer (ONS postcodes, TfL stations, buses and PTAL, Ofcom broadband, area codes) - tables, find a postcode, place or code, get rows; read-only, every answer names its source table and publisher | windows, linux |
| `fieldkit undo` | One list of the last things you did, in plain words, and one command that reverses them (review, inbox, ideas, and the tools' own undos) | windows, linux |
| `fieldkit kit validate-json` | Check that every JSON file in a folder parses (UTF-8, BOM or UTF-16) | windows, linux |
| `fieldkit kit validate-pwsh` | Syntax-check every PowerShell script in a folder | windows, linux |
| `fieldkit ideas vision-check` | Vision check (fk vision) - does an idea or review item work AGAINST the project's own goal (adds a human step, an approval, a wait on a machine, a small fixed cap, a time-based kill, one vendor only, no alias)? Rules are data (fieldkit/ideas/vision_rules.yaml), the goal is read from the project; hits are a red warning in ideas add and the review, logged once, report-only | windows, linux |
| `fieldkit voice` | Voice alerts and the voice: on, off, mute, hook, doctor, install, say and clean | windows, linux, darwin |
| `fieldkit web download` | Download a URL to a new local file through Gorilla.Web (no decompression, never overwrites, prints bytes and SHA-256) | windows, linux |
| `fieldkit web fetch` | A web page as text: the HTTP reader first, Gorilla.Web (sandboxed QuickJS) or an installed headless browser (Chromium family dump-dom, Firefox 129+ over WebDriver BiDi, Safari) only when blocked or empty; throwaway profile, vendor channels off, nothing installed | windows, linux, darwin |
| `fieldkit web more` | Next slice of a long web page or search saved by Gorilla.Web, using its cursor without re-downloading | windows, linux |
| `fieldkit web search` | A web search: Gorilla.Web when installed (DuckDuckGo, Brave, Seznam and more), else Brave, Ecosia, Mojeek, Marginalia by plain HTTP or an installed browser; results as title, url, snippet | windows, linux, darwin |
| `fieldkit kit wifiradios` | Which wifi radios this computer has, what each really is, and which one is in use | windows, linux |
| `fieldkit win-kb find` | Search Microsoft's own Windows documentation (win32, drivers, Windows Server, PowerShell, WSL, Sysinternals) offline and get passages with the learn.microsoft.com address to cite | windows, linux |
| `fieldkit win-kb fix` | Apply a documented Windows fix (long paths, crash dumps, update peering, telemetry, print spooler) with preview, undo and verify | windows, linux |
| `fieldkit win-kb get` | Install the Microsoft Windows documentation index on this computer (download the verified pack, build it from the public repos, or index a folder you already have) | windows, linux |
| `fieldkit winadmin` | Every Windows admin and diagnostic command in one numbered menu (rows are data) | windows |
| `fieldkit kit windows-diagnostics` | Read-only Windows 11 checks and citation verification (run without arguments to list the scripts) | windows, linux |
| `fieldkit wintweak` | Every Windows and Windows 11 tweak as one tool: preview, apply, undo, verify, modules, fit, OEM check, Copilot, OneDrive, visual effects, services, update deferral, no automatic restart, app debloat, recommendations, Xbox services, Explorer and TextInputHost | windows |
| `fieldkit zero` | The agent net, the military way - 'Zero has been established': one net control station (Zero) for every agent session, an epoch that fences a second Zero out (split-brain refused), a 2IC for failover, check-ins on a lease (comms check / radio check), roll calls answered with a fixed sitrep, LATE / SILENT / MISSING stations on the PLAN.md Board and in the owner inbox, a dead cable revived, clocks compared, an append-only hash-chained net log with acked, retried messages; the command layer: orders per station (objective, ground, done), ground claims enforced by the PreToolUse hook (a write on another station's ground or outside its own is refused), drift and idle-without-done flagged by the scheduled check, a station idle asked why, Zero woken only by a NEW finding (the 2IC through the inbox when Zero is silent), orders carried across rotation. Also `fieldkit net VERB`; failover from any computer: depose on the owner's order, revoke a compromised computer, a succession order, a quorum-gated lease-expiry watchdog, health states, post-mortems, drills (docs/ZERO-FAILOVER.md). | windows, linux, darwin |

## Unchanged since v0.10.30 (281)

`fieldkit academic accessed` · `fieldkit academic brief` · `fieldkit academic build` · `fieldkit academic check` · `fieldkit academic countries` · `fieldkit academic dashes` · `fieldkit academic date` · `fieldkit academic extract` · `fieldkit academic finish` · `fieldkit academic init` · `fieldkit academic language` · `fieldkit academic local` · `fieldkit academic menu` · `fieldkit academic next` · `fieldkit academic plagiarism` · `fieldkit academic portfolio` · `fieldkit academic preflight` · `fieldkit academic record` · `fieldkit academic refs` · `fieldkit academic search` · `fieldkit academic setup` · `fieldkit academic shortcut` · `fieldkit academic structure` · `fieldkit academic style` · `fieldkit academic template` · `fieldkit academic types` · `fieldkit academic words` · `fieldkit accept` · `fieldkit admit` · `fieldkit agents` · `fieldkit antigravity check` · `fieldkit antigravity doors` · `fieldkit antigravity migrate-workflows` · `fieldkit app` · `fieldkit appcapture` · `fieldkit autoaccept` · `fieldkit autopilot` · `fieldkit build-harness build-run` · `fieldkit build-harness capture` · `fieldkit build-harness clip-check` · `fieldkit build-harness decode-test` · `fieldkit build-harness leakgate` · `fieldkit build-harness leakgate-ci` · `fieldkit build-harness leakgate-selftest` · `fieldkit build-harness pref-bisect` · `fieldkit build-harness profile-check` · `fieldkit build-harness release-roundtrip` · `fieldkit build-harness release-shots` · `fieldkit build-harness request` · `fieldkit repair brace-parity-check` · `fieldkit canary` · `fieldkit capture` · `catchup` · `fieldkit cmd` · `code-review` · `code-review-doctor` · `fieldkit compileonce` · `fieldkit cost firstcall` · `fieldkit repair cp1252-stdout-fix` · `fieldkit drift` · `fieldkit emerge` · `fieldkit escalate` · `fieldkit eta` · `fieldkit evidence check` · `fieldkit evidence fetch` · `fieldkit evidence import` · `fieldkit repair evidence-macho-extract` · `fieldkit evidence render` · `fieldkit evidence search` · `fieldkit evidence show` · `fieldkit evidence sources check` · `fieldkit evidence sources find` · `fieldkit evidence sources probe` · `fieldkit explain` · `fieldkit audio` · `fieldkit backup` · `fieldkit backup remind` · `fieldkit backup usb` · `fieldkit cookbook` · `fieldkit firefox` · `fieldkit firmware check` · `fieldkit gtk-theme check` · `fieldkit icons` · `fieldkit icons cache` · `fieldkit jobs` · `fieldkit leftovers` · `fieldkit mac` · `fieldkit macair` · `fieldkit.aliases` · `fieldkit friction` · `fieldkit github` · `fieldkit goal` · `fieldkit audit --format json` · `fieldkit pipeline run gorilla-opencode` · `fieldkit size --json` · `fieldkit size newest --json` · `fieldkit size apply --json` · `fieldkit size bench --json` · `fieldkit size compare --json` · `fieldkit size copy --json` · `fieldkit size dupes --json` · `fieldkit size empty --json` · `fieldkit size find --json` · `fieldkit size free --json` · `fieldkit size hash --json` · `fieldkit size move --json` · `fieldkit size profile --json` · `fieldkit size reparse --json` · `fieldkit size trash --json` · `fieldkit size types --json` · `fieldkit size undo --json` · `fieldkit size watch --json` · `gpudecode` · `fieldkit handoff` · `fieldkit handover` · `fieldkit capture project firefox` · `fieldkit capture project kernel` · `fieldkit capture project opencode` · `fieldkit harvest --find` · `hdmi-tv-wake` · `fieldkit heal-round` · `fieldkit hog` · `fieldkit hog churn` · `fieldkit hog consoles` · `fieldkit i18n` · `fieldkit ideas` · `fieldkit idle report` · `fieldkit inbox` · `fieldkit install preflight` · `install-ps1` · `install-sh` · `fieldkit install` · `fieldkit build-harness installer-test` · `fieldkit integration` · `inventory` · `fieldkit repair keep-both` · `fieldkit keeper tick` · `fieldkit laptop rules` · `fieldkit build-harness leakgate-runs` · `fieldkit lifecycle` · `linkcheck` · `fieldkit.core.longpath` · `fieldkit machine` · `fieldkit mandate` · `fieldkit mandate gate` · `fieldkit mandate install-hooks` · `fieldkit merge-driver` · `fieldkit ship train` · `fieldkit metrics` · `fieldkit repair missing-import-fix` · `model-eval` · `model-eval-grade` · `fieldkit models gguf` · `fieldkit models menu` · `fieldkit models remember` · `fieldkit models tune` · `fieldkit mutate` · `fieldkit net antenna` · `fieldkit net route` · `fieldkit network` · `fieldkit next` · `fieldkit build-harness night-pack` · `fieldkit observe` · `fieldkit once` · `fieldkit onestart` · `fieldkit orchestrate` · `fieldkit orchestrate job` · `fieldkit orchestrate load` · `fieldkit orchestrate offload` · `fieldkit orchestrate place` · `fieldkit orchestrate job session` · `fieldkit orchestrate split` · `fieldkit overhead` · `fieldkit parity` · `fieldkit parity os` · `fieldkit office form-bbox-check` · `fieldkit office fillable-check` · `fieldkit peers link` · `fieldkit peers link agents` · `fieldkit peers link find` · `fieldkit peers link heal` · `fieldkit peers link keepalive` · `fieldkit peers link probe` · `fieldkit peers link relay` · `fieldkit peers link rescue` · `fieldkit peers link restart` · `fieldkit peers link setup` · `fieldkit peers link startcheck` · `fieldkit peers link toolset` · `fieldkit peers link verify-start` · `fieldkit peers link watchdog` · `fieldkit peers list` · `fieldkit peers send` · `fieldkit peers wait` · `fieldkit permanence check` · `pfind` · `fieldkit repair pid-guarded-stop` · `fieldkit pins` · `fieldkit pipeline` · `fieldkit repair plan-row-insert` · `fieldkit.desk.platformcheck` · `fieldkit pool plan` · `fieldkit office pptx-chart-check` · `fieldkit office pptx-master-check` · `fieldkit office pptx-schema-verdict` · `fieldkit build-harness pref-conflicts` · `fieldkit prefix-diff` · `fieldkit.core.preflight` · `fieldkit prepare` · `fieldkit privacy scan` · `profilefix` · `fieldkit repair ps-compat-check` · `fieldkit repair pwsh-parent-chains` · `fieldkit repair pwsh-syntax-check` · `fieldkit pycache audit` · `fieldkit pycache compare` · `fieldkit pycache profile` · `fieldkit pycache warm` · `fieldkit pyliterals` · `fieldkit refcheck` · `fieldkit refusals` · `fieldkit regress` · `fieldkit release check` · `fieldkit build-harness release-publish` · `fieldkit release table` · `fieldkit release verify` · `fieldkit repro compare` · `fieldkit review` · `fieldkit.autopilot.room` · `fieldkit rotate` · `fieldkit route` · `fieldkit rules` · `fieldkit rules` · `fieldkit runbook` · `fieldkit scratch` · `searchfox` · `fieldkit sessions` · `fieldkit sessions tag` · `fieldkit ship` · `fieldkit shot` · `fieldkit shot` · `fieldkit shot speedtest` · `fieldkit shot verdict` · `fieldkit skills validate --strict` · `fieldkit skills package` · `fieldkit skills sets` · `fieldkit skills` · `fieldkit snapshot diff` · `fieldkit stranger` · `fieldkit survey` · `fieldkit ownership take-drive` · `fieldkit ownership take` · `fieldkit task` · `fieldkit teach` · `fieldkit telemetry` · `fieldkit terminal` · `fieldkit testcost` · `fieldkit thermal ensure` · `fieldkit thermal monitor` · `fieldkit thermal profile` · `thermal-profile-daemon` · `fieldkit tidy` · `fieldkit.autopilot.toolrouter` · `fieldkit tools external` · `fieldkit repair tpfan-config-verify` · `fieldkit.desk.trashmenu` · `fieldkit trim` · `fieldkit update` · `videokit` · `fieldkit wait` · `fieldkit web browsers` · `fieldkit web doctor` · `fieldkit webtest` · `fieldkit wifi card` · `fieldkit wifi channels` · `fieldkit wifi doctor` · `fieldkit wifi scan` · `fieldkit wifi upgrade` · `wintrace` · `fieldkit repair worktree-classify-recycle` · `fieldkit xzcheck`

## Why these tools exist (132 of 132 explained so far)

The problem each tool solves and the danger it covers, in plain words. The full explanation of any tool: `fieldkit explain TOOL`.

- **`fieldkit kit agent-sandbox`**: An agent you do not trust can touch any file you own. It protects against: Writes outside the job folder.
- **`fieldkit analytics`**: The same mistakes turned the checks on GitHub red for days, across many projects, and nobody counted them. Over a thousand failed runs sat on GitHub, each one a lesson that was never written down. It protects against: Repeated red builds, model money spent on failures already understood, and the GitHub rate limit being exhausted by many tools polling at once.
- **`fieldkit antigravity`**: One agent editor's sessions cannot be reached from outside without clicking in its window. It protects against: Manual relaying, injected instructions in replies and exposure to the open network.
- **`fieldkit antigravity`**: One coding agent's saved sessions and add-on skills pile up and slow every new conversation down. It protects against: Context bloat, forgotten stuck sessions and lost conversation history.
- **`fieldkit antigravity start-session`**: A new agent session normally has to be opened and filled in by hand. It protects against: Overlong sessions and lost context on restart.
- **`fieldkit kit black-gorilla-theme`**: Grey text on grey is hard to read. It protects against: Unreadable secondary text and invisible menu edges.
- **`fieldkit kit blast-radius`**: A rewrite can silently delete most of a file. It protects against: A careless overwrite by a person or a model.
- **`fieldkit brain`**: The owner's lessons and notes (the SECOND.BRAIN) were reachable only through a Linux shell launcher with a fixed home path, so nothing on Windows could search them. It protects against: Forgetting a lesson already paid for, losing the only copy when the index is rebuilt (the old index is kept and the new one is checked first), and installing a heavy vector library without being asked.
- **`fieldkit brain-lessons`**: Lessons the owner paid for in earlier mistakes sit as XML files that no one thinks to open at the moment they would help. It protects against: Repeating a known mistake, and lesson files that lose their cue fields or grow into long documents nobody reads.
- **`fieldkit brevity`**: Asking 18 sessions of about 500,000 tokens each for their status woke every one of them, about 9 million tokens for one question, and ending a finished session needed it woken again just to show a report. It protects against: Token bills from waking sessions for status, work lost by archiving a dirty session, and pushes or merges landing while the line is stopped.
- **`fieldkit bugreport`**: A person who finds a real bug in someone else's product rarely reports it, because filing well is a long chain of small steps. It protects against: a half-finished report, a leaked secret or personal detail, a lost original text, and a post made without your yes
- **`fieldkit build-harness`**: The Firefox build harness had about a hundred separate tool cards, one for each step (start, status, next, submit, leak gate, release page and so on). A person or a small model had to find the right one among hundreds of tools. It protects against: lost tools, duplicate cards, and a model picking the wrong near-copy; every old name keeps working
- **`fieldkit capture clean --json`**: Captured scratch material piles up and some of it should not be kept. It protects against: Disk growth and lingering sensitive leftovers.
- **`fieldkit capture slate`**: Agents leave scripts scattered in many folders that nobody knows about. It protects against: Forgotten scripts lying around the computer.
- **`fieldkit cards distill`**: One person builds hundreds of small tools over months, and nobody can tell which are general, which are private and which are copies or dead. It protects against: Publishing personal data, publishing duplicates, and losing good tools in a private folder.
- **`fieldkit ci`**: Each pull request ran about 200 checks and edited the same few files as every other, so merges waited and conflicted. Test runs split over several machines are also unbalanced if nobody knows how long each test takes. It protects against: Slow merges, conflicts between unrelated changes, uneven test runs and a broken main nobody sees.
- **`fieldkit kit citation-fixer`**: A cited source points to a folder only the author has. It protects against: Sources nobody else can open.
- **`fieldkit capture audit`**: Before starting fresh, you need to know what old material is still lying about. It protects against: Contamination from leftovers of earlier work.
- **`fieldkit cost`**: AI usage adds up across many sessions and the total is a surprise at the end of the month. It protects against: Unnoticed overspending and not knowing which job caused it.
- **`debian-kernel-project`**: Custom kernel patches and settings are easy to lose track of between builds. It protects against: The risk of unrecorded kernel changes.
- **`fieldkit default-terminal`**: On Windows every command window opened in the old console, and long reports became a wall of text. It protects against: Unreadable output, and a setting changed behind the user's back.
- **`fieldkit dispatch`**: Fifteen to twenty sessions each merged their own PRs. Every merge made every other PR out of date, so each one updated and ran its whole CI again. The GitHub budget ran out, main went red, and PRs waited for hours. It protects against: BEHIND cascades (one merge restarting every other PR's CI), the GitHub REST and CI-token limits, oversubscribed runners, and one broken PR blocking every other one.
- **`fieldkit docs`**: Writing documents for a reader who has never opened a terminal is slow and each writer does it differently. It protects against: Documents that skip the plain-language version, use banned phrases, or lack the agreed structure.
- **`fieldkit doctor`**: A new computer lacks things Fieldkit needs, and the errors do not say which. It protects against: Failed installs from missing software.
- **`dual-track`**: Documentation written only for developers shuts out everyone else, and documentation written only for beginners leaves developers without the details. It protects against: Documents that only one kind of reader can use, and documents that drift from the code they describe.
- **`fieldkit kit duplicate-report --action report`**: The same file gets saved many times under different names. It protects against: Wasted space and edits to the wrong copy.
- **`fieldkit kit elevate`**: An agent cannot and must not give itself admin rights. It protects against: Hidden admin actions and endless babysitting.
- **`fieldkit kit env-bootstrap`**: A new computer lacks the small programs scripts expect. It protects against: Failures halfway through a job.
- **`fieldkit exam`**: Which model is good enough for a task is guessed, so a cheap model is trusted too early or an expensive one is used for nothing. It protects against: Trusting a model that has not shown it can do the job, and comparing models on different tasks.
- **`fieldkit kit fan-installer`**: Installing a fan driver by hand is easy to get wrong. It protects against: A half-installed fan driver left behind.
- **`fieldkit ff-ftl-repair`**: Renaming a product can damage translation files in small, hard to see ways. It protects against: Doubled or broken interface text.
- **`fieldkit ff-lesson-preflight`**: Mistakes that cost a whole build once tend to return in the next version. It protects against: The risk of repeating past build failures.
- **`fieldkit ff-manifest-verify`**: It is hard to be sure a source folder matches a saved snapshot. It protects against: Missing or silently altered source files.
- **`fieldkit cv`**: A job application can be rejected for avoidable mistakes in the document. It protects against: Common mistakes that sink applications.
- **`fieldkit find`**: With hundreds of tools, nobody can remember the name of the one they need. It protects against: Reinvented scripts and unused tools.
- **`fieldkit firefox oneshot`**: Many small scripts each changed one thing in the Firefox source, so nobody could see what a script would do, or take its change back, without running it and hoping. It protects against: Blind edits to source files, changes lost without anyone noticing after an update, and old scripts being forgotten when they are replaced.
- **`fieldkit kit firefox-scripts`**: A Firefox patch set needs many small checks that live in nobody's memory. It protects against: Privacy claims that nobody ever tested.
- **`fieldkit fit`**: A new user installs Fieldkit and sees hundreds of tools, with no idea which of them fit the work they do on this computer. It protects against: Wasted hours on problems a ready tool already solves, and running tools that do not fit the machine.
- **`fieldkit gh`**: On 2026-12-12 the whole queue slowed down and nobody could see why. GitHub lets only so many jobs run at once (21 Linux, 20 Windows, 5 macOS on this plan) and the rest wait. To learn that, a person or a model had to open each repository page by page, and a model that cannot see a wait tends to call it a failure and cancel or restart work. It protects against: mistaking a queue for a failure, cancelling or re-running work that is only waiting, many sessions burning the API rate limit on the same question, and a red main branch going unseen.
- **`fieldkit kit gohang`**: A hanging test stops the whole run without saying where. It protects against: Silent hangs in a test run.
- **`fieldkit size recycle --json`**: Deleting is permanent, but moving a folder into a bin frees no space, so small computers fill up on long runs. Owner, 2026-12-11, on a git worktree whose work is safe on GitHub - "Yes, delete directly". It protects against: Permanent loss of files through a mistaken or automated delete; full disks on small machines; two jobs flooding Windows Explorer at once; Windows silently destroying an item too big for the bin.
- **`fieldkit kit gpnh-bench`**: A hub that works with one phone can fail with ten. It protects against: Releasing a hub that was never loaded.
- **`fieldkit harvest discover`**: Every coding agent keeps its history somewhere else, and a fixed list of folders always misses some. It protects against: An agent silently left out of the lessons and the tools.
- **`fieldkit hdmi`**: A television on an HDMI cable stays black or not found, and it is hard to tell why. It protects against: A stuck screen connection that otherwise needs a reboot.
- **`fieldkit kit hdmi-harness`**: A TV on a cable often shows nothing and gives no reason. It protects against: Guesswork repairs to the screen setup.
- **`fieldkit hog budget`**: A helper that runs in the background for every session quietly grew to 570 MB, and 85 of them ate 46 GB. A big computer hid it. A 4 GB laptop would have frozen. It protects against: A hook or background loop that is too big, runs twice, or never ends.
- **`fieldkit.hookd.switch`**: A safety check runs before every action an agent takes, and starting it fresh each time is slow. It protects against: Slow safety checks and the temptation to remove them.
- **`fieldkit hub`**: The AI sessions coordinated by writing to a shared log and by waking each other with whole messages. Every wake made a large session read its whole conversation again, and a day of coordination cost millions of tokens. It protects against: Token bills from waking whole sessions, messages lost because a session was asleep, one session pretending to be another or to be ZERO (every request is signed with the net's key), and outsiders on the wifi (the agents' net listens on this computer and the cable only, never the wifi; no cloud, no telemetry).
- **`fieldkit image`**: Offline image inspection, compression, comparison, OCR and privacy redaction were split across six separate cards. It protects against: Oversized screenshots, visual regressions and leaking personal text inside published images.
- **`fieldkit installed`**: The command you type can run an old copy of Fieldkit although fixes were already published. It protects against: Running stale code after a fix.
- **`fieldkit models jobmodel`**: One 30-day permission for the big model turned every job into a big-model job, because six places each chose the model. For a person whose whole month is twenty dollars a wrong default is ruin. It protects against: A surprise bill from a grant used as a default, an unattended job that waits on a question, and a broken file that silently picks a dearer model.
- **`fieldkit kernel-preflight`**: A small mistake in a kernel build script shows up only after a long compile. It protects against: Kernel builds wasted on small script mistakes.
- **`fieldkit kerneltweak`**: Separate scripts wrote settings and changed driver files into the kernel source (the core of Linux), with no common way to look first, take the change back or check it is still there. It protects against: Wrong or forgotten build settings, patched files overwritten with no way back, and old script names that stop working after a cleanup.
- **`fieldkit kpi`**: The goal is 2000 merges a day, fully autonomous, and nobody was told when the pace fell or whose job it was to fix it. It protects against: silent slowdowns, alarms nobody owns, alarms repeated every pass, and a number that reads green only because it could not be read
- **`fieldkit laptop`**: Laptop hardware checks and fixes (CPU throttling, alert speech, Windows sound, volume, NVIDIA Control Panel) were split across separate cards. It protects against: Firmware CPU throttling (BD PROCHOT), silent Windows speakers, and missing GPU control panels.
- **`fieldkit lessons add`**: Sessions working in their own copy of the project (a worktree) were told to write down their mistakes in the shared folder, but the agent app refused that write, so almost nobody's lessons were kept. It protects against: Lessons lost because one agent's editor is fenced into its own folder.
- **`fieldkit lessons check`**: The same CI failure was diagnosed again and again by different sessions, and nothing made sure it got a check that stops it. It protects against: Repeat failures with no guard, and lessons kept only in a session's memory.
- **`fieldkit lessons collect`**: Lessons ended up in several places (the shared folder, and the notes folders sessions fell back to), so no one saw them all. It protects against: Lessons hidden in a folder nobody reads.
- **`fieldkit lex find`**: Legal questions are often answered from memory or unreliable websites. It protects against: The risk of invented or misquoted law.
- **`fieldkit lex get`**: The law library has to be on the computer before it can be searched privately. It protects against: Private legal questions leaking through online searches.
- **`fieldkit lex silence`**: Official replies often answer easier questions and quietly ignore the hard ones. It protects against: The risk of evasive replies going unchallenged.
- **`fieldkit mandate inbox`**: In a run that goes on all night or for months, small questions pile up in the owner's inbox (add a required check, a pointer line, a model from the agreed list) and the run waits for a person who is asleep. It protects against: A run stalled on routine questions, approvals with no record, and a session stretching a routine approval into a dangerous one such as weakening a guard, touching a secret, moving a tag, deleting runs or spending money.
- **`fieldkit many`**: Starting one program per file opens hundreds of windows or processes and can freeze the computer. It protects against: Process storms, window floods and overloading the computer.
- **`fieldkit kit markdir-ignore`**: Huge folders slow every search and drown the results. It protects against: Search tools reading folders nobody wants.
- **`fieldkit mcp`**: Serving, probing, calling remote MCP servers and evaluating them were spread across separate commands. It protects against: Broken MCP handshakes, oversized tool schemas, and installing untrusted remote MCP servers permanently.
- **`fieldkit models`**: Model choices, client model IDs, subagent pins and local LM Studio logs were scattered across separate commands. It protects against: Unplanned model spend, broken client model catalogs and unexplained local model slowdowns.
- **`fieldkit models bench`**: A local AI model runs slowly with the wrong settings, and the right ones differ on every computer. It protects against: Wasted time from poorly tuned local models.
- **`fieldkit models preset`**: A local model program has over a hundred settings, and one wrong value can ruin the result. It protects against: Invalid or misspelled model settings.
- **`fieldkit models profile`**: Which model does which job, and what it costs, was scattered over six files and a standing question, so the owner was asked again and again "the big model for the jobs?" and a model could not see at a glance what is cheap and what is ruinous. It protects against: A surprise bill from a model left running, a time-critical job starved on a small model, a question that blocks an unattended run, and a price that went stale without anyone noticing.
- **`fieldkit models scorecard`**: Nobody could say what a finished job really costs when it starts on one model or another, so the model for the next job was picked by habit or by how often it succeeds at once, which hides what the retries cost. It protects against: Model choice by guesswork or by first-try success alone, and numbers invented for cells that have no data.
- **`fieldkit kit msdocs`**: Reading the same web pages again costs data and needs a connection. It protects against: Working from memory because the page is unreachable.
- **`fieldkit kit nettriage`**: A computer with two connections can use the dead one. It protects against: Hours spent fixing the wrong thing.
- **`fieldkit office`**: Working with office documents normally needs paid programs or uploading files to a website. It protects against: Leaking documents to online services and sending broken files. Check mode: Sending someone a file that is corrupt.
- **`fieldkit override`**: A Fieldkit gate with a bug refused, again and again, archives the owner had approved. Other gates looped or blocked real work. A run of months with nobody at the keyboard stopped dead behind one badly written check. It protects against: Long runs stuck behind a broken workflow gate, the same gate failing for weeks unseen, and a model leaning on the override (more than 5 uses of one gate a day, or more than 3 sessions, raise one item for Zero).
- **`fieldkit peers ear`**: Each session listened for its own messages only while it was running, so notes that came in while sessions were idle reached nobody. It protects against: Silent deafness after a crash or a reboot, and notes waiting for a person to notice.
- **`fieldkit peers link connect`**: Pairing two computers involves many manual steps on both sides. It protects against: The risk of half-configured links.
- **`fieldkit peers link inbox`**: Messages from the other computer pile up and old ones hide new ones. It protects against: The risk of missed or re-read notes.
- **`fieldkit peers shot`**: You cannot see what a remote screen shows, and a sleeping display gives an empty picture. It protects against: Guessing the state of a screen nobody is looking at.
- **`fieldkit peers try`**: Trying a new program build on another computer took a long hand-made series of commands. It protects against: Touching live sessions and forgetting a step.
- **`fieldkit peers type`**: Another session's program has no door except its window, and a remote computer drops typed keys silently when a permission is missing. It protects against: Silent dropped keystrokes and Enter on text that never arrived.
- **`fieldkit peers unread`**: Notes between the computers and between sessions were stored and then forgotten. A note could sit for an hour with nobody reading it, and the sender was only told "ok". It protects against: Lost requests, sessions finishing or being archived with questions left unanswered, and the owner acting as the only reminder.
- **`fieldkit plan`**: A long project plan is hard to read and its real position is unclear. It started with 57 rows and had 188 two days later, and nobody could see that rows were added faster than they were finished. It protects against: Working on the wrong item, and a plan that never finishes because its total keeps growing.
- **`fieldkit portable`**: Most of what makes Fieldkit safe (hooks, skills, rules files, subagent settings, the keeper timer) was set up by hand on the owner's laptop; a stranger who downloads the code may get none of it. It protects against: a public install that is only code, a hook set that exists on one computer, an update that silently leaves a new guard out, and a guard that is present but never fires
- **`fieldkit power`**: The owner orders a laptop switched off or put to sleep, and no agent has a safe way to do it, least of all on the other computer. It protects against: Lost power orders, and a sender smuggling an arbitrary command in as a "power" request.
- **`fieldkit powertoys profile`**: PowerToys was installed but every one of its tools was left at the factory setting, so nobody got the help it can give, and turning modules on by hand in its settings window is slow and confusing. It protects against: A change nobody can see or reverse. Nothing is written without --apply, the old settings are copied first, the file is read back after the write, and undo restores it byte for byte.
- **`fieldkit kit preflight-backup`**: Changes are made to files that have no recent copy. It protects against: Losing work to a change with no way back.
- **`fieldkit project`**: A lay user or a tired developer starts a project and never writes down what it is for, so every agent guesses and the vision guard has nothing to check work against. It protects against: starting without a goal, agents guessing the purpose, missing licence, security and contribution files, and a vision draft being taken as confirmed.
- **`fieldkit kit prompt-audit`**: Instruction files grow, repeat themselves and disagree. It protects against: Paying for rules that cancel each other.
- **`fieldkit kit prompt-tokens`**: Models charge by tokens, not by words. It protects against: Surprise bills and overfull requests.
- **`fieldkit cards rationale`**: A list of tools that says what each one does, but never why it is there, leaves a newcomer guessing which ones matter and what danger each one covers. It protects against: Tools that nobody outside their author can understand, and new tools merged without an explanation.
- **`fieldkit recyclebin`**: The Windows Recycle Bin does not let you peek inside a file before restoring it. It protects against: Wrong restores and accidental permanent deletion.
- **`fieldkit release`**: A release has many stages (version check, page, checksums, publish) and it is easy to skip one or mismatch versions. It protects against: Skipped release stages, version mismatches, and unverified public releases.
- **`rental-inventory-photos`**: Someone who cannot type long text (ADHD, an older person with arthritis in their fingers) still has to answer a letting or estate agency inventory report with dozens of photos and one comment per item, or lose part of the deposit. The agent does the whole rental inventory for them. Proven 2026-10-12 - 136 photos sorted by report item, one factual comment per item, 106 uploaded through a browser extension the agent drives, the clerk email drafted. It protects against: A missing or mislabeled evidence photo, a comment that blames a cause nobody can prove, and a signed-in browser profile left behind on the computer after the job (the finish step reports it and the owner signs out, or it goes to the Recycle Bin after a yes).
- **`fieldkit roundup`**: A coordinator messaged nine sessions for status reports. Each one re-read its whole conversation, and a fifth of the five-hour usage limit was gone, while idle sessions had cost nothing. It protects against: Runaway message storms between many sessions on several devices, hidden overrides, and agents granting themselves exceptions.
- **`fieldkit.lifecycle.screenguard`**: A helper program can take over the screen and mouse while the owner is working on it. It protects against: Computer-use taking the screen while the owner is at the keyboard.
- **`fieldkit send`**: Twelve different commands send messages between sessions and computers, each with its own flags, and even Zero picked the wrong one four times in a row. It protects against: a message lost because the sender guessed the wrong command, flag or route
- **`sensors-gorilla`**: Temperatures and fan speeds on Linux are scattered across obscure system files. It protects against: Unnoticed overheating or failing hardware.
- **`fieldkit agent-sessions control`**: Open AI sessions pile up on several computers, some hidden, some forgotten, and each agent has its own way (or none) to close, pause or clear one. It protects against: Killing the wrong process (only a process proven to hold the session id, and its children, is touched), acting on Zero's own seat, and acting on age or silence alone.
- **`fieldkit sessions hidden`**: Some sessions run or wait invisibly, with no title or no record, and nobody thinks to close them. It protects against: Invisible resource use and stuck sessions.
- **`fieldkit ship preflight`**: The same small mistakes (a command missing from a list, a stale generated file, a syntax error) turned CI red again and again, and each one cost 30 to 60 minutes of runners before anyone saw it. It protects against: Known CI mistakes coming back, and red runs that eat the shared GitHub runner and API budget.
- **`fieldkit signin`**: Switching a coding agent to a free account means knowing each agent's own login command, in English. It protects against: Keys typed into the wrong place and agents left on a paid account by mistake.
- **`fieldkit sitrep`**: AI helpers report the way they were trained, in shapes the owner cannot see or check, so finished and unfinished work look the same. It protects against: Missing or vague reports, work marked done without proof, and sessions that finish while their job folder still says something out of date.
- **`fieldkit size-dupfuncs`**: The same function copied into several files gets fixed in one place and not the others. It protects against: Copy-and-paste drift and unused twins.
- **`fieldkit software`**: Finding out whether a program is installed works differently on every system (dpkg, rpm, winget, Homebrew, the Applications folder), so people and small models guess a command, get it wrong, and conclude a program is missing when it is not. It protects against: Wrong "not installed" answers, rules and hooks silently missing for a detected agent, and a model choosing a system command it cannot check.
- **`fieldkit kit sweep-encoding`**: Text saved with the wrong encoding shows strange symbols. It protects against: Publishing text a reader cannot read.
- **`fieldkit sync`**: Two computers that both run the harness drift apart, and each ends up with fixes the other never got. It protects against: Machines running stale or untested code, and local changes being overwritten by an update.
- **`fieldkit ownership install-helper`**: Taking ownership of a file needs a yes on a Windows prompt. With nobody at the computer for months, the job would hang or fail. It protects against: Stalls without a person, and abuse of the helper, because it acts only on the approved list and refuses a changed list.
- **`fieldkit task adapters`**: A job started on the other computer could not be stopped from here. Stopping one meant finding its process by hand, and the way to stop it was written for one coding agent only, while jobs run on many. It protects against: Jobs that cannot be recalled, a stop that kills the wrong process (stopped by name or by a reused PID), one station stopping another station's work, and a new agent arriving without a way to stop it.
- **`fieldkit theme`**: Screens that are a grey wall of text are hard to read and hard to focus on, most of all for people with ADHD, autism, dyslexia, photosensitivity or epilepsy. It protects against: Unreadable colour pairs, blinking, screens wiped on every key, colour with no plain-text path, and a model that cannot drive a menu without a terminal.
- **`fieldkit thermal budget`**: On 2026-12-11 the laptop reached 75 degrees while several agent sessions ran at once. A normal laptop has no aggressive fan control, so the programs must not use the processor in bursts that heat it. It protects against: Heat bursts when many jobs start together, and a flicker of start-wait-start at the edge of the limit.
- **`fieldkit thermal sensors`**: The sensor dashboard (sensors-gorilla) existed only on the Linux laptop; on the Windows laptop there was no single place to see temperatures, fan, battery and disks. It protects against: Missing overheating or a failing disk on the Windows laptop because nothing showed it.
- **`fieldkit timers`**: The keeper cancelled every CI run older than 30 minutes, queued ones included. With about 20 pull requests sharing the runners, every run went to the back of the queue and read as red. A rule that looks sensible on one PR wrecks a run of months with hundreds of PRs. It protects against: A watchdog, hook, lease or lock that stops, cancels, takes over or archives something on elapsed time or silence alone; a new one added later without anyone noticing.
- **`fieldkit tinymodel dataset`**: Routine harness work needs a paid model even when the job is the same steps done many times before. It protects against: Secrets or personal paths ending up in training data; learning from failed work.
- **`fieldkit kit tool-discipline-benchmark`**: Some models run searches when the user only said hello. It protects against: Choosing a model that acts without being asked.
- **`fieldkit uk-data`**: Open UK data (postcodes, stations, buses, broadband, area codes) sits in one 2.8 GB file that nobody can read without knowing SQL and 447 table names. It protects against: Guessing, an answer with no source, and an accidental change to the data (the file is opened read-only).
- **`fieldkit undo`**: A person acts fast, picks an option in the review or the inbox, then reads and sees the mistake. Nothing could take it back in one place. It protects against: Impulsive choices that cannot be reversed, and a model undoing a decision that belongs to the owner.
- **`fieldkit kit validate-json`**: One missing comma makes a settings file unreadable. It protects against: Shipping a settings file no program can read.
- **`fieldkit kit validate-pwsh`**: A script with a typing mistake fails only when it runs. It protects against: Starting a script that cannot finish.
- **`fieldkit ideas vision-check`**: An eager helper can park an idea only because it sounds like what the owner said, although it puts a person or a brake back into a run that should go on alone. It protects against: Approvals, waits on a machine that is off, small fixed caps, kills on a timer, one-vendor lock-in and long commands with no short name sneaking into the plan.
- **`fieldkit voice`**: The built-in speech on Linux often sounds so robotic that warnings are ignored. It protects against: Spoken warnings that nobody can understand.
- **`fieldkit web download`**: A download can overwrite a file or arrive damaged without anyone noticing. It protects against: Overwritten files and unverified downloads.
- **`fieldkit web fetch`**: Web pages are full of clutter that is expensive for a model to read, and some need scripts to show. It protects against: Wasted context and unreadable pages.
- **`fieldkit web more`**: Very long pages cannot be read all at once without flooding the conversation. It protects against: Context overload and repeat downloads.
- **`fieldkit web search`**: Built-in search tools may be unavailable, tracked or tied to one provider. It protects against: Guessing facts and dependence on one search provider.
- **`fieldkit kit wifiradios`**: The system names a wifi adapter after a generic driver. It protects against: Using or removing the wrong radio.
- **`fieldkit win-kb find`**: Searching the web for Windows problems returns forum guesses and unsafe advice. It protects against: Bad advice and needing internet to troubleshoot.
- **`fieldkit win-kb fix`**: Fixes found online for Windows problems often lack a way back and may be outdated. It protects against: Unsafe and irreversible repair attempts.
- **`fieldkit win-kb get`**: The offline Windows documentation must first be put on the computer safely. It protects against: Corrupt or incomplete reference material.
- **`fieldkit winadmin`**: Windows admin and diagnostic scripts are scattered; nobody remembers which one to run. It protects against: Running an unknown or unpreviewed script on a Windows computer.
- **`fieldkit kit windows-diagnostics`**: Windows settings change quietly and nobody can see why it slowed down. It protects against: Changing a setting before knowing the cause.
- **`fieldkit wintweak`**: Old tweak scripts change Windows without preview, record or way back. It protects against: Irreversible and unverifiable system changes.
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

Version 0.11.1 collects the fixes merged between `v0.10.30` (3 December 2026) and 19 December 2026, about 880 pull requests. The fixes come from 16 days of unattended runs. Each fix ships with a test. Scope: job lifecycle (stop only on proof, queue instead of drop), thermal and Windows Update restart protection (`fk update-no-restart`), one model decision per job (`jobmodel.decide`, difficulty normal, hard or extreme), short `fk` aliases with `fk man` pages, an action journal behind `fk undo`, report templates in seven languages, multi-agent adapters, the `fk portable` completeness check, and test selection on pull requests. The release gate itself gains two fixes: `cmd_audio`, `cmd_searchfox` and `cmd_dual_track` import `fkproc` locally, and `osparity.check` builds the platform index from the cards when the git-ignored `platform_index.json` is absent. The integration check gains the change kind `packages_lost_card` and the card field `packages:`. Tag `v0.11.0` exists but is not published: its page was over GitHub's 125,000-character release body limit, and a tag never moves, so `v0.11.1` carries the same release with the page fix.

### Known alternatives considered

For the 12 packages that lost their card in card merges (14 to 17 December), one job re-added the old cards. That undoes the approved merges: `tests/test_merge_plan.py` and `tests/test_merge_sessions.py` assert the old ids are gone. The release instead lets the absorbing card own the package through `packages:`.

### Architecture impact

Card schema: a card can list extra packages it owns in `packages:`. Integration check: `check_package_card` accepts that list, and `changed_names` re-checks a package whose card a change removes. Job model: `jobmodel.decide` is the single place that chooses the model; a standing permission raises the ceiling only.

### Toolchain

```
Python 3.11 or newer; no compiled parts in the core. Build and release: `fieldkit emerge run fieldkit --mode release --var tag=v0.11.1`, then `fieldkit ship gh-release v0.11.1`.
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
| ``pyproject.toml`, `fieldkit/__init__.py`` | modified | Version `0.10.30` | Version `0.11.1` |
| ``fieldkit/gdocs/releasepage.py`` | modified | The page lists every tool with a row and a reason: 180,000 characters for 413 tools, and GitHub refuses the release body (HTTP 422, over 125,000) after the tag is pushed | With `--since` the previous tag, only new or changed tools keep a row and a reason; the others are named in one line; `check` refuses a page over 125,000 characters before the tag |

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
# Expected: The tag `v0.11.1` is listed by `git tag -l v0.11.1`
# install
git checkout v0.11.1
# Expected: `HEAD is now at` the `v0.11.1` commit
# verify
python -m fieldkit --version
# Expected: `0.11.1`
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
