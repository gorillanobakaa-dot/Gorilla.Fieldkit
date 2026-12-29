# Fieldkit 0.12.5 — Fieldkit 0.12.5 — finished work goes out faster, and a job never waits for nothing

**Date:** 2026-12-29
**Previous version:** 0.12.4

---

## Why this release exists

Version 0.12.4 went out on the morning of 29 December. During the same day the project used Fieldkit to finish its own list of jobs, with AI workers running unattended. The day showed where work stood still for no good reason. Finished changes waited at the door before they were added to the main code. Jobs that the owner had approved still waited for the owner. A job was built one step at a time, with a long wait after each step. Job places on the computer stood empty while open jobs existed.

None of this breaks your computer. It costs time, and for a person who pays for an AI by the month, time is money. So each fault was repaired in the code the same day, with a test that fails without the repair, and written into the cookbook and the list of mistakes, so the next AI does not repeat it.

This version is published one day early on the owner's order: thirteen finished jobs waited only for a public version. Everything that version 0.12.4 brought is still here; its page describes it in full.

## What you will notice

**Finished changes waiting to be added**
- Before: A bundle of finished changes took only what was ready when it was packed. A change that became ready a minute later waited for the next round.
- After:  The bundle also takes the changes that became ready before it is opened. `fieldkit ship batch status` shows how many were left out today, and for which file.
- Affects: people who run many AI jobs

**One failing bundle**
- Before: While Fieldkit searched a failed bundle for the change that broke it, all the good changes outside it waited too.
- After:  The good changes that are not in the failed bundle go on.
- Affects: people who run many AI jobs

**Jobs you approved**
- Before: You said yes to a request, and the job behind it still stood as 'waits for the owner' until somebody noticed.
- After:  An approved request opens its job by itself. One job that is set aside no longer holds back the others in its group.
- Affects: everyone who answers requests

**Free job places**
- Before: After a round of work the keeper rested, also when a job place was free. After a change was added, the free places were filled only at the next look.
- After:  A free place is filled at once: when a job ends, and when a change is added.
- Affects: people who run many AI jobs

**A job that waits for something**
- Before: A job that waited for a version or for another change was looked at again once a day.
- After:  The reason is read at every pass. When the version is out or the other change is in, the job starts at once.
- Affects: people who run many AI jobs

**A failed test on GitHub**
- Before: A worker with no GitHub sign-in could not read why a test failed, and the job waited, once for two days.
- After:  Every test job keeps its own output file, also after a failure, and the keeper fetches the kept files for a job that names the run.
- Affects: people who test on GitHub

**Two repairs written at the same time**
- Before: Two repairs that each added a mistake record at the end of one file collided, and one of them had to be redone by hand.
- After:  The mistake records are joined entry by entry by the merge tool. Both repairs go in.
- Affects: people who run many AI jobs

**Publishing a version**
- Before: The check before publishing also read other work folders that lay inside the project folder, and failed on old text there.
- After:  The check reads what is published and nothing else.
- Affects: people who publish with Fieldkit

**The roadmap**
- Before: A job with some steps done showed only 'open'.
- After:  The roadmap says 'partly' and how many steps of how many are done.
- Affects: everyone

## Deliberately not done

- **No new pictures on this page** — The owner decided on 29 December: pictures are taken at the last version, when the list of jobs is finished.
- **Two bundles of changes are not yet tested at the same time** — The repair is being built and is not in this version. Until then one bundle is tested at a time, about one every twenty minutes.
- **A job that used all four tries still waits up to a day** — The repair (start it again as soon as the main code has changed) is being built and is not in this version.
- **The check that says what a set-aside finding costs your goal is not in this version** — It is half built. It comes with the next version.
- **Counts over a week are not waited for** — The owner decided on 29 December that no version waits for a week of records. They are collected after publishing, in one job of their own.
- **The plugin is not in Claude's store** — The store refused the first package. An appeal is open. Nothing more is sent until it is answered.

## Privacy and security

Nothing new is sent anywhere. One thing changed on GitHub's side of the project only: the test that downloads the project's own check programs now uses GitHub's own pass for that one job, which the owner approved; the program you install still reads GitHub without any pass. No telemetry, no new permission.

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
✓ The last line names version 0.12.5.

**To go back:** Run `fk undo` after `fk update`. To remove a new installation: Windows: Settings, then Apps, then Fieldkit, then Uninstall. Debian, Ubuntu and Mint: `sudo apt remove fieldkit`. Mac: run `fk-uninstall` in a terminal.

## If something goes wrong

**A job says it waits for you, and you already said yes**
The worker wrote the reason in its own words, so Fieldkit did not match it to your answer.
What to do: Run `fieldkit inbox list` to see that your yes is recorded, then `fk queue retry` with the job's name. The cookbook has this as a step.
Status: partly fixed in 0.12.5; the automatic check comes with the next version

**Job places stand empty and the alarm says all tries are used**
A job that failed four times is looked at again once a day.
What to do: Run `fk queue retry` with the job's name and one line that says what changed.
Status: deferred to the next version

**Finished changes seem to wait at the door**
One bundle is tested at a time. A change that becomes ready during a test waits for that test to end.
What to do: Run `fieldkit ship batch status`. It shows the last bundles and what was left out, and why.
Status: known; two bundles at once is being built

**The computer says the file is from an unknown maker**
The file has no paid signature.
What to do: Step 2 above.
Status: known

## Common questions

**Q: I installed 0.12.4 this morning. Do I need this one?**
A: If you use Fieldkit by yourself: there is no hurry. If you let AI workers do many jobs unattended: yes, they finish sooner and wait less.

**Q: Why two versions in one day?**
A: Fieldkit normally publishes at most once a day. The owner ordered this one early, because thirteen finished jobs waited only for a public version. Fieldkit allows ten such early versions a day, and each one is logged.

**Q: What happened to everything in 0.12.4?**
A: It is all here. The lighter start of the computer, the questions on the first screen, the law tools and the cleaner are unchanged. The page of 0.12.4 describes them.

**Q: Were the mistakes only repaired, or also written down?**
A: Both. Each repair has a test that fails without it, a line on the list of things not to do, a step in the cookbook and a record on the list of mistakes.

## Bottom line

This is a small version that came out of one long working day. It does not add a new tool for you to learn. It removes waiting: finished work is added sooner, an approved job starts by itself, a free place is filled at once, and a failed test leaves a file that says why. Three repairs from the same day are still being built and are named above as not done. If you run Fieldkit by yourself on an old laptop, you will notice little. If you let AI workers run for hours, you pay for fewer idle minutes.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| A prepared bundle takes the changes that became ready before it is opened | 📄 stated in input | fieldkit/method/batch.py _join_late, left_per_file; tests/test_g19_569_late_green_joins.py (G19.569 steps 4, 5) |
| A red bundle's search never holds the green changes that are not in it | 📄 stated in input | fieldkit/method/batch.py (G19.568) |
| An approved inbox item opens its plan row by itself; one parked row never holds its group | 📄 stated in input | G19.548, step 7 |
| A free job place never waits for a rest; a merge fills the free places at once | 📄 stated in input | fieldkit/lifecycle/keeper.py merge_done (G19.556); owner order 2026-12-29 10:17 |
| A blocked row is freed by a published release or a closed request; the reason is read every pass | 📄 stated in input | fieldkit/lifecycle/slotfill.py released, _release_over (G19.553) |
| Every test job keeps its output, also after a failure; the keeper fetches the kept logs | 📄 stated in input | owner yes on inbox 759 and 761; G19.555 |
| The mistake records merge entry by entry | 📄 stated in input | fieldkit merge-driver; pull request 4475 |
| The release scan reads the tree, not nested work folders | 📄 stated in input | row G19.543 step 2 |
| Thirteen finished jobs waited only for a public version; the owner ordered the early version | 📄 stated in input | inbox item 777, approved 2026-12-29 20:47:25 |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*