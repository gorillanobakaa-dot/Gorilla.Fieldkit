# Everything Fieldkit learned since version 0.6.0 — Plain Language Guide

> Generated 2026-12-01 from `CAPABILITIES.md`

---

## Should you run this?

Run it if you work with AI helpers on your own Windows or Linux computer and want them to act safely and unattended. Do not expect it to replace your judgment on owner-only decisions; those always wait for you.

## Worst case, honestly

A tool you approve changes files in the wrong folder. Fieldkit limits this: risky tools show a preview first, back up the files they touch, and `fk rm` moves files to the Recycle Bin instead of deleting them, so you can restore them.

## What data this touches

Everything stays on your computers. Your answers in the review list go to local files in the `state/` folder. A privacy scan checks for names, secrets and personal data before anything is published to GitHub. Fieldkit sends nothing anywhere unless you push to GitHub or ask it to fetch a tool.

## Before you trust it

Check any tool before you let it act on your files.

**Step 1:** Run `fk` and read the full commands it lists.
  - Look for: Each short name shows the real command it runs.
**Step 2:** Run `fk man NAME` for a command you plan to use.
  - Look for: The manual page says what it reads and what it changes.
**Step 3:** Run `fk privacy` in a folder before publishing it.
  - Look for: It reports 0 findings.

## The big picture

This page lists, release by release, what 21 releases added: the fk menu, the review index, guards with exact commands, audits, unattended shipping, a team of AI sessions, the cable link, build recipes and everyday tools. Fieldkit is a set of tools that run on your own computer. An AI helper, or you, picks a tool; the tool does the job the same way every time, checks its own result, and answers in plain words.

Its goal is that one command builds a whole product while nobody watches. An AI model is called only when something fails, and the fix it finds is saved as a script, so the same failure is never diagnosed twice.

It works offline first, on Windows and Linux alike, and it sends no telemetry (usage reports to a company).

## Key concepts

| Name | What It Means | Real-World Comparison |
|------|--------------|------------------------|
| `fk` | The short command. `fk` alone lists every short name and the full command behind it. | A speed-dial list that also shows the full phone number. |
| `Guard` | A check that stops a risky action and prints the exact command to use instead. | A road barrier with a detour sign on it. |
| `Pull request and CI` | A proposed change, and GitHub running every test on fresh Windows and Linux machines before it is accepted. | A draft that two inspectors must sign before it is printed. |
| `Zero` | The AI session chosen to coordinate the other sessions. | The shift supervisor on a factory floor. |
| `Recipe` | A written list of build steps, each with a check. | A cooking recipe where you taste after every step. |

## How it works — step by step

### Step 1: You ask

You type `fk`, `fk what WORDS` or a short name, or your AI helper picks a tool for you.

### Step 2: The full command is shown

`fk` prints the full command before it runs it, so you always see what happens.

### Step 3: Guards check the action

If the action is risky or a better tool exists, a guard refuses in one line and gives the exact command to use.

### Step 4: The tool checks its own result

The tool verifies what it made, not only whether it exited without an error.

### Step 5: Only owner decisions wait for you

Everything else continues unattended; decisions that belong to you go to `fk inbox` and `fk review`.

## Quirky things worth knowing

### It refuses on purpose

A refusal is not a failure. It always names the command that does the job safely.

### Tests do not run on your laptop

Tests run on GitHub, split across 40 machines, so your laptop stays cool and free.

### Nothing is deleted

Files go to the Recycle Bin or trash. Permanent deletion is not offered.

## What this means for you

### Battery, Processor & Memory

Not measured as a whole. Long builds run under a guard that watches the processor temperature and stops the job past a safe limit.

### Speed

Not measured as a whole. Python modules are compiled once ahead of time so tools start faster.

### Your Privacy

No telemetry, analytics or crash reports. A privacy scan runs before every push.

### Your Internet

Used only to push to GitHub, to wait for its test results, or to fetch a tool you asked for.

## The off switch

**What it is:** Approval. Risky tools need your approval, and the hard lines (such as never pushing straight to the main branch) cannot be crossed by an AI.

**Without it:** An AI helper could publish or change things you never saw.

**Think of it like:** A second signature required on a large cheque.

## How to use this

**Before you start:**
- Fieldkit installed (see Install below)
- A terminal: PowerShell on Windows, any shell on Linux

**Step 1:** Type `fk`.
  - You should see: A menu of short names, what each does, and the full command.
**Step 2:** Type `fk what` followed by what you want, in plain words.
  - You should see: The tool that does it.
**Step 3:** Type `fk man NAME`.
  - You should see: The manual page, offline.
**Step 4:** Type `fk review`.
  - You should see: A full-screen list of what waits for you, one item at a time.

## If something goes wrong

**A command is refused.**
A guard found a safer tool or a hard line.
What to do: Run the exact command printed in the refusal.

**`fk` is not found or is out of date.**
The installed `fk` command is stale.
What to do: Run `fieldkit doctor --install`.

## Why a developer would do this

Small AI models guess when left alone. Deterministic tools that check themselves let even a small model, or a tired person, do real work correctly.

## Why it matters that you can read this

Fieldkit is public. You can read every tool, every guard and every rule, and check that it does what this page says, instead of trusting a company's promise.

## Glossary

**Terminal** — A window where you type commands.

**Offline** — Working with no internet connection.

**Telemetry** — Usage reports a program sends to its maker.

**Tab completion** — The terminal finishes a word when you press the Tab key.

**Pager** — A viewer that shows long text one screen at a time.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| fk prints the full command before running it | 📄 stated in input | It always prints the full command before running it |
| Tests run on 40 machines | 📄 stated in input | Tests now run on 40 machines at once |
| fk rm moves files to the trash | 📄 stated in input | move files to the trash, not delete |
| No telemetry | 📄 stated in input | no telemetry |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Human Track. Its Developer Track twin covers the same changes in technical detail. Neither is a simplified copy of the other — they are the same truth in two languages.*