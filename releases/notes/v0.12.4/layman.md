# Fieldkit 0.12.4 — Fieldkit 0.12.4 — a quiet start, every question on the first screen, and law and renting in one place

**Date:** 2026-12-26
**Previous version:** 0.12.3

---

## Why this release exists

On 25 December the owner of this project switched a laptop on and found it busy at once: the processor at half and almost half the memory used, before any work had begun. The cause was Fieldkit itself. A check that should run once a week ran at every start. Several timers started in the same second. Small helper programs were started hundreds of times.

That is the opposite of what Fieldkit is for. It is built for old laptops with 4 GB of memory, and for people who should not have to wonder why their computer is slow. So this version repairs the cause, and adds the commands that found it, so that you can ask the same question on your own computer.

The second part of this version is about questions. When Fieldkit asks you something, the question now stands on the first screen. You no longer page through text to reach it, and one set of keys works on every list.

The third part is the law. Fieldkit could already search UK Acts on your own computer, but the download of the law index failed for everyone, and nobody had noticed. That is repaired. And the law tools now do what they were built for: they carry a dispute with an agency or an office from the first letter to the end. Renting a home is in the same place, because dealing with a letting agency only works with the law beside you.

## What you will notice

**The first minutes after you switch the computer on**
- Before: A weekly check started at every logon. Several timers started together. The computer was busy before you did anything.
- After:  The weekly check runs once a week. The timers start apart from each other. A background round counts the programs it starts, and a round that starts too many is reported.
- Affects: Everyone, most of all people with an old laptop

**Finding what makes the computer busy**
- Before: You had Task Manager and a guess.
- After:  `fk storm` names who started the most programs in the last minutes. `fk startup` lists what starts with the computer and marks what is new. `fk who busy` and `fk who memory` name the programs that use the processor and the memory, and say which source answered.
- Affects: Everyone who wonders why the computer is slow

**Helper programs from Microsoft (Sysinternals)**
- Before: Each helper program asked for its own license click. A yes could be lost, and nothing told you.
- After:  The helper programs and their license are one labelled line in the one approval you give Fieldkit (the mandate). You see the line before you say yes. One yes covers them.
- Affects: People on Windows

**Questions**
- Before: Some commands printed pages of text and asked at the end. Some keys did nothing and said nothing.
- After:  Every question of every command is on the first screen. A list above a question is short. A key that does nothing in that place says so in one line.
- Affects: Everyone

**The list of things that wait for your yes (`fk inbox`, `fk review`)**
- Before: You had to open a request and page to its end to approve it. After your yes the screen moved on at once.
- After:  You can answer from the list, as in an email program. The same keys work in both commands. Your answer and its time stay on screen until you press Enter. A printed page says that it ended.
- Affects: Everyone who approves requests

**A yes that starts a command**
- Before: A yes on a request could be saved while its command never ran, and nothing said why.
- After:  The command runs in that step. A command that needs your typing runs in your own window. The request closes when its check passes, not when a window opened.
- Affects: Everyone who approves requests

**The work plan**
- Before: One list grew for two weeks and passed 1,000 rows. Finished and open rows stood together.
- After:  A finished plan is closed, kept unchanged with a fingerprint, and stays readable. A new, short plan starts. `fk master` shows only what is left.
- Affects: People who run long jobs with an AI assistant

**Stores**
- Before: The Fieldkit check for GitHub was not in GitHub's store.
- After:  The GitHub Marketplace lists the Fieldkit action. The plugin was sent to Claude's store; that store has not accepted it yet.
- Affects: People who have a project on GitHub, or use Claude

**Many AI jobs at once**
- Before: Two merge queue runs could work on the same changes. A job that a reviewer sent back could still be merged. A job that failed could lose its work.
- After:  Only one merge queue run works at a time. A sent-back change is held until it is repaired. A failed job keeps its commit. A slow test gets its own time limit and is named.
- Affects: People who let AI assistants work unattended

**The law (UK)**
- Before: The download of the law index failed for everyone. The index held 38 Acts and no way to add another.
- After:  The index is published as one download of 6 MB (lex-2026-12-26). `fk law-get` fetches it, checks it against the checksum this version carries, and installs 15,293 passages. The index installs. It holds 47 Acts and orders, with the ones for renting a home. Any other Act or statutory instrument on legislation.gov.uk is one command away: `fk law-add ukpga/2019/4`. `fk law WORDS` gives the passage and the address to cite, with no internet.
- Affects: Everyone in the UK with a question about a rule

**A dispute with an agency, a landlord, an employer or an office**
- Before: One command read one reply and listed what it left unanswered.
- After:  `fk law-thread` reads the whole exchange and keeps every point you raised: open, answered, or ignored twice. It names the stalling tactic in each reply and prints the points to repeat in your next message. Three short procedures say how to read a message that presses on you, how to find the person who can act, and how to tell whether your message worked. One real dispute over a holding deposit, won, is written out step by step with every name, place, date and amount removed.
- Affects: Everyone who is not being answered

**Renting a home**
- Before: The rental inventory tool (photos against the agency's report) stood alone.
- After:  It is one harness with the law. Each step of renting names the search that goes with it: the holding deposit, the deposit scheme, a one-sided term, repairs, entry, pressure to leave, where a complaint goes.
- Affects: Tenants and lodgers

**What Fieldkit is, in its own words**
- Before: The front page, the store texts and the letter to support groups described a toolbox you drive from a terminal.
- After:  They say what it is: a harness your AI works through, unseen. Nobody has to open a terminal. Full control from the terminal is there when you want it.
- Affects: Everyone reading about Fieldkit for the first time

**Seeing that the harness gets smarter**
- Before: Each repair added a rule, a cookbook step and a test, but there was no one place to see them. You had to trust that the experience was kept.
- After:  `fk learned` shows it in a second: how many rules, cookbook steps, tests, checks and known failures were added in the last days, and the newest of each. It reads the project's own history; no AI and no network.
- Affects: Everyone who wants to check the work instead of trusting it

**The nightly proof that the tests can fail**
- Before: For three nights the proof run on GitHub lost one machine after two hours and ended red. A test had left a program running, and the proof tool waited for it for ever.
- After:  The proof tool stops every program a test started, at the test's time limit and after it ends. The release check that found this (no run left red since the last release) held this version until it was repaired.
- Affects: Nobody directly; it keeps the checks behind every release honest

## Deliberately not done

- **Two Microsoft helper programs, RAMMap and VMMap, are not used** — They are windows that need a click and give no text. `fk who memory` reads Windows' own records instead.
- **The plugin is not in Claude's store** — The store refused the first package. An appeal is open. Nothing more is sent until it is answered.
- **Thirty-six older commands are not yet run under the automatic first-screen check** — They were read by hand; the question is on the first screen in all of them. The automatic check covers every new command and five old ones, and the list of the others can only shrink.
- **No new pictures on this page** — The changes are mostly things you no longer see: less load, fewer pages.
- **Court judgments (case law) are not in the law index** — They are published under another licence. Only Acts and statutory instruments under the Open Government Licence are taken.
- **An Act you added yourself is not kept when you install the whole index again** — Installing replaces the index. Add the Act again afterwards; it takes seconds.
- **The law tools give no legal advice and send nothing** — They find the passage, list what was not answered and name the tactic. You, or an AI that read the letters, check each flag. You decide what is sent.

## Privacy and security

Nothing new is sent anywhere. The new commands (`fk storm`, `fk startup`, `fk who busy`, `fk who memory`) read records that are already on your computer and print them; nothing leaves it. The Microsoft helper programs are downloaded from Microsoft only after your yes on the mandate line that names them, and the line says so. A new page tells what Fieldkit reads, keeps and sends; the store plugin links to it. The plugin keeps no copy of your talk with the assistant. The law search never leaves your computer. Installing the index talks to GitHub, or to legislation.gov.uk when you build it yourself or add an Act; the publisher then sees which Act was fetched. Your letters are read as files on your computer; `fk law-thread` stores nothing and sends nothing.

## How to install

**Before you start:**
- Windows 10 or 11, or
- Debian, Ubuntu or Mint with Python 3.11 or newer (the system adds it), or
- a Mac with an Intel processor and macOS 10.13 or newer

**Step 1:** Download one file from the list *Assets* on this page. Windows: the file that ends in `setup.exe`. Debian, Ubuntu and Mint: `.deb`. Mac: `.pkg`.
✓ The file is in your Downloads folder.

**Step 2:** Double-click it. If Windows warns you, choose **More info**, then **Run anyway**: the file has no paid signature. If a Mac warns you, close the warning, right-click the file and choose **Open**.
✓ The last page says that Fieldkit is installed.

**Step 3:** Double-click the Fieldkit icon. On Linux and Mac the first start takes a few minutes, once.
✓ You see the menu.

**Step 4:** You already have Fieldkit? Update it instead.
```
fk update
```
✓ The last line names version 0.12.4.

**To go back:** Run `fk undo` after `fk update`. To remove a new installation: Windows: Settings, then Apps, then Fieldkit, then Uninstall. Debian, Ubuntu and Mint: `sudo apt remove fieldkit`. Mac: run `fk-uninstall` in a terminal.

## If something goes wrong

**The computer is still busy right after you switch it on**
Something else starts with the computer, or an old Fieldkit timer is still there.
What to do: Run `fk startup`. It lists what starts with the computer, marks what is new, and names Fieldkit's own wrong entries. Then run `fk storm` to see who starts the most programs.
Status: known

**`fk storm` or `fk who busy` says a helper program is missing or waits for a license**
The Microsoft helper programs are not installed, or their license line was not approved yet.
What to do: The commands still answer from Windows' own records. To add the helpers, approve the mandate line that names them. Fieldkit says this once, not every time.
Status: known

**You said yes to a request and its command did not start**
The command needs your typing, and you answered in a window where Fieldkit cannot type for you.
What to do: Open the request again with `fk review` in your own terminal. It says what happened to your yes, and runs the command there.
Status: fixed in 0.12.4 for the cases we found

**The computer says the file is from an unknown maker**
The file has no paid signature.
What to do: Step 2 above.
Status: known

**`fk law-get` says there is no pack, or cannot reach GitHub**
The ready-made law index is not published yet, or there is no connection to GitHub.
What to do: Run `fieldkit lex get --from-source`. It builds the same index from legislation.gov.uk in about two minutes.
Status: known

## Common questions

**Q: My computer was never slow. Do I need this version?**
A: There is no hurry. You get the questions on the first screen and the one set of keys. If you have an old laptop, please update: the start is lighter.

**Q: What is the mandate?**
A: It is the one approval you give Fieldkit at the start: a short list of labelled lines, each saying what your yes allows. It replaces many separate clicks. You can read every line before you say yes, and it ends on a date.

**Q: Do I have to install the Microsoft helper programs?**
A: No. Without them the commands answer from Windows' own records. With them the answers are faster and name more detail.

**Q: Where did my long plan go?**
A: Nothing is lost. A finished plan is kept unchanged in its own folder with a fingerprint. `fk master` shows the new plan; `fieldkit plan master closed` lists the earlier ones.

**Q: Does it work on Linux and Mac too?**
A: Yes. `fk storm`, `fk startup`, `fk who busy` and `fk who memory` have Linux readers. The Microsoft helper programs are for Windows only.

**Q: Does the law part replace a solicitor?**
A: No. It is general information, not legal advice. It finds what an Act says and shows what a reply left unanswered. Where a solicitor or a court is needed, it says so.

## Bottom line

This version exists because Fieldkit made its own author's laptop slow, and that must not happen to you. The start is lighter now, and the commands that found the cause are yours to use. Questions stand on the first screen, and the list of requests works like an email list. Be aware of the limits: the load was measured on one laptop, not on a 15-year-old one; thirty-six older commands were checked by hand and not by the automatic check; the plugin is not in Claude's store. If your computer is still busy after the update, `fk startup` and `fk storm` will tell you who it is. New in this version too: the law index installs, reaches any UK Act, and with `fk law-thread` and three short procedures carries a dispute from the first letter to the end; renting is in the same harness. It is a reading aid, not legal advice, and the ready-made index was built on one laptop and in CI, not yet fetched by a stranger.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| A weekly check ran at every logon; timers started together | 📄 stated in input | A weekly job is not a logon job; timers start apart (G19.127) |
| A background round counts the programs it starts | 📄 stated in input | A loop pays for the programs it starts (G19.126) |
| fk storm names who started the most programs | 📄 stated in input | One command names who started the most programs in a stretch of time (G19.133) |
| fk startup lists what starts with the computer | 📄 stated in input | fieldkit who startup (fk startup): what starts with the computer, what is new, Fieldkit's own wrong entries |
| who busy and who memory say which source answered | 📄 stated in input | G19.135: who busy and memory name the program that answered (PsList only when accepted; Linux ps/pidstat) |
| The Sysinternals license is one line of the mandate | 📄 stated in input | The Sysinternals license is one labelled line of the mandate (G19.139) |
| Every question is on the first screen | 📄 stated in input | Every question of every command is on the first screen (G19.142) |
| One set of keys on every list; the answer stays on screen | 📄 stated in input | One key set on every list, the answer stays on screen, a dead key says so (G19.175) |
| A request closes on its check | 📄 stated in input | G19.138: an inbox request closes on its check, not on a window that opened |
| A finished plan closes and stays readable | 📄 stated in input | G19.166, G19.167: finished rows live apart; a finished plan closes, stays unchanged and readable |
| The GitHub Marketplace lists the action | 📄 stated in input | The GitHub Marketplace lists the Fieldkit action (G16.5) |
| The plugin was sent to Claude's store and an appeal is open | 📄 stated in input | What the two stores answered, and the appeal text for Claude's store |
| Only one merge queue run works at a time | 📄 stated in input | Only one merge queue run works at a time (G19.145) |
| The load was measured on one laptop only | 🤖 model inference | *(none — model judgment)* |
| The download of the law index failed for everyone | 📄 stated in input | fieldkit lex get: could not reach GitHub: HTTP Error 404 (2026-12-26); fieldkit/lex/sources.yaml named a repository name that does not exist |
| 47 Acts and orders; built from the source in about two minutes | 📄 stated in input | fieldkit lex get --from-source on the owner's laptop, 2026-12-26: 46 Acts, 15279 provisions, 1.2 minutes; the redress scheme order added after |
| A real dispute over a holding deposit, won | 📄 stated in input | skills/fieldkit-lawyer/walkthrough-holding-deposit.md; the owner's own case, personal details removed |
| The texts now describe a harness, not a terminal toolbox | 📄 stated in input | README.md, docs/outreach/listings.md, docs/outreach/EMAIL-DRAFT.md; rule message.harness-first-terminal-second |
| `fk learned` counts rules, cookbook steps, tests, checks and known failures from the history | 📄 stated in input | fieldkit lessons learned --days 2 on main, 2026-12-26: 133 rules, 102 cookbook steps, 712 tests, 11 gates, 9 signatures; the rule, gate and signature counts equal a count of the added lines in git diff |
| The proof run was red three nights and lost one machine each night | 📄 stated in input | GitHub workflow proofs, runs of 2026-12-24, 12-25 and 12-26 (the newest: 51935215910): one prove job of 24 ended with 'The hosted runner lost communication with the server'; fieldkit ship release-ready v0.12.4: FAIL left-red |
| The law index is one download of 6 MB with 15,293 passages, checked against a checksum | 📄 stated in input | fieldkit lex get in an empty folder, 2026-12-26 18:30: 'downloading lex-2026-12-26: 6 MB', 'installed 15293 provisions (sha256 verified)'; fieldkit lex find holding deposit answers Tenant Fees Act 2019, section 5 first |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*