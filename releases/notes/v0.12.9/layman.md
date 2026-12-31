# Release  — The background helper stops reading what has not changed

**Date:** 2026-12-31

---

## Why this release exists

Fieldkit has a small helper that looks every five minutes whether the work goes on. On an old laptop such a look must be cheap, or you hear the fan and wait for your own programs. We set a limit: 5 seconds of processor work for one look.

Version 0.12.8 went over that limit, and its page said that we did not know why. Now we know. A change made the night before was the cause. The helper looked through all work folders, two in each look. On a computer with 358 such folders that takes 15 hours, but it was due again every two hours. So it never rested.

This version repairs that, and two more places where the helper read the same things again and again.

## What you will notice

**Looking through the work folders**
- Before: With many folders the helper was never finished. It started two small programs for it in every look, day and night.
- After:  A folder that has not changed keeps its answer. It is read again when something in it changed, or after a week. In between the helper rests.
- Affects: People with an old computer

**The check for a second to-do list**
- Before: Every hour the helper read about 4,000 files again, although nothing in them had changed.
- After:  It keeps the answer until one of the files changes. It still checks every hour, and it gave the same answer as before on the real project.
- Affects: People with an old computer

**The page that shows where a project stands**
- Before: Each new page started four small programs to read a plan that had not changed.
- After:  It keeps what it read until the project gets a new change.
- Affects: People with an old computer

**What one quiet look costs**
- Before: Version 0.12.8: 6.0 seconds of processor work (the middle value of 16 looks).
- After:  About 4.8 seconds, under the limit of 5. This number is worked out, not seen yet: the quiet looks we measured took 5.4 to 6.1 seconds, and about 1 second of that was the last pass through the old folders, which ends by itself. Memory: 66 MB, under its limit of 80 MB.
- Affects: People with an old computer

**What a look with extra work costs**
- Before: Now and then a look has an extra job, and then it goes over the limit.
- After:  This is still so. Between 14:20 and 16:30 on 31 December the middle value of all 26 looks was 6.4 seconds, about 1 second of it for the old folders. The highest was 13.7. After that, three looks with rare jobs took 21 to 32 seconds.
- Affects: People with an old computer

**How it was tested**
- Before: The same way as 0.12.8.
- After:  GitHub's computers ran the tests for both repairs on Linux and Windows, and then again after the repairs were added to the main version. None failed. The installers for Windows, Linux and Mac are built, installed and started before a version goes out.
- Affects: Everyone

## Deliberately not done

- **The looks with extra work are not under the limit** — Each of those jobs has its own cause. The three dearest are known by name now, but they are not repaired in this version.
- **No real laptop of 2010 was measured** — The seconds are counted on a new laptop that is slowed down on purpose. It stands for an old one, but it is not one.

## Privacy and security

Nothing new is sent anywhere. The kept answers are files on your own computer. No telemetry, no new permission.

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
✓ The last line names version 0.12.9.

**To go back:** Run `fk undo` after `fk update`. To remove a new installation: Windows: Settings, then Apps, then Fieldkit, then Uninstall. Debian, Ubuntu and Mint: `sudo apt remove fieldkit`. Mac: run `fk-uninstall` in a terminal.

## If something goes wrong

**After the update the helper still works more than 5 seconds in each look**
It finishes the pass through the work folders that it had already begun. With hundreds of folders this can take some hours.
What to do: Nothing to do. It ends by itself.
Status: by design

**The computer says the file is from an unknown maker**
The file has no paid signature.
What to do: Step 2 above.
Status: known

## Common questions

**Q: Should I update?**
A: Yes, if your computer is old or if you have many projects. Everyone else gains a little.

**Q: Can it now miss a change?**
A: It looks at the time and size of the files, or at the last change of the project. If one of them is different, or in doubt, it reads again. One case can wait: an edit deep inside a work folder that was not saved as a change yet can be seen up to a week later.

**Q: What happened to everything in 0.12.8?**
A: It is all here. The page of 0.12.8 describes it.

## Bottom line

The helper does the same checks and reads less. A quiet look should be under its limit again; a look with extra work is not.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| 358 folders, two a look, 15 hours for a pass that was due every two | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/pull/4843 |
| About 4,000 files read every hour, and four programs for each page | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/pull/4844 |
| 6.0 seconds in version 0.12.8 | 📄 stated in input | the page of version 0.12.8 |
| The cost of the looks after the repair | 📄 stated in input | the helper's own cost record on the owner's laptop, 31 December 2026, 14:20 to 16:45 |
| The tests on Linux and Windows | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/actions/runs/52978152331 |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*