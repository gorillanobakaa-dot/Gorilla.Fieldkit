# Fieldkit 0.11.1 — Fieldkit 0.11.1 keeps working while you sleep, is easier to use, and a new install gets every fix

**Date:** 2026-12-19
**Previous version:** 0.10.30

---

## Why this release exists

If you leave Fieldkit running for hours or days, this release is for you. For 16 days Fieldkit ran long jobs on its own, day and night, on an ordinary laptop. Each time something went wrong, the cause went into the code with a test that proves the fix. Examples: a job stopped for no reason, the laptop overheated, Windows restarted itself, a screen was hard to read, or money went to the wrong AI model. This release hands all of those fixes to you. Think of a car after a long test drive: the factory fixes every rattle the test driver heard, so your car does not have the rattle.

## What you will notice

**Long jobs**
- Before: A job that was quiet for a while could be treated as dead and stopped, and its work was lost.
- After:  Fieldkit stops a job only on proof that it failed: its program is gone, or it reported an error. A job that cannot start now waits in a queue and starts by itself later. Picture a night nurse who checks the pulse instead of guessing from silence.
- Affects: Anyone who leaves work running overnight or for days

**Heat and Windows restarts**
- Before: Heavy work could heat the laptop until it slowed down or shut off. Windows could restart the computer at night to finish updates, which killed every running job.
- After:  New jobs wait while the processor is hot and start when it cools. A job pauses only at a real danger point (90 degrees C or a fan fault). On Windows, `fk update-no-restart` stops Windows Update from restarting the computer while you are logged in. Updates still install and finish at your next restart. `fk update-no-restart --undo` puts it back.
- Affects: Everyone; the restart part only on Windows

**Commands**
- Before: Many tools had long names, and some had no help page.
- After:  Every command has a short name after `fk`, from any terminal and any folder: `fk inbox`, `fk find`, `fk status`, `fk undo`. `fk man NAME` shows a help page with a real example. `fk ask WORDS` finds a tool from your own words.
- Affects: Everyone, most of all people with ADHD or dyslexia

**Undo**
- Before: Some changes Fieldkit made could not be reversed.
- After:  `fk undo` lists what changed and puts it back. Every change ends with the exact undo command. Files go to the Recycle Bin or a trash folder, never deleted for good.
- Affects: Everyone

**Decisions and reports**
- Before: Some questions used technical words or asked you to type an answer back.
- After:  A decision is a short numbered list, and Enter picks the recommended choice. Each choice says what happens if you say yes and what happens if you leave it. Reports come from fill-in templates in seven languages.
- Affects: Everyone

**AI cost**
- Before: A long-lasting permission for the most expensive AI model was sometimes read as the everyday default.
- After:  Each job has a difficulty: normal, hard or extreme. A normal job always runs on the cheaper standard model. You mark a job as hard with `fk hard BRIEF`. `fk scorecard` shows what each finished job cost in dollars. Picture taking the bus every day and a taxi only when you are late.
- Affects: Everyone who pays for AI

**Assistants**
- Before: Some checks worked with one AI assistant only.
- After:  The same commands and safety checks work with Claude Code, Google Antigravity, Gemini, OpenAI Codex and Gorilla OpenCode.
- Affects: Everyone who uses an AI assistant

**New install**
- Before: Many safety checks and helpers lived only on the maintainer's laptop, so a new user could get the program without them.
- After:  `fk portable` checks that a fresh install has every safety check, helper, rule file and timer, and installs what is missing. A test on clean Windows, Linux and macOS machines proves it on every change. Picture a car sold with the keys, mirrors and seat belts included.
- Affects: Every new user

**Publishing checks**
- Before: Every change waited for the full test suite, and a missing command card could slip through when two tools merged into one.
- After:  A change first runs only the tests it can affect; the full suite runs after it is accepted and every night. The pre-publish check now also catches a command that lost its card when two tools merged.
- Affects: Programmers who send changes

## Deliberately not done

- **Turning off Windows Update or security updates** — Updates protect you. Fieldkit stops only the automatic restart.
- **Choosing an expensive AI model by itself** — You decide when a job is hard, so you control the cost.
- **Plug-ins for Gorilla OpenCode in the portable install, and native hooks for Codex** — The work is still open and comes in a later release.

## Privacy and security

No telemetry, analytics or crash reports are added. Fieldkit sends nothing about you anywhere. `fk update-no-restart` changes Windows Update restart settings only after you run it as administrator, and `--undo` restores them.

## How to install

**Before you start:**
- Windows 10 or 11, Linux, or macOS
- Python 3.11 or newer
- Git, or the zip from the GitHub release page

**Step 1:** Open a terminal and download Fieldkit, or update the copy you have.
```
git clone https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit.git Fieldkit
```
✓ A folder named `Fieldkit` exists. If you already have Fieldkit, run `fk update` instead.

**Step 2:** Move into the folder and pick this version.
```
cd Fieldkit && git fetch --tags origin && git checkout v0.11.1
```
✓ Git says `HEAD` is now at `v0.11.1`.

**Step 3:** Check the version.
```
python -m fieldkit --version
```
✓ It prints `0.11.1`.

**Step 4:** Check that the install is complete and add anything missing.
```
fk portable
```
✓ It lists every safety check, helper and timer as present.

**To go back:** Run `git checkout v0.10.30` inside your `Fieldkit` folder, or `fk undo` after `fk update`.

## If something goes wrong

**`fk` is not recognized in a new terminal window**
The folder with the `fk` launcher is not on your PATH yet, or an update replaced the launcher while the window was open.
What to do: Open a new terminal, or run `python -m fieldkit` with the same words.
Status: investigating

**`fk update-no-restart` says it needs an administrator**
Changing Windows Update settings needs administrator rights.
What to do: Open PowerShell as administrator once and run the same command.
Status: Expected behavior

## Common questions

**Q: Will this turn off my Windows updates?**
A: No. Updates still download and install. Only the automatic restart while you are logged in stops.

**Q: Do I need an AI assistant to use it?**
A: No. Every command works at a terminal with no AI and no internet. With an assistant, the commands are the same.

**Q: How do I go back if something breaks?**
A: Run `fk undo`. It lists what changed and puts it back.

**Q: Where is version 0.11.0?**
A: It was never published. Its release page was too long for GitHub, so the same release comes out as 0.11.1 with a shorter page.

## Bottom line

Version 0.11.1 collects 16 days of fixes from running Fieldkit unattended. Long jobs survive being slow, the laptop stays cool, and Windows no longer restarts in the night when you ask it not to. Commands are short, almost everything can be undone, and decisions come in plain words. A new install now brings every safety check with it. Some work, such as OpenCode plug-ins in the portable install and native Codex hooks, waits for a later release.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| This release hands every fix from 16 days of unattended running to users | 📄 stated in input | 16 days of fixes (about 880 changes since v0.10.30 |
| Long jobs are stopped only on proof of failure | 📄 stated in input | never kill ... on time alone, only on proof |
| A normal job always runs on the cheaper standard model | 📄 stated in input | one jobmodel.decide |
| The pre-publish check now catches a command that lost its card in a merge | 📄 stated in input | packages_lost_card |
| Users with ADHD or dyslexia benefit most from short commands | 🤖 model inference | *(none — model judgment)* |
| The fan and heat changes keep the laptop from shutting off | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*