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
