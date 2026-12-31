# Release  — No repair job before the fault is proven, and a gate that hears your answer

**Date:** 2026-12-31

---

## Why this release exists

Fieldkit can start a repair job by itself when one of its parts stops working. The job is done by an AI, and an AI costs money or credit. The idea is good. The way it was built was not.

In the night of 31 December three such jobs were started, and all three were false alarms. Nothing was broken. Nobody had checked first, and nobody was told. The owner said it plainly: a system that starts work it does not need, and empties your wallet while it does so, is sabotage.

So this version asks before it spends. No proof, no job. And you are told each time.

## What you will notice

**Before a repair job starts**
- Before: An alarm that was old enough was reason enough.
- After:  Four questions are answered first, without an AI and without cost: is it really broken, does it matter, is nobody repairing it already, has this alarm been right before? A no, or an answer that cannot be found, means that nothing starts.
- Affects: People who let AI workers run

**What you are told**
- Before: Nothing. You could only find such a job in a list.
- After:  A message says who started the job, why, each fault in plain words, what it does to you and to your project, where it is, what was checked and where the full review is. A second message says how the job ended.
- Affects: People who let AI workers run

**After a false alarm**
- Before: The same alarm could start the next job.
- After:  That kind of alarm starts nothing more until the part that raised it is repaired. The false alarm is written down as a lesson.
- Affects: People who let AI workers run

**The limit of four jobs a day**
- Before: In 0.12.7 the clean-up forgot a new job in the moment it started. So the limit counted none, and it held nobody back.
- After:  The jobs of the last two days stay on the count. The limit holds again.
- Affects: People who let AI workers run

**What counts as broken**
- Before: A part that said "I found something" or "I wait for a limit" was read as a part that had crashed.
- After:  Only a real crash, two times in a row, counts as broken.
- Affects: People who let AI workers run

**Looking back**
- Before: There was no list.
- After:  `fk rsi repairs` shows each repair job Fieldkit started by itself, its proof, how it ended and how many were false alarms. The goal for false alarms is zero.
- Affects: People who let AI workers run

**Fieldkit learns from it (its part called RSI)**
- Before: The three false alarms were not written down by any part of Fieldkit.
- After:  Self-repair is now part of RSI, the part of Fieldkit that learns. The road is always the same: the mistake is written down, its cause is found, a rule is made, a test checks the rule, and every other copy of Fieldkit gets it with the next version. After a false alarm the first step, the writing down, now happens by itself. The others are still done in a repair, and the tests decide whether it holds. `fk rsi` shows all five parts.
- Affects: People who let AI workers run

**The rule "answer the person first"**
- Before: When you asked something while the AI worked, the AI had to answer you before it went on. But the rule knew only one of the two ways an answer is stored. So it stopped the AI although the answer was already on your screen. It also stopped jobs in the background, where nobody waits for an answer. From 28 to 31 December it stopped 761 steps in 366 sessions. In 180 of them the words were already there.
- After:  Words you can see count as an answer. A background job is not held. If the AI has really said nothing, it is still stopped.
- Affects: Everyone who talks to an AI while it works

**What one look of the background helper costs**
- Before: Version 0.12.7: 4.8 seconds of processor work, 66 MB of memory and 3 small programs in a quiet look (the middle value).
- After:  Now: 6.0 seconds, 66 MB and 5 small programs (the middle value of 16 looks on 31 December, highest 11.5 seconds and 75 MB). Memory stays under its limit of 80 MB. The processor is above its limit of 5 seconds again. The new questions are not the cause: one round of them takes about 0.02 seconds. The cause is not found yet. The seconds are counted on a slowed-down new laptop that stands for one of 2010; no real one was measured.
- Affects: People with an old computer

**How it was tested**
- Before: The same way as 0.12.7.
- After:  GitHub's computers ran the tests of this code before the answer rule was added: 18,353 tests passed on Linux and 17,284 on Windows, none failed. The repair of the answer rule was tested on its own, on both. On a Mac the whole set does not run. There, 9 jobs try whole tasks from start to end, and the Mac installer is built, installed and started before a version goes out.
- Affects: Everyone

## Deliberately not done

- **The questions do not prove that the repair will work** — They prove that the fault is real. Whether the repair holds is decided by its tests, as for every other change.
- **Two kinds of repair are not asked the four questions** — One is a change that failed its tests on GitHub: the failed test is the proof. The other is a change the reviewer sent back: the reviewer's finding is the proof.
- **No real message has been seen yet** — Since the check is in place, no fault has passed it. The message was tested with made-up faults only. No paid job was started only to show one.
- **The message does not reach every window** — It appears in the chat window of the AI session that listens for Fieldkit's alarms. Everywhere else, `fk rsi repairs` shows the same record.
- **A known waste is still open** — When a change passes its tests but fails a separate check, the step that adds finished changes can start again every five minutes for nothing. It costs a little computer work and no AI.

## Privacy and security

Nothing new is sent anywhere. The reviews and the messages are files on your own computer. No telemetry, no new permission.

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
✓ The last line names version 0.12.8.

**To go back:** Run `fk undo` after `fk update`. To remove a new installation: Windows: Settings, then Apps, then Fieldkit, then Uninstall. Debian, Ubuntu and Mint: `sudo apt remove fieldkit`. Mac: run `fk-uninstall` in a terminal.

## If something goes wrong

**A part is broken and no repair job starts**
One of the four questions got a no, or the limit of the day is used up.
What to do: Run `fk rsi repairs` to see what was started and which kinds are shut. You can always ask your AI to repair it yourself.
Status: by design

**The computer says the file is from an unknown maker**
The file has no paid signature.
What to do: Step 2 above.
Status: known

## Common questions

**Q: Should I update?**
A: Yes. If you let AI workers run with 0.12.7, update today: its daily limit for jobs that start by themselves does not hold.

**Q: I use Fieldkit without an AI. Does this matter to me?**
A: Not much. No job is started without an AI.

**Q: Was my money spent on false alarms?**
A: It can have been, if AI workers ran in the background. From this version on, `fk rsi repairs` shows each such job and how it ended.

**Q: What happened to everything in 0.12.7?**
A: It is all here. The page of 0.12.7 describes it.

## Bottom line

Fieldkit may still start a repair by itself. Now it has to prove first that you need it, and it tells you what it did.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Three self-started repair jobs in one night, all three false alarms | 📄 stated in input | the three reviews of 31 December 2026 on the owner's laptop, listed by `fk rsi repairs` |
| The limit of four a day counted none of the new jobs | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/pull/4838 |
| Four questions before a job, and a no for each kind that has no proof | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/pull/4837 and tests/test_self_repair.py |
| The answer rule: 761 steps stopped, 180 of them after words on the screen | 📄 stated in input | a count of the refusals in the session records of 28 to 31 December 2026, https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/pull/4840 |
| The load of one look | 📄 stated in input | the helper's own cost record, 31 December 2026, 09:50 to 11:10 |
| The tests on Linux, Windows and Mac | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/actions/runs/52940984493 |
| A finding or a wait for a limit is not a crash | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/pull/4834 and https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/pull/4835 |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*