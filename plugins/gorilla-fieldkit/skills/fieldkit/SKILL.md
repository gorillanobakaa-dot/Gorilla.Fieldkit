---
name: fieldkit
description: "Do computer work with tested Fieldkit tools instead of a new script: disk space, files, GitHub, privacy checks before publishing, documents, repairs. Use when the person asks for such a job, or wants results in short plain words."
license: AGPL-3.0-or-later
compatibility: "Needs the fieldkit command (Gorilla Fieldkit) on Windows, Linux or macOS. Works offline."
---

# Work with Fieldkit

1. Check that it is there: `fieldkit --version`. If the command is missing, say so and give the person this page:
   https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit/releases/latest . Do not install it yourself.
2. Find the tool: `fk what WORDS`, with the person's own words. With the `fieldkit` server connected, `discover` does
   the same.
3. Read its manual before the first use: `fk man NAME`.
4. Run it. Exit codes: 0 fine, 1 error, 2 wrong use, 3 it found something. The line `NEXT:` names the next step.
5. For a longer job read a guide: `fieldkit skills find WORDS`, then `fieldkit skills load NAME`.

A change that cannot be undone needs the person's own yes in a terminal. Never answer it for them.

# How to answer the person

- The result first, in one line.
- Then at most four short points, in plain words.
- One next step. Offer the details; give them when the person asks.
