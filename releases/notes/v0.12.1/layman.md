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

## Deliberately not done

- **No paid signature.** Windows and Mac may warn that they do not know who made the file. A signature costs money every year. The next section says how to check the file yourself.
- **No file for a Mac with an Apple processor.** We have none to test on. The terminal way in `INSTALL.md` is there for it.

## Privacy and security

Nothing new is sent anywhere. There is no account and no tracking. Each file has a fingerprint, a long number, in `SHA256SUMS-v0.12.1.txt` on this page. If the number of your file is the same, it is the file we published.

## How to install

| Your computer | Download the file that ends in | Size |
|---|---|---|
| Windows 10 or 11 | `-windows-x86_64-setup.exe` | about 59 MB |
| Debian, Ubuntu, Mint | `_amd64.deb` | about 24 MB |
| Mac with an Intel processor, macOS 10.13 or newer | `-mac-10.13.pkg` | about 58 MB |

1. Download your file from the list *Assets* at the bottom of this page.
2. Double-click it. If Windows warns you, press *More info*, then *Run anyway*. If a Mac warns you, close the warning, right-click the file and choose *Open*.
3. Follow the pages. Then double-click the Fieldkit icon. On Linux and Mac the first start takes a few minutes, once.

**Already have Fieldkit?** Run `fk update`. If `fk` does not work, use the file above.

**To go back:** Run `fk undo` after `fk update`.

## If something goes wrong

**The computer says the file is from an unknown maker**
The file has no paid signature.
What to do: Step 2 above. If you want to be sure, compare the fingerprint first.
Status: known

**`fk` is not recognized in a terminal window that was already open**
A window that is open does not learn new words.
What to do: Open a new terminal window.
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
