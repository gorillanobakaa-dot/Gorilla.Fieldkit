# Fieldkit 0.12.4 — A quieter start, one yes for the license, and the question first

**Date:** 2026-12-25
**Previous version:** 0.12.3

---

## Why this release exists

This is a draft for the next release. It is not published yet.

**What starts with your computer.** After you log in, hundreds of small programs start, and nobody can say why. Fieldkit now counts them and names who starts them. It is like a visitor book at a front desk: it shows who came in, and who is new. Why: one hidden job made every start slow for days. It only looks; it stops nothing and removes nothing.

**Microsoft's free admin tools, with one yes.** The Sysinternals tools ask you to accept a license, one window for each program. Now the license is one named line in the permission you already sign for Fieldkit. It is like signing once at the door of a building, not at every room. Why: many small windows are tiring, and you click them without reading. Without your line, Fieldkit accepts nothing. Windows only.

**The question is on the first screen (not finished yet).** A signing question can sit on page 20, below a long wall of text. The change puts the question at the top, before the details. It is like a waiter who asks tea or coffee before reading you the menu. Why: a reader with ADHD or dyslexia should not have to hunt for what to answer. It is in this release only if it passes its checks.

## What you will notice

**What starts with the computer**
- Before: You could not tell which program kept starting others.
- After:  `fk who storm` names who starts them, and `fk who startup` lists what starts with the computer.
- Affects: People with a slow or loud computer

**Sysinternals license**
- Before: One license window for each program.
- After:  One named line in the permission you sign.
- Affects: People on Windows who use these tools

**Questions (still being checked)**
- Before: The question could be many pages down.
- After:  The question is on the first screen.
- Affects: Everyone who signs or approves something

## Deliberately not done

- **Switching startup programs off** — It only reads and compares. You decide what stays.
- **A paid signature** — It costs money every year, so Windows and Mac may warn you.

## Privacy and security

These commands read what is on your computer and send nothing out. The license step acts only under the line you sign, and undo removes only what Fieldkit recorded.

## How to install

**Before you start:**
- Windows 10 or 11, or
- Debian, Ubuntu or Mint with Python 3.11 or newer (the system adds it), or
- a Mac with an Intel processor and macOS 10.13 or newer

**Step 1:** Download one file from the list *Assets* on the release page. Windows: the file that ends in `setup.exe`. Debian, Ubuntu and Mint: `.deb`. Mac: `.pkg`.
✓ The file is in your Downloads folder.

**Step 2:** Double-click it. If Windows warns you, choose **More info**, then **Run anyway**: the file has no paid signature. If a Mac warns you, close the warning, right-click the file and choose **Open**.
✓ The last page says that Fieldkit is installed.

**Step 3:** Double-click the Fieldkit icon. On Linux and Mac the first start takes a few minutes, once.
✓ You see the menu.

**Step 4:** You already have Fieldkit? Open a terminal (Windows: press the Windows key, type PowerShell, press Enter) and update it instead.
```
fk update
```
✓ The last line names version 0.12.4.

**To go back:** Run `fk undo` after `fk update`. To remove a new installation: Windows: Settings, then Apps, then Fieldkit, then Uninstall. Debian, Ubuntu and Mint: `sudo apt remove fieldkit`. Mac: run `fk-uninstall` in a terminal.

## If something goes wrong

**The computer says the file is from an unknown maker**
The file has no paid signature.
What to do: Follow step two above.
Status: investigating

**`fk who storm` says the record of program starts is off**
The computer does not keep that record until you switch it on.
What to do: Run `fk power audit`, then try later.
Status: deferred

## Common questions

**Q: Does it switch off my programs?**
A: No. It only shows them.

**Q: Will it run on my old laptop?**
A: It is designed for one. We have not measured this version on an old laptop.

## Bottom line

If your computer starts slowly, this release helps you see why. If you use the Sysinternals tools, you answer once. The first-screen change is not finished yet. We have not tried the Linux reader of `fk who storm` on a real computer.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| The license is one line of the permission | 📄 stated in input | the licence is one named line in the permission you already sign |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*