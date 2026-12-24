# Fieldkit 0.12.0 — calmer screens, a lighter helper, and nothing paid for twice

**Date:** 2026-12-24
**Previous version:** 0.11.1

---

## Why this release exists

Most AI tools are built by engineers, for engineers. They leave questions open, fill the screen, and bill you for every word. Fieldkit is built for the people that leaves out: people with ADHD, autism, dyslexia or bipolar disorder, autistic people who do not speak, people who never studied IT, people with little money, and people with a laptop from 2010. For some of them that laptop is the only link to other people. It must stay calm, honest and predictable, and it must never break.

**What we tried to do.** Let the computer do long work by itself, for days, and let the person stay in charge without having to watch it. That needs three things: screens a tired person can read, a helper that does not wear out an old laptop, and no money spent twice.

**How the month went.** For a month Fieldkit ran day and night on one laptop, building and repairing itself. About 2,000 accepted changes went in since 3 December. Version 0.11.1, on 19 December, carried the first half. This version carries the second: 1,025 accepted changes in five days, up to 357 in one day.

**What went wrong, and why we tell you.** On 20 December one repair locked every AI session on the computer for 43 minutes, because it worked inside the copy that the safety checks run from. Another day the same finished job was paid for six times. A screen let a person approve things they had not read. Each fault was traced to its cause, repaired in the program itself, and given a test that fails if the fault comes back. Then all 409,000 lines of the project were put on a list to be read one by one, to find the faults nobody had met yet. About 402,000 have been read.

**What you get.** Everything that came out of it. When you download this version, the same repairs, the same checks and the same helpers that run on our laptop run on yours. Picture a car after a month of test driving: the rattles the driver heard were fixed before you get the keys.

## What you will notice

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

## Deliberately not done

- **Closing your programs by surprise** — Fieldkit asks only the window that holds the file it needs, and never one with unsaved text.
- **An AI that picks the most expensive model by itself** — You decide, so you control the cost.
- **Removing the old Python session readers** — The Rust programs come ready-made for the first time in this version. The old ones go only after the new ones are proven on computers that are not ours.
- **A promise that everything is finished** — Assistants are still refused about 42 times in 1,000 commands. The goal is under 5. We will read the logs again after this version.

## Privacy and security

No telemetry, analytics or crash reports are added. Fieldkit does not report to us or to anybody else. It sends your work to GitHub only when you use it for that. Session logs, costs and reports stay on your computer. During this month we found that our own tool had written the name of our computer into public comments. We removed it, and Fieldkit no longer writes a computer name there.

## How to install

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

## If something goes wrong

**`fk` is not recognized in a new terminal window**
The folder with the `fk` launcher is not on your PATH yet.
What to do: Open a new terminal, or run `python -m fieldkit` with the same words.
Status: known

**An assistant's command is refused**
Fieldkit still refuses some harmless commands of an AI assistant.
What to do: Nothing. The refusal tells the assistant the right command.
Status: being improved

## Common questions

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

## Bottom line

A month of nonstop work went into this, and this version holds its second half. One request is one screen. The background helper needs a small part of the work it needed before. Finished work is not paid for twice, and every mistake we made is written down with the test that guards against it wherever there is one. It is not perfect: some harmless commands are still refused, and the Rust programs are new. If you find computers tiring, this was built with you in mind, not adapted for you afterwards.

## Claim sources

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