# Fieldkit 0.12.6 — Fieldkit 0.12.6 — much less work for your computer

**Date:** 2026-12-30
**Previous version:** 0.12.5

---

## Why this release exists

On the night after version 0.12.5 the owner of this project looked at the processor and the memory and saw both far too high. Fieldkit runs small background programs that keep your AI's jobs going. They did the same work again and again: they asked GitHub the same question several times in one round, wrote thousands of files that had not changed, and loaded far more than they needed.

The owner's laptop is new and fast, so it only looked busy. On a laptop from 2010 with 4 GB of memory the same load would stop you from working. That is the computer Fieldkit is made for, so this version is about one thing: do the same work with much less.

Every repair was measured before and after on the same laptop. The numbers are below, also the one that is not reached yet.

## What you will notice

**Memory of the background programs**
- Before: On the morning of 30 December they held 484 MB together. Fieldkit's own limit is 300 MB.
- After:  One reading a minute for an hour: 149 MB when no round was running, 230 MB in the middle. It still went over 300 MB in 9 of 60 readings, at most 383 MB, while Fieldkit merged or updated.
- Affects: Everyone, most of all people with 4 GB of memory

**Bringing your copy up to date**
- Before: Each update wrote every file again, also the ones that had not changed: about 90 seconds of processor work.
- After:  Only the changed files are written: less than 1 second for the same step. The whole background round that contains an update fell from about 130 to 30 seconds of processor work.
- Affects: Everyone

**The background helper that looks for work**
- Before: It took four separate looks every few minutes and started about 60 small programs each time, also when nothing had changed for hours.
- After:  One short question comes first. In the measured hour these looks started 321 small programs instead of about 720, and used 136 seconds of processor time instead of 276.
- Affects: People who let AI workers run

**The worst minute of the day**
- Before: 1,397 small programs started in one minute on the owner's laptop on 28 December.
- After:  457 in the worst minute on 30 December, measured the same way.
- Affects: Everyone, most of all people with an old laptop

**Your computer's own limits**
- Before: Fieldkit knew the memory and the processor, but not the age of the processor, the speed of the disk or a Mac.
- After:  It measures your computer once, in under a second, and gives an old one a lower limit. `fieldkit machine show` tells you what it found.
- Affects: Everyone with an old laptop or a Mac

**Mistakes and learning**
- Before: The ways Fieldkit records a mistake and learns from it had several names in several places.
- After:  One name shows them as one tree: `fk rsi`. The old names still work.
- Affects: People who let AI workers run

**A small budget**
- Before: Each problem an AI found could become a new job, so the list never ended.
- After:  One switch, `fk park on`, says: no more jobs, finish what we have. New findings are kept for later. Only you can set it or lift it.
- Affects: People who pay 10 to 20 dollars a month for an AI

**Your goal**
- Before: A reached goal could be lost again without anybody saying so.
- After:  `fk goals` shows your goal in three layers, and a goal you reached stays as a floor that must not be lost.
- Affects: Everyone with a project of their own

**The alarm**
- Before: The alarm said that jobs stood still, also when every open job only waited for a new version.
- After:  It rings only when somebody can do something.
- Affects: People who let AI workers run

**A second computer on a cable**
- Before: You had to type a long command on the second computer.
- After:  You double-click one file on the USB stick.
- Affects: People with two computers

## Deliberately not done

- **A real laptop from 2010 was not tested** — The project has none that runs. The limits were set in the code and tested on GitHub's machines. If your old laptop is slow with Fieldkit, please report it.
- **The queue that adds finished changes still asks GitHub for its sign-in many times in one run** — Reading it once and keeping it for the run is a safety question. The owner decides it.
- **Task Manager on Windows can still show small Windows helpers under the name Gorilla OpenCode** — The name comes from how that program's shortcut is made, and the shortcut must stay as it is. The helpers are about 1 MB each and are not that program.
- **The USB stick was not tried on a real second computer** — The second computer was not connected. It was tried with a stand-in on Windows.
- **No new pictures on this page** — The owner decided on 29 December: pictures are taken at the last version, when the list of jobs is finished.
- **The plugin is not in Claude's store** — The store refused the first package. An appeal is open. Nothing more is sent until it is answered.

## Privacy and security

Nothing new is sent anywhere. The new measurement of your computer stays on your computer. Fieldkit asks GitHub fewer questions than before. No telemetry, no new permission.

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
✓ The last line names version 0.12.6.

**To go back:** Run `fk undo` after `fk update`. To remove a new installation: Windows: Settings, then Apps, then Fieldkit, then Uninstall. Debian, Ubuntu and Mint: `sudo apt remove fieldkit`. Mac: run `fk-uninstall` in a terminal.

## If something goes wrong

**The computer is still busy while you do nothing**
Another program is busy, or an old Fieldkit program from before the update still runs.
What to do: Restart the computer once after the update. Then run `fk who busy` for the processor and `fk who memory` for the memory.
Status: known

**Fieldkit starts only one job at a time**
It found an old processor, a slow disk or little memory, and keeps the computer free for you.
What to do: Run `fieldkit machine show` to read why. `fieldkit machine again` measures again.
Status: by design

**A new job does not appear on the list**
The switch `fk park` is on, so new findings are kept for later.
What to do: Run `fk park` to see it, and `fk park off` to lift it.
Status: by design

**The computer says the file is from an unknown maker**
The file has no paid signature.
What to do: Step 2 above.
Status: known

## Common questions

**Q: Should I update?**
A: Yes. This version does the same work with much less processor and memory. The older your computer, the more you gain.

**Q: Does it do less for me now?**
A: No. Every check still runs. What is gone is the same question asked twice, the same file written twice and parts that were loaded and never used.

**Q: Is the memory under the limit now?**
A: Most of the time, yes. In one measured hour 51 of 60 readings were under the 300 MB limit, and 149 MB was normal when no round was running. While Fieldkit merges or updates it can go over for a minute or two; the highest reading was 383 MB. That is not solved yet.

**Q: What happened to everything in 0.12.5?**
A: It is all here. The page of 0.12.5 describes it.

## Bottom line

This version adds little that you will see. Your computer does less for the same result. The numbers were read before and after on the same laptop, and what is not solved is written above in plain words. If your laptop is old, please update.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Background programs held 484 MB, limit 300 MB | 📄 stated in input | fieldkit who memory, 2026-12-30 09:17; fieldkit/hog/budget.yaml total_background_mb |
| Fieldkit's own programs: 484 MB before; after: 60 readings in an hour, lowest 149, median 230, highest 383 MB, 9 over 300 | 📄 stated in input | docs/plan/rows/G19.521.md, step 7; `fieldkit who memory` at 09:17 and one reading a minute from 11:20 to 12:19 on 30 December |
| An update wrote every file: about 90 CPU-seconds; now under 1 | 📄 stated in input | docs/plan/rows/G19.132.md, measured on a copy of the installed package, 2026-12-30 |
| A round with an update: 127 to 147 CPU-seconds before, 29.9 after | 📄 stated in input | docs/plan/rows/G19.518.md, table Counts |
| Four looks, 60 programs a pass | 📄 stated in input | docs/plan/rows/G19.518.md, step 8: hours 08:28 to 09:28 and 11:20 to 12:20 on 30 December |
| 1,397 programs in the worst minute on 28 December, 457 on 30 December | 📄 stated in input | docs/plan/rows/G19.518.md, table Counts |
| The computer is measured in under a second | 📄 stated in input | docs/plan/rows/G19.518.md step 1d: 0.38 s |
| The switch that parks new jobs, the learning tree | 📄 stated in input | rows P171 and P170 |
| The stick is started with a double-click; not tried on a real second computer | 📄 stated in input | docs/plan/done/P169.md |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*