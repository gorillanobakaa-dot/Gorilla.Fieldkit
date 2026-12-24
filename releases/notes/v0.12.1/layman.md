# Fieldkit 0.12.1 — install it with a double click, and it works without git

**Date:** 2026-12-24
**Previous version:** 0.12.0

---

## Why this release exists

Version 0.12.0 came out a few hours before this one, and it had a fault we did not see. Fieldkit makes its own list of commands the first time it starts. To do that, it asked a developer program called *git* a question. Without git on the computer, it stopped, and most commands did not work.

We did not see it because every computer we tested on had git. We found it when we built the new installers and tried them on clean computers. It is like a flat-pack cupboard that needs a tool nobody put in the box: the people who made it all have that tool in their pocket.

## What you will notice

**It works without git**
- Before: On a computer without git, Fieldkit said that its own files were missing or damaged. Nothing was wrong with your computer, and you did nothing wrong.
- After:  Fieldkit makes its list of commands by itself. Git is needed only for work with git projects.
- Affects: Everyone who installed 0.12.0 without git

**Install it with a double click**
- Before: You had to open a terminal and copy commands.
- After:  There is one file for Windows, one for Debian, Ubuntu and Mint, and one for a Mac with an Intel processor. Open it and follow the pages. It brings what it needs, puts an icon on your computer, and leaves your AI programs alone unless you say yes.

![The Fieldkit icon you double-click after the installation](https://raw.githubusercontent.com/gorillanobakaa-dot/Gorilla.Fieldkit/v0.12.1/docs/img/v0.12.1/icon.png)
- Affects: Everyone new

**An update no longer takes the command away**
- Before: While Fieldkit updated itself, the word `fk` could be missing for up to 25 seconds, and one update could be installed several times.
- After:  The old command stays until the new one is ready, and one update is installed once. The update *to* this version still runs the old way, one last time.
- Affects: Everyone who updates

**An update leaves the other Python packages alone**
- Before: Some installations are a *copy*: the installer makes one when you type `--wheel`, or when it finds the Antigravity program. That copy shares a folder with other Python packages, some of which Fieldkit needs. The next automatic update would have moved them all aside. We found this before it could happen: this version is the first one it could have happened with.
- After:  0.12.1 stops that. The old version tries, notices that something is wrong, and puts every file back.
- Affects: Only people with such a copy. Please install 0.12.1 once more by hand, before you start an AI program.

## Deliberately not done

- **No paid signature** — Windows and Mac may warn that they do not know who made the file. A signature costs money every year. The next section says how to check the file yourself.
- **No file for a Mac with an Apple processor** — We have none to test on. The terminal way in `INSTALL.md` is there for it.

## Privacy and security

Nothing new is sent anywhere. There is no account and no tracking. Each file has a fingerprint, a long number, in `SHA256SUMS-v0.12.1.txt` on this page. If the number of your file is the same, it is the file we published.

## How to install

**Before you start:**
- Windows 10 or 11, or
- Debian, Ubuntu or Mint with Python 3.11 or newer (the system adds it), or
- a Mac with an Intel processor and macOS 10.13 or newer

**Step 1:** Download one file from the list *Assets* on this page. Windows: the file that ends in `setup.exe` (about 59 MB). Debian, Ubuntu and Mint: `.deb` (about 24 MB). Mac: `.pkg` (about 58 MB).
✓ The file is in your Downloads folder.

**Step 2:** Double-click it. If Windows warns you, choose **More info**, then **Run anyway**: the file has no paid signature. If a Mac warns you, close the warning, right-click the file and choose **Open**.
✓ The last page says that Fieldkit is installed.

**Step 3:** Double-click the Fieldkit icon. On Linux and Mac the first start takes a few minutes, once.
✓ You see the menu.

**Step 4:** You already have Fieldkit? Update it instead. If `fk` does not work, use the file from step 1.
```
fk update
```
✓ The last line names version 0.12.1.

**To go back:** Run `fk undo` after `fk update`. To remove a new installation: Windows: Settings, then Apps, then Fieldkit, then Uninstall. Debian, Ubuntu and Mint: `sudo apt remove fieldkit`. Mac: run `fk-uninstall` in a terminal.

## If something goes wrong

**The computer says the file is from an unknown maker**
The file has no paid signature.
What to do: Step 2 above. If you want to be sure, compare the fingerprint first.
Status: known

**`fk` is not recognized in a terminal window that was already open**
A window that is open does not learn new words.
What to do: Open a new terminal window.
Status: known

**You used `--wheel` or have Antigravity, and you still have 0.12.0**
The old version tries to update every 10 minutes, fails safely, and tries again.
What to do: Install 0.12.1 the same way as the first time. Then it stops.
Status: known

## Common questions

**Q: Did 0.12.0 damage my computer?**
A: No. It could not start its commands. Nothing of yours was changed.

**Q: Do I need Python?**
A: Not on Windows or Mac: the file brings it. On Debian, Ubuntu and Mint the system adds it for you.

**Q: Will it run on my old laptop?**
A: It is designed for a laptop from about 2010 with 2 cores and 2 to 4 GB of memory. The new installers were tried on GitHub's computers, which are newer. Tell us if yours struggles.

## Bottom line

If you have 0.12.0, update. If you are new, download one file and double-click it. We shipped a fault because our own computers were too well equipped; from now on every version is installed on clean ones first.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| 0.12.0 has no commands on a computer without git | 📄 stated in input | reproduced twice from the 0.12.0 sources on 2026-12-24, and in the first run of .github/workflows/installers.yml |
| Each installer was installed, started and removed on a clean computer | 📄 stated in input | .github/workflows/installers.yml |
| An update of a --wheel install would have moved the other Python packages of its folder; 0.12.1 makes the old version put them back | 📄 stated in input | the real 0.12.0 updater run against a pretend package folder of 2,115 files, before and after, compared by hash (PR 3264) |
| `fk` missing for up to 25 seconds, one update installed three times | 📄 stated in input | measured on 2026-12-24 at 21:16 on the development laptop |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*