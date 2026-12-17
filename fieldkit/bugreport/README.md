# fk bug.report (fieldkit bugreport)

One verb per step; each prints `NEXT:`. The draft lives in a folder (`title.txt`, `body.md`, `state.json`), so a stop halfway resumes with `fk bug.report status FOLDER`.

```
fk bug.report new PROFILE "TITLE" [--repo OWNER/REPO]   draft folder from the profile's template (opens nothing)
fk bug.report dupes FOLDER                              similar reports, to link as Related
fk bug.report check FOLDER                              summary line first, sections, no TODO, no secrets or personal text, pictures exist
fk bug.report file FOLDER                               creates the issue (your own yes at the terminal)
fk bug.report pictures FOLDER [--readback]              opens the issue, names the files to drag; --readback maps the asset links by pixel size
fk bug.report add FOLDER FILE                           merges FILE into the body (one post), backup first
fk bug.report fold FOLDER                               folds your own comments into the body, deletes them, backup first
fk bug.report status FOLDER                             url, state, labels, comment count, every picture answering 200
```

Profiles are data: `profiles/*.yaml` (anthropic, github-generic, firefox, kernel). A tracker that is not GitHub prints the steps for the web with the body ready to paste.
GitHub's CLI and API cannot upload pictures; only the web editor can, so `pictures` guides the drag. Publishing the files elsewhere (a gist) is never done without the user's agreement.
Nothing is sent except through the user's own `gh` session. Tests: `tests/test_bugreport.py` (a fake gh).

## No model, no network (G15.36b)

- `fk bug.report` alone: a guided walk, one plain question at a time; it writes the draft folder and prints `NEXT:`.
- Offline: `file`, `add` and `fold` save the step in `outbox.json`; `fk bug.report send` replays it in order (your yes per public post); `fk bug.report status` lists what waits. The duplicate search runs before sending.
- `NO_COLOR` turns colour off. `--json` and exit codes serve models.
