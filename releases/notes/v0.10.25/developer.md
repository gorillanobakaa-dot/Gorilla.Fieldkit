# v0.10.25, for developers
**Date:** 2026-12-02

---

## Summary

Covers `v0.10.24..origin/main`, pull requests 817, 818, and 819: fixes `fieldkit antigravity start-session` for Antigravity IDE `ConversationService` loopback launches, passes `CREATE_NO_WINDOW` to Windows child `git`/`gh` processes in `gorilla-tidy`, and fixes the `gorilla-tidy` emerge recipe binary suffix.

## Known alternatives considered

Not available in the source material.

## Architecture impact

- `fieldkit/antigravity/session_start.py`: omits empty `projectId` from `CreateConversation` payloads, maps Fieldkit rotation model names (`gemini-4-hydrogen`, `gemini-4-carbon-medium`, `gemini-4-neon-medium`, and short aliases) to `ConversationService` tier aliases (`flash`, `flash_lite`, `pro`) via `_ide_model()`, surfaces HTTP error bodies cleanly via `urllib.error.HTTPError`, releases failed launch reservations via `rotate.release_launch()`, and prints a clear `ALREADY LAUNCHED` message on idempotent re-calls.
- `fieldkit/tokens/rotate.py`: adds `release_launch(job_id, note_path)` to clear a reserved launch slot when spawning fails.
- `fieldkit/desk/tools.yaml`: clarifies the `antigravity.start-session` card description and `--surface`/`--cwd` inputs for visible Antigravity IDE left-sidebar launches.
- `rust/gorilla-tidy/src/git.rs`: applies `CREATE_NO_WINDOW` on Windows when spawning `git` and `gh` child processes.
- `fieldkit/emerge/recipes/gorilla-tidy.yaml`: declares the built binary using the platform program suffix.

## Tests

Covered on Linux and Windows CI by `tests/test_antigravity_session_start_ide.py`, `tests/test_antigravity_rotate_300k.py`, `tests/test_tidy.py`, and `tests/test_emerge_recipes.py`.
