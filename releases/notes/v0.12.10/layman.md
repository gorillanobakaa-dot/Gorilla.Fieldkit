# Release  — The rare jobs of the background helper cost much less

**Date:** 2026-12-31

---

## Why this release exists

Fieldkit has a small helper that looks every five minutes whether the work goes on. A quiet look is cheap. But about once a day a look has an extra job, and some of those jobs kept an old laptop busy for 8 to 95 seconds. You hear that as a loud fan.

The page of version 0.12.9 named this as not repaired. This version repairs the five dearest of those jobs. They read far more than their answer needed.

It also repairs a sixth fault, found on 31 December when the internet went away for a few minutes. The helper asked 83 questions over a dead line, one after the other.

## What you will notice

**When the internet is gone**
- Before: The helper asked GitHub 83 questions in one look, and each one failed. That look took 40 seconds of processor work.
- After:  After the first "no internet" this check stops asking. It tries again in the next look, five minutes later.
- Affects: People with an old computer

**Taking in a new version of Fieldkit**
- Before: 95 seconds, also when only the version number was new.
- After:  About 3 seconds for the same step when only the version number is new. This was tried on a copy.
- Affects: People with an old computer

**Looking for lost changes**
- Before: 11.6 seconds and 116 small programs.
- After:  2.3 seconds and 20 small programs.
- Affects: People with an old computer

**Looking for leftover files**
- Before: Two checks walked through the same folders one after the other: 18.2 seconds together.
- After:  They share one walk: 6.7 seconds together.
- Affects: People with an old computer

**Preparing the review of the day**
- Before: 14.3 seconds. It read twelve sources and used five.
- After:  7.2 seconds. It reads only what it uses.
- Affects: People with an old computer

**The price check**
- Before: 7.9 seconds and 729 MB of memory, a lot for a laptop with 2 to 4 GB.
- After:  5.1 seconds and 35 MB of memory.
- Affects: People with an old computer

**How it was tested**
- Before: The same way as 0.12.9.
- After:  The old and the new way were run on the same real data and gave the same answers. GitHub's computers ran the tests on Linux and Windows, and again after the repairs were added to the main version. None failed. The installers for Windows, Linux and Mac are built, installed and started before a version goes out.
- Affects: Everyone

## Deliberately not done

- **The new costs were not yet seen in daily use** — The numbers come from running the old and the new way side by side. Each of these jobs runs about once a day, so the first normal runs come after this version is out.
- **Three of the jobs are still a little over the limit** — Our limit for one look is 5 seconds. The review, the first leftover check and the price check take 5.1 to 7.2 seconds, once a day.
- **No real laptop of 2010 was measured** — The seconds are counted on a new laptop that is slowed down on purpose. It stands for an old one, but it is not one.

## Privacy and security

Nothing new is sent anywhere. When the internet is gone, fewer questions are asked. No telemetry, no new permission.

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
✓ The last line names version 0.12.10.

**To go back:** Run `fk undo` after `fk update`. To remove a new installation: Windows: Settings, then Apps, then Fieldkit, then Uninstall. Debian, Ubuntu and Mint: `sudo apt remove fieldkit`. Mac: run `fk-uninstall` in a terminal.

## If something goes wrong

**The computer is busy for a minute or two during this update**
The version you have now still installs the old, slow way. The new way starts with the update after this one.
What to do: Nothing to do. It ends by itself.
Status: by design

**The computer says the file is from an unknown maker**
The file has no paid signature.
What to do: Step 2 above.
Status: known

## Common questions

**Q: Should I update?**
A: Yes, if your computer is old or if your internet is not reliable. Everyone else gains a little.

**Q: Was version 0.12.9 as good as its page said?**
A: Yes. That page worked out about 4.8 seconds for a quiet look. The 12 quiet looks between 19:31 and 20:51 on 31 December had a middle value of 4.7 seconds. With the looks that had extra work it was 5.2.

**Q: Does it check less now?**
A: No. Every check is still made. Without internet the answer is "not known", never "nothing there", and it asks again in the next look.

**Q: What happened to everything in 0.12.9?**
A: It is all here. The page of 0.12.9 describes it.

## Bottom line

The helper does the same jobs and reads only what it needs. Without internet it stops asking after the first failure.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| The five rare jobs, before and after | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/pull/4849 |
| 83 questions without internet, and the repair | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/pull/4850 |
| 40 seconds for the look without internet, and the quiet looks of version 0.12.9 | 📄 stated in input | the helper's own cost record on the owner's laptop, 31 December 2026 |
| The tests on Linux and Windows | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/actions/runs/53048341989 |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*