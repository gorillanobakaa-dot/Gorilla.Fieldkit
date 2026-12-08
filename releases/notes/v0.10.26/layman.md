# Fieldkit v0.10.26 — Antigravity Harness, visible rotated-session markers, side sessions, and Windows no-console hardening

**Date:** 2026-12-03
**Previous version:** v0.10.25

---

## Why this release exists

Managing multiple Antigravity IDE sessions by hand left rotated sessions sitting in the left sidebar under their original titles, making it hard to tell which conversation was active and which had already handed over its work. At the same time, Windows background tools needed stronger protection against flashing console windows and orphaned shell processes. Fieldkit v0.10.26 combines three merged pull requests (PR #821, PR #822, and PR #823) into one release that unifies Antigravity session administration, marks rotated sessions visibly without deleting or hiding them, adds zero-context side sessions, and enforces Windows no-console child process rules across Python, Rust, and Go.

## What you will notice

**Unified Antigravity Harness and visible superseded markers (PR #823)**
- Before: Listing, archiving, pinning, exporting, sweeping, or auditing Antigravity IDE sidebar sessions required ad-hoc calls, and rotated sessions stayed pinned under their original title.
- After:  The `fieldkit antigravity` command provides `list`, `archive`, `delete --confirm --backup`, `pin`, `audit`, `skills`, `export`, `dispatch`, `sweep`, `mark-superseded`, and `watchdog`. On rotation, the predecessor session is unpinned and renamed `[SUPERSEDED -> <successor>] <old title>` while remaining visible in the sidebar so you can still review it.
- Affects: Anyone managing Antigravity IDE sessions on Windows, Linux, or macOS.

**Fresh zero-context IDE side sessions (`--side` and `--replace`, PR #822)**
- Before: Opening a clean side session in the Antigravity IDE sidebar or retiring a full-context session required manual UI clicks.
- After:  Running `fieldkit antigravity start-session --side` opens one or more fresh zero-context sidebar sessions without rotating your current session, and `--replace` retires old inactive sessions (archiving by default, or deleting with `--delete-old`).
- Affects: Users who run parallel tasks in Antigravity IDE and want clean sessions with zero carried-over context.

**Cross-language no-console gate and `hog consoles` hardening (PR #821)**
- Before: Windows Rust helper tools (`gorilla-tidy`, `gorilla-audit`, `agy-tools`) and background shells could still flash visible console windows or leave orphaned `powershell`, `pwsh`, or `cmd` processes behind.
- After:  Rust child spawns use `DETACHED_PROCESS` with `CREATE_NO_WINDOW` fallback for shell and shim calls plus null standard input, `fieldkit/no_console.py` scans Python, Rust, and Go codebases for bare console spawns, and `fieldkit hog consoles` detects and reaps flood and orphan shell processes.
- Affects: Windows users running Fieldkit background helpers and automated builds.

## Deliberately not done

- **Auto-archiving rotated Antigravity sessions** — Rotated sessions stay unpinned and visibly renamed `[SUPERSEDED -> ...]` in the sidebar so you can inspect their history and archive them yourself when ready.
- **Opening the Antigravity bridge to non-loopback network addresses** — ConversationService calls remain restricted to loopback (`127.0.0.1` / `::1`) to prevent remote access to local sessions.

## Privacy and security

Fieldkit runs locally on your computer and sends zero telemetry, analytics, or crash reports. All Antigravity `ConversationService` requests validate loopback addresses (`127.0.0.1` or `::1`) fail-closed and never log or write `ANTIGRAVITY_CSRF_TOKEN` to disk. Before release, the repository passes `fieldkit privacy scan` with zero personal data findings.

## How to install

**Before you start:**
- A computer running Windows 10/11, Linux, or macOS with Python 3.11 or newer installed.
- Git installed (or the release source archive downloaded from GitHub).

**Step 1:** Open a terminal (PowerShell on Windows, Terminal on Linux or macOS) and move into your Fieldkit folder, or clone it if this is a new install.
```
git clone https://github.com/gorillanobakaa-dot/Gorilla.Fieldkit.git Fieldkit
cd Fieldkit
```
✓ The prompt shows you are inside the `Fieldkit` folder and `git status` completes with zero errors.

**Step 2:** Fetch tags and check out release `v0.10.26`.
```
git fetch --tags origin
git checkout v0.10.26
```
✓ Git confirms HEAD is at tag `v0.10.26`.

**Step 3:** Verify that Fieldkit loads cleanly and reports version `0.10.26`.
```
python -m fieldkit --version
```
✓ The command prints `0.10.26` and exits with status 0.

**Step 4:** Check your machine prerequisites and installed tools.
```
python -m fieldkit doctor
```
✓ Doctor lists the checked dependencies and prints zero blocking errors.

**To go back:** To return to the previous release, run `git checkout v0.10.25` inside your `Fieldkit` folder.

## If something goes wrong

**`fieldkit antigravity list` reports that `ANTIGRAVITY_LS_ADDRESS` or `ANTIGRAVITY_CSRF_TOKEN` is missing.**
The Antigravity IDE language server environment variables are only exported inside an Antigravity IDE session shell.
What to do: Run the command from inside an Antigravity IDE terminal or pass `--surface cli` for `start-session`.
Status: Expected behavior by design.

**`fieldkit hog consoles` reports flood or orphan shells on Windows.**
A background script or older tool spawned a detached shell that stayed alive without a parent process.
What to do: Run `python -m fieldkit hog consoles` to inspect the list, then run `python -m fieldkit hog consoles --reap` to clean up verified orphan shells.
Status: Handled in v0.10.26.

## Common questions

**Q: Does marking a session as `[SUPERSEDED -> ...]` delete my chat history?**
A: No. Fieldkit only renames the sidebar title, unpins the old session, and adds the `superseded` tag. Your full transcript stays intact until you choose to archive or delete it.

**Q: Do I need Rust installed to use Fieldkit v0.10.26?**
A: Only if you rebuild the optional Rust helper crates (`gorilla-tidy`, `gorilla-audit`, `agy-tools`) with `fieldkit emerge`. All Python Fieldkit commands work with Python alone.

## Bottom line

Upgrade to Fieldkit v0.10.26 if you manage Antigravity IDE sessions from the command line, want rotated sessions visibly labeled instead of looking active, or run Windows background helpers and want console-window flashes prevented.

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| Fieldkit v0.10.26 combines PR #821, PR #822, and PR #823 into one release | 📄 stated in input | Merge pull request #823, Merge pull request #822, and release v0.10.26 commit history between v0.10.25 and v0.10.26 |
| Unpinning and renaming rotated sessions without auto-archiving improves reviewability for users | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated plain-language release notes.*