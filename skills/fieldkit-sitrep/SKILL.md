---
name: fieldkit-sitrep
description: Write the end-of-session status report in the shape a reader with ADHD, dyslexia or autism can take in a few seconds at a time, and have it checked against written rules before it is shown. Use at the end of any session, after any long run, when the owner says "sitrep", "sit rep" or "SITREP" (owner, 2026-10-31 - where we started, what we did, what is going on now, what is left), when asked for a status, "where are we", "what happened", or "what do you need from me", and whenever the reader is a student working with the academic harness. Works the same on Windows and Linux.
license: AGPL-3.0-or-later
compatibility: "Needs the fieldkit command (Gorilla Fieldkit, github.com/gorillanobakaa-dot/Gorilla.Fieldkit; Python 3.11+ with PyYAML) on Windows, Linux, macOS, freebsd. Works offline; no network access unless a step says so."
---

# The sitrep (fieldkit/sitrep)

## Pre-filled drafts: run these first (G15.47)

`fk aar` (also `fk debrief`), `fk brief`, `fk order`, `fk sitrep` (also `fk report`) = `fieldkit sitrep gather --type TYPE
[--since 2h|1d] [--lang de|ro|es|it|pt|fr] [--out FILE]`. A script fills the facts (merges into main, jobs, items waiting for
the owner) and checks the draft; you write only the lines marked `[WRITE]` (why, what was missed, what comes next), then run
`fieldkit sitrep check FILE --type TYPE`. Asked in plain words ("what did you do", "ce ai făcut", "qué hiciste", "brief me",
"unde suntem") the prompt hook names the command: run it, never write free text. The keeper drafts an AAR at each milestone
(state/zero/aar-draft-*.md) and says it once in Zero's hook file; no model is started for it.

A status report is a FILE you fill in. The tool checks it and renders it. No model writes the content, so it
says the same thing every time and can be corrected once for everybody.

## The shape, and why it is in this order

```
One line               the result, one sentence, 25 words or fewer, with a full stop
What I need from you   the asks, numbered, three at most, one sentence each   <- SECOND, not last
Where we started       two or three bullets
What happened          numbered steps, seven at most
What was achieved      bullets the reader could check
Where we are now       one to three bullets
What is left           bullets: what is not done, and who it waits on
```

The asks come second because a reader who stops after the first screen must still know what is being asked
of them. That is the one change from the classic military order; `--order classic` gives the classic one.

## Every report type, one entry point (fieldkit/reports, owner 2026-12-10)

The sitrep is one of five checked report types. Each has a template that fails until filled and a checker that fails
on any missing part. The shapes are modeled on US Army staff doctrine, made lighter for civilian use:
`docs/COMMS-AND-REPORTS-SOURCES.md`.

```
fieldkit sitrep types                       sitrep, brief (coordination), order (job order for a side session),
                                            state (state of the job), aar (after-action review)
fieldkit sitrep template --type order       brief a side session from this; `check` it before you send it
fieldkit sitrep check FILE --type aar       exit 3 lists every FAIL
fieldkit sitrep state write DIR             DIR/README.state.of.the.job.md from DIR/state.of.the.job.yaml:
                                            done only with proof (merged PR, commit, file); absolute paths
fieldkit sitrep rhythm                      every live station's last sitrep: LATE, MISSING, INCOMPLETE are findings
```

A session that wrote a job folder's state file cannot pass `sitrep check`, archive or stop while that file is stale:
run `fieldkit sitrep state write DIR` again first.

## Gather first (plan P34: a sitrep needs no model to collect its facts)

```
fieldkit sitrep gather --render --lang ro     the facts in the shape above, checked, no model, about a second
fieldkit sitrep gather --json                 only the facts (tasks, pull requests with CI, builds, inbox, ideas, net)
fieldkit sitrep gather --words                one Haiku call writes the prose (never above haiku)
```

Run it BEFORE any Bash call of your own. An expensive model that reads status with a dozen Bash calls pays for the
whole conversation on each one; Zero's hook says so after the fourth read in a row. A fact the command could not read
(for example `gh` is not logged in) is said in the report, never left out.

## Do this at the end of a session

```
fieldkit sitrep template > sitrep.md        (or --lang ro, es, pt, it, de for the headings)
... fill it in ...
fieldkit sitrep check sitrep.md             exit 0 passes; exit 3 lists every FAIL line, fix them all
fieldkit sitrep render sitrep.md            the report, plain text, wrapped at 80 columns
fieldkit sitrep render sitrep.md --md       the same as markdown, for a chat window or a file
```

`fieldkit sitrep example` prints a report that passes, to copy the tone from. `fieldkit sitrep doctor` says
whether the tool can run here (it has no machine dependencies beyond Python and PyYAML).

## What the check refuses, and what it only warns about

FAIL (the report is not rendered until these are fixed):
- a missing or empty section; a one-liner that is two sentences, over 25 words, or has no full stop
- more than three asks, or an ask that is more than one sentence
- any sentence over 25 words
- an idiom from the list in `fieldkit/sitrep/rules.yaml` ("circle back", "at the end of the day", ...)
- an abbreviation ("e.g.", "i.e.", "etc.")
- an em-dash, italics or underline (bold is allowed, on the first words of an item)

WARN (rendered, but said):
- more than seven steps under What happened
- a question outside the asks
- a word in capitals that is never expanded

## Rules for the writer that the check cannot see

- Say the literal thing. "Can you check the log?" is a question; "Check the log." is an ask.
- One idea per sentence. Numbers in a table or on their own line, not inside a sentence.
- Name a file only when the reader has to go there.
- British English. No em-dashes anywhere.
- If nothing is needed from the reader, leave the asks section empty: the render prints "Nothing."

## Where the rules come from

`fieldkit/sitrep/__init__.py` lists the sources read on 2026-10-14 (the Ako Aotearoa / British Dyslexia
Association style guide, Scope citing the National Autistic Society, workplace neurodiversity guidance,
CHADD on working memory) and marks every number as "stated in source" or "model inference". The ones marked
inference are the ones to argue with, in `rules.yaml`, not in the code.

## The archive gate

`sitrep check` records its result for this session. `archive_session` is refused until a passing report was
checked after the last code change, in the same turn, and your last chat message shows it (headline or body).
A later failing check revokes an earlier pass (`fieldkit/lifecycle/sitrepgate.py`, owner 2026-11-25).

## A status of OTHER sessions: read them, never message them

Messaging a session wakes it to re-read its whole context; nine at once cost 20% of the 5-hour limit (owner,
2026-12-06). One line per session: `fk sitrep-of all`; end one: `fk endex SESSION|all` (archive, wait, keep or one wake
line; the archive gate accepts its record for another session for 15 minutes); freeze pushes and merges: `fk hold`,
`fk resume`. For the full reports run `python -m fieldkit roundup sitreps` (reads the app's records and transcripts, wakes nobody), then
`roundup handover` (one brief per session plus FINISHER.md for ONE fresh session), then `roundup retire` (the quiet
briefed ones, ready to archive). The tool router refuses a send_message to a sixth session in 15 minutes.
