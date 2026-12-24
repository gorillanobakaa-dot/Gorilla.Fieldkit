# The first AI harness built for neurodivergent people

For people with ADHD, autism or dyslexia, people with no IT background, and people with no money. Free, offline, made for old laptops.

## What this is

Fieldkit is a free toolbox that runs on your own computer. It does the boring, repeatable parts of computer and software work for you, and it keeps AI coding assistants on a short, safe leash. You can use it alone at a terminal, with no AI and no internet, or together with an AI assistant. The commands are the same either way.

It is built for people with ADHD, autism, dyslexia or bipolar disorder, for people who never studied IT, and for old laptops.

## Should you download it?

Yes, if you use Fieldkit today: version `v0.12.0` collects 1,025 accepted changes made since `v0.11.1` on 19 December 2026. Yes, if you are new: the first screens now always show you a way forward.

## Why this matters

This version is about calm. One request is one screen, an old laptop has less to do, and no money is spent twice on the same finished job. Everything we learned in a month of nonstop work is in the download, not only on our laptop.

---
# In plain language: everything in this release

This is the complete explanation, not a summary of one. Nothing below is behind a link.

<!-- plain-language track: in full, on this page -->

### Why this release exists

Most AI tools are built by engineers, for engineers. They leave questions open, fill the screen, and bill you for every word. Fieldkit is built for the people that leaves out: people with ADHD, autism, dyslexia or bipolar disorder, autistic people who do not speak, people who never studied IT, people with little money, and people with a laptop from 2010. For some of them that laptop is the only link to other people. It must stay calm, honest and predictable, and it must never break.

**What we tried to do.** Let the computer do long work by itself, for days, and let the person stay in charge without having to watch it. That needs three things: screens a tired person can read, a helper that does not wear out an old laptop, and no money spent twice.

**How the month went.** For a month Fieldkit ran day and night on one laptop, building and repairing itself. About 2,000 accepted changes went in since 3 December. Version 0.11.1, on 19 December, carried the first half. This version carries the second: 1,025 accepted changes in five days, up to 357 in one day.

**What went wrong, and why we tell you.** On 20 December one repair locked every AI session on the computer for 43 minutes, because it worked inside the copy that the safety checks run from. Another day the same finished job was paid for six times. A screen let a person approve things they had not read. Each fault was traced to its cause, repaired in the program itself, and given a test that fails if the fault comes back. Then all 409,000 lines of the project were put on a list to be read one by one, to find the faults nobody had met yet. About 402,000 have been read.

**What you get.** Everything that came out of it. When you download this version, the same repairs, the same checks and the same helpers that run on our laptop run on yours. Picture a car after a month of test driving: the rattles the driver heard were fixed before you get the keys.

### What you will notice

**One request, one screen**
- Before: Several requests stood on one long page. The command for one request opened all of them, and pressing `A` twice, as many people do to be done with it, approved things they had not read.
- After:  `fk review 1` opens request 1 and nothing else, and `A` or `A A` is the same single yes. On the main list, `A A` says yes to everything, on purpose; old requests are left out and named. The screen starts with what it is, what happens if you say yes, what happens if you leave it, the worst case, and how to undo it. Picture one letter on the table instead of the whole post bag.

![One request on one screen: what it is, if you approve, if you leave it, worst case, undo](https://raw.githubusercontent.com/gorillanobakaa-dot/Gorilla.Fieldkit/v0.12.0/docs/img/v0.12.0/one-request.png)
- Affects: Everyone, most of all people with ADHD, autism or dyslexia

**Four things at most**
- Before: A screen could ask you to keep seven or more things in mind.
- After:  People hold about four things in mind at once (Cowan, 2001). That is now a written rule for every screen, command and tool Fieldkit gets. The waiting list shows what each request is about in one line.

![The waiting list: three requests, one line of reason each](https://raw.githubusercontent.com/gorillanobakaa-dot/Gorilla.Fieldkit/v0.12.0/docs/img/v0.12.0/waiting-list.png)
- Affects: Everyone

**No open questions**
- Before: A message could say only "file missing", and leave you to wonder who deleted it and whether it was your fault.
- After:  A message says what happened, why, whether anything is lost, and the next step. A program runs the commands in an empty home folder, as a new user would, and fails when a message leaves a question open.
- Affects: Everyone

**The first minutes**
- Before: Some first screens ended with nothing to press.
- After:  Every first screen shows the next key or the next command. A program walks through them and fails when one is a dead end.
- Affects: Every new user

**Your own words**
- Before: You had to know the name of a tool.
- After:  Write what is wrong, in your own words. `fk what my laptop is too hot` finds it, with no AI and no internet.

![You type: my laptop is too hot. Fieldkit offers one numbered choice](https://raw.githubusercontent.com/gorillanobakaa-dot/Gorilla.Fieldkit/v0.12.0/docs/img/v0.12.0/your-own-words.png)
- Affects: Everyone

**Where a project stands**
- Before: You asked an AI assistant "how far are we?", paid for the answer, and got a different one each time.
- After:  `fk roadmap` shows one page: what is done, what is going on, what comes next. A program writes it from facts, not an AI. It works for any project, also a recipe book.

![A roadmap page of a recipe book: two of five stages done](https://raw.githubusercontent.com/gorillanobakaa-dot/Gorilla.Fieldkit/v0.12.0/docs/img/v0.12.0/roadmap.png)
- Affects: Everyone

**Your AI sessions in one place**
- Before: Ten separate tools read AI sessions, each with its own name. Asked what one stretch of work had cost, one said $693 and another $2,275, because the first looked at one session only.
- After:  `fk session` is the one door: list, find, read, cost, stop and hand over, for every assistant on the computer. The old names still work.

![A list of three AI sessions with their last use, model and title](https://raw.githubusercontent.com/gorillanobakaa-dot/Gorilla.Fieldkit/v0.12.0/docs/img/v0.12.0/sessions.png)
- Affects: Everyone who uses an AI assistant

**What it costs**
- Before: It was hard to see what an assistant had cost you.
- After:  `fk session cost --week` shows it in dollars, per assistant and per model.

![The cost of a week of AI sessions in dollars](https://raw.githubusercontent.com/gorillanobakaa-dot/Gorilla.Fieldkit/v0.12.0/docs/img/v0.12.0/cost.png)
- Affects: Everyone who pays for AI

**Nothing paid for twice**
- Before: A finished job could be started and paid for again. In the worst case one finished job was paid for six times in less than two hours.
- After:  Before a paid job starts, a program looks whether the fault is still there and whether somebody already did the work. When a job answers "nothing left to do", nobody is paid to ask again.
- Affects: Everyone who pays for AI

**Old laptops**
- Before: The helper that wakes every 5 minutes used 26 to 60 seconds of processor time each round, on a fast laptop, and 250 MB of memory.
- After:  A round uses about 3 seconds and 63 to 76 MB. On an old laptop the maker's fan control reacts late, so Fieldkit limits the work itself and does not wait for the heat.
- Affects: Everyone, most of all people with a laptop from 2010

**Faster parts in Rust**
- Before: Most of Fieldkit is written in Python, which has to start again for each small task.
- After:  The parts that run most often or read the most are moving to Rust, a language that makes small, fast programs. The Rust code doubled in this version, from 17,000 to 35,500 lines: the program that reads your AI sessions, the search, and the messenger that carries each safety question. One honest limit: the download brings the session reader ready to run on common computers. The safety messenger still has to be built, so a new install uses the Python one, with the same rules.
- Affects: Everyone; you notice it as less waiting

**Safety checks that do not slow you down**
- Before: The check before each step of an assistant took 0.3 to 0.4 seconds, and it also refused harmless commands because of one word in them.
- After:  The check takes about 0.1 seconds. It looks at what a command does, not at the words in it. Refusals fell from about 100 to 42 in every 1,000 commands, and a refusal names the right command.
- Affects: Everyone who uses an AI assistant

**A file that is open**
- Before: A step failed because a program held the file, and you had to find out which one.
- After:  Fieldkit handles the open file. If that window has unsaved text, it leaves it alone and puts the new text beside it. You never have to remember to close things.
- Affects: Everyone

**Slow is not dead**
- Before: A quiet job could be stopped because a clock ran out.
- After:  Fieldkit stops work only on proof that it failed. A slow computer or a long queue is not a failure.
- Affects: Everyone, most of all people with a slow computer

**Mistakes are not repeated**
- Before: A lesson was written down and forgotten.
- After:  Every mistake goes on a "do not do this" list with what it cost, what to do instead, and, where one exists, the test that guards it. It has 226 entries, and an assistant is shown the right ones before it touches that part. You can read it: `fk dont`.
- Affects: Everyone

**Tests that really test**
- Before: A test could be green and notice nothing.
- After:  A program breaks Fieldkit on purpose, one line at a time, and looks whether a test notices. There were 246 such lists at the last version and there are 446 now. Picture a fire drill for the smoke alarm.
- Affects: Everyone, without seeing it

**Your language**
- Before: Parts of Fieldkit changed language without asking.
- After:  Fieldkit speaks English unless you choose Spanish, Italian, Portuguese or Romanian. Other languages were removed: five kept well are better than seventeen kept badly.
- Affects: Everyone

**School and university work**
- Before: Help for students was split over 27 tools.
- After:  `fk academic` is one tool. You say the step: sources, style, check, finish.
- Affects: Students

**One owner at a time**
- Before: Two assistants could work on the same file and undo each other's work.
- After:  Fieldkit sees work that is not sent yet and warns both. When a person decides, only that person can take the decision back.
- Affects: Everyone with more than one assistant

### Deliberately not done

- **Closing your programs by surprise** — Fieldkit asks only the window that holds the file it needs, and never one with unsaved text.
- **An AI that picks the most expensive model by itself** — You decide, so you control the cost.
- **Removing the old Python session readers** — The Rust programs come ready-made for the first time in this version. The old ones go only after the new ones are proven on computers that are not ours.
- **A promise that everything is finished** — Assistants are still refused about 42 times in 1,000 commands. The goal is under 5. We will read the logs again after this version.

### Privacy and security

No telemetry, analytics or crash reports are added. Fieldkit does not report to us or to anybody else. It sends your work to GitHub only when you use it for that. Session logs, costs and reports stay on your computer. During this month we found that our own tool had written the name of our computer into public comments. We removed it, and Fieldkit no longer writes a computer name there.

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
cd Fieldkit && git fetch --tags origin && git checkout v0.12.0
```
✓ Git says `HEAD` is now at `v0.12.0`.

**Step 3:** Check the version.
```
python -m fieldkit --version
```
✓ It prints `0.12.0`.

**Step 4:** Check that the install is complete and add anything missing.
```
fk portable apply
```
✓ It lists every safety check, helper and timer as present.

**To go back:** Run `git checkout v0.11.1` inside your `Fieldkit` folder, or `fk undo` after `fk update`.

### If something goes wrong

**`fk` is not recognized in a new terminal window**
The folder with the `fk` launcher is not on your PATH yet.
What to do: Open a new terminal, or run `python -m fieldkit` with the same words.
Status: known

**An assistant's command is refused**
Fieldkit still refuses some harmless commands of an AI assistant.
What to do: Nothing. The refusal tells the assistant the right command.
Status: being improved

### Common questions

**Q: Do I need an AI assistant to use it?**
A: No. The commands work at a terminal with no AI. The internet is needed only for what lives there, such as an update or sending your work to GitHub.

**Q: Will it run on my old laptop?**
A: It is designed for a laptop from about 2010 with 2 cores, 2 to 4 GB of memory and a slow disk. We measured it on a newer laptop and counted processor seconds, so tell us if yours struggles. One limit today: it needs Python 3.11, which does not run on Windows 7. A Windows 7 laptop needs a light Linux first.

**Q: How do I go back if something breaks?**
A: Run `fk undo`. It lists what changed and puts it back.

**Q: Who tested the screens?**
A: The owner of the project, who is neurodivergent, used them every day and said, plainly, what did not work.

**Q: Is there research behind this?**
A: Yes. `docs/research/WHY-FIELDKIT-EXISTS.md` lists each study, what we built because of it, and what the study does not prove.

### Bottom line

A month of nonstop work went into this, and this version holds its second half. One request is one screen. The background helper needs a small part of the work it needed before. Finished work is not paid for twice, and every mistake we made is written down with the test that guards against it wherever there is one. It is not perfect: some harmless commands are still refused, and the Rust programs are new. If you find computers tiring, this was built with you in mind, not adapted for you afterwards.

### Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| 1,025 accepted changes since 0.11.1 | 📄 stated in input | pull request numbers in the merges v0.11.1..main, counted 2026-12-24 |
| A helper round fell from 26-60 s to about 3 s of processor time | 📄 stated in input | 26 to 60 s on 2026-12-22; eight rounds on 2026-12-24, median 3.2 s |
| The safety check fell from 0.3-0.4 s to about 0.1 s | 📄 stated in input | one call takes 0.11 s (0.3 to 0.4 s before) |
| 43 minutes of locked sessions on 20 December | 📄 stated in input | docs/incidents/2026-12-20-live-copy-lockout.md |
| Rust code grew from 17,036 to 35,516 lines | 📄 stated in input | lines of rust/**/*.rs at both versions |
| Four things at most helps neurodivergent readers most | 🤖 model inference | *(none — model judgment)* |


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
# Every tool in this release (394)

Each line is one tool that is new or changed since v0.11.1 (14): the command you type, what it does, and the systems it runs on. This list is made from the tool cards, so nothing the release carries is left off it. The tools that did not change follow the table by name; `fieldkit explain TOOL` explains any of them.

| command | what it does | runs on |
|---|---|---|
| `fieldkit academic` | Academic writing helper: set up a course, find sources, check references, style, language and plagiarism, build and finish the paper; one subcommand each (fk academic) | windows, linux |
| `fieldkit cmd` | A command is checked before it is given - every fieldkit command in a text (a sudoers line, a brief, an inbox command, a doc, a bash -c, a PowerShell line) looked up in the LIVE argparse command tree (fieldkit/core/cmdtree.json, regenerated from every verb's own parser; a stale tree fails CI); exit 3 on an unknown verb or sub-verb with the closest real command (did you mean: fieldkit build-harness leakgate). The same lookup refuses an unknown verb in inbox add and task lint/start, gives the program its did-you-mean for a mistyped command, and scans docs, rules, skills, cards and generated unit lines in CI | windows, linux, darwin |
| `fieldkit icons crisp` | Crisp transparent icons for any project - describe, make, check, repair (transparent corners, subject fills the frame, a Lanczos frame per size) | windows, linux |
| `fieldkit flow` | The one runner: fk flow run NAME runs a YAML workflow with checkpoints, resume, an event log and triage-first failures; flow plan fits this machine; flow bench proves the speed | windows, linux |
| `fieldkit free` | A file somebody left open never stops the work - free PATH makes it replaceable: replace, write in place, close only the window that shows it (never one with unsaved text), else a dated backup plus NAME.new that goes in by itself later; free list shows what was closed, reopened or parked | windows, linux, darwin |
| `fieldkit audit --format json` | Every audit (requests, ci, claims, supervisor, git evidence), any file or YouTube link to Markdown, one AI session as Markdown, which tools (yt-dlp, whisper, ffmpeg, git, gh) are missing with an approved install plan, and which failures came back after a promise to repair them | windows, linux |
| `fieldkit keeper tick` | Work never waits for a model turn: one deterministic pass (a timer runs it every 5 min while a task, PR or queued brief is open) updates BEHIND PRs, starts one fix job for a red PR and one restart for a dead task, starts queued briefs into free slots, wakes Zero when only a model can decide, cleans up ended work folders (finished job worktrees whose work is on GitHub, a few at a time), and journals each action (Windows and Linux) | windows, linux, darwin |
| `fieldkit kpi` | The 9 KPIs of the 2000-merges goal (merges today, main red, PR red share, queue time, CI machines, free job slots, idle sessions, blocked PRs, model money) with thresholds and one responsible actor each; exit 3 when one is in alarm. Also: where is the limit now, before and after a change, one merge batch step by step | windows, linux |
| `fieldkit pages` | The public site (site/ and llms.txt) built from README.md - build writes it, check fails on drift from the README, a tracker, cookie, web font, script, a picture without alt text, or a page over 400 words | windows, linux, darwin |
| `fieldkit plan` | Where the harness plan stands - the current phase of the plan's Order table, its open items, the items merged pull requests finished; --write marks them DONE; the one line zero, the handovers and the room hook carry. `plan progress` (fk progress) is the burndown from git history, no model, says whether the plan is shrinking or growing. `plan master` (fk master) is the ONE master plan - one left number, the owner's copy generated from it, and the gate that finds a second list | windows, linux |
| `fieldkit roadmap` | Where a job or project stands on one page, written by a program: fk roadmap, init, write, tick; plain words, any project, ro/en, no model | windows, linux, darwin |
| `fieldkit session` | One front door for every AI-session tool: fk session list, find, read, export, cost, audit, verify, send, control, rotate, handoff, kpi and the rest; no verb shows them as a tree | windows, linux |
| `fieldkit tester-path` | Run the commands a tester is given from an empty home folder and hand them over only when no message leaves a reader with an open question (--sweep runs every fk short name) | windows, linux |
| `fieldkit tree` | Every harness as one tree: what GitHub, sessions, icons, screens, Firefox, kernel and OpenCode tools can do, with their cookbooks; fk github and fk session open their own | windows, linux, darwin |

## Unchanged since v0.11.1 (380)

`fieldkit accept` · `fieldkit admit` · `fieldkit kit agent-sandbox` · `fieldkit agents` · `fieldkit analytics` · `fieldkit antigravity` · `fieldkit antigravity check` · `fieldkit antigravity doors` · `fieldkit antigravity` · `fieldkit antigravity migrate-workflows` · `fieldkit antigravity start-session` · `fieldkit app` · `fieldkit appcapture` · `fieldkit autoaccept` · `fieldkit autopilot` · `fieldkit build-harness build-run` · `fieldkit build-harness capture` · `fieldkit build-harness clip-check` · `fieldkit build-harness decode-test` · `fieldkit build-harness leakgate` · `fieldkit build-harness leakgate-ci` · `fieldkit build-harness leakgate-selftest` · `fieldkit build-harness pref-bisect` · `fieldkit build-harness profile-check` · `fieldkit build-harness release-roundtrip` · `fieldkit build-harness release-shots` · `fieldkit build-harness request` · `fieldkit kit black-gorilla-theme` · `fieldkit kit blast-radius` · `fieldkit repair brace-parity-check` · `fieldkit brain` · `fieldkit brain-lessons` · `fieldkit brevity` · `fieldkit bugreport` · `fieldkit build-harness` · `fieldkit canary` · `fieldkit capture` · `fieldkit capture clean --json` · `fieldkit capture slate` · `fieldkit cards distill` · `catchup` · `fieldkit ci` · `fieldkit kit citation-fixer` · `fieldkit capture audit` · `code-review` · `code-review-doctor` · `fieldkit compileonce` · `fieldkit cost` · `fieldkit cost firstcall` · `fieldkit repair cp1252-stdout-fix` · `debian-kernel-project` · `fieldkit default-terminal` · `fieldkit docs` · `fieldkit doctor` · `fieldkit drift` · `dual-track` · `fieldkit kit duplicate-report --action report` · `fieldkit kit elevate` · `fieldkit emerge` · `fieldkit kit env-bootstrap` · `fieldkit escalate` · `fieldkit eta` · `fieldkit evidence check` · `fieldkit evidence fetch` · `fieldkit evidence import` · `fieldkit repair evidence-macho-extract` · `fieldkit evidence render` · `fieldkit evidence search` · `fieldkit evidence show` · `fieldkit evidence sources check` · `fieldkit evidence sources find` · `fieldkit evidence sources probe` · `fieldkit exam` · `fieldkit explain` · `fieldkit kit fan-installer` · `fieldkit ff-ftl-repair` · `fieldkit ff-lesson-preflight` · `fieldkit ff-manifest-verify` · `fieldkit audio` · `fieldkit backup` · `fieldkit backup remind` · `fieldkit backup usb` · `fieldkit cookbook` · `fieldkit cv` · `fieldkit find` · `fieldkit firefox` · `fieldkit firmware check` · `fieldkit gtk-theme check` · `fieldkit icons` · `fieldkit icons cache` · `fieldkit jobs` · `fieldkit leftovers` · `fieldkit mac` · `fieldkit macair` · `fieldkit firefox oneshot` · `fieldkit kit firefox-scripts` · `fieldkit fit` · `fieldkit.aliases` · `fieldkit friction` · `fieldkit gh` · `fieldkit github` · `fieldkit goal` · `fieldkit kit gohang` · `fieldkit pipeline run gorilla-opencode` · `fieldkit size --json` · `fieldkit size newest --json` · `fieldkit size apply --json` · `fieldkit size bench --json` · `fieldkit size compare --json` · `fieldkit size copy --json` · `fieldkit size dupes --json` · `fieldkit size empty --json` · `fieldkit size find --json` · `fieldkit size free --json` · `fieldkit size hash --json` · `fieldkit size move --json` · `fieldkit size profile --json` · `fieldkit size recycle --json` · `fieldkit size reparse --json` · `fieldkit size trash --json` · `fieldkit size types --json` · `fieldkit size undo --json` · `fieldkit size watch --json` · `fieldkit kit gpnh-bench` · `gpudecode` · `fieldkit handoff` · `fieldkit handover` · `fieldkit capture project firefox` · `fieldkit capture project kernel` · `fieldkit capture project opencode` · `fieldkit harvest discover` · `fieldkit harvest --find` · `fieldkit hdmi` · `fieldkit kit hdmi-harness` · `hdmi-tv-wake` · `fieldkit heal-round` · `fieldkit hog` · `fieldkit hog budget` · `fieldkit hog churn` · `fieldkit hog consoles` · `fieldkit.hookd.switch` · `fieldkit hub` · `fieldkit i18n` · `fieldkit ideas` · `fieldkit idle report` · `fieldkit image` · `fieldkit inbox` · `fieldkit install preflight` · `install-ps1` · `install-sh` · `fieldkit install` · `fieldkit installed` · `fieldkit build-harness installer-test` · `fieldkit integration` · `inventory` · `fieldkit models jobmodel` · `fieldkit repair keep-both` · `fieldkit kernel-preflight` · `fieldkit kerneltweak` · `fieldkit laptop` · `fieldkit laptop rules` · `fieldkit build-harness leakgate-runs` · `fieldkit lessons add` · `fieldkit lessons check` · `fieldkit lessons collect` · `fieldkit lex find` · `fieldkit lex get` · `fieldkit lex silence` · `fieldkit lifecycle` · `linkcheck` · `fieldkit.core.longpath` · `fieldkit machine` · `fieldkit mandate` · `fieldkit mandate gate` · `fieldkit mandate inbox` · `fieldkit mandate install-hooks` · `fieldkit many` · `fieldkit kit markdir-ignore` · `fieldkit mcp` · `fieldkit merge-driver` · `fieldkit ship train` · `fieldkit metrics` · `fieldkit repair missing-import-fix` · `model-eval` · `model-eval-grade` · `fieldkit models` · `fieldkit models bench` · `fieldkit models gguf` · `fieldkit models menu` · `fieldkit models preset` · `fieldkit models profile` · `fieldkit models remember` · `fieldkit models scorecard` · `fieldkit models tune` · `fieldkit kit msdocs` · `fieldkit mutate` · `fieldkit net antenna` · `fieldkit net route` · `fieldkit kit nettriage` · `fieldkit network` · `fieldkit next` · `fieldkit build-harness night-pack` · `fieldkit observe` · `fieldkit office` · `fieldkit once` · `fieldkit onestart` · `fieldkit orchestrate` · `fieldkit orchestrate job` · `fieldkit orchestrate load` · `fieldkit orchestrate offload` · `fieldkit orchestrate place` · `fieldkit orchestrate job session` · `fieldkit orchestrate split` · `fieldkit overhead` · `fieldkit override` · `fieldkit parity` · `fieldkit parity os` · `fieldkit office form-bbox-check` · `fieldkit office fillable-check` · `fieldkit peers ear` · `fieldkit peers link` · `fieldkit peers link agents` · `fieldkit peers link connect` · `fieldkit peers link find` · `fieldkit peers link heal` · `fieldkit peers link inbox` · `fieldkit peers link keepalive` · `fieldkit peers link probe` · `fieldkit peers link relay` · `fieldkit peers link rescue` · `fieldkit peers link restart` · `fieldkit peers link setup` · `fieldkit peers link startcheck` · `fieldkit peers link toolset` · `fieldkit peers link verify-start` · `fieldkit peers link watchdog` · `fieldkit peers list` · `fieldkit peers send` · `fieldkit peers shot` · `fieldkit peers try` · `fieldkit peers type` · `fieldkit peers unread` · `fieldkit peers wait` · `fieldkit permanence check` · `pfind` · `fieldkit repair pid-guarded-stop` · `fieldkit pins` · `fieldkit pipeline` · `fieldkit repair plan-row-insert` · `fieldkit.desk.platformcheck` · `fieldkit pool plan` · `fieldkit portable` · `fieldkit power` · `fieldkit powertoys profile` · `fieldkit office pptx-chart-check` · `fieldkit office pptx-master-check` · `fieldkit office pptx-schema-verdict` · `fieldkit build-harness pref-conflicts` · `fieldkit prefix-diff` · `fieldkit.core.preflight` · `fieldkit kit preflight-backup` · `fieldkit prepare` · `fieldkit privacy scan` · `profilefix` · `fieldkit project` · `fieldkit kit prompt-audit` · `fieldkit kit prompt-tokens` · `fieldkit repair ps-compat-check` · `fieldkit repair pwsh-parent-chains` · `fieldkit repair pwsh-syntax-check` · `fieldkit pycache audit` · `fieldkit pycache compare` · `fieldkit pycache profile` · `fieldkit pycache warm` · `fieldkit pyliterals` · `fieldkit cards rationale` · `fieldkit recyclebin` · `fieldkit refcheck` · `fieldkit refusals` · `fieldkit regress` · `fieldkit release` · `fieldkit release check` · `fieldkit build-harness release-publish` · `fieldkit release table` · `fieldkit release verify` · `rental-inventory-photos` · `fieldkit repro compare` · `fieldkit review` · `fieldkit.autopilot.room` · `fieldkit rotate` · `fieldkit roundup` · `fieldkit route` · `fieldkit rules` · `fieldkit rules` · `fieldkit runbook` · `fieldkit scratch` · `fieldkit.lifecycle.screenguard` · `searchfox` · `fieldkit send` · `sensors-gorilla` · `fieldkit sessions` · `fieldkit agent-sessions control` · `fieldkit sessions hidden` · `fieldkit sessions tag` · `fieldkit ship` · `fieldkit ship preflight` · `fieldkit shot` · `fieldkit shot` · `fieldkit shot speedtest` · `fieldkit shot verdict` · `fieldkit signin` · `fieldkit sitrep` · `fieldkit size-dupfuncs` · `fieldkit skills validate --strict` · `fieldkit skills package` · `fieldkit skills sets` · `fieldkit skills` · `fieldkit snapshot diff` · `fieldkit software` · `fieldkit stranger` · `fieldkit survey` · `fieldkit kit sweep-encoding` · `fieldkit sync` · `fieldkit ownership take-drive` · `fieldkit ownership take` · `fieldkit ownership install-helper` · `fieldkit task` · `fieldkit task adapters` · `fieldkit teach` · `fieldkit telemetry` · `fieldkit terminal` · `fieldkit testcost` · `fieldkit theme` · `fieldkit thermal budget` · `fieldkit thermal ensure` · `fieldkit thermal monitor` · `fieldkit thermal profile` · `thermal-profile-daemon` · `fieldkit thermal sensors` · `fieldkit tidy` · `fieldkit timers` · `fieldkit tinymodel dataset` · `fieldkit kit tool-discipline-benchmark` · `fieldkit.autopilot.toolrouter` · `fieldkit tools external` · `fieldkit repair tpfan-config-verify` · `fieldkit.desk.trashmenu` · `fieldkit trim` · `fieldkit uk-data` · `fieldkit undo` · `fieldkit update` · `fieldkit kit validate-json` · `fieldkit kit validate-pwsh` · `videokit` · `fieldkit ideas vision-check` · `fieldkit voice` · `fieldkit wait` · `fieldkit web browsers` · `fieldkit web doctor` · `fieldkit web download` · `fieldkit web fetch` · `fieldkit web more` · `fieldkit web search` · `fieldkit webtest` · `fieldkit wifi card` · `fieldkit wifi channels` · `fieldkit wifi doctor` · `fieldkit wifi scan` · `fieldkit wifi upgrade` · `fieldkit kit wifiradios` · `fieldkit win-kb find` · `fieldkit win-kb fix` · `fieldkit win-kb get` · `fieldkit winadmin` · `fieldkit kit windows-diagnostics` · `wintrace` · `fieldkit wintweak` · `fieldkit repair worktree-classify-recycle` · `fieldkit xzcheck` · `fieldkit zero`

## Why these tools exist (14 of 14 explained so far)

The problem each tool solves and the danger it covers, in plain words. The full explanation of any tool: `fieldkit explain TOOL`.

- **`fieldkit academic`**: Help for school and university work was split into 27 separate tools (countries, types, init, refs, style, language, plagiarism, build, finish and so on). A student, or a small model, had to pick the right one among hundreds. It protects against: lost tools, duplicate cards and picking the wrong near-copy; every old name keeps working
- **`fieldkit cmd`**: Instructions often contain commands that do not exist, because they were typed from memory. It protects against: Invented or outdated commands in documents, briefs and approvals.
- **`fieldkit icons crisp`**: A program icon made from an AI picture keeps a solid black or white square behind it, so on the desktop the emblem looks small and blurry. It protects against: Opaque corners, a shrunken subject, dark or light edge fringe, a nearest-neighbour small frame, a one-line picture prompt.
- **`fieldkit flow`**: Session, GitHub and build work each had their own loop; a stopped run could not resume and a model had to babysit every step. It protects against: a stopped run that restarts from zero, a failure that is diagnosed twice, a model asked for something a script can fix
- **`fieldkit free`**: A person leaves files open all the time; Windows then refuses to replace them and the program only crashed. It protects against: Lost work from a forced close, and silent stale pages.
- **`fieldkit audit --format json`**: Checking claims about work, or turning a video or file into readable text, needs many separate tools. It protects against: Unverified claims and unreadable source material.
- **`fieldkit keeper tick`**: Finished checks and dead jobs wait until somebody happens to look. It protects against: Stalled queues, dead background jobs and wasted model usage on routine chores.
- **`fieldkit kpi`**: The goal is 2000 merges a day, fully autonomous, and nobody was told when the pace fell or whose job it was to fix it. It protects against: silent slowdowns, alarms nobody owns, alarms repeated every pass, and a number that reads green only because it could not be read
- **`fieldkit pages`**: A person with ADHD, dyslexia, no money or an old laptop searches for help and never finds Fieldkit, or an AI assistant describes it wrongly. It protects against: Site text that drifts from the README, and trackers, cookies, web fonts or scripts on the pages.
- **`fieldkit plan`**: A long project plan is hard to read and its real position is unclear. It started with 57 rows and had 188 two days later, and nobody could see that rows were added faster than they were finished. It protects against: Working on the wrong item, and a plan that never finishes because its total keeps growing.
- **`fieldkit roadmap`**: To learn where a big job stands you had to ask a model, and each answer cost minutes and tokens and could differ from the last one. It protects against: a status that depends on a model's memory, and a stale page that looks fresh
- **`fieldkit session`**: Ten Fieldkit tools read AI sessions, each under its own name, and nobody can remember them; the same question got different answers. It protects against: a wrong or forgotten tool name, and a session question that is never answered
- **`fieldkit tester-path`**: A message that only says "file missing" makes a reader ask who deleted it, and what it was for. It protects against: Errors, refusals and "nothing here" lines with no why, no word on loss and no next step.
- **`fieldkit tree`**: Fieldkit has hundreds of commands and nobody, person or model, can see which ones belong together. It protects against: a tool that exists and is never found, and a second tool written for the same job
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

## Every short command, in plain words

Type `fk NAME` (or `fk NAME value`): it shows the full command, then runs it. Grouped by what it starts.

**academic**

- `fk ac` - school and university work: one tool, the step is the next word (fk ac countries, fk ac check, fk ac refs)

**agent-sessions**

- `fk id` - the id of this session, for any coding agent (Claude Code, Codex, Antigravity, Kiro, ...)
- `fk session.control` - control your AI sessions: pick, stop, pause, resume, restart, clear context; here and on linked computers
- `fk sessions` - your open AI sessions as one table: id, last active, agent, title; sessions another started sit under it
- `fk sessions-find` - find a past session of any coding agent (Claude Code, Codex, Antigravity, agy, Gorilla OpenCode, Kiro, IBM Bob, ChatGPT) by id, title or project
- `fk sessions-read` - print one session of any coding agent as readable text, read-only
- `fk sessions-where` - where each coding agent keeps its sessions on this computer, and which of those exist

**agents**

- `fk agents` - ask another agent in Economy mode or check SSH readiness

**analytics**

- `fk gh-lessons` - learn from every failed check on GitHub: read, group, show what is new

**antigravity**

- `fk ag-export` - save the newest Antigravity session as a Markdown file on your Desktop (the app has no export button); add an ID or --out to choose

**audio**

- `fk speaker-loudness-fix` - Loudness compressor for quiet laptop speakers with undo (old name kept)
- `fk speaker-loudness-status` - Is the speaker loudness compressor installed and active (old name kept)

**audit**

- `fk audit` - every audit: requests, ci, claims, git and more
- `fk relapse` - which failures came back after a promise to repair them, read from a session log

**brevity**

- `fk endex` - end a session safely: archive, wait or one wake line (SESSION or all)
- `fk hold` - stop every push, merge and re-run until resume
- `fk resume` - lift the hold: pushes and merges run again
- `fk sitrep-of` - what a session is doing, read from disk, nobody woken (SESSION or all)

**bugreport**

- `fk bug.report` - report a bug or ask for a feature upstream, one step at a time

**build-harness**

- `fk bh` - the Firefox build harness: one tool, the step is the next word (fk bh status, fk bh next, fk bh start)
- `fk symptom` - describe what you see; get the tool that diagnoses it

**capture**

- `fk agy-clean` - preview and confirm sending eligible Antigravity data to Trash
- `fk antigravity-clean` - preview and confirm sending eligible Antigravity data to Trash
- `fk bob` - preview, list targets, or clean slate IBM Bob CLI and IDE
- `fk bob-clean` - preview and confirm sending eligible IBM Bob data to Trash
- `fk bob-ide` - preview, list targets, or clean slate IBM Bob CLI and IDE
- `fk bobide` - preview, list targets, or clean slate IBM Bob CLI and IDE
- `fk claude` - preview, list targets, or clean slate Claude Code and Claude Desktop
- `fk claude-clean` - preview and confirm sending eligible Claude data to Trash
- `fk claude-code` - preview, list targets, or clean slate Claude Code and Claude Desktop
- `fk claude-desktop` - preview, list targets, or clean slate Claude Code and Claude Desktop
- `fk clean-agy` - preview and confirm sending eligible Antigravity data to Trash
- `fk clean-antigravity` - preview and confirm sending eligible Antigravity data to Trash
- `fk clean-bob` - preview and confirm sending eligible IBM Bob data to Trash
- `fk clean-claude` - preview and confirm sending eligible Claude data to Trash
- `fk clean-codex` - preview and confirm sending eligible Codex data to Trash
- `fk clean-copilot` - preview and confirm sending eligible GitHub Copilot data to Trash
- `fk clean-gemini` - preview and confirm sending eligible Gemini CLI data to Trash
- `fk clean-gorilla-opencode` - preview and confirm sending eligible Gorilla OpenCode data to Trash
- `fk clean-kiro` - preview and confirm sending eligible Kiro data to Trash
- `fk clean-opencode` - preview and confirm sending eligible OpenCode data to Trash
- `fk clean-qwen` - preview and confirm sending eligible Qwen Code data to Trash
- `fk codex` - preview, list targets, or clean slate Codex CLI and App
- `fk codex-clean` - preview and confirm sending eligible Codex data to Trash
- `fk codex-cli` - preview, list targets, or clean slate Codex CLI and App
- `fk copilot` - preview, list targets, or clean slate GitHub Copilot
- `fk copilot-clean` - preview and confirm sending eligible GitHub Copilot data to Trash
- `fk gemini` - preview, list targets, or clean slate Gemini CLI
- `fk gemini-clean` - preview and confirm sending eligible Gemini CLI data to Trash
- `fk gemini-cli` - preview, list targets, or clean slate Gemini CLI
- `fk gh-copilot` - preview, list targets, or clean slate GitHub Copilot
- `fk github-copilot` - preview, list targets, or clean slate GitHub Copilot
- `fk gorilla` - preview, list targets, or clean slate Gorilla OpenCode
- `fk gorilla-opencode` - preview, list targets, or clean slate Gorilla OpenCode
- `fk gorilla-opencode-clean` - preview and confirm sending eligible Gorilla OpenCode data to Trash
- `fk gorilla.opencode` - preview, list targets, or clean slate Gorilla OpenCode
- `fk ibm-bob` - preview, list targets, or clean slate IBM Bob CLI and IDE
- `fk kiro` - preview, list targets, or clean slate Kiro CLI, IDE, and Crew
- `fk kiro-clean` - preview and confirm sending eligible Kiro data to Trash
- `fk kiro-cli` - preview, list targets, or clean slate Kiro CLI, IDE, and Crew
- `fk kiro-crew` - preview, list targets, or clean slate Kiro CLI, IDE, and Crew
- `fk kirocrew` - preview, list targets, or clean slate Kiro CLI, IDE, and Crew
- `fk lesson-start` - start recording a lesson after the slate is clean
- `fk lesson-state` - is a lesson recording, for which lesson, until when
- `fk lesson-stop` - stop the lesson and distill what was recorded
- `fk open-code` - preview, list targets, or clean slate upstream OpenCode
- `fk opencode` - preview, list targets, or clean slate upstream OpenCode
- `fk opencode-clean` - preview and confirm sending eligible OpenCode data to Trash
- `fk qwen` - preview, list targets, or clean slate Qwen Code CLI and Desktop
- `fk qwen-clean` - preview and confirm sending eligible Qwen Code data to Trash
- `fk qwen-code` - preview, list targets, or clean slate Qwen Code CLI and Desktop
- `fk slate` - every folder where agents left scripts: counts and full paths on one screen
- `fk slate-wipe` - preview, then (with --apply, you type WIPE) move agents' scratch to the Recycle Bin

**cards**

- `fk cards` - do tool cards still match commands?
- `fk distill` - sort your own tools: publish, keep private, or merge into an existing one

**ci**

- `fk ci-steps` - Run the CI workflow's job for this OS (old name kept)
- `fk ciaudit` - Audit what CI really ran across runs (old name kept)
- `fk flaky` - tests that failed once and passed again; batch checks skip them
- `fk gen` - rebuild the generated files (never committed)
- `fk mainred` - is main green, and which merge broke it
- `fk strikes` - Track branch CI strikes and parked branches (old name kept)
- `fk triage` - Recognize the failure in a build or CI log file (old name kept)
- `fk triage-learn` - Record a review fix as a triage signature (old name kept)

**cookbook**

- `fk home` - the one project a tool, recipe, skill or document belongs to, and all it owns
- `fk step` - the one step of a project's procedure (its cookbook) to do now
- `fk step-add` - add a step to a project's procedure; refused unless it is sound and proven
- `fk step-audit` - does every procedure step have a real hook, loop, gate or test behind it? exit 3 if not
- `fk step-done` - run that step's check; a pass moves to the next step, a fail stops
- `fk step-retire` - say that a procedure is not to be used any more, and which one to use
- `fk step-stale` - the procedures nobody has proved in the last 90 days
- `fk step-update` - change a step, or record that the procedure was seen working today

**cost**

- `fk costguard` - No cold wakes, retire idle sessions, money brake (old name kept)
- `fk economy` - check, apply, strip or restore agent economy settings
- `fk goal-cost` - What /goal costs and its warning before you turn it on (old name kept)
- `fk session-cost` - What an AI coding session costs in dollars (old name kept)
- `fk token-audit` - Where the tokens of AI coding sessions went (old name kept)

**costguard**

- `fk cap` - money spent today and this month, and your limit if you set one
- `fk retire-session` - write a session's handover and never wake it again
- `fk wake-cost` - what would waking that session cost? is it allowed?

**deadend**

- `fk deadend` - walk the first-run screens; fails when one ends with no key or command to go on

**default-terminal**

- `fk old-terminal` - put back the command window you had before use-terminal
- `fk use-terminal` - open every command window in Windows Terminal (undo: fk old-terminal)

**doctor**

- `fk core-doctor` - What this computer still needs before Fieldkit works (old name kept)
- `fk machine` - what this computer is, easy install
- `fk needs` - what every tool still needs here
- `fk ready` - is the small, core install complete?

**dual-track**

- `fk dual-track-cleanup` - Move the working files out of a docs folder once its Markdown is committed (old name kept)
- `fk dual-track-code-render` - Turn the filled document specs into Markdown and check them (old name kept)
- `fk dual-track-generator` - Prepare plain-language and developer documents for a source file or folder (old name kept)
- `fk dual-track-precheck` - Rule check of source files or a patch for left-behind defects (old name kept)
- `fk dual-track-release-prep` - Prepare release notes from a changelog or diff file (old name kept)
- `fk dual-track-release-render` - Turn the filled release-note specs into Markdown and check them (old name kept)
- `fk dual-track-session-prep` - Prepare documents about the work done in a git folder (old name kept)
- `fk dual-track-session-render` - Turn the filled session specs into Markdown and check them (old name kept)

**emerge**

- `fk build` - every build in one place: fk build list, fk build plan NAME, fk build run NAME, fk build status NAME
- `fk ff` - the Firefox build, step by step (fk ff status firefox-debian for the Linux one)

**find**

- `fk ask` - say what you want to do, see what Fieldkit has for it
- `fk harness` - the tools by the job they do (windows, firefox, github, ...); a name lists its tools
- `fk windows` - everything about Windows in one list: services and settings, the Microsoft docs index, take ownership, the trash menu, the Recycle Bin viewer

**fit**

- `fk fit` - what kind of developer machine this is, and which tools apply to it
- `fk setup` - the steps that set this machine up for one kind of work (fk fit names it)

**flow**

- `fk flow` - the one runner: run a workflow with checkpoints and resume, fit the plan to this machine, prove the speed
- `fk flow.bench` - speed test with synthetic logs: time, MB/s and RAM peak at three sizes
- `fk flow.plan` - how this machine reads big logs: readers, block size, RAM ceiling
- `fk flow.run` - run a workflow (data) step by step; a stopped run resumes at the first unfinished step
- `fk session.flow` - audit the whole week end to end, by itself, with resume

**gh**

- `fk ci-now` - GitHub sitrep: what runs and what waits right now (same as fk gh)
- `fk gh` - GitHub sitrep: runners used and free, the queue, pull requests, the last hour
- `fk gh-branches` - GitHub branches left over: merged or closed but not deleted, stale
- `fk gh-cache` - the GitHub Actions cache against its 10 GB limit; prune what no workflow makes
- `fk gh-close` - close a pull request another one carries (needs --why and --carried-by)
- `fk gh-docs` - what GitHub's own pages say about limits, checks, queues and rate limits, read from a local copy (--effects: the cause -> effect rules)
- `fk gh-findings` - GitHub roadblocks we measured, cost per day, fix; --check . scans a repo's workflows
- `fk gh-limits` - how many jobs GitHub lets run at once: documented, measured, and the 85 % we use; --measure re-runs the probe
- `fk gh-log` - why a pull request or run failed: first error, failing tests, known cause
- `fk gh-pr` - every open pull request with one verdict and the next step
- `fk gh-reds` - every red GitHub CI job sorted by failure kind, with the local check that catches each kind
- `fk gh-rerun` - re-run a failed GitHub run once per commit (only when GitHub says failed)
- `fk gh-runners` - check the self-hosted runner switch, its threat model and that no job can run a fork code on our machines
- `fk gh-runs` - GitHub runs now: running, waiting, failed, cancelled, with age and system
- `fk gh-since` - what happened on GitHub: merged per day, queue wait, main red to green
- `fk gh-speed` - GitHub throughput: merges per day against the goal, queue time, CI wall, slots, red by cause
- `fk gh-supersede` - cancel a queued main run that a newer main run already contains (proof, logged)
- `fk gh-update` - bring main into a pull request that is behind (GitHub update-branch)

**goal-cost**

- `fk goal.cost` - what /goal (repeat until done) costs in dollars, and the warning before you turn it on; fk goal.cost SESSION prices a real session

**guard**

- `fk heavy` - run any heavy command with the fan in Compile mode and the temperature watched

**harvest**

- `fk harvest` - read what every coding agent did: fk harvest discover finds their stores; fk harvest --find WORDS searches your scripts

**hog**

- `fk hung` - list Fieldkit programs stuck waiting for a key nobody can press; --stop ends them
- `fk liveness` - Process liveness: stalled, orphan or ok (old name kept)
- `fk procs` - Every process tree Fieldkit started (old name kept)
- `fk who` - who started this program, when and why (a name or a pid)

**hub**

- `fk hub` - the agents' live net: start, join, say, read, who, check, answer
- `fk hub-read` - new #main lines after your cursor, waiting up to 25 s

**ideas**

- `fk vision` - does any idea work AGAINST the goal? (adds a human step, a wait, a small cap): fk vision I-12 | --all

**inbox**

- `fk inbox` - things only you (the owner) can do
- `fk inbox-explain` - Zero: write an open inbox item's plain-words block (project, effects, advice)

**integration**

- `fk doors` - which tools lack a command door, a text-screen door, or work for one agent only
- `fk integrate` - write the pieces a new tool still lacks: skill, help, alias, platforms

**inventory**

- `fk code-count` - count code, tests, config and skills per project folder (was fk inventory)

**kit**

- `fk admin-run` - run an admin script with one Yes from the person (Windows)
- `fk backup-fresh` - is there a fresh backup of this file or folder?
- `fk black-theme` - a pure black, high-contrast desktop theme (Linux)
- `fk fan-install` - build and install helpers for the ThinkPad fan controller
- `fk ff-scripts` - working scripts for Firefox patch sets, call logs and privacy audits
- `fk fix-citations` - turn local Microsoft Learn paths into real web addresses
- `fk go-hang` - find the Go test package that hangs
- `fk hub-bench` - network hub and hotspot bench tests
- `fk json-check` - check that every JSON file in a folder parses
- `fk mojibake` - find text files with broken characters
- `fk ms-docs` - keep an offline copy of Microsoft Learn pages up to date
- `fk net-triage` - why is the internet not working? (Windows)
- `fk no-index` - tell search tools to skip one folder, and prove it
- `fk prompt-cost` - what written instructions cost and where they contradict
- `fk pwsh-check` - syntax-check every PowerShell script in a folder
- `fk safe-replace` - replace a file only if the change is small
- `fk same-files` - find files with identical content
- `fk sandbox` - run an untrusted agent inside a locked-down folder
- `fk token-count` - count the tokens in a text or file
- `fk tool-manners` - does a model use tools only when asked?
- `fk tools-missing` - list and install missing command-line tools
- `fk tv` - diagnose and connect an HDMI TV (Windows)
- `fk wifi-radios` - which wifi radios are here and what each really is
- `fk win-checks` - read-only Windows 11 checks and citation verification

**kpi**

- `fk gh-numbers` - the old name of fk kpi: merges per day and how long a green change waits
- `fk kpi` - are we on the way to 2000 merges a day: the 9 KPIs, the top blocker and who acts
- `fk where` - the ONE narrowest place now: merging, starting jobs or job length; also kpi compare, batch, seconds, rows, refusals

**lessons**

- `fk causes` - the three mistakes that came back most this week, and whether a check stops each
- `fk dont` - what NOT to build (hooks, loops, guards, CI, ports) and what works instead, with what it cost
- `fk lesson` - write down what failed and what fixed it, from any folder
- `fk lesson-notes` - every lesson any session wrote down, in one list
- `fk lessons` - how often a CI mistake came back after it was fixed
- `fk mistake` - a mistake happened again: record it from the template, then fill every barrier
- `fk slip` - write down that an agent made a known mistake again, with the proof

**lex**

- `fk law` - search UK legislation offline: passages and the legislation.gov.uk address to cite (not legal advice)
- `fk law-get` - install the UK legislation index (download, or --from-source from legislation.gov.uk)
- `fk law-pack` - make the release pack of the UK legislation index (what the emerge recipe lex runs)
- `fk law-silence` - what a reply left unanswered and which evasion tactics it uses (word overlap, no model)
- `fk law-sources` - which Acts are in the pack, the licence, and what is left out and why
- `fk law-status` - is the UK legislation index installed, which Acts, how many provisions

**mac**

- `fk mac` - can this computer reach the Mac?
- `fk mac-awake` - keep the Mac awake for a long job (2 hours)
- `fk mac-browser` - make the Gorilla browser the Mac's default, so sign-ins stop opening Safari (add --plan to only look)
- `fk mac-info` - what the Mac is: model, memory, macOS, disk
- `fk mac-retire` - move an old app (Safari.app) into the Mac's Trash folder, never deleting it
- `fk mac-screen` - a picture of the Mac's screen, here
- `fk mac-text` - the text in a Terminal window on the Mac

**mandate**

- `fk inbox-auto` - which inbox items your signed mandate approves by itself
- `fk inbox-auto-off` - owner: stop the mandate approving inbox items by itself
- `fk inbox-sweep` - approve now the open inbox items your mandate covers
- `fk inbox-why` - why the mandate would or would not approve inbox item N

**mcp**

- `fk mcp-eval` - Evaluate an MCP server with explicit opt-in model API calls (old name kept)
- `fk mcp-probe` - Speak MCP to a stdio server as a client: handshake, tool list and one call (old name kept)
- `fk mcp-remote` - Inspect tools or run one-shot calls against a remote HTTP/SSE MCP server (old name kept)

**mcp-remote**

- `fk mcp-call` - call a tool on a remote HTTP MCP server (use --dry-run to preview)
- `fk mcp-inspect` - inspect a remote HTTP MCP server: handshake and list tools

**models**

- `fk agent-models` - Keep Claude Code subagents on their pinned models (old name kept)
- `fk extreme-fable` - the top model as the brain, never swapped out (Opus executes, Haiku helps). It can drain your bank account: you type the most it may spend first. At a terminal
- `fk lmstudio-log` - Analyze LM Studio server logs per request and report Vulkan device lost (old name kept)
- `fk model-policy` - is the signed model ladder in force, and how much budget is left
- `fk model-preset` - LM Studio presets: list, blank, check, make
- `fk model-revoke` - stop the signed model ladder now
- `fk model-sign` - sign the model ladder once (owner, your passphrase)
- `fk model-test` - measure a local model's settings on this computer
- `fk model-wishes` - stronger models workers asked for and did not get
- `fk modelcatalog` - Verify a client's model ids, headers and catalogue against the backend reply (old name kept)
- `fk profile` - the model modes with price and tier (economy, crunch, budget, extreme-fable): fk profile use crunch | show | cost | ask MODEL --why W | check | ceiling DOLLARS
- `fk scorecard` - what a finished job really costs per model you start it on, from your own logs: fk scorecard
- `fk sign-in` - sign in to an installed coding agent with a free account

**mutate**

- `fk proofs` - which proof rows can no longer run because the code moved on? (fk proofs origin/main: only the ones your branch killed)

**network**

- `fk diag` - Short name for network diagnose (old name kept)
- `fk diagnose` - Offline diagnostic of Wi-Fi and network stack (old name kept)
- `fk join` - Join a saved Wi-Fi network (old name kept)
- `fk net-webrtc-diag` - WebRTC CPU, UDP socket and packet diagnostic for Firefox (old name kept)
- `fk network-connect` - Connect to a saved Wi-Fi network and verify internet (old name kept)
- `fk network-show` - Show Wi-Fi and network overview (old name kept)
- `fk reconnect` - Reconnect to a saved Wi-Fi network (old name kept)
- `fk watchdog` - Keep this laptop online and alert when offline (old name kept)
- `fk wifi` - Wi-Fi and network toolkit (old name kept)
- `fk wlan` - Wi-Fi and network toolkit (old name kept)

**office**

- `fk office-check` - office --check: what is on now, read-only (old name kept)

**override**

- `fk override` - get past a broken gate once, with a reason (logged, the gate gets fixed)
- `fk overrides` - which gates were overridden and whether they are fixed

**pages**

- `fk site-build` - write the public site (site/) and llms.txt from README.md
- `fk site-check` - fail if the site drifted from README.md or has a tracker, cookie, font or script

**parity**

- `fk parity-helpers` - the helper tools pinned for Windows, Linux and Mac match (old name kept)
- `fk parity-installed` - Gorilla OpenCode here, on the other computer and the newest release match (old name kept)

**peers**

- `fk peer-power` - sleep, hibernate or power off the other computer over the cable (shows the command; --apply --owner-order does it)
- `fk peer-shot` - a screenshot of this or --on HOST screen (the old mac shot keeps working)
- `fk peer-try` - try a Gorilla OpenCode binary on --on HOST in a new window, shots each step
- `fk peer-type` - type into a session window like a person, here or --on HOST (read back; Enter only if it landed)
- `fk peers-link-check` - peers-link --check: what is on now, read-only (old name kept)

**pipeline**

- `fk pipeline-plan` - what a pipeline would do, fully resolved, read-only (old name kept)

**plan**

- `fk board` - Every finished session has its Board row in PLAN.md (old name kept)
- `fk gaps` - what this computer has that a fresh install would not: scan, rows (a plan row per gap), install
- `fk idle` - Idle report: gaps where work was open and nothing acted (old name kept)
- `fk master` - the ONE master plan: one left number (fk master render writes the copy, fk master check finds a second list)
- `fk next` - the one next thing to do
- `fk next-order` - Next job order so no worker sits idle with work left (old name kept)
- `fk pool` - Plan Zero's session pool: keep, recycle or archive (old name kept)
- `fk progress` - is the plan shrinking or growing?
- `fk queue` - what the keeper starts next; fk queue add BRIEF.md puts a job in line (a free slot is filled with no model)
- `fk row` - read or set one plan row (add --state S)
- `fk rows` - the plan rows kept as one file each

**portable**

- `fk portable` - does a new computer get every hook, skill, rules file and guard: check, apply, prove

**powertoys**

- `fk powertoys` - the PowerToys profiles (minimal, agent-dev, accessibility, presenter), then fk powertoys-apply NAME
- `fk powertoys-apply` - switch the PowerToys modules to a profile (old settings saved, undo: fk powertoys-undo)
- `fk powertoys-undo` - put back the PowerToys settings saved before the last profile

**privacy**

- `fk privacy` - anything private git would publish?

**project**

- `fk new` - start a project with its goal, vision and plan files already in place (fk new NAME --goal "one sentence")
- `fk project` - does this project have its goal, vision and plan files; an empty vision is a finding (draft, fix, interview are its verbs)

**queue**

- `fk retry` - give plan rows their tries back: fk retry ROW --why WORDS

**relapse**

- `fk cost.keep` - copy every agent session log into one folder so the evidence survives the own cleanup of the agent (never deletes)
- `fk cost.mixes` - the real tokens of the same week re-priced under other model mixes, with the cost per merged pull request
- `fk cost.models` - one table per model and week: tool calls, failures split into blocked by our own harness and the own failures of the model, output per message
- `fk cost.week` - what every AI agent session on this machine cost this week, one true number from one reader, per agent, model, day and session

**release**

- `fk publish` - Push and release only after privacy checks and owner approval (old name kept)
- `fk release-cycle` - One release, the whole cycle, each stage proven by its artefact (old name kept)
- `fk release-page` - Compose or check a GitHub release page from notes and SHA256SUMS (old name kept)
- `fk version-sync` - Verify every place a project states its version agrees (old name kept)

**rental-inventory-photos**

- `fk inventory` - do my rental inventory: the job in plain words, one step at a time (fk inventory 2 for the next step)
- `fk rental-inventory` - the same as fk inventory, under its full name

**review**

- `fk review` - answer all that waits for you, once

**roadmap**

- `fk roadmap` - one page of where this project or job stands (stages, PRs, commits), written by a program; init makes roadmap.yaml, --write saves ROADMAP.md

**roundup**

- `fk reports-off` - owner: end the permission for sessions to report up
- `fk reports-on` - owner: let sessions report to Zero until midnight

**searchfox**

- `fk searchfox-blast-radius` - Every Firefox file that mentions a name, with how many times, from Searchfox (old name kept)
- `fk searchfox-deps` - The include lines of one Firefox file, from Searchfox (old name kept)
- `fk searchfox-file` - The Searchfox web address of a Firefox source file (old name kept)
- `fk searchfox-includers` - Firefox files that include a header, from Searchfox (old name kept)
- `fk searchfox-map` - Where a Firefox class is defined, plus usages with nearby lines, from Searchfox (old name kept)
- `fk searchfox-svg-keeplist` - Is an SVG referenced anywhere in Firefox, from Searchfox (old name kept)
- `fk searchfox-symbol` - Where a Firefox symbol is defined and used, from Searchfox (old name kept)

**send**

- `fk send` - message another AI session or linked computer: fk send TARGET text, fk send --list (also: contact, tell, get in touch with, trimite lui, scrie-i lui, dile a)
- `fk sessions-list` - every open session of every agent, here and on linked computers: id, agent, model, device, last activity (the list view of fk send)

**session**

- `fk session` - every AI session tool in one place: list, read, cost, audit, send, rotate and the rest; no word shows them as a tree
- `fk session.audit` - which failures came back after a promise to repair them
- `fk session.capture` - capture session records for one lesson: on, off, scan, find, ledger, verify
- `fk session.cost` - what AI sessions cost in dollars: --week, --day, or one session id
- `fk session.export` - write one session to a file; --json or --csv for the audit tables
- `fk session.find` - find a past session of any coding agent by id, title or project
- `fk session.handoff` - find a saved session and prepare a cross-provider handoff
- `fk session.harvest` - index every script and search the index
- `fk session.hidden` - desktop sessions the owner cannot see or stop (--stop, --sitrep ID)
- `fk session.id` - the id of this session, for any coding agent
- `fk session.keep` - copy every agent's session logs into one folder (never deletes)
- `fk session.kpi` - the KPIs of the 2000-merges goal
- `fk session.list` - every open session of every agent, newest first
- `fk session.metrics` - numbers about how sessions went
- `fk session.models` - which model did the work, and what it cost (scorecard)
- `fk session.read` - print one session as readable text, read-only
- `fk session.refusals` - every refusal reason and how often it happened
- `fk session.review` - find and export saved agent conversations to Markdown
- `fk session.rotate` - is a session too long: OK / WARN / ROTATE, hand-over, successor
- `fk session.roundup` - read every open session from disk: sitreps, hand-overs
- `fk session.selection` - choose which sessions to keep, with the evidence
- `fk session.send` - send a note to a session of any agent or a linked computer
- `fk session.sessions` - finished or idle sessions with RAM and CPU: sweep, protocol, rule, doctor
- `fk session.teach` - turn a session into teaching material
- `fk session.verify` - the second, independent check of the session audit
- `fk session.where` - where each coding agent keeps its sessions on this computer

**sessions**

- `fk agent-sessions` - List, find, read and export coding agent sessions (old name kept)
- `fk session-review` - Find and export saved agent conversations to Markdown (old name kept)
- `fk sessions-nested` - Check and protect nested side sessions from archive (old name kept)

**ship**

- `fk batch` - join the green PRs that wait into one branch, one CI, one merge
- `fk ci` - wait for this branch's GitHub checks
- `fk ci-board` - main and every open PR's checks, in one look
- `fk gh-doctor` - are the GitHub settings as written down? fixes what only adds safety
- `fk identity` - does every commit of this branch carry the owner's noreply email, not a stranger's?
- `fk preflight` - run the quick CI checks here, before you push
- `fk preflight-audit` - does every CI check have a quick check here that wakes on every file it reads?
- `fk prune` - remove merged branches on GitHub
- `fk push` - send this branch to GitHub safely
- `fk release` - publish a GitHub release, checked
- `fk train` - the merge train: send all the finished changes into main together, tested once
- `fk unreleased` - which of my projects have fixes not yet in a release: every repo, its last release and the commits since
- `fk weaken` - did this branch quietly weaken its tests (asserts or tests removed, skips added)?

**signin**

- `fk signin` - the coding agents installed here, by number; open one's free-account sign-in (--lang N for your language)

**sitrep**

- `fk aar` - after-action review: what was planned, what happened, filled in from facts; you write only why, missed, next (fk aar --since 2h --lang ro)
- `fk brief` - coordination brief: situation, decisions waiting for you, tasks by station, filled in from facts
- `fk debrief` - the same as fk aar: what did you do, in a short checked report
- `fk order` - job order for a side session: situation filled in, limits and reporting fixed, you write mission and tasks
- `fk report` - the same as fk sitrep: a short checked status report
- `fk sitrep` - the status report, filled in from facts and checked (fk sitrep --lang ro; fk sitrep check FILE checks one)
- `fk status` - how far we are: where we started, % done, jobs, problems, what waits for you

**size**

- `fk find` - find files, or lines in a file
- `fk recycle` - same as rm: move files to the Recycle Bin / trash
- `fk rm` - trash files; delete a worktree that is on GitHub
- `fk space` - where did the disk space go: a screen with the arrow keys (biggest folders and files, find, recycle with a check first)

**software**

- `fk has` - is this program installed here? one line: where, which version, which probe found it (fk has git)
- `fk programs` - Find installed programs and write local tool cards (old name kept)
- `fk sw` - what programs are installed here: fk sw find NAME, fk sw list, fk sw audit

**sync**

- `fk sync` - is this computer in step with GitHub?
- `fk update` - update Fieldkit on this computer, git checkout or release folder, to the newest checked version; fk undo takes it back

**task**

- `fk agent-adapters` - which coding agents this computer can start and stop
- `fk hard` - start ONE hard job on the stronger model (Opus-class worker): fk hard BRIEF.md; every other job stays cheap
- `fk peer-jobs` - list the jobs running on the other computer
- `fk stop-job` - stop one job by its id (add --on PEER for the other computer)
- `fk truth` - of the jobs that said done, how many reached main? (merged, open, closed, no PR)

**tester-path**

- `fk tester-path` - before a tester gets a command: run it from an empty home folder and refuse it if it leaves a reader wondering (fk tester-path 'next' 'sitrep')

**theme**

- `fk colores` - elige los colores de la pantalla, faciles de leer (arriba/abajo, Enter guarda, Esc mantiene)
- `fk culori` - alege culorile ecranului, usor de citit (sus/jos, Enter salveaza, Esc pastreaza)
- `fk tema` - alege culorile ecranului, usor de citit (sus/jos, Enter salveaza, Esc pastreaza)
- `fk tema-es` - elige los colores de la pantalla, faciles de leer (arriba/abajo, Enter guarda, Esc mantiene)
- `fk teme` - alege culorile ecranului, usor de citit (sus/jos, Enter salveaza, Esc pastreaza)
- `fk theme` - pick readable screen colours (Up/Down, Enter saves, Esc keeps); fk theme list | audit | ID

**thermal**

- `fk heat` - GO or WAIT: is the computer cool enough to start a job?
- `fk sensors` - every hardware sensor on one screen: CPU, fan, zones, battery, disks (Windows)

**tidy**

- `fk tidy-plan` - shows what a cleanup would do, changes nothing (old name kept)
- `fk tidy-prove` - proves whether local changes are already published (old name kept)
- `fk tidy-run` - cleans up projects, every step with a way back (old name kept)
- `fk tidy-status` - old and forgotten work across local and GitHub, read-only (old name kept)
- `fk tidy-verify` - checks local copies match GitHub (old name kept)

**timers**

- `fk timers` - show every place that could stop something on a timer, and why it is safe (slow is not stuck)

**tinymodel**

- `fk tiny.data` - training pairs for a small local model, from your finished jobs, private data held back: fk tiny.data

**tools**

- `fk tools` - every tool Fieldkit knows
- `fk tools.measure` - how many tool cards are left to merge, and the list size in tokens

**tree**

- `fk kernel` - the kernel harness as a tree: where it stands and its cookbook, step by step
- `fk tree` - every harness as a tree: what GitHub, sessions, icons, screens, Firefox, kernel and OpenCode tools can do, with their cookbooks

**undo**

- `fk anuleaza` - undo, under its Romanian name: take back what I just did
- `fk undo` - undo something I just did: the last 10 actions, type a number

**update**

- `fk updates` - what on this machine is behind what was published

**voice**

- `fk mute` - keep one session silent: a word from its title
- `fk quiet` - stop the voice alerts
- `fk speak` - turn the voice alerts on (they speak only when there is something new for you)
- `fk unmute` - let that session speak again
- `fk voice` - voice alerts: on or off, what is muted, why the last ones were silent

**web**

- `fk web` - search the internet or read a page with Gorilla Web (direct, no browser opened)
- `fk web-search` - search the internet with Gorilla Web (DuckDuckGo and others), no browser opened

**who**

- `fk busy` - what is using the processor and the disk right now, and whose it is
- `fk crashed` - why a program crashed: crash records and local dumps
- `fk locks` - which programs hold this file or folder open
- `fk memory` - where the memory went: RAM, the biggest programs, local models loaded
- `fk talkers` - which programs talk on the network, and who listens on which port

**win-kb**

- `fk msdocs` - search Microsoft's own Windows documentation offline: passages and the address to cite
- `fk msdocs-get` - install the Microsoft Windows documentation index (download, or --from-source, or --local PATH)
- `fk msdocs-pack` - make the release pack of the Microsoft documentation index (what the emerge recipe win-kb runs)
- `fk msdocs-sources` - which Microsoft documentation repos are in the pack and which are left out, and why
- `fk msdocs-status` - is the Microsoft documentation index installed, how many articles, from which sources

**win11**

- `fk explorer-dump` - save the proof when Windows Explorer next crashes
- `fk win11-app-debloat-check` - win11-app-debloat --check: what is on now, read-only (old name kept)
- `fk win11-copilot-check` - win11-copilot --check: what is on now, read-only (old name kept)
- `fk win11-explorer-separate-check` - win11-explorer-separate --check: what is on now, read-only (old name kept)
- `fk win11-onedrive-check` - win11-onedrive --check: what is on now, read-only (old name kept)
- `fk win11-recommendations-check` - win11-recommendations --check: what is on now, read-only (old name kept)
- `fk win11-services-check` - win11-services --check: what is on now, read-only (old name kept)
- `fk win11-text-input-guard-check` - win11-text-input-guard --check: what is on now, read-only (old name kept)
- `fk win11-update-deferral-check` - win11-update-deferral --check: what is on now, read-only (old name kept)
- `fk win11-update-distribution-check` - win11-update-distribution --check: what is on now, read-only (old name kept)
- `fk win11-visual-effects-check` - win11-visual-effects --check: what is on now, read-only (old name kept)
- `fk win11-xbox-services-check` - win11-xbox-services --check: what is on now, read-only (old name kept)

**winadmin**

- `fk wa` - the Windows admin menu: type a number, it runs that one command (fk wa list for the list)

**wintweak**

- `fk update-no-restart` - Stop Windows Update restarting this computer by itself; updates still install (needs administrator; --undo puts it back)
- `fk update-no-restart-check` - Is the no-automatic-restart policy in place? Read-only
- `fk win11` - The Windows 11 tweaks framework: modules, fit, OEM check, run a module (old name kept)
- `fk win11-app-debloat` - Remove preinstalled Windows apps by tier (old name kept)
- `fk win11-copilot` - Turn Copilot off on Windows 11 (old name kept)
- `fk win11-explorer-dump` - Save the proof when Windows Explorer next crashes (old name kept)
- `fk win11-explorer-separate` - Open folder windows in their own process (old name kept)
- `fk win11-fit` - Check which Windows 11 tweaks fit this PC (old name kept)
- `fk win11-modules` - The Windows 11 tweaks modules completeness check (old name kept)
- `fk win11-oem` - Check OEM apps and drivers before tweaking Windows 11 (old name kept)
- `fk win11-onedrive` - Block OneDrive on this machine (old name kept)
- `fk win11-recommendations` - Turn off Start menu recommendations and tips (old name kept)
- `fk win11-services` - Disable background services by profile (old name kept)
- `fk win11-text-input-guard` - Install guard that ends a stuck TextInputHost (old name kept)
- `fk win11-update-deferral` - Hold Windows feature updates for 3, 6 or 12 months (old name kept)
- `fk win11-update-distribution` - Stop Windows Update Delivery Optimization peering (old name kept)
- `fk win11-visual-effects` - Turn off Windows visual animations (old name kept)
- `fk win11-xbox-services` - Disable Xbox background services (old name kept)

**zero**

- `fk zero.off` - turn the coordinator (Zero) off: no check-in and no Zero hints; guards and fk inbox still work
- `fk zero.on` - turn on one coordinator session (Zero) that watches your other sessions

---

# For developers: how it works, and how to check it

Written for someone who will audit, fork or change the code. It covers the same release as the plain-language part above; neither is a summary of the other.

<!-- developer track: in full, on this page -->

### Summary

1,025 pull requests (3,856 commits, 2,419 files) merged between `v0.11.1` (19 December 2026) and 24 December. They come from unattended runs and from a line-by-line audit of the tree (401,729 of 409,048 lines read). Scope: session tools behind `fk session` with a Rust engine, review and inbox screens, message rules, roadmap writer, keeper and hook cost, merge train and CI selection, tool-router precision, proof plans, and the don't list.

### Known alternatives considered

A higher memory budget for the hook server was not chosen: the 50 MB budget protects 4 GB laptops, so the unread ledger was cut from 10.8 MB to 2.5 MB instead. A fixed number of parallel job starts was not chosen: the bound follows the machine (one on a two-core laptop). Removing the Python session readers was not chosen: they are the fallback until the ready-made Rust program is proven on a new install.

### Architecture impact

Work stops on proof only, never on elapsed time. `fk session` is a facade over the existing readers. The don't list is data (`fieldkit/method/dont.yaml`) that briefs and hooks quote before an edit. `slotfill` asks the ledger, GitHub and the last job's answer before a paid start.

### Toolchain

```
Python 3.11 or newer; Rust crates are std only and optional. Release: `fieldkit emerge run fieldkit --mode release --var tag=v0.12.0`, then `fieldkit ship gh-release v0.12.0`.
```

### Resource deltas

| What | Before | After |
|------|--------|-------|
| Keeper round, CPU | 26 to 60 s (22 Dec) | 2.3 to 5.3 s, median 3.2 s (24 Dec, 8 rounds) |
| Keeper round, memory | 250 MB | 63 to 76 MB |
| Tool-router hook call | 0.3 to 0.4 s | 0.11 s |
| Job start | 33 to 164 s | median 15 s (19 starts; two outliers, 105 and 293 s) |
| Unread ledger read by the hook | 10.8 MB, 21,028 rows | 2.5 MB, 4,736 rows |
| `ship overlap` at a push | 35 to 42 s | 4.2 s |
| `codegate` on 237 files | 55 s | 8 s |
| 425 manual pages | 6.5 s | 1.3 s |
| Refused agent calls per 1,000 | 99.5 (16 Dec) | 41.8 (24 Dec) |

All measured on a 12-thread laptop with 64 GB. No figure was measured on 2010 hardware.

### Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| `fieldkit/sessionfront/` | added | Ten session commands, each with its own parser | `fk session VERB`; old commands stay as aliases |
| `rust/gorilla-audit/` | modified | Audit and relapse reader | Also cost, agent-sessions, rotate, hand-off, harvest, capture and counters, with a parity test against the Python answers |
| `.github/workflows/audit-binaries.yml` | added | Cargo needed on the user's computer | Ready programs for Windows x64, static Linux x64, macOS x64 and arm64, built from the tag |
| `fieldkit/roadmap/` | added | Status asked from a model | `ROADMAP.md` generated from git, pull requests and plan rows |
| `fieldkit/method/dont.yaml` | added | Lessons in prose | 226 rules: id, cost, replacement, proof file or `open` |
| `.github/workflows/proofs.yml` | added | Proof plans ran on one laptop | Every `tests/*_mutations.yaml` runs nightly; a pull request runs the plans it changes |
| `fieldkit/lifecycle/slotfill.py` | modified | A finished row could get paid jobs again | Waits for the merge, for changed text, or closes when the gap is gone |
| `fieldkit/lifecycle/spares.py` | added | `git worktree add` at each start (38 s) | One folder kept ready per job place |
| `fieldkit/review.py` | modified | One request opened the whole list | `fk review N` shows one request; repeated keys are idempotent |

### Subsystem changes

**SESSIONS:** One YAML adapter per agent; `cost --week` counts every agent that writes its usage.

**MERGE TRAIN:** Batches join green pull requests; a red member is dropped alone; reruns only failed jobs; direct merges when the queue is short.

**TOOL ROUTER:** Judges the statement that runs, not quoted text; refuses an identical repeat with the next command.

**INTERFACE:** Message rules in `fieldkit/ui/message_rules.yaml`, swept from an empty home folder in CI; five languages, English by default.

**TOOLS:** 413 cards became 394 while functions were added: 27 academic cards are one.

**ENGINEERING:** `docs/ENGINEERING.md`: standard library first, bounded memory, no speculative layers; every rule has a gate.

### Test coverage

- **Added:** Test files 881 to 1,126; mutation plans 246 to 446.
- **Removed:** Tests of the removed languages and of the retired dispatcher.
- **Notes:** Tests run in GitHub CI on Windows and Linux; install paths also on macOS. A mutation that survives fails the proofs run.

### Security posture

No new network service and no telemetry. The live copy that hooks run from refuses branch switches after the lockout of 2026-12-20 (`docs/incidents/`). Commits may carry only allowed identities. Computer names are no longer written to GitHub.

### Deployment

**Prerequisites:**
- Python 3.11 or newer
- Git

```bash
# fetch
git fetch --tags origin
# Expected: The tag `v0.12.0` is listed by `git tag -l v0.12.0`
# install
git checkout v0.12.0
# Expected: `HEAD is now at` the `v0.12.0` commit
# verify
python -m fieldkit --version
# Expected: `0.12.0`
# verify_active
python -m fieldkit portable
# Expected: Every component listed as present; exit status `0`
```

**Rollback:**
  1. Return to the previous version
     `git checkout v0.11.1`

### Known issues

**[medium]** Refusals stay near 42 per 1,000 (deferred to next version)
- Cause: About 10 per 1,000 are rightful; the rest are shapes the router still misreads
- Remedy: `fieldkit refusals --json list` shows each; the next log review follows this release

**[low]** The hook server restarts about every 60 calls (deferred to next version)
- Cause: Its working set sits 2 to 3 MB under the 50 MB budget
- Remedy: None needed: the cold path answers meanwhile

**[low]** `fk session` answers from Python
- Cause: The ready Rust program was not found
- Remedy: Update from the release; the answers are the same

### Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| 1,025 pull requests, 3,856 commits, 2,419 files | 📄 stated in input | git log, git rev-list and git diff --shortstat v0.11.1..origin/main, 2026-12-24 |
| Resource table | 📄 stated in input | docs/plan/rows G18.96, G18.98, G18.107, G18.74 and the keeper timing log |
| All binaries come from the tag | 📄 stated in input | audit-binaries.yml workflow_call from release.yml |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*
