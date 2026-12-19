# Fieldkit v0.11.0: it keeps working while you sleep, it is easier to use, and a new install gets everything

**Date:** 2026-12-19
**Previous version:** v0.10.30 (3 December 2026)

---

## Why this release exists

For 16 days Fieldkit ran long jobs on its own, day and night, on an ordinary laptop. Every time something went wrong
(a job stopped for no reason, the laptop overheated, Windows restarted itself, a screen was hard to read, money was
spent on the wrong AI model) the cause was found and fixed in the code, with a test that proves the fix. This release
hands all of those fixes to you.

Think of it like a car after a long test drive: every rattle the test driver heard has been fixed at the factory, so
your car does not have the rattle.

## What you will notice

**1. Long jobs are no longer stopped just because they are slow**
- Before: a job that was quiet for a while could be treated as dead and stopped, and its work was lost.
- After: Fieldkit stops a job only when there is proof it failed (its program is gone, or it reported an error).
  Slow, quiet or waiting is not the same as dead. A job that cannot start now (for example because the computer is
  hot or busy) is saved and starts by itself later. It is never thrown away.
- Picture it as: a night nurse who checks the patient's pulse instead of guessing from silence.
- Who it helps: anyone who leaves work running overnight or for days.

**2. Your computer is protected**
- Before: heavy work could heat the laptop until it slowed down or shut off, and Windows could restart the computer at
  night to finish updates, which killed every running job.
- After: new jobs wait while the processor is hot and start when it cools. A job is paused only at a real danger
  point (90 degrees C or a fan fault). On Windows, `fk update-no-restart` stops Windows Update from restarting the
  computer while you are logged in. Updates still install; they finish at your next restart. It needs an
  administrator window once, and `fk update-no-restart --undo` puts it back.
- Also: background jobs no longer open a flood of console windows.
- Picture it as: a kitchen timer that turns the oven down before the food burns, and a "do not disturb" sign on the
  door for the night.

**3. Short, easy commands for everything**
- Before: many tools had long names you had to remember, and some had no help page.
- After: every command has a short name you type after `fk`, from any terminal, in any folder: `fk inbox`,
  `fk find`, `fk status`, `fk undo`. `fk man NAME` shows a help page for each one, with a real example.
  If you mistype, `fk` suggests the nearest names. `fk ask WORDS` finds a tool from your own words.
- Who it helps: people who do not want to memorize paths, including people with ADHD or dyslexia.

**4. Almost every change can be undone**
- Before: some changes Fieldkit made could not be reversed.
- After: `fk undo` lists what was changed and puts it back. Every change ends with a line telling you the exact undo
  command. Files are moved to the Recycle Bin or a trash folder, never deleted for good. The few actions that cannot
  be undone say so, with the reason.
- Picture it as: the "undo" button in a word processor, for your whole computer setup.

**5. Decisions are asked in plain words**
- Before: some questions used technical words, or asked you to type an answer back.
- After: a decision is a short numbered list. Pressing Enter picks the recommended choice. Every choice says what
  happens if you say yes and what happens if you leave it. Reports come from fill-in templates in English, Romanian,
  German, Spanish, Italian, Portuguese and French, and a checker refuses jargon and walls of text.

**6. AI assistants cost less**
- Before: a long-lasting permission for the strongest (most expensive) AI model was sometimes read as the everyday
  default, so ordinary jobs ran on the most expensive model.
- After: each job has a difficulty: normal, hard or extreme. A normal job always runs on the cheaper standard model.
  A stronger model is used only when you mark a job as hard (`fk hard BRIEF`). A permission can only raise the limit;
  it never changes the default. `fk scorecard` shows what each finished job really cost, in dollars.
- Picture it as: taking the bus every day and a taxi only when you are really late.
- Who it helps: everyone who pays for AI, and most of all people for whom a few dollars matter.

**7. It works with the assistant you already have**
- After: the same commands and safety checks work with Claude Code, Google Antigravity, Gemini, OpenAI Codex and
  Gorilla OpenCode. At first install Fieldkit notes which assistants are on your computer, and a sign-in screen lists
  them in your language.

**8. A new install is complete**
- Before: many safety checks and helpers lived only on the maintainer's laptop. A new user could get the program
  without them.
- After: `fk portable` checks that a fresh install has every safety check, helper, rule file and timer, and installs
  what is missing. A test on clean Windows, Linux and macOS machines proves it on every change. `fk sync` keeps your
  copy level with the newest tested version, and `fk` keeps working from any terminal.
- Picture it as: buying a car with the keys, the mirrors and the seat belts included, not sold separately.

**9. Faster, safer publishing for programmers**
- After: when a programmer sends a change to GitHub, only the tests that change can affect run first, so it is checked
  faster. The full test suite still runs after the change is accepted, and again every night. If the main version
  breaks, a repair job starts by itself, and the broken change is the only one held back. `fk gh` shows the state of
  every project on one screen.

## Deliberately not done

- Fieldkit does not turn off Windows Update or security updates. It only stops the automatic restart.
- Fieldkit does not choose an expensive AI model by itself. You decide when a job is hard.
- Some work is still open and will come in a later release. Examples: plug-ins for Gorilla OpenCode in the portable
  install, and native hooks for Codex.

## What to do

1. Install or update Fieldkit as the README explains.
2. Type `fk` in any terminal to see the menu, or `fk status` to see where things stand.
3. On Windows, if you leave the computer working at night, run `fk update-no-restart` once in an administrator window.
