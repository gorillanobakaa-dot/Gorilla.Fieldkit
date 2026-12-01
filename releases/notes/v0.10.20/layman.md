# v0.10.20, in plain language

**Date:** 2026-12-01

---

## Why this release exists

Fieldkit has many commands, and their full names are long. Answers could run past the screen, and the list of things waiting for your decision was hard to read. This version gives every command a short name, puts your decisions on one full screen, and keeps Fieldkit up to date for you. A command is a line you type; a terminal is the window you type it in.

## What you will notice

**Finding a command**
- Before: You needed to know the long name.
- After:  Type `fk` for a one-screen menu, `fk what` followed by your goal in plain words, or `fk man NAME` for an offline manual page. Every command has a short name, and an automatic check fails when one has none.
- Affects: everyone

**Typing**
- Before: You typed each name in full.
- After:  Press Tab to complete `fk` and `fieldkit` in PowerShell and Bash (the two command windows). PowerShell shows a menu with a short explanation for each choice. `fieldkit doctor --install` sets this up and also repairs an out-of-date `fk` command.
- Affects: everyone

**Long answers**
- Before: Text ran past the screen, and some of it did not appear in a Windows console.
- After:  One page is 30 lines or 1,500 characters. A pager (a viewer showing one screen at a time) opens at a terminal. Elsewhere the full text is saved and `trim show` displays it.
- Affects: everyone

**Refusals**
- Before: A safety check refused with a longer explanation.
- After:  A refusal is one line and one exact command to use instead. What the checks block does not change. Reading a single file within a size limit now runs.
- Affects: everyone

**Your decisions**
- Before: You read waiting items as a long list.
- After:  `fk inbox` and `fk review` open a full screen with the newest items first. You open one item, read it, and go back. The screen redraws when you change the window size. Approved does not show as done.
- Affects: the owner

**Approving everything**
- Before: There was no highlighted confirmation step.
- After:  The confirmation is highlighted, and you press A twice to approve all.
- Affects: the owner

**Updating**
- Before: You updated Fieldkit by hand, and the status check ran longer than 10 minutes on one laptop.
- After:  `fk update` moves a clean copy to the newest version that passed the automatic tests on Windows and Linux. It also starts once per work session in the background, and the status check finishes in seconds.
- Affects: everyone

**Checking records**
- Before: Checks were separate commands.
- After:  `fk audit` covers requests, automatic test results, claims, the supervisor, the slate and tokens. Checking your requests uses no AI model.
- Affects: everyone

**Continuing a publish job**
- Before: A stopped job had no single record.
- After:  Each publish job has one record with a plan and a status, and `ship push --auto --resume JOB` continues it.
- Affects: people who publish

**The front page**
- Before: It did not explain the capabilities added since v0.6.0.
- After:  The front page explains them in plain words and developer words, with screenshots. It states 596 tools, 58 groups, 26 build recipes and 38 skills. The CV and academic menus work in six languages: English, Spanish, Portuguese, Italian, German and Romanian.
- Affects: everyone

## Deliberately not done

- **Changing what the safety checks block** — This version changes only how a refusal reads, plus running bounded one-file reads.
- **Updating a copy that has your unsaved changes** — The self-update moves only a clean copy, so your work stays as it is.

## Privacy and security

The self-update downloads from the GitHub copy your Fieldkit already follows. It only moves a clean copy to a version the automatic tests passed. Past Antigravity (an AI coding program) sessions are exported to a `Desktop/Review` folder on your own computer when each session stops.

## How to install

**Before you start:**
- A computer with Git and Python
- An existing or new copy of Fieldkit

**Step 1:** Update an existing copy.
```
fieldkit sync --apply
```
✓ The copy reports that it is level with the published version.

**Step 2:** Install the short command and Tab completion.
```
fieldkit doctor --install
```
✓ Typing `fk` shows the menu.

**To go back:** You can return to v0.10.19 with Git; turn the same copy to the v0.10.19 tag.

## If something goes wrong

**Typing `fk` does not work or shows an old menu.**
The installed short command is out of date.
What to do: Run `fieldkit doctor --install`.
Status: handled by doctor

**One visual check of the first PowerShell menu is not recorded.**
It needs a person to look at the screen.
What to do: None needed to use the menu.
Status: open

## Common questions

**Q: Do I have to learn the short names?**
A: No. The full `fieldkit` commands still work.

## Bottom line

This version is about finding, reading and deciding. You get short names, one-page answers and one screen for your decisions. Fieldkit now updates itself when your copy is clean. The self-update changes files on your computer without asking, so know that before you install. The screenshots show the review screen.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| fk update is new | 📄 stated in input | I-45: Fieldkit updates itself at session start (fk update) |
| A twice confirms approve-all | 📄 stated in input | approve-all confirm highlighted; A twice confirms |
| counts | 📄 stated in input | 596 tools, 58 groups, 26 recipes, 38 skills |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*

---
