## What this is

Fieldkit is a toolbox that runs on your own computer and does the repeatable parts of software work. Version v0.10.26 ships the unified Antigravity Harness (`list`, `archive`, `delete --backup`, `pin`, `audit`, `skills`, `export`, `dispatch`, `sweep`, `mark-superseded`, `watchdog`), visible `[SUPERSEDED -> ...]` rotation markers and inline successor handover notices in rotated Antigravity sessions, fresh zero-context IDE side sessions (`--side` / `--replace`), and cross-language Windows no-console spawn enforcement (`DETACHED_PROCESS` in Rust crates, Python/Rust/Go gate, and hardened `hog consoles`).

## Should you download it?

Download it if you manage Antigravity IDE sessions from the command line, want rotated sessions clearly marked `[SUPERSEDED -> ...]` with a visible pointer to their active successor instead of going silently idle, or want Windows background tools (`gorilla-tidy`, `gorilla-audit`, `agy-tools`) and `hog consoles` hardened against stray console windows.

## Why this matters

Rotated Antigravity sessions no longer sit in the left sidebar looking active while silently dropping follow-up prompts: they are unpinned, visibly renamed `[SUPERSEDED -> #NN HH:MM]`, and display an inline message naming the successor session without auto-archiving so you can still review them. On Windows, Rust helper tools and the cross-language no-console gate prevent background child processes from flashing or leaking console windows.
