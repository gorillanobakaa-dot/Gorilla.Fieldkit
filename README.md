# Fieldkit

<!-- WHO-THIS-IS-FOR -->

# The first AI harness built for neurodivergent people.

## The safety net under your AI.

Fieldkit is a harness: the working layer your AI runs on. Your AI, a large one in the cloud or a small one on your
own laptop, does the work through it, quietly, in the background. The harness makes it work the same careful way
every time: it checks results, undoes mistakes and asks before anything risky. You say what you need in plain
words. You never have to open a terminal.

**And when you want control, you have all of it.** Every part of the harness also answers to you from the
terminal, with no AI at all. That is your choice, never a requirement, and no other harness we found offers it.

### For people with ADHD, autism, dyslexia or bipolar disorder, people with no IT background, and people with no money. We looked, and nothing else like it exists.

Other AI "harnesses" (the layer that tells an AI agent how to work) are mostly **a rules file, a few skills and a
connection to a paid cloud AI that bills you for every word.** The neurodivergent add-ons we found are the same
thing: one more instructions file that changes how the AI *talks*, not what it can *do*.

**Fieldkit is different in kind.** It is close to an operating system on top of your operating system:

- **413 real, tested tools**, not instructions. Each one does the same thing every time and checks its own result.
- **Built around how your brain works:** result first, one short screen, one next step, plain words, your own
  colours, a short name for every command, and a manual that works offline.
- **Free and offline.** It runs with a small AI model on your own laptop, or with no AI at all. No account,
  no subscription, no bill that grows while you sleep.
- **Made for old laptops.** If it does not run on a 2010 budget laptop with 4 GB of memory, we treat it as a bug.

*Checked in December 2026 across agent harnesses, local agent apps and neurodivergent AI add-ons. If you know of
something like it, tell us: we would rather be corrected than wrong.*

## Computers were built by engineers, for engineers. Fieldkit is for everyone they left out.

AI is meant to help everybody. In practice it is built by people with deep engineering backgrounds, for people
who think like them. The manuals assume you already know. The error messages make you feel stupid. The good tools
cost money every time you use them. If your brain works differently, if you never studied IT, or if your wallet
is thin, the door is closed before you reach it.

**Fieldkit holds that door open.** It is a free harness: tested scripts do the hard, boring, exact parts of computer
work, so the AI on your own laptop (or you, when you want to) only has to pick the right tool.

### Who this is for

- **You find it hard to focus (ADD, ADHD).** Every screen gives you the result first, on one short page,
  then one next step. Nothing to keep in your head.
- **You are autistic or dyslexic, or you do not speak.** Literal words, short sentences, one layout on every
  screen, colours you choose (`fk theme`). You can type everything; no voice needed.
- **You live with bipolar disorder.** Every decision Fieldkit asks of you comes with its story and whether it can
  be undone, so nothing is left hanging.
- **You never studied IT.** Say what you want in your own
  words, `fk what my laptop is too hot`, and it finds the tool. Every short command prints the full command
  before it runs.
- **You have little or no money.** Free forever. No account, no card, no
  subscription. It works offline with a small free AI model on your own laptop, or with no AI at all.
- **Your computer is old.** It is designed for a 2010 budget laptop: two slow cores, 2 to 4 GB of memory, a slow
  disk, a dusty fan. If it does not run there, we treat it as a bug.
- **English is not your first language.** Plain words, short sentences, every technical term explained the first
  time it appears. Reports and review screens also speak German, French, Spanish, Portuguese, Italian
  and Romanian (`--lang de`).

### Our promise

> A gorilla in a cage is not short of strength or intelligence. It is held back by the bars around it.

For most people the bars are jargon and assumed experience. Our rule is simple: **if a person cannot understand
it, it is not finished.** A feature without a plain explanation is a feature that is not done.

**Honestly:** today the part of Fieldkit you can see and steer yourself is the terminal: there are no buttons to
click yet. And it still has rough edges. When someone hits one (a
screen with no way forward, a page that says nothing useful), we treat it as a defect and fix it, not as the
user's fault.

<!-- DEMO -->
<p align="center"><img src="docs/demo/fieldkit-demo.svg" width="683" alt="A 30-second terminal demo. First, 'fk what my laptop is too hot' lists the matching tool. Then 'fk inbox' shows one list: arrow keys move, Enter opens an item, a key answers it. Last, 'fk theme' shows the colour choices. Every step has a plain-words caption."></p>
<p align="center"><sub>Still picture for readers that cannot animate: <a href="docs/demo/fieldkit-demo-still.svg">first screen</a>. Rebuild: <code>python -m fieldkit.demosvg</code>.</sub></p>
<!-- /DEMO -->

### Your first three commands

```sh
fk                              # everything you can do, in plain words
fk what my laptop is too hot    # say what you want; Fieldkit finds the tool
fk inbox                        # everything that waits for you, in one list
```

The full story, with the numbers: [who it is for and why](docs/VISION.md), [the philosophy in one page](PHILOSOPHY.md), and [why Fieldkit exists: the research behind each design choice](docs/research/WHY-FIELDKIT-EXISTS.md).

<!-- /WHO-THIS-IS-FOR -->

[![tests](https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/actions/workflows/tests.yml/badge.svg)](https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/actions/workflows/tests.yml)

**The model is a small part of the job. The tools around it decide whether the job gets done.**
Fieldkit is those tools: deterministic Python that does the same thing every time, checks
its own result, and answers in plain JSON. The model only has to choose the right tool.

> Measured on one ordinary laptop (Intel i7-1255U, LM Studio): the same small model, Gemma,
> got **one of five** tasks right with basic tools and **five of five** with Fieldkit, in
> about half the time and with fewer tokens. Five tasks is a small test; run it on your own
> model with `fieldkit exam`.


## Fieldkit at a glance

**Fieldkit is the harness your AI helpers work in: it runs, builds, ships and guards work on your own computers, unseen. One command line gives you control of all of it, when you want it.**

### How it learns from a mistake

A mistake is written down, fixed at the source with a test, turned into a rule and a checklist step, and shipped in the next release. It is a harness that keeps what was learned, not a model that trains itself: [docs/LEARNING-LOOP.md](docs/LEARNING-LOOP.md) (also in es, it, pt, ro).

### Why it exists

- **One command builds a product, unattended.** You start it and walk away.
- **Models run only when something fails.** Scripts do the routine work. A fix a model finds becomes a script.
- **Offline first.** Your own laptop does the work. No account and no cloud service are required.
- **Windows and Linux, side by side.** CI tests the tools on both.
- **Private by default.** No telemetry, no analytics, no crash pings. A privacy scan runs before every push.

### What is in the box

Counted on 2026-12-01: 596 registered tools in 58 groups, 26 build recipes, 38 skills, and 28 published releases.

| Area | What it does for you | Start with |
|---|---|---|
| Builds | Every build, compile and package runs as a checked recipe, stage by stage. | `fieldkit emerge list` |
| Shipping to GitHub | Push, pull request, merge on green CI, tags and releases, all through one gate. | `fk push` |
| Agent harness | Sessions, hand-overs, a coordinator ("Zero"), and notes between computers. | `fieldkit zero` |
| Guards and the tool router | Hooks stop risky actions and point the AI at the right tool instead. | `fieldkit guard -- CMD` |
| Audits | Requests, CI, claims, git and more, checked in one run. | `fk audit` |
| Finding your way | Short names, a plain-words search, offline manual pages, Tab completion. | `fk`, `fk what WORDS` |
| Owner inbox and review | Everything that waits for you, answered once, in one list. | `fk review` |
| Hardware | Fan control, temperature sensors, a thermal brake during long builds. | `fieldkit tools find fan` |
| Disk space | Find files, measure space, and recycle instead of deleting. | `fk rm PATH` |
| Privacy | Scan a repository for names, secrets and personal data before publishing. | `fk privacy` |
| Office documents | Read, create, check, scrub and safely send Word, PDF and PowerPoint files. | `fieldkit office deliver FILE` |
| Academic and career | Help for students and job seekers, built on the same checked tools. | `fieldkit tools find academic` |
| Other computers | A direct cable link to a Linux laptop, SSH to a Mac, peer health checks. | `fieldkit peers` |
| Network and Wi-Fi | Channel survey, network benchmarks, connection checks. | `fieldkit tools find wifi` |
| The browser build | The Gorilla Firefox port, build, install proof, and a leak gate. | `fieldkit emerge plan firefox-windows` |
| Measure your model | An exam that scores your own AI model with and without Fieldkit. | `fieldkit exam` |

### See it

The waiting list: everything only you can decide, in one place, one line of reason each.

![Three requests that wait for a person, each with its reason](docs/img/v0.12.0/waiting-list.png)

One request, opened: what it is, what a yes does, what happens if you leave it, the worst case, and how to undo it.

![One request on one screen](docs/img/v0.12.0/one-request.png)

### Quick start: three commands

```sh
fk                 # every short name, what it does, and the full command
fk what WORDS      # describe what you want in plain words; get the tool
fk man NAME        # the manual page for a command, offline
```

`fk` always prints the full command before it runs it, so you learn as you go.

### Talk to us

Questions, ideas, something that did not work, or just to say hello:
[GitHub Discussions](https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/discussions). Plain words are welcome;
there are no silly questions.

### Read more

- Where it is going: [docs/VISION.md](docs/VISION.md)
- The work that gets it there: [docs/HARNESS-PLAN.md](docs/HARNESS-PLAN.md)
- The build harness, explained: [docs/THE-BUILD-HARNESS-EXPLAINED.md](docs/THE-BUILD-HARNESS-EXPLAINED.md)
- What "built in" means: [docs/INTEGRATION.md](docs/INTEGRATION.md)
- For coding agents: [AGENTS.md](AGENTS.md) and [docs/AGENTS-REFERENCE.md](docs/AGENTS-REFERENCE.md)
- Everything added since v0.6.0, release by release: [docs/CAPABILITIES.md](docs/CAPABILITIES.md)
- The dual-track summaries of this page and the capability list (plain and developer): [docs/dual-track/readme/](docs/dual-track/readme/)
- Every part, in depth: the two tracks below.


---

## What it does (Layman Track)

Start here if you have never opened a terminal. This section explains every part of Fieldkit in
plain words: what it does for you, how it works step by step, what it touches on your computer,
and what it cannot do. Each part ends with two links: a full plain-language guide, and the
technical guide for people who want to check the work.

### The idea in one paragraph

You run an AI helper on your own computer, and it is usually a small model. Left alone, a small
model guesses: it opens file after file, loses track, and sometimes makes things up. Fieldkit is a
box of tools that do the hard part, check their own result and hand back a plain answer, so the
model only has to pick the right tool. Everything runs on your own machine. There is no account,
nothing is sent anywhere, and it costs nothing.

### How you use it

There are two ways, and they reach the same tools.

1. **You type a command.** On Windows, press the Windows key, type `PowerShell` and press Enter.
   Then type a command such as `fieldkit host` and press Enter. It answers in plain words.
2. **Your AI helper uses it for you,** through the "agent door" described in part 1. You stay in
   charge: anything risky waits for you.

### The easy way: a double click

From version 0.12.1 there is one file for each system on the
[newest release page](https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/releases/latest), under *Assets*:

| Your computer | Download the file that ends in | Then |
|---|---|---|
| Windows 10 or 11 | `-windows-x86_64-setup.exe` | double-click it, press Next |
| Debian, Ubuntu, Mint | `_amd64.deb` | double-click it, or `sudo apt install ./FILE.deb` |
| Mac with an Intel processor, macOS 10.13 or newer | `-mac-10.13.pkg` | double-click it, press Continue |

![The Fieldkit icon you double-click after the installation](docs/img/v0.12.1/icon.png)

It puts a Fieldkit icon on your computer. Double-click the icon to open the menu. You do not need Python, git or any
other program first. It does not change your AI programs unless you say yes.

**You may see a warning.** The files carry no paid signature, so the system does not know who made them. Windows: press
*More info*, then *Run anyway*. Mac: close the warning, then right-click the file and choose *Open*. To be sure the file
is the published one, compare it with the `SHA256SUMS` file on the same page.

### Installing it on a computer without git (an old Mac, a small Linux box)

You do not need git, Homebrew, Xcode or an administrator password. In a terminal:

```sh
curl -fLO https://raw.githubusercontent.com/gorillanobakaa-dot/Gorilla.Fieldkit/main/install.sh
sh install.sh
```

What you get: fieldkit is a menu that finds the right tool for what you want to do, plus safety rules for AI coding agents. It takes about 5 minutes, and nothing outside its folder changes unless you say yes. At the end it prints the one command that opens the menu.

It takes the newest published version (about 29 MB) and compares it with the published checksum before it unpacks anything.
It asks before each download or install, puts everything in one folder (`Fieldkit`), and at the end
writes `Fieldkit/INSTALLED.txt`: what it downloaded and installed, and how to remove it (delete the
folder). No `curl`? Download the zip from GitHub in your browser, unzip it, and run `sh install.sh`
inside the unzipped folder. On a computer with less than 8 GB of memory or no compiler it installs only
the two small packages the core needs; the others come when a tool that needs them is wanted. First
tried on a 2011 MacBook Air (macOS 10.13, 4 GB) on 2026-10-23.

**Updating it later:** `fk update` brings the folder to the newest release. It downloads the release, checks it against the published SHA256SUMS before it changes anything, keeps every replaced file in `.update-backup`, and prints one line: the version you had, the version you have, and `fk undo` to go back. On a git checkout the same command moves it to the newest commit whose tests passed.

Every command ends with a fixed number that programs can read: `0` all fine, `1` something broke,
`2` the command was typed wrongly, `3` it found problems you should look at. Add `--json` to any
command for an answer a program can read.

### 1. The agent door: how an AI is allowed to touch your computer

Think of a reception desk. The AI never walks into the building; it asks at the desk.

1. The AI describes the job in plain words, for example `fieldkit agent discover word file safe to send`,
   and gets back the tools that fit.
2. Every tool has a **card**: what it needs, what it changes, and how risky it is: *read-only*,
   *reversible* or *irreversible*.
3. A tool nobody has reviewed is refused, with the reason.
4. What the AI asks for is checked against the card before anything runs.
5. A tool that changes files shows a **preview** first. When it runs for real, Fieldkit backs up
   the files, runs the tool, checks the result, and puts the backup back by itself if the check
   fails. It keeps a record so `fieldkit agent undo RUN` can reverse it later.
6. Anything that changes your system (registry, services, power, hardware) or cannot be undone
   waits for **you** to type `--approve`. AI programs reach Fieldkit through MCP, the standard link
   for AI tools, and that link has no way to approve.

**What it touches:** only the files and folders a card names, plus its backups and records in the
`state` folder. `undo` checks its own record before trusting it, like a cloakroom attendant who
checks the ticket number and the coat: it puts back only files inside that run's own backup and
scope, and refuses if you edited a file after the run (you can overrule that at the keyboard with
`--approve`; an AI cannot). **What it cannot do:** it is not a sandbox: a tool still does what its
own code does. `fieldkit agent run` applies the change unless you add `--mode preview`.

Guides: [plain language](docs/dual-track/agent-door/agent-door_layman.md) ·
[technical](docs/dual-track/agent-door/agent-door_developer.md)

### 2. The engine: long jobs, privacy checks and before/after pictures

- **Long jobs in stages.** A job such as a build is a list of numbered stages. A stage counts as
  finished only when its checks pass (a file exists, the output says what it should), never just
  because the program said it finished. If the job stops, it resumes where it stopped.
  `fieldkit next NAME` tells you the one next thing to do: `DO`, `BLOCKED`, `CANNOT HERE` or `DONE`.
- **Privacy scan.** `fieldkit privacy scan FOLDER` looks for passwords and keys, home-folder paths,
  email addresses and your own private words before you publish anything. You list your private
  words in `fieldkit.local.json`, so they are never written into the code.
- **Before and after.** `fieldkit snapshot take before`, do something, `fieldkit snapshot take after`,
  then `fieldkit snapshot diff before after` shows exactly what changed: files, services, scheduled
  tasks and installed programs.
- **Stopping programs safely.** Fieldkit remembers the programs it started and stops only those,
  never a program of the same name that you are running.

**What it cannot do:** the privacy scan only finds patterns it knows and words you listed. A file
it cannot read, or one over 5,000,000 bytes, is reported as "not scanned", which counts as a
problem, never as clean. A pipeline file can run any program, so run only pipelines you trust. The
Linux side of snapshots and of stopping programs has only been tested on Windows so far.

Guides: [plain language](docs/dual-track/core/core_layman.md) ·
[technical](docs/dual-track/core/core_developer.md)

### 3. The tool collection: knowing which scripts can be trusted

1. `fieldkit gather` copies scripts from the GitHub projects and folders listed in `imports.yaml`
   into one `toolbox` folder, and records where every file came from with a fingerprint, so it can
   tell you later if a copy has changed.
2. `fieldkit harvest` reads every script **without running it** and writes a one-line index of
   what each does and what it touches. `fieldkit harvest --find WORDS` searches it in plain words.
3. `fieldkit cards list` and `fieldkit readiness` give each tool a trust level: *gathered* (only
   copied in), *carded* (reviewed), *tested* (its tests passed on this exact file) and *verified*.
   An AI may only start tools that have been reviewed.

**What it cannot do:** the "safe to start with `--help`" check reads the script's structure
without running it and treats any real work at the top of the file as unsafe; it can still miss
work hidden behind an unusual trick. `fieldkit gather --check` never touches the network, and a
failed update is reported as an error instead of quietly keeping the old copy. Draft cards stay at
*gathered*, so an AI must not run them unreviewed.

Guides: [plain language](docs/dual-track/tool-collection/tool-collection_layman.md) ·
[technical](docs/dual-track/tool-collection/tool-collection_developer.md)

### 4. Office documents: read, make, check, clean, send

| You want to | Type |
|---|---|
| Read a Word, Excel, PowerPoint or PDF file as plain text | `fieldkit office read FILE` |
| Make a new one from a short description | `fieldkit office create SPEC OUT` |
| Check the file is not broken | `fieldkit office check FILE` |
| Remove people's names from its hidden properties, comments and tracked changes | `fieldkit office scrub FILE` |
| All of that, then a privacy search: is it safe to send? | `fieldkit office deliver FILE` |
| Check a CV, hear what is missing, and get a UK-style CV in English, Spanish, Portuguese, Italian, German and Romanian | `fieldkit cv check FILE`, `fieldkit cv render` |
| Find UK jobs on official job sites, score them, and prepare each application (you press Submit) | `fieldkit jobs run` |
| A student: when is it due, is every source cited and listed, is it all in the right language, what do I do next | `fieldkit academic next FOLDER` |
| A research run: did it open what it cites, and does each page say what the claim says? | `fieldkit evidence check FINDINGS.md --store` |
| Which free sources cover sanctions, migration, genomics...? Search scholarly and data APIs without a key | `fieldkit evidence sources find WORDS`, `fieldkit evidence search SOURCE QUERY` |
| Tell the other AI session on this laptop something, or wait until it has finished | `fieldkit peers list`, `fieldkit peers send NAME "text"`, `fieldkit peers wait --notify-when-idle NAME` |
| Back up the whole kit into your backup folder, and prove the copy is good | `fieldkit backup` |
| Copy that backup to a USB stick and prove it there; nothing on the stick is ever deleted or overwritten | `fieldkit backup usb` |
| A student before submitting: every check in order, one verdict, the first thing to fix | `fieldkit academic check FOLDER DRAFT` |
| A student with no AI to hand: a numbered menu, in English, Spanish, Portuguese, Italian, German or Romanian, from a desktop shortcut | `fieldkit academic menu` |
| Blurry desktop icons: find out why and fix them with one click (Windows, and GTK/KDE on Linux) | `fieldkit icons cache --apply`, `fieldkit icons install-fix-button` |

`deliver` answers `SAFE TO SEND` or `NOT SAFE`, with the reason. Nothing is uploaded.

Backups of cleaned files go into Fieldkit's own `state` folder, never next to your document, so
sharing the folder cannot leak the names that were removed. `deliver` says NOT SAFE if an old
backup or a Word lock file sits beside the document.

**What it cannot do:** it cannot clean the Author and similar properties inside a PDF; it finds
them and says NOT SAFE, so you re-export the PDF with those fields empty. Parts it cannot read or
decode are reported as "not scanned", which also means NOT SAFE. `create` refuses to replace an
existing file unless you add `--force`.

Guides: [plain language](docs/dual-track/office/office_layman.md) ·
[technical](docs/dual-track/office/office_developer.md)

### 5. Builds, releases and the laptop's temperature

- **Why did the build fail?** `fieldkit triage LOG` reads a failed build log and names the known
  cause and fix, or says plainly that this failure is new.
- **Does everything it names exist?** `fieldkit refcheck` checks every file, link and module a
  project names really exists.
- **Is this release true?** `fieldkit release check` refuses to call a release safe to publish
  unless the published files match the tested ones and every claim in the release notes has a
  passing proof. There is no way to force it.
- **Install, test, remove.** `fieldkit lifecycle SPEC --approve` installs a program, checks it,
  uninstalls it, and lists anything left behind.
- **Debian kernels.** `fieldkit kernel` helps build a custom Debian kernel step by step. On
  2026-10-11 its build, RPM and reproduction stages ran for real on Linux 7.2.9 with a small
  configuration; a build with the full kernel.config has not run in this setup.
- **Is the binary the same when someone else builds it?** `fieldkit repro compare A B` checks
  two builds byte for byte. When they differ, it names the file (inside .deb, tar and zip
  archives too) and the cause: a build folder, a date, a file order, a Windows link time. The
  Go pipelines build every binary a second time in another folder and stop if the bytes
  differ (Gorilla OpenCode: both binaries identical). The kernel pipeline does the same for
  its packages, and `fieldkit build-harness repro TASK --run` does it for the Firefox build.
- **Temperature.** On 2026-10-02 the build laptop switched itself off in the middle of a compile.
  The build had been trusting a temperature sensor that was stuck at 41.85 C for 386 readings
  while the processor heated up. Now Fieldkit trusts a sensor only after watching it rise under
  full load (`fieldkit thermal prove`). During a long build it lowers the processor's top speed
  to keep the laptop under the limit (`fieldkit thermal watch`).

**What it cannot do:** `thermal watch` changes your power plan's maximum processor setting while it
runs and puts it back when it stops, also when you press Ctrl+C; if the laptop loses power mid-run,
check the setting in Power Options. It only understands English `powercfg` output. The kernel
download's signature is not checked yet.

Guides: [plain language](docs/dual-track/builds-releases-thermal/builds-releases-thermal_layman.md) ·
[technical](docs/dual-track/builds-releases-thermal/builds-releases-thermal_developer.md)

### 6. The exam: measure your own model

`fieldkit exam run --model ID` builds the same small invented project every time and gives your
model five jobs: find a function, spot a name that does not exist, explain a failed build log,
find a block of code, and list missing files. It runs each job once with basic tools and once with
Fieldkit. A fixed script marks each answer; no AI judges another. `fieldkit exam report` shows the
table. The same small model, Gemma, got 1 of 5 right with basic tools and 5 of 5 with Fieldkit.

**What it cannot do:** five jobs is a small test, and the same author wrote the jobs and the tools.
The tools were improved after watching Gemma fail these jobs, so 5 of 5 shows the effect; it does
not prove your model will do every real job.

Guides: [plain language](docs/dual-track/exam/exam_layman.md) ·
[technical](docs/dual-track/exam/exam_developer.md)

### 7 to 10. The Gorilla Firefox build harness

The last four parts carry the Gorilla Firefox privacy changes onto each new Firefox release, build
it, install it, and prove it does not talk to anyone it should not. They were built for that
browser, but the lesson applies to any big build: **a build that finished is not a browser that
works, and a browser that works is not a browser that keeps your secrets.** Each step must be proven.

What this whole machine is, why it exists, who else does similar work and how much it does, with the
numbers: **[The build harness, explained](docs/THE-BUILD-HARNESS-EXPLAINED.md)**.

### 7. Porting a new Firefox release

1. Fieldkit fetches the untouched source of the latest stable Firefox from Mozilla's own release
   tag and keeps a read-only copy (the *vault*).
2. It makes a working copy and applies every Gorilla change that still fits, with no guessing.
3. Every change that no longer fits becomes one small, checked job. Fieldkit tries it itself
   first, carrying wording files, key files and settings across by name.
4. Only the leftovers go to the small local model. The model answers in text; Fieldkit makes the
   edit and checks the file.
5. Anything that needs human judgement is parked for the maintainer with a written explanation.
6. The maintainer's own fixes are recorded (`fieldkit build-harness record`) and exported as
   patches (`fieldkit build-harness export-hand`), so the next Firefox release starts from them.
   For Firefox 157 that was 20 patches: 3 port fixes and 17 privacy cuts. Applied in order, they
   rebuild the exact same source tree.

**What it cannot do:** a failed model attempt resets the working copy, so an edit that was not
recorded is lost. Kernel porting is not available. Each recorded edit says whether it is a privacy
cut or a port fix; an older edit without that label is sorted by keywords, and the export prints
each patch's kind and how it was decided, so read the list before publishing it.

Guides: [plain language](docs/dual-track/port-engine/port-engine_layman.md) ·
[technical](docs/dual-track/port-engine/port-engine_developer.md)

### 8. Checking the source and building it

In Firefox 157 a half-removed piece of code left one file that could not be read. The build still
finished, and the browser's address bar did nothing. So before compiling, Fieldkit reads the files
themselves, not the work record:

1. Every changed JavaScript file must parse.
2. Every name a file imports must still exist in the file it comes from.
3. No build list may be left empty.
4. Every change must be explained by the previous release or by a recorded step (`truthbound`).
5. Three known kinds of breakage are fixed by `repair` itself. Each fix is proven, and the file is
   put back if the proof fails.

Then `build-run` waits for an idle processor, proves a temperature sensor, and runs the build under
the temperature guard. It recognises known stops (a broken object file, a missing tool, a full
disk, an interrupted console, an empty build list and others), fixes them and retries. A stop it
does not know is written down with its first errors, so a fixer can be added and the next one fixes
itself. When an AI does the work, its result is judged from the files on disk, not from its report.

A repair is proven with Node.js; if Node.js is missing, the repair counts as failed and the file is
put back. A fix that names a file outside the working copy is refused.

**What it cannot do:** several paths are set for the maintainer's own machine. The session watcher
has no tests yet.

Guides: [plain language](docs/dual-track/verify-and-build/verify-and-build_layman.md) ·
[technical](docs/dual-track/verify-and-build/verify-and-build_developer.md)

### 9. Installing the browser and proving it works

1. **Backup.** The installed browser and your profiles are zipped into
   `Documents\Gorilla.Firefox.Backups`, with a fingerprint list.
2. **Install from the fingerprinted zip,** not the installer: the installer once reported success
   after installing nothing.
3. **Clear old cached scripts.** Four builds once shared one build number, and a profile kept
   running a broken build's cached scripts. Now the build number changes with the source, and every
   install clears the caches.
4. **Prove it on the browser you actually run** (`fieldkit build-harness post-install TASK`): the
   settings are in force, the removed AI parts are really gone, it starts cleanly, its own web log
   shows no Mozilla addresses, ads are blocked on a real news page, and a web page cannot see your
   local network address. Build 11 asked 0 Mozilla or Firefox addresses over 75 seconds on a real
   page and reached 0 of 16 ad and tracker domains.
5. **The address-bar test takes your keyboard.** It runs only with `--drive`, after a 20-second
   countdown. Save your work and stop typing when you see the warning.
6. **The way back:** `fieldkit build-harness install TASK --restore BACKUP_FOLDER`.

It only installs over a program that is clearly Gorilla: an entry that only says "Firefox" is never
picked, and if it finds none or several it stops and asks for `--install-dir`. `--restore` puts
back the browser and your profiles; your current profiles are moved aside, never deleted. A check
that was skipped is shown as SKIPPED, and the verdict is OK only when every check ran and passed.
Throwaway test profiles are deleted after each check; the logs are kept as evidence.

**What it cannot do:** it cannot prove a website works the way you expect; it proves the settings,
the removed parts, a clean start, the web addresses the browser asks for on its own, ad blocking
and local-address hiding.

Guides: [plain language](docs/dual-track/install-and-proof/install-and-proof_layman.md) ·
[technical](docs/dual-track/install-and-proof/install-and-proof_developer.md)

### 10. The leak gate: no release until every connection is proven

This is the last checkpoint before a build is published. It answers `PASS` or `FAIL`.

- **It fails closed.** Anything the browser does that is not on the approved list is a failure.
  An entry nobody approved is a failure. A check that collected no evidence is a failure, never a
  pass. `PASS` needs all 18 rules to pass.
- **It uses many witnesses, not one.** Up to seven watch at once: the browser's own logs, a
  decrypting proxy, the table of open connections, the list of running programs, the files on disk,
  a packet capture, and a test name server that logs every name looked up. One witness can be
  fooled; seven that must agree are much harder to fool.
- **It plays 13 scenes:** starting and idling, the new tab, the home page, the add-ons and settings
  pages, secret "canary" words in normal and private windows, background workers, WebRTC, bad
  certificates, a crash, deliberately broken server answers, a real web page, and a normal close.
- **Only the maintainer approves.** A model may propose an entry for the list; approving it needs
  the maintainer at a real keyboard.
- **It reads the code too.** 103 source files that can reach the network, in 25 parts of Firefox,
  each have a written decision; one (OCSP, certificate checking) is still the maintainer's call. It
  also checks the packed files, the programs' network libraries and the Rust libraries against the
  previous release.
- **Quick and release runs.** A quick run helps while fixing and can never pass. Only a release run
  in an administrator window, three times over with packet capture, counts.

**The first baseline.** The regression rule compares a new build with the last approved one. For
the very first release there is nothing to compare with, so the maintainer, at the keyboard, may
save the first baseline from a release run whose only failure is that missing baseline; every
other rule must have passed. The next release run must then pass in full before anything is
published.

**What it cannot do:** the Linux runner, meant to be the final referee, has never been run on Linux.
On Windows the packet capture records every program's traffic, not only the browser's.

Guides: [plain language](docs/dual-track/leakgate/leakgate_layman.md) ·
[technical](docs/dual-track/leakgate/leakgate_developer.md)

### 11 to 20. What Fieldkit learned since v0.6.0

Parts 1 to 10 describe the foundation.
The next ten parts describe what 21 releases added on top of it, from v0.7.1 to v0.10.19.
Nothing here is simplified away. Each technical word is translated once, the first time it appears.
The full list, item by item, is in [docs/CAPABILITIES.md](docs/CAPABILITIES.md).

### 11. Finding your way: `fk`, `fk what`, `fk man` and Tab

**The problem.** Fieldkit commands are long. Typing them by hand took longer than doing the job.

**What it does.**

- `fk` alone shows a menu: every short name, one line on what it does, and the full command behind it.
  The menu fits an 80-column window and never cuts a description in half.
- `fk NAME` runs the short name. It always prints the full command first, so you learn the real command as you go.
- `fk what WORDS` is the front door. You describe what you want in your own words, and it points you to the tool.
- `fk man NAME` opens the manual page for a command. It works offline. `fk help NAME` and `fk manual NAME` do the same.
- **Tab completion** (the terminal finishes a word when you press the Tab key):
  in PowerShell, Tab opens a menu of commands with a short tooltip for each one.
- Long answers go through a **pager** (a viewer that shows one screen at a time):
  arrow keys scroll, PgUp and PgDn turn the page, `q` or Esc goes back.

![You type "my laptop is too hot" and fk what offers one numbered choice](docs/img/v0.12.0/your-own-words.png)

**What it touches.** Nothing. These commands only read.

### 12. The owner's desk: the inbox and the review index

**The problem.** AI sessions run unattended, but a few decisions belong only to you, the owner.
Before, they were scattered across notes and messages.

**What it does.**

- `fk inbox` lists only the things you alone can do, for example a step that needs your physical presence at the laptop.
- `fk review` is one full-screen list of everything that waits for you: ideas and inbox items together, newest first.
- You open one item at a time. Each item says, in plain words, what it is, what happens if you approve it, and what happens if you leave it.
- `fk review 1` opens request 1 and nothing else. There, one `A` is the yes, and pressing it twice changes nothing.
- On the main list, `A A` says yes to all of them. One `A` alone does nothing, so a slip of the finger is safe.
- The screen redraws itself when you resize the window.

![The list of requests that wait for you](docs/img/v0.12.0/waiting-list.png)

**What it touches.** Your answers are written to the plan and ideas files in the local `state/` folder. Nothing is sent anywhere.

### 13. Guards that tell you the exact command

**The problem.** A guard (a check that stops a risky action) that only says "no" leaves a person, or a small AI model, stuck.

**What it does.**

- The **tool router** watches what an AI session is about to do by hand. When a Fieldkit tool already does that job, it refuses in one line and gives the exact command to use instead.
- A small, bounded read of one file is simply run for you, rather than refused.
- Hard lines (rules nobody may cross, such as pushing straight to the main branch) print the reason in plain words.
- A guard on long builds watches the processor temperature and stops the job past a safe limit. It never changes your power plan.

**What it touches.** Only the action it refuses. Every refusal is logged, so a repeated refusal can become a better tool.

### 14. Audits: one command checks everything

`fk audit` runs every audit in one pass: open requests, CI results, claims made in reports, the state of git, and more.
Each finding names the file and the next step.
A separate read-only "clean slate" audit checks all your computers at once, in one command instead of one manual check per computer.

### 15. Shipping to GitHub without babysitting

**The words.** GitHub stores the code. A *pull request* (PR) is a proposed change. *CI* (continuous integration) is GitHub running the tests on fresh Windows and Linux machines. *Green* means every test passed.

**What it does.**

- `fk push` (`fieldkit ship push --auto`) sends a branch, opens the pull request, and sets it to merge by itself once CI is green.
- `fieldkit ship ci-wait` waits for CI without you watching. Failures caused by GitHub's own machines are retried.
- **Two strikes:** after two red CI runs of your own, the branch is parked, and the job moves on to other work.
- `ship batch` joins many waiting pull requests into one CI run and one merge.
- `ship prune` removes merged branches. `ship gh-release` publishes a release only after its checks pass.
- The tests run split across 40 machines at once, 20 on Windows and 20 on Linux, and only the tests that cover what you changed.

### 16. Many AI sessions working as a team

**The words.** A *session* is one running AI helper. *Zero* is the session chosen to coordinate the others.

**What it does.**

- `fieldkit zero` says who coordinates. A roll call asks every session to answer. If Zero stops, another live session can take its seat.
- Each session has an "ear" that hears messages from the other computer and from other sessions while it works.
- `fieldkit task start BRIEF.md` starts a side job; `fieldkit task watch` flags a job that stalled or died.
- **Handoff:** a long session writes what it was doing and continues in a fresh one, so nothing is lost when the AI's memory fills up. This works across Claude Code, Antigravity and Gorilla OpenCode.
- **Escalation:** when a job fails, it is retried on a stronger setting, step by step, instead of giving up.
- A **spend guard** stops expensive premium models from starting without approval, and a quota guard pauses work when the account runs low.
- `fieldkit sitrep` writes a status report you can take in a few seconds at a time: where we started, what we did, what is going on now, what is left.

### 17. Two computers, one cable

Fieldkit links a Windows laptop and a Linux laptop over a direct network cable.
`fieldkit peers link` sends signed, numbered notes between them.
Heavy jobs, such as builds and test runs, can be sent to whichever computer is free.
A Mac is reached over SSH, and `fieldkit mac` can drive its screen.

### 18. Builds as recipes: `emerge`

**The word.** A *recipe* is a written list of build steps, called stages, each with a check.

`fieldkit emerge list` shows 26 recipes today: Fieldkit itself, the Gorilla Firefox builds for Windows and Debian, a Debian kernel, Rust tools, themes and more.
A stage that already ran with the same inputs is not run again.
A stage can run on the other computer.
`fieldkit emerge repair` makes a small fix in one checked step.

### 19. Your disk, your trash, your privacy

- `fk rm PATH` moves files to the Recycle Bin or trash. Fieldkit never deletes permanently.
- `fk find` searches files and lines in files.
- Gorilla Size (disk space) and Gorilla Trash come ready inside Fieldkit on Windows and Linux; `fieldkit size integrate` also puts them into your command line and the Recycle Bin menu. There is no Mac version of these two.
- `fk privacy` scans a repository for names, secrets and personal data before anything is published.
- `fieldkit pins` refuses a helper download whose fingerprint is not on record.
- `fieldkit observe` shows which connections and name lookups a program makes.

### 20. More everyday tools

- **Office documents:** `fieldkit office convert` turns almost any file, including images through OCR (reading text from a picture), into plain Markdown, offline.
- **Local models:** `fieldkit models gguf` tells you, before you load a model file, what kind it is and what speed to expect.
- **Everyday jobs test:** `fieldkit accept` runs 13 everyday jobs and records the result.
- **Power:** `fieldkit power investigate` ranks the likely causes of a shutdown nobody explained.
- **Network:** `fieldkit network` gathers the network checks under one command. `fieldkit web` drives a browser with no extra installs.
- **Repair:** `fieldkit repair` holds the repair actions in one place.
- **Ideas:** `fieldkit ideas add` keeps an idea for later, so it does not interrupt the job at hand.
- **Short output:** `fieldkit trim -- CMD` keeps the exit code and saves the full output, but shows only what fits.
- **Skills on demand:** `fieldkit skills find WORDS` and `fieldkit skills load NAME` load an AI skill only when the job needs it.

### What Fieldkit will never do

- Approve something on your behalf, or let an AI approve it.
- Count a check that did not run as a pass.
- Send your files anywhere. It uses the network only when you ask: to fetch tools (`gather`), to
  talk to the model server on your own computer (`exam`), or to open the leak gate's test pages.

## Guard a project on GitHub

Do you share a project on GitHub? Fieldkit can look at every change for passwords, keys, personal folder names and email
addresses. Make a file named `.github/workflows/privacy.yml` in your project with this text:

```yaml
name: privacy
on: [push, pull_request]
permissions:
  contents: read
jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: gorillanobakaa-dot/Gorilla.Fieldkit@v0.12.10
```

A finding makes the check red. It names the file and the line, and hides the secret itself:

![GitHub names the file and the line where the scan found a key, and hides the key itself](docs/img/v0.12.3/action-findings.png)

Email addresses are fine in your project? Add `with:` and `allow-emails: true` under the last line. A real key that was
public must be replaced, not only deleted.

## Technical Definition (Developer Track)

Python 3.11+, one codebase for Windows 11 and Debian, AGPL-3.0-or-later. Every command
takes `--json`; exit codes are fixed: `0` fine, `1` error, `2` bad usage, `3` findings.

- **Agent interface.** `discover`, `describe`, `run`, `undo`, served on the command line
  and over MCP (`fieldkit mcp`, JSON-RPC 2.0 on stdio). `run` enforces one sequence: refuse
  draft cards, validate inputs, preview, require approval where the card says so, back up
  the scope, apply, verify, restore on failure. The MCP surface has no approval argument.
- **Tool cards.** Each tool declares inputs (read from argparse by AST, never by running
  it), effects, safety (`read-only`, `reversible`, `irreversible`), modes (preview, apply,
  undo, verify) and tests. Trust ladder: gathered, carded, tested (a pass recorded on the
  file's current sha256), verified.
- **Pipelines.** YAML stages with fingerprinted, resumable state and verify checks
  (`files_exist`, `file_contains`, `output_contains`, `output_lacks`, `python`). A stage
  is done only when its checks pass, never on exit code alone.
- **Release gate.** `release check` exports the tag with `git archive`, runs its tests
  there, compares published files by sha256, privacy-scans, and demands a passing proof
  for every claim in the notes. `release prove` records evidence from another machine
  (platform, git tree id, result). No `--force`.
- **Tests.** `python -m pytest`. On the author's Windows 11 laptop (2026-10-02): 809 passed,
  1 skipped, 1 known fault kept as a strict xfail. GitHub Actions runs them on Windows and
  Ubuntu on every push (see the badge). A skipped test names the tool it needs.
- **Documentation.** `fieldkit docs` (Gorilla.Documentation.IBM.Style): every module group has a
  layman and a developer track built with DualTrackAgent and the writer brief
  (`fieldkit/gdocs/WRITER_BRIEF.md`), and `fieldkit docs check --strict` fails when a track is
  stale, thin, unsafe or quotes a number nobody measured. Index: [docs/dual-track](docs/dual-track/README.md).

Release notes: [GitHub releases](https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/releases).

---

## Table of contents

1. [Install](#1-install)
2. [Connect it to your AI helper](#2-connect-it-to-your-ai-helper)
3. [What is in the box](#3-what-is-in-the-box)
4. [How it keeps changes safe](#4-how-it-keeps-changes-safe)
5. [Your own tools stay private](#5-your-own-tools-stay-private)
6. [Measure it on your own model](#6-measure-it-on-your-own-model)
7. [The release gate](#7-the-release-gate)
8. [Honest limits](#8-honest-limits)
9. [Layout](#9-layout)

---

## 1. Install

**Step-by-step guide, for people and for developers: [INSTALL.md](INSTALL.md).** It shows how to
ask your AI to install Fieldkit or do it yourself, where to put it, how to connect it to
Gorilla OpenCode and LM Studio, and how to make a small model aware of it.

The short version (Python 3.11 or newer and Git):

```
git clone https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit
cd Gorilla.Fieldkit
python -m pip install -e ".[test]"
python -m pytest -q
fieldkit host
```

- **Pass:** the tests end with zero failed. Some say `skipped` and name a tool: those need
  `fieldkit gather` first (section 3).
- **Pass:** `fieldkit host` prints your system and Python version.
- **If `fieldkit` is not recognised:** use `python -m fieldkit` instead. It does the same.

To remove it: `python -m pip uninstall fieldkit`, then delete the folder. Fieldkit changes
nothing else on your computer.

## 2. Connect it to your AI helper

Full steps, backups and checks: [INSTALL.md](INSTALL.md), steps 4 to 6.

Fieldkit speaks MCP, the standard way AI helpers use outside tools. Your helper then sees
nine tools: `discover`, `describe`, `run`, `undo`, `next` and `readiness`, plus the three the build
harness gives a model (`build_harness_status`, `build_harness_next`, `build_harness_submit`: one
small job at a time, and the harness checks the result; approving and skipping are not among them).

**Gorilla OpenCode** - add to your `config.json` (on Windows,
`%USERPROFILE%\.config\gorilla-opencode\config.json`), then restart it:

```json
"mcpServers": {
  "fieldkit": { "type": "stdio", "command": "fieldkit", "args": ["mcp"], "trust": "local" }
}
```

`"trust": "local"` (Gorilla OpenCode with local-server trust) lets Fieldkit say, per answer, whether it
carries text someone else wrote and whether it went online. Your own checks then run without the "untrusted
content" question after every step; reading a downloaded document still asks. Tools that go online run only
when the call says `network=true`. Leave `trust` out to have every call treated as a stranger's.

**Claude Code:**

```
claude mcp add fieldkit -- fieldkit mcp
```

**LM Studio (versions with MCP support)** - add the same `fieldkit` entry to its
`mcp.json`.

If your helper cannot find the `fieldkit` command, give the full path to it instead, for
example the `fieldkit.exe` in your Python `Scripts` folder.

- **Pass:** the first time the AI uses Fieldkit, your helper asks you to allow it.

## 3. What is in the box

| Job | Command |
|-----|---------|
| Read a Word, Excel, PowerPoint or PDF file as text | `fieldkit office read FILE` |
| Create one from a JSON or YAML description | `fieldkit office create SPEC OUT` |
| Check it is not broken | `fieldkit office check FILE` |
| Remove people's names from its hidden properties | `fieldkit office scrub FILE` |
| All of the above, safe to send? | `fieldkit office deliver FILE` |
| A CV against fixed rules (general + trade), the questions to ask; UK CVs from a profile, EN/RO, .docx + .pdf | `fieldkit cv check FILE` / `fieldkit cv render --variant V --lang ro` |
| UK job hunt: Reed and Adzuna APIs only, scoring, packs, letters of approved sentences only, tracking; never submits | `fieldkit jobs run --top 8` (skill: `fieldkit-career`) |
| Academic work in 7 countries (uk, us, es, pt, it, de, ro): the deadline and upload date asked, citations <-> references, APA 7 / Harvard / ISO 690 shape, work-language and spelling check, words, plagiarism pre-check, the one next step; finished Word documents, slides and posters, and templates for 32 document types, in the country's layout and the work language | `fieldkit academic` (skill: `fieldkit-academic`) |
| Research evidence: pages fetched safely (no private addresses, robots.txt obeyed, paced, honest User-Agent) into a store kept by hash with their words; a run's findings imported as one record per claim; every claim checked against the output contract, the run's own fetches, its snapshot and its quote | `fieldkit evidence` (skill: `fieldkit-evidence`) |
| A laptop on a TV by HDMI: is it connected, what is wrong, and connect it now - restarting a stuck GPU driver (TV seen, 0 modes) when that is what it needs, with Windows' own consent prompt | `fieldkit hdmi status`, `fieldkit hdmi fix` |
| Windows 11, made lighter on any PC: the tweaks framework's ten modules with a preview and an undo each, elevated runs waited for, and `fit` - which service-profile entries (measured on a ThinkPad) would be wrong on this PC | `fieldkit win11` (skill: `fieldkit-win11`) |
| Sessions that talk: list the AI sessions on this computer, send one a note ("I am about to restart the build"), wait for a reply or for "my turn is done". Gorilla OpenCode's own protocol, so an OpenCode session hears it; same account only, no network; what arrives is fenced as text from another program, never as an order | `fieldkit peers` |
| A dated, verified zip of the harness into the backup folder (never guessed) | `fieldkit backup --to FOLDER` |
| A status report a reader with ADHD, dyslexia or autism can take in pieces: one line, then what is asked of them, then the rest; seven headings in six languages; sentences, asks, idioms, abbreviations and italics checked against written rules; the report is a file you fill in, no model involved | `fieldkit sitrep template / check / render FILE` (skill: `fieldkit-sitrep`) |
| A teaching log from a session transcript: every shell command an AI session ran, in order, with what came back and whether it failed; the session's own words left out, so a job done once becomes a record the harness can be taught from | `fieldkit teach [SESSION] --out LOG.md`; `fieldkit teach propose LOG.md --out DIR` turns a log into a pipeline draft, signature stubs and card candidates, every unknown marked TO FILL |
| A terminal window opened in front of a person who does not know where the terminal is, with the command printed and ready: `ask` waits for their Enter (closing the window is a refusal), `run` runs at once; the window is the desktop's own and outlives the session; everything printed goes to a log | `fieldkit terminal ask -- /full/path/to/program ...` |
| A laptop's everyday repairs, from the academic harness, for any laptop: the processor locked slow by the firmware (measured, unlocked, proven; a logon guard on Windows), a voice when an AI assistant finished or waits for an approval (Claude Code hooks, Antigravity's transcripts), low sound on Windows (diagnose, the safe fix and its undo, the driver listed for the exact chip), the master volume, the NVIDIA Control Panel app, the wallpaper, identical AI rule files | `fieldkit laptop cpu / alerts / sound / volume / video / wallpaper / rules` |
| Everyday cooling on Windows: a profile (quiet, balanced, performance, off), a monitor that lowers the processor cap when hot and says so, started at login; HWiNFO's readings as a proven sensor | `fieldkit thermal profile / monitor / autostart` |
| The newest backup copied to a USB stick and read back (SHA-256, every CRC); a reminder when the last copy is old. Nothing already on the stick is deleted, moved or overwritten; a full stick stops the copy | `fieldkit backup usb`, `fieldkit backup remind` |
| The academic harness's remaining parts, for any student: the whole pre-submission check with one verdict (`check`), reading the brief (`brief`, `date`), the marks and what markers say (`record`), assignments copied out of OneDrive (`local`), a self-test that builds real files (`preflight`), the numbered menu and its desktop shortcut (`menu`, `shortcut`); guides in [English](docs/academic/GUIDE.md), [Spanish](docs/academic/GUIDE.es.md), [Portuguese](docs/academic/GUIDE.pt.md), [Italian](docs/academic/GUIDE.it.md), [German](docs/academic/GUIDE.de.md) and [Romanian](docs/academic/GUIDE.ro.md) | `fieldkit academic check / brief / record / local / preflight / menu` |
| IconKit: why icons are soft (icon cache vs. the file), cache rebuild with backup, .ico frame reader and crisp gates, recoloured icons from one master | `fieldkit icons --help` (skill: `fieldkit-icons`) |
| profilefix (Windows): a renamed profile the registry still points at (installers writing into `C:\Users\<OLD>`), fixed with a manifest and undo; `purge-app` = the Windows apt-get purge; one standalone file | `fieldkit profile --help` (skill: `fieldkit-profile-repair`) |
| Find secrets, home paths, emails, your private words | `fieldkit privacy scan PATH [--git]` |
| Name the cause of a failed build | `fieldkit triage LOG` |
| Run a staged, resumable build | `fieldkit pipeline run NAME` |
| The one next thing to do in a pipeline | `fieldkit next NAME` |
| Every named file, link or module must exist | `fieldkit refcheck ...` |
| Record state, then prove what changed | `fieldkit snapshot take / diff` |
| Install, check, uninstall; list leftovers | `fieldkit lifecycle SPEC --approve` |
| Prove a release before publishing it | `fieldkit release check / prove` |
| Find a tool by describing the job | `fieldkit agent discover WORDS` |
| Index what every script in a folder does | `fieldkit harvest --find WORDS` |
| Bring in tools from GitHub, with their tests | `fieldkit gather [--test]` |
| Measure a model with and without the kit | `fieldkit exam run --model ID` |
| Is the temperature sensor real? Keep a build cool | `fieldkit thermal prove / watch` |
| Port, build, install and prove Gorilla Firefox | `fieldkit build-harness ...` (part 7 to 10 above) |
| Release gate for leaks and telemetry | `fieldkit build-harness leakgate TASK --release` |
| Open every about: page of the installed build and judge it (text, artwork, errors, missing strings, requests); `walk=1` clicks every about:about link in a visible window, live | `fieldkit build-harness about-pages TASK [walk=1]` |
| Every about: page the source can register (tree and upstream), what the last build registered, and the owner's verdict from decisions/ABOUT-PAGES.yaml; the register is enforced before the build (D-157-40) and after it (about-pages) | `fieldkit build-harness about-registry TASK` |
| Every hidden about: page explained, with its picture: English (both tracks, published) and Romanian, rendered from one source and checked against the research (also in release-check) | `fieldkit build-harness hidden-pages-doc TASK [write=1]` |
| The release page tells everything since the last release: every decision named, under GitHub's 125,000-character limit, the hidden pages on the page itself | `fieldkit build-harness release-cover TASK page=FILE` (and `hidden-pages-doc TASK release=FILE` for the hidden pages' release edition) |
| What a change costs or saves in RAM and CPU, page by page | `fieldkit build-harness weigh TASK` |
| Run a long build-harness command like `screen`: its own visible window, started by Windows, survives the session, logged, and the machine kept from idle-sleeping until it ends | `fieldkit build-harness window build-run TASK` |
| Keep the machine from idle-sleeping until a run already going ends | `fieldkit build-harness awake PID` |
| Satellite mode judged: identity and scripts per level and per kind of site, call sites included (also after every build and install) | `fieldkit build-harness satellite TASK` |
| Help > About carries the build stamp; build-verify and post-install hold it to the build that was made | `buildstamp.py` (rows in build-verify and post-install `stamp`) |
| Write or check the dual-track documentation | `fieldkit docs plan / prep / render / check` |
| Learn how to write for a reader who has never opened a terminal | `fieldkit docs guide` |
| Read why: the Gorilla Open Source Philosophy | `fieldkit docs philosophy` |
| Build a release page with both documents on it, plain language first | `fieldkit release-page compose` |
| Check a release page before publishing it | `fieldkit release-page check PAGE` |

Pipelines that ship: `office-deliver`, `firefox-windows` (drives the Gorilla Firefox build
harness) and `debian-kernel`. Triage knows Firefox on Windows, the Debian kernel and Debian
packaging failures. New failures are added as data, in `fieldkit/build/signatures/`.

`fieldkit gather` copies these repositories into `toolbox/` and records the commit and
sha256 of every file: pfind, searchfox-tools, model-eval, code-review-toolkit,
dual-track-doc-generator, debian-kernel, sensors-gorilla, speaker-loudness-fix,
black-gorilla-theme, apple-superdrive-enabler, respect-your-llms and the HDMI harness.
`fieldkit gather --test` runs each one's own tests.

## 3a. Added since v0.6.0 (v0.7.1 to v0.10.19)

The item-by-item inventory, with release and PR numbers, is [docs/CAPABILITIES.md](docs/CAPABILITIES.md).

- **Front door.** `fk` (`fieldkit/aliases.py`): hand-written names in `fieldkit/desk/aliases.yaml`, one generated name per
  command in `aliases_generated.yaml` (`fk --check` fails CI when a command has none), local overrides in
  `local/aliases.yaml`. `fk what` (`fieldkit/front.py`), `fk man` (`fieldkit/man.py`, offline), PowerShell Tab
  completion with tooltips (`fieldkit/completion.py`), a pager (`fieldkit/pager.py`), and `fieldkit trim -- CMD`
  (exit code kept, full output in reused files; a PostToolUse hook shortens long Bash results).
- **Owner desk.** `fieldkit inbox` (owner-only kinds), `fieldkit review` (`fieldkit/review.py`,
  `fieldkit/inbox_index.py`): a full-screen index of ideas and inbox items, per-item "what / if you approve /
  if you leave" text, approve-all behind a second `A`, redraw on resize. `fieldkit ideas add|list|brief|review`.
- **Tool router and guards.** A refusal is one line plus one exact command; bounded one-file reads are run, not
  refused. Hard-line refusals print the mandate's reason. Main-checkout, tag and archive guards. Thermal governor and
  build guard (`fieldkit/thermal/`) stop a job past the kill line and never change the power plan; a TPFanControl
  fault status refuses the job. Refusals are a ledger (`fieldkit refusals list`).
- **Audits.** `fk audit` (`fieldkit/auditall.py`, `audit_requests.py`): requests, CI, claims, git and more in one run.
  Install preflight (`fieldkit install preflight`) runs read-only before `.venv`, pip or compile-once.
- **Shipping.** `ship push --auto [--job NAME] [--hold]`, `ship ci-wait PR [--merge]` (infrastructure reds retried with
  backoff; per-repository OS jobs from `fieldkit/method/ci_os_jobs`), TWO STRIKES (`fieldkit strikes`), `ship batch`,
  `ship prune` (report-only ref classifier), managed releases (one per OS per window). CI: 20 shards per OS,
  diff-selected tests (`fieldkit testcost`), file-count fallback split on low duration coverage.
- **Agent harness.** Roles and reviewer verdicts (`fieldkit/lifecycle/`), `task start|watch` (UNHANDLED, STALLED, DIED),
  model choice (`choice.yaml`: agent, provider, model, reasoning), spend and account-wide quota guards, session modes,
  `fieldkit escalate` (low, high, then xhigh rungs), `fieldkit handoff` (Claude Code, Antigravity and Gorilla OpenCode
  session discovery; `--list`, `--dry-run`), `fieldkit session-review`, rotation thresholds per source, Antigravity hooks
  and an atomic successor launcher, skills on demand (`fieldkit skills find|load|check`), rules as data
  (`rules/rules.yaml` -> `rules/CORE.md`, `fieldkit rules lint`).
- **Net.** `fieldkit zero` (seat, roll call, takeover of a dead Zero), per-session ear (`peers link relay listen`),
  SITREP4 check-ins, `fieldkit sitrep check`, signed cable notes (`fieldkit peers link`), cable probes
  (`claude-health`, `claude-settings`), offload of heavy jobs to the free machine.
- **Build.** `fieldkit emerge` (26 recipes): content-addressed stages, offload, a fix judge, `emerge repair`.
  `fieldkit firefox status|next|release|handoff`, leak gate with Linux readers, `fieldkit parity os`, `fieldkit pycache`
  (compile hot modules once), `fieldkit compileonce`.
- **Everyday.** `office convert` (offline Markdown, OCR), `models gguf`, `accept` (13 everyday jobs), `power investigate`,
  `fieldkit network`, `fieldkit web` (stdlib browser drivers), `fieldkit repair`, `fieldkit pins`, `fieldkit observe`,
  `fieldkit github` (checked setup), Gorilla Size and Gorilla Trash install, Take Ownership in File Explorer,
  capture and distillation of failure-to-fix signatures (`fieldkit/capture/`).

## 4. How it keeps changes safe

Every tool has a card that says what it changes. When the AI asks to run one:

1. **Read-only tools** run straight away.
2. **Tools that change files** show a preview first. When applied, Fieldkit backs up the
   files, runs the tool, checks the result, and puts the backup back if the check fails.
   `undo` restores them later.
3. **Tools that change the system** (registry, services, power, hardware) **or cannot be
   undone** wait for your approval. Over MCP there is no way for the AI to give it.

The process runner records the programs it starts and stops only those, never a program
of the same name that you are running yourself.

## 5. Your own tools stay private

Put your own tools in a `local/` folder next to the code. Git ignores it, and Fieldkit
merges it in when it loads:

| File | What goes in it |
|------|-----------------|
| `local/tools.yaml` | Cards for your own scripts (same format as `fieldkit/desk/tools.yaml`) |
| `local/imports.yaml` | Your own folders for `fieldkit gather` |
| `local/tests/` | Tests for your own scripts; `pytest` runs them with the rest |
| `fieldkit.local.json` | Machine paths and your private words for the privacy scan |

Copy `fieldkit.local.example.json` to `fieldkit.local.json` to start. Your name and email go
in its `privacy.terms` list, so the scan finds them without them ever being written in code.

## 6. Measure it on your own model

`fieldkit exam` builds the same small test project every time and gives your model five
tasks, once with basic tools and once with Fieldkit. It talks to an OpenAI-compatible
server on your own computer (LM Studio's address by default).

```
fieldkit exam run --model <model id as your server lists it>
fieldkit exam report
```

The result on the author's laptop:

| Model | Basic tools | With Fieldkit |
|-------|-------------|---------------|
| Gemma | 1 of 5, 762 s, 8,349 tokens | 5 of 5, 410 s, 6,630 tokens |
| Qwen3 30B-A3B | 3 of 5, 1,415 s, 60,379 tokens | 5 of 5, 1,030 s, 34,455 tokens |

Five tasks on one test project, written by the same author as the tools. It shows the
effect; it does not prove it for every job.

## 7. The release gate

A release spec in `releases/` lists the tag, its tests, the files that must match what was
tested, and the claims the release notes may make, each with a proof.

```
fieldkit release check releases/<name>.yaml    CLEAR, or DO NOT PUBLISH with every reason
fieldkit release prove releases/<name>.yaml    run the tag's tests on THIS machine; record evidence
```

A claim such as "runs on Windows and Linux" passes only with a passing `prove` from each
platform for the same code. There is no `--force`: a failing gate means you fix the
release or fix the check.

## 8. Honest limits

- The Debian kernel pipeline has run for real only with a small configuration (2026-10-11),
  not yet with the full kernel.config.
- The Firefox package has not been reproduced yet: `build-harness repro` needs a second full
  build on the build machine.
- The `firefox-windows` pipeline needs the Gorilla Firefox build harness.
- The privacy scan finds patterns and the words you list. It cannot know a secret it has
  no pattern for.
- Fieldkit reads commands and files. It is **not a sandbox**.
- Office text extraction handles ordinary documents; for complex layouts, install the
  optional `[readers]` extra (markitdown, docling).
- Known faults are kept as tests marked "expected to fail", so a fix is noticed.

## 9. Layout

```
fieldkit/core     host, settings, process runner, privacy, pipeline engine, next, snapshot
fieldkit/office   read, create, check, scrub, deliver
fieldkit/build    triage + signatures, kernel, refcheck, lifecycle, pipelines
fieldkit/desk     registry (tools.yaml), cards, discover, readiness
fieldkit/exam     fixture, tasks and graders, toolsets, runner
fieldkit/thermal  proven temperature sensors, the build governor
fieldkit/buildh   Gorilla Firefox build harness: port, verify, repair, build-run, install, proof
fieldkit/leakgate the fail-closed leak and telemetry release gate
fieldkit/gdocs    Gorilla.Documentation.IBM.Style: fieldkit docs plan/prep/fill/render/check/index/guide
docs/             groups.yaml, dual-track/<group>/ layman and developer tracks, MEASUREMENTS.md
fieldkit/agent.py, mcp.py, release.py, gather.py, harvest.py
skills/           Agent Skills folders (agentskills.io); install_skills.py puts them where agents look
third_party/      adopted third-party skills, pinned, with their licenses (anthropic-skills/ADOPTION.yaml)
tests/            python -m pytest
AGENTS.md         instructions for AI agents working on this code
```

Licence: [AGPL-3.0-or-later](LICENSE). If you run a changed version as a service, its
source must stay open too.
