---
name: fieldkit-find-skills
description: "More skills exist than are listed. Before a job, run `fieldkit skills find WORDS`, then `fieldkit skills load NAME`."
license: AGPL-3.0-or-later
compatibility: "Needs the fieldkit command (Gorilla Fieldkit, github.com/gorillanobakaa-dot/Gorilla.Fieldkit; Python 3.11+ with PyYAML) on Windows, Linux, macOS. Works offline; no network access unless a step says so."
---

# Skills on demand

Skills are not loaded at startup. They stay on disk and are read only when a job needs one.

1. `fieldkit skills find WORDS` lists the matching skills, one line each.
2. `fieldkit skills load NAME` prints that skill's SKILL.md and its folder. Follow it. Files it names are relative to
   that folder.

`python -m fieldkit skills find ...` works where the `fieldkit` command is not on PATH.
`fieldkit skills check` says whether an agent's startup list has grown back.
