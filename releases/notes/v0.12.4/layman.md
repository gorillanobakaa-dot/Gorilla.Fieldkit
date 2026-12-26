# Fieldkit 0.12.4 — Fieldkit 0.12.4 — a quiet start, and every question on the first screen

**Date:** 2026-12-26
**Previous version:** 0.12.3

---

## Why this release exists

On 25 December the owner of this project switched a laptop on and found it busy at once: the processor at half and almost half the memory used, before any work had begun. The cause was Fieldkit itself. A check that should run once a week ran at every start. Several timers started in the same second. Small helper programs were started hundreds of times.

That is the opposite of what Fieldkit is for. It is built for old laptops with 4 GB of memory, and for people who should not have to wonder why their computer is slow. So this version repairs the cause, and adds the commands that found it, so that you can ask the same question on your own computer.

The second part of this version is about questions. When Fieldkit asks you something, the question now stands on the first screen. You no longer page through text to reach it, and one set of keys works on every list.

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

## Deliberately not done

- **Two Microsoft helper programs, RAMMap and VMMap, are not used** — They are windows that need a click and give no text. `fk who memory` reads Windows' own records instead.
- **The plugin is not in Claude's store** — The store refused the first package. An appeal is open. Nothing more is sent until it is answered.
- **Thirty-six older commands are not yet run under the automatic first-screen check** — They were read by hand; the question is on the first screen in all of them. The automatic check covers every new command and five old ones, and the list of the others can only shrink.
- **No new pictures on this page** — The changes are mostly things you no longer see: less load, fewer pages.

## Privacy and security

Nothing new is sent anywhere. The new commands (`fk storm`, `fk startup`, `fk who busy`, `fk who memory`) read records that are already on your computer and print them; nothing leaves it. The Microsoft helper programs are downloaded from Microsoft only after your yes on the mandate line that names them, and the line says so. A new page tells what Fieldkit reads, keeps and sends; the store plugin links to it. The plugin keeps no copy of your talk with the assistant.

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

## Bottom line

This version exists because Fieldkit made its own author's laptop slow, and that must not happen to you. The start is lighter now, and the commands that found the cause are yours to use. Questions stand on the first screen, and the list of requests works like an email list. Be aware of the limits: the load was measured on one laptop, not on a 15-year-old one; thirty-six older commands were checked by hand and not by the automatic check; the plugin is not in Claude's store. If your computer is still busy after the update, `fk startup` and `fk storm` will tell you who it is.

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


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*