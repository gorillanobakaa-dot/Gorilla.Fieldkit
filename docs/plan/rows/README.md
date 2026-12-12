# One file per plan row

A new plan row, or a new state of an old one, is a file here named `<ID>.md`. Do not edit a table in
`docs/P53-ACTION-PLAN.md` or `docs/HARNESS-PLAN.md`: every pull request did, and they conflicted with each other.

```
python -m fieldkit plan row G11.45 --text "what must happen" --state OPEN
python -m fieldkit plan row G11.2 --state "DONE (PR #1100)"
```

A file wins over the table row with the same id. `fk progress`, `fk next` and `fieldkit plan next` read this folder.
A branch that still edits a table is told the one command that moves the edit: `python -m fieldkit plan rows --move BASE`.
