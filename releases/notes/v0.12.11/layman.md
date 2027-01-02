# Release  — A new computer now gets everything

**Date:** 2027-01-02

---

## Why this release exists

On 2 January 2027 a friend of the maker installed Fieldkit. Gorilla Trash was not there. We then compared a new installation with the computer where Fieldkit is made. Ready programs, whole collections of tools, watchers and menus were missing. They had been switched on by hand on one computer and never packed for anyone else.

This version packs them. It also brings one list of everything a new computer must get, and checks that stop a new version when something on that list is missing.

## What you will notice

**Ready programs**
- Before: Most were not in the download. Gorilla Size and Gorilla Trash were two of them.
- After:  They are in the download, for Windows and Linux. The Mac gets the ones that exist for a Mac.
- Affects: Everyone

**Collections of tools**
- Before: Commands named them, but the files were not there.
- After:  The collections that may be published are in the download.
- Affects: Everyone

**Watchers and menus**
- Before: Only the first computer had them.
- After:  One question at installation, or one command later: `fk portable apply --machine`. One command takes them out again: `fk portable remove`.
- Affects: Everyone

**Helpers that need an administrator**
- Before: Some commands looked for a file that only the maker had.
- After:  The helper is in the download. Your computer still asks you before anything runs as administrator.
- Affects: Everyone

**How a new version is checked**
- Before: Nobody installed it as a new person and then looked for every part.
- After:  GitHub installs the finished download on clean Windows, Linux and Mac computers, asks for every part on the list and removes it again. A missing part stops the version.
- Affects: Everyone

## Deliberately not done

- **Some Gorilla programs stay separate** — Gorilla OpenCode, Gorilla.Web and the fan control for ThinkPads are products of their own, with their own pages. PowerToys and Sysinternals belong to Microsoft.
- **Gorilla Size and Gorilla Trash for the Mac** — They do not exist for a Mac yet.
- **One collection for checking code is left out** — It is private at the moment. The commands that need it say so.
- **Watchers are not started without your yes** — They run by themselves. That is your choice to make.

## Privacy and security

Nothing new is sent to us. No telemetry. Everything that starts by itself is on one list you can read: `fk portable table`. Your own settings and keys are never overwritten.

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

**Step 4:** Ask for everything: the watchers, the menus and the helpers. One question, one yes.
```
fk portable apply --machine
```
✓ Each line says what was set up. Lines that do not fit your system say why.

**Step 5:** You already have Fieldkit? Update it instead.
```
fk update
```
✓ The last line names version 0.12.11.

**To go back:** Take out the watchers, menus and helpers: `fk portable remove`. Run `fk undo` after `fk update`. To remove a new installation: Windows: Settings, then Apps, then Fieldkit, then Uninstall. Debian, Ubuntu and Mint: `sudo apt remove fieldkit`. Mac: run `fk-uninstall` in a terminal.

## If something goes wrong

**You updated, but the watchers and menus are not there**
An update never starts new programs without asking.
What to do: Run `fk portable apply --machine`.
Status: by design

**You want to know what is missing**
Some parts fit only one system.
What to do: Run `fk portable check --machine`. It names each part.
Status: by design

**The computer says the file is from an unknown maker**
The file has no paid signature.
What to do: Step 2 above.
Status: known

## Common questions

**Q: Should I update?**
A: Yes, if you installed Fieldkit from GitHub. You did not have everything.

**Q: Is the download bigger?**
A: Yes. It was about 29 MB. It is now about 33 MB, because the programs are inside.

**Q: Will the watchers slow down an old laptop?**
A: They are made for a laptop with 2 slow cores and 2 to 4 GB of memory. You can take them out at any time with `fk portable remove`.

**Q: Can something still be missing?**
A: A part nobody wrote down could be. So the computer where Fieldkit is made is compared with the list before every new version.

## Bottom line

What the page promises is now in the download, and a check stops a version that lacks any of it.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| The programs and collections in the download | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/pull/4861 |
| The one list, the watchers, the menus and the checks | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/pull/4862 |
| The installation as a new user on Windows, Linux and Mac | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/actions/runs/53318267186 |
| The tests on Linux and Windows | 📄 stated in input | https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/actions/runs/53319747717 |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*