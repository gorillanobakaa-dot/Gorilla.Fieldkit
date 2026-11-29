# gorilla-audit

Read-only, local, deterministic folder and git audit (slice P1/P3 of the Gorilla.Audit proposal). No network, no model calls.

Build only through emerge:

    python -m fieldkit emerge run gorilla-audit --var src=<worktree> --var exe=.exe

Commands:

- `read PATH` / `explain PATH`: inventory (files by extension, newest notes) plus every git repository's state.
- `git PATH [--since 7d]`: repository state only.
- `profile`, `doctor`: environment facts.
- `say "read this" PATH`: plain phrase mapped to a command.

Later-phase commands (`audit`, `review`, `report`, ...) are refused with exit 2, never faked.

Git runs with `GIT_OPTIONAL_LOCKS=0`, fsmonitor off and hooks disabled, so nothing in the audited repo changes.
Exit codes: 0 fine, 1 error, 2 usage, 3 findings (unpushed, no upstream, diverged, conflicted, detached).
Add `--format json` for sorted JSON.

## triage (admin: what to keep, what to recycle)

`gorilla-audit triage DIR --repo R [--repo R ...] [--repos-under D] [--plan FILE] [--json]` sorts every file in a
working folder (plans, patches, session exports, copies) into three verdicts, from git evidence only:

- RECYCLE - an exact duplicate of another file in DIR, identical to a file at HEAD of a given repository, build
  output, or a patch already applied (`git apply --check --reverse` passes).
- REVIEW - a patch that applies neither way, content committed once but no longer at HEAD, an empty file, or a
  document whose code references are at least 80% present at HEAD (likely done).
- KEEP - everything else, including every file inside a git checkout found in DIR (judge a checkout as a whole with
  `gorilla-audit status`, so a plan can never hollow out a working tree).

The binary never deletes. `--plan FILE` writes the RECYCLE paths, one per line; the owner recycles them with
`fieldkit size recycle` (undoable). Exit 3 when anything is RECYCLE or REVIEW. All document references are looked
up with one `git grep` per repository, so a folder of about 800 files takes seconds.
