# v0.10.26, for developers
**Date:** 2026-12-03

---

## Summary

Covers `v0.10.25..origin/main`, pull requests 821, 822, and 823: delivers the unified Antigravity Harness (`fieldkit/lifecycle/antigravity_harness.py`), visible `[SUPERSEDED -> ...]` sidebar renaming and inline `user_markdown` handover notices on rotated-session termination, IDE `--side`/`--replace` session creation, Rust `DETACHED_PROCESS` spawn hardening, the Python/Rust/Go no-console gate, and `hog consoles` flood/orphan reaping.

## Known alternatives considered

- Auto-archiving rotated sessions in `start_session()`: rejected so the owner can keep rotated conversations visible in the sidebar for inspection and archive them manually; instead, rotated sessions are renamed `[SUPERSEDED -> ...]` and unpinned.

## Architecture impact

- `fieldkit/lifecycle/antigravity_harness.py`: adds loopback-validated `ConversationService` administration (`list`, `archive`, `delete --confirm --backup`, `pin`, `audit`, `skills`, `export`, `dispatch`, `sweep`, `mark-superseded`, `watchdog`), consolidating Antigravity tool cards and updating `fieldkit/cli.py`, `fieldkit/desk/tools.yaml`, and `aliases_generated.yaml`.
- `fieldkit/antigravity/session_start.py`: adds `open_side_sessions()` (`--side`, `--replace`, `--delete-old`) and `_mark_old_conversation_superseded()` so every IDE/CLI rotation renames the predecessor to `[SUPERSEDED -> <successor>]`, unpins it, and adds the `superseded` tag without auto-archiving.
- `fieldkit/antigravity/hooks.py`: updates `pre_invocation()` and `post_invocation()` to return `_rotated_terminate_response(rot)` with `injectSteps` (`systemMessage.metadata.user_markdown`) alongside `"terminationBehavior": "terminate"`, surfacing the successor title and ID inline at zero extra model tokens.
- `rust/gorilla-tidy/`, `rust/gorilla-audit/`, `rust/agy-tools/`: switches Windows child process spawning to `DETACHED_PROCESS` (`0x0000_0008`) with `CREATE_NO_WINDOW` fallback for shell/shim calls and `Stdio::null()`.
- `fieldkit/no_console.py`, `fieldkit/hog/consoles.py`, `fieldkit/emerge/inventory.yaml`: adds cross-language Python/Rust/Go no-console scanning, registers `gorilla-tidy` in `inventory.yaml`, and hardens `hog consoles` with 60s flood reap and orphan shell detection.

## Tests

Covered on Linux and Windows CI by `tests/test_antigravity_harness.py`, `tests/test_antigravity_rotate_300k.py`, `tests/test_antigravity_session_start_ide.py`, `tests/test_no_console_spawn.py`, `tests/test_hog_consoles.py`, and `tests/test_alias_coverage.py`.
