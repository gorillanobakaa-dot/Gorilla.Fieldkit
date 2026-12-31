# Release  — A background round that an old laptop can carry

**Date:** 2026-12-31

---

## Why this release exists

Fieldkit runs a small helper in the background. Every few minutes it looks whether a job of your AI ended, failed or can start. Version 0.12.6 made it lighter, but its owner still heard the fan. The numbers looked harmless only because they were read on a new laptop.

So this version was counted for the computer Fieldkit is made for: a laptop of 2010 with two slow processor cores, 2 to 4 GB of memory and an old hard disk. The limit for one look was set first: 5 seconds of processor work, 80 MB of memory and 25 small programs. Then the causes above that limit were looked for, removed and written down, so that a new program does not start with the same fault.

## What you will notice

**One look of the background helper**
- Before: On 30 December one look took 30 to 49 seconds of processor work, 94 MB of memory and started 76 to 146 small programs.
- After:  On 31 December a quiet look took about 4 seconds, 66 MB and 2 or 3 small programs. The middle value of half an hour was 4.8 seconds, and the dearest look of that half hour was 7.3 seconds, 71 MB and 9 programs.
- Affects: Everyone, most of all people with an old laptop

**Questions to GitHub**
- Before: Each question started a separate program. On an old laptop that is half a second of work every time, before the question is even sent.
- After:  The helper asks by itself, over one connection. When it gets no clear answer it asks the old way.
- Affects: People who let AI workers run

**The same answer again**
- Before: The helper read the same files and asked the same things in every look, also when nothing had changed for hours.
- After:  An answer is kept until its file or its version changes. Then it is worked out again.
- Affects: Everyone

**Noise**
- Before: Checks before a change is sent, and other background work, could use half of a new processor for up to a minute. You could hear the fan.
- After:  Background work now has a hard ceiling: one fifth of the processor, less than half a core on an old laptop. It takes longer and leaves the rest to you.
- Affects: Everyone

**Checks before a change is sent**
- Before: They needed more memory than a laptop with 2 GB can give.
- After:  They fit in 2 GB and find the same faults.
- Affects: People who change Fieldkit or their own project

**Memory over weeks**
- Before: The helper remembered every job and mark for ever, so it grew each day.
- After:  It forgets the marks of things that ended. A test runs forty looks and fails when the helper keeps growing.
- Affects: Everyone

**A new program**
- Before: Nothing stopped a new program from being built with the same expensive faults.
- After:  A list of questions stands at the start of every new program and every change. Each question names a fault that was already paid for.
- Affects: People who build with an AI

**False alarms**
- Before: The alarm rang for a finished plan, and then wrote a job for itself.
- After:  A finished plan is quiet, and an alarm is no longer counted as work.
- Affects: People who let AI workers run

## Deliberately not done

- **A real laptop from 2010 was not tested** — The project has none that runs. The numbers come from a new laptop on its slow, power-saving clock, which does about as much per second as a core of 2010. If your old laptop is slow with Fieldkit, please report it.
- **Not every look is this small** — A few times an hour one look also does a chore: it checks the timers, reads the memory or renews the road map page. Such a look took 5 to 7 seconds. The count of the plan, once an hour, is dearer: about 9 seconds, worked out and not measured again. While changes are being added or Fieldkit takes in a small update, a look can take about 20 seconds. The look that takes in a whole new version is far dearer: 101 seconds of processor work in the one case measured. That was read when this version came out, and this page was corrected afterwards.
- **The ceiling for background work is softer on Linux and Mac** — Windows itself holds all background work under one ceiling. On Linux and Mac each program pauses by itself when it used its share, so two at once can take two shares.
- **No new pictures on this page** — Nothing on the screen changed.
- **The plugin is not in Claude's store** — The store refused the first package. An appeal is open. Nothing more is sent until it is answered.

## Privacy and security

Nothing new is sent anywhere. Fieldkit asks GitHub the same questions as before, only from its own program. Your GitHub sign-in is read once for each look and once for each run that adds finished changes. It is kept in memory only and never written to a file. No telemetry, no new permission.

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
✓ The last line names version 0.12.7.

**To go back:** Run `fk undo` after `fk update`. To remove a new installation: Windows: Settings, then Apps, then Fieldkit, then Uninstall. Debian, Ubuntu and Mint: `sudo apt remove fieldkit`. Mac: run `fk-uninstall` in a terminal.

## If something goes wrong

**The computer is still busy while you do nothing**
Another program is busy, or an old Fieldkit program from before the update still runs.
What to do: Restart the computer once after the update. Then run `fk who busy` for the processor and `fk who memory` for the memory.
Status: known

**A check in the background takes longer than before**
It may use only a small part of the processor, so that you do not notice it.
What to do: Nothing. Let it finish.
Status: by design

**The computer says the file is from an unknown maker**
The file has no paid signature.
What to do: Step 2 above.
Status: known

## Common questions

**Q: Should I update?**
A: Yes. The older your computer, the more you gain.

**Q: Does it do less for me now?**
A: No. Every check still runs. What is gone is the same question asked twice, the same file read twice and programs started for one small answer. One thing is slower: when nothing is going on, the statistics are counted once an hour, not four times.

**Q: Is it finished now?**
A: The limit is met in a normal look. Looks with a chore still go a little over it, and this page says which. The number of everything together is now 138 seconds of processor work an hour on a quiet computer; it was 570 the evening before, with work going on.

**Q: What happened to everything in 0.12.6?**
A: It is all here. The page of 0.12.6 describes it.

## Bottom line

You will not see much that is new. Your computer has less to do, and an old one can carry it. What is not proven is written above in plain words.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| One look before: 30 to 49 CPU-seconds, 94 MB, 76 to 146 programs | 📄 stated in input | keeper rounds of 30 December, 15:21 to 15:31, state/hog/loops.jsonl of the owner's laptop (slow clock) |
| Quiet round now: 4.1 to 4.2 CPU-seconds, 65 to 66 MB, 2 to 3 programs; median of six rounds 4.8 CPU-seconds, highest 7.3 CPU-seconds, 71 MB, 17 programs | 📄 stated in input | six keeper rounds of 31 December, 02:26 to 02:51, state/hog/loops.jsonl of the owner's laptop on the slow clock |
| One GitHub question through the gh program: about 0.45 CPU-seconds on the slow clock | 📄 stated in input | fieldkit/method/dont.yaml, rule loop.a-round-asks-the-web-itself |
| Background work has a ceiling of one fifth of the processor | 📄 stated in input | fieldkit/core/ceiling.py and the pull request https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/pull/4804 |
| The checks before a change is sent fit in 2 GB | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/pull/4806 |
| Forty looks in a row do not grow | 📄 stated in input | the endurance test of the background loop, run by GitHub on every change to it |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*