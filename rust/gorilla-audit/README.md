# gorilla-audit

Read-only, deterministic folder and git audit (slices P1-P4 of the Gorilla.Audit proposal). No model calls; only `remote` reads the network (git ls-remote and the gh CLI), and `--offline` turns that off.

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

## remote (local branches against GitHub, PRs, CI, quality)

`gorilla-audit remote --repo R ... [--repos-under D] [--offline] [--json]` compares every local branch with the
remote as it is now (`git ls-remote`, not stale tracking refs) and with the repository's pull requests (`gh pr list`):

- state: SAME, LOCAL-ONLY, LOCAL-AHEAD, REMOTE-AHEAD, DIVERGED, REMOTE-UNFETCHED, plus remote-only branches,
  stashes and worktrees.
- quality, from evidence only: MERGED (already in the default branch), GOOD (CI green, tests touched, no markers),
  RISKY (no tests touched, or no CI), UNFINISHED (wip/draft/not proven markers in commit subjects, or TODO lines
  added), UNKNOWN. The facts behind each grade are printed on the row.

The full pull request list is read without checks; the CI rollup is read for the newest 60 (or 20) only, because
GitHub answers HTTP 504 to the rollup of hundreds at once. A note says when that happened.

## matrix (requirements reconciliation)

`gorilla-audit matrix SOURCE ... --repo R ... [--out FILE.md] [--json]` pulls requirement lines from plans and
briefs (checkboxes, must/should lines, items under requirement or acceptance headings) and checks the code
references in each against HEAD of the repositories. Status words are the brief's own: Implemented but unverified,
Partially implemented, Not started, Unable to verify (no code reference to check). A checkbox ticked as done whose
references are absent is flagged CLAIMED DONE, NO CODE FOUND. Nested git checkouts inside SOURCE are skipped.

## verdict (decide every file: recycle, keep or review)

`gorilla-audit verdict DIR --repo R ... [--installed DIR ...] [--fetch] [--offline] [--out FILE.md] [--plan FILE] [--json]`
searches each file in DIR against local main, GitHub main (with `--fetch` it fetches first), every unmerged local and
GitHub branch (newest 60 per repository), open pull request heads, and installed program folders. A patch is judged by
its added lines (verbatim, trimmed, 15 characters or more); a document by its requirement lines and the names they cite.
Verdicts: APPLIED or DONE (on main) -> RECYCLE; WAITING-MERGE, INSTALLED-ONLY, NOT-APPLIED, OUTSTANDING -> KEEP;
PARTIAL, LIKELY-DONE, NO-CONTENT, NO-REFS -> REVIEW. `--plan` writes the RECYCLE paths for `fieldkit size recycle`.
SUPERSEDED -> RECYCLE: the code a patch removes is gone from main (90% or more) and main changed its files after the
patch was written (local HEAD and the last-fetched GitHub default branch), with no copy on a branch or installed: the
code was rewritten another way. A patch that only adds new files has no old code to check and stays NOT-APPLIED.
Exit 3 when any file is KEEP or REVIEW.


Deploy check: each `--installed` directory is paired with the `--repo` whose folder name it contains. When its newest file is more than a day older than that repository's newest commit on main, the report notes that what runs may not be what main holds.

## sweep (sort a folder by facts, no model)

`gorilla-audit sweep DIR --repos-under ROOT [--installed DIR ...] --out report.md --plan recycle.txt`

Every file is hashed as a git blob (raw bytes and CRLF-to-LF). A file whose bytes are a blob reachable from any
ref of any repository found, or a file in an installed program, is IN-GIT or IN-INSTALLED; compiler output is
BUILD-OUTPUT; repeated bytes are DUPLICATE; empty files are EMPTY. All of those go to `--plan` for
`fieldkit size recycle`. Only UNIQUE files are kept for a human or a model to read. Exit 3 when anything is kept.

## Capability matrix (proposal P0, checked against `main.rs`)

| Phase | In this engine | Reused from Fieldkit, not rebuilt | Gap |
|-|-|-|-|
| P0 discovery | `profile`, `doctor`, `deps` | `fieldkit tools find` | licence and interface record per linked repository; pinned revisions |
| P1 scanner | `read`, `explain`, `sweep` | `fieldkit size` | persistent checkpoints, shared host profile |
| P2 broker | none | `fieldkit guard`, the governor | I/O backends, calibration, benchmarks |
| P3 git evidence | `git`, `remote` | `fieldkit ship audit` | stash and remote-failure fixtures |
| P4 documents | `matrix`, `verdict`, `triage`, `convert`, `sessions` | `fieldkit session-review` | timeline, review adapters |
| P5 reconciliation | none | the documentation generator | report adapter, model gateway, budget refusal |
| P6 integration | emerge recipe `gorilla-audit`, `install` | `fieldkit ship gh-release` | release (held), hooks and cards |
| P7, P8 | none | none | pilot; distributed backend |

`audit`, `review`, `status`, `resume`, `report` and `evidence` exit 2: they are not built.
