## What this is

Fieldkit v0.10.18 adds deterministic 300k-token automatic session rotation for Antigravity IDE and `agy` CLI, an atomic `fieldkit antigravity start-session` command and MCP tool (`antigravity_start_session`), and Antigravity guard hooks v2.0.0.

## Should you download it?

Yes, if you run autonomous `/goal` sessions in Antigravity IDE or `agy` CLI and want sessions to rotate cleanly at 300k tokens into a fresh pinned Economy-mode successor without prompting or losing the original plan.

## Why this matters

Long Antigravity sessions previously hit premature 150k prompts or stalled on interactive approval dialogs, and handovers could lose the original working directory and approved plan across multiple rotations. This release enforces 250k WARN and 300k deterministic rotation with SHA-256 plan inheritance, loopback-only ConversationService spawning, and immediate termination of the rotated predecessor.
