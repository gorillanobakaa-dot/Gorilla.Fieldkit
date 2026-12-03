# v0.10.26, in plain language

**Date:** 2026-12-03

---

## Why this release exists

Managing multiple Antigravity IDE sessions by hand left rotated sessions sitting in the left sidebar without a clear label, and when the rotation guard stopped follow-up turns it did so silently without telling you which new session took over. At the same time, Windows background tools needed stronger protection against flashing console windows and orphaned shell processes. Version v0.10.26 brings the complete Antigravity Harness and cross-language no-console hardening into one release.

## What you will notice

**Complete Antigravity Harness & visible superseded session markers (PR #823)**
- Before: Listing, archiving, pinning, exporting, sweeping, or auditing Antigravity IDE sidebar sessions required ad-hoc calls, and already-rotated sessions stayed in the sidebar under their original title and silently terminated follow-up prompts.
- After: `fieldkit antigravity` provides unified commands (`list`, `archive`, `delete --confirm --backup`, `pin`, `audit`, `skills`, `export`, `dispatch`, `sweep`, `mark-superseded`, `watchdog`). On rotation, the old session is unpinned and renamed `[SUPERSEDED -> <successor>] <old title>` (never auto-archived, so you can still review it), and both `PostInvocation` and `PreInvocation` display a clear inline message naming the active successor in the left sidebar.

**Fresh zero-context IDE side sessions (`--side` and `--replace`, PR #822)**
- Before: Opening a clean side session in the Antigravity IDE sidebar or retiring a full-context session required manual UI steps.
- After: `fieldkit antigravity start-session --side` opens one or more fresh 0-context IDE sidebar sessions without rotating the caller, and `--replace` cleanly retires old sessions (archiving by default, or deleting with `--delete-old`).

**Cross-language no-console gate and `hog consoles` hardening (PR #821)**
- Before: Rust helper crates (`gorilla-tidy`, `gorilla-audit`, `agy-tools`) and background shells on Windows could still spawn visible console windows or leave orphaned `powershell`/`pwsh`/`cmd` processes behind.
- After: Rust child spawns use `DETACHED_PROCESS` with `CREATE_NO_WINDOW` fallback for shell/shim invocations and null stdin; `fieldkit/no_console.py` enforces no-console rules across Python, Rust, and Go; and `fieldkit hog consoles` detects and reaps flood and orphan shell processes safely.
