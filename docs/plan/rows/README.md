# One file per plan row

This folder holds only the rows still to do. A finished or dropped row moves to `docs/plan/done/` in the change that
finishes it (G19.166); a finished plan moves to `docs/plan/closed/` (G19.167). See `docs/plan/README.md`.

A new plan row, or a new state of an old one, is a file here named `<ID>.md`. Do not edit a table in
`docs/P53-ACTION-PLAN.md` or `docs/HARNESS-PLAN.md`: every pull request did, and they conflicted with each other.

```
python -m fieldkit plan row G11.45 --text "what must happen" --state OPEN
python -m fieldkit plan row G11.2 --state "DONE (PR #1100)"
```

A file wins over the table row with the same id. `fk progress`, `fk next` and `fieldkit plan next` read this folder.
A branch that still edits a table is told the one command that moves the edit: `python -m fieldkit plan rows --move BASE`.

## One master plan (P77, owner 2026-12-14)

These files are THE plan. Rows with private content live in `local/plan/rows/` (git-ignored, read the same way). The old
plan tables are read underneath. Every reader prints one "left" number: `fk master`. The owner's copy is generated, never
edited: `fk master render` (a hand edit is merged back as a row by `fk master adopt`). A row covered twice keeps one id and
records the other as `alias: ID` in its header. A second plan, to-do or status list is found by `fk master check`
(pre-commit, CI, the keeper) and merged by `fk master merge FILE`.
