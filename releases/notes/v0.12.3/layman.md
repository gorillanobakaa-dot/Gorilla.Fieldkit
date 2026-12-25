# Fieldkit 0.12.3 — it can now guard a project on GitHub

**Date:** 2026-12-25
**Previous version:** 0.12.2

---

## Why this release exists

People who write programs often share them on GitHub, a website for that work. People often share too much by accident: a password, a secret key, or a folder name with your own name in it. Once it is public, others can copy it before you notice.

Fieldkit has long had a command that looks for these things before you share. But a command helps only if somebody runs it. Now GitHub can run it for you. It is like a smoke alarm: you put it up once, and you do not have to think about it again.

Version 0.12.2 brought this check. GitHub has a store for such checks, the *Marketplace*, and it refused ours: our description was too long. We saw that only after the release. This version has a shorter one. Everything below came with 0.12.2 and is told again here, because most people will read only this page.

## What you will notice

**A privacy check on GitHub**
- Before: You had to run `fk privacy scan` yourself, on your own computer.
- After:  A project on GitHub can run the same check on every change. It marks the file and the line, and hides the secret itself. If it finds something, the check turns red. If it could not read any file, it also turns red: it never says *clean* about something it did not read.

![GitHub names the file and the line where the scan found a key, and hides the key itself](https://raw.githubusercontent.com/gorillanobakaa-dot/Gorilla.Fieldkit/v0.12.3/docs/img/v0.12.3/action-findings.png)
- Affects: People who have a project on GitHub. Everyone else can ignore it

**A plugin for Claude and Antigravity**
- Before: You connected your AI assistant to Fieldkit with a command.
- After:  There is also a small package, a *plugin*, in the form that the two programs expect. It connects the assistant to the Fieldkit you already installed. It is not in their stores yet.
- Affects: People who use Claude Code or Antigravity

**Finding who opened a black window**
- Before: On Windows 11, `fk hog consoles` sometimes blamed Windows itself for a black window that another program had opened.
- After:  It looks one step further and names the program that opened it.
- Affects: People on Windows 11 who see black windows flash

## Deliberately not done

- **The check does not repair anything** — It shows you the place. Only you know whether a key is real. A real key that was public must be replaced, not only deleted.
- **No paid signature** — Windows and Mac may warn that they do not know who made the file. A signature costs money every year.

## Privacy and security

The check on GitHub runs on GitHub's computer, where your project already is. It downloads one small helper, PyYAML, and sends nothing out. The plugin sends nothing by itself; the AI assistant you connect sees what the tools answer. There is no account and no tracking. Each file on this page has a fingerprint, a long number, in `SHA256SUMS-v0.12.3.txt`. If the number of your file is the same, it is the file we published.

## How to install

**Before you start:**
- Windows 10 or 11, or
- Debian, Ubuntu or Mint with Python 3.11 or newer (the system adds it), or
- a Mac with an Intel processor and macOS 10.13 or newer

**Step 1:** Download one file from the list *Assets* on this page. Windows: the file that ends in `setup.exe` (about 71 MB). Debian, Ubuntu and Mint: `.deb` (about 34 MB). Mac: `.pkg` (about 69 MB).
✓ The file is in your Downloads folder.

**Step 2:** Double-click it. If Windows warns you, choose **More info**, then **Run anyway**: the file has no paid signature. If a Mac warns you, close the warning, right-click the file and choose **Open**.
✓ The last page says that Fieldkit is installed.

**Step 3:** Double-click the Fieldkit icon. On Linux and Mac the first start takes a few minutes, once.
✓ You see the menu.

**Step 4:** You already have Fieldkit? Update it instead.
```
fk update
```
✓ The last line names version 0.12.3.

**To go back:** Run `fk undo` after `fk update`. To remove a new installation: Windows: Settings, then Apps, then Fieldkit, then Uninstall. Debian, Ubuntu and Mint: `sudo apt remove fieldkit`. Mac: run `fk-uninstall` in a terminal.

## If something goes wrong

**The computer says the file is from an unknown maker**
The file has no paid signature.
What to do: Step 2 above. If you want to be sure, compare the fingerprint first.
Status: known

**The check on GitHub is red, but what it found is not a secret**
It looks for shapes. An example address looks like a real one.
What to do: If addresses are fine in your project, write `allow-emails: true` in the settings of the check. For folder names, write `allow-paths: true`.
Status: known

**You used `--wheel` or have Antigravity, and you still have 0.12.0**
The old version tries to update every 10 minutes, fails safely, and tries again.
What to do: Install this version the same way as the first time. Then it stops.
Status: known

## Common questions

**Q: I do not use GitHub. Is this version for me?**
A: You can take it, but you lose nothing if you wait. The tools on your computer are the same as in 0.12.2.

**Q: Does the check cost money?**
A: Fieldkit is free. GitHub runs checks for public projects free of charge; for private ones it gives a number of free minutes.

**Q: Will it run on my old laptop?**
A: It is designed for a laptop from about 2010 with 2 cores and 2 to 4 GB of memory. We have not measured this version on such a laptop. Tell us if yours struggles.

## Bottom line

If you share a project on GitHub, add the check: it takes a few lines, once. If you do not, this is a quiet version. Install it if you are new, or let it arrive by itself.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| The check passes a clean folder, fails a folder with a key, and hides the key, on Windows, Linux and macOS | 📄 stated in input | .github/workflows/action-proof.yml, run 51692653723 |
| The plugin is in the form that Claude and Antigravity expect | 📄 stated in input | `claude plugin validate --strict` and `agy plugin validate --strict` passed on 2026-12-25 |
| Each installer is installed, started and removed on a clean computer | 📄 stated in input | .github/workflows/installers.yml, a required part of release.yml |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*