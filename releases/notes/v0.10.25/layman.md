# v0.10.25, in plain language

**Date:** 2026-12-02

---

## Why this release exists

Rotating a long Antigravity IDE session into a fresh visible conversation in the left sidebar was failing with HTTP 400 Bad Request, forcing a fallback to a separate CLI window and leaving a stuck launch reservation behind. Version v0.10.25 fixes the Antigravity IDE `ConversationService` launch path and polishes `gorilla-tidy` on Windows.

## What you will notice

**Visible Antigravity IDE sidebar rotation works cleanly (`fieldkit antigravity start-session`, PR #819)**
- Before: Sending an empty `projectId` or a full model name (`gemini-4-hydrogen`, `gemini-4-carbon-medium`, `gemini-4-neon-medium`) caused `CreateConversation` to return HTTP 400, and the failed launch left a lock that blocked retries.
- After: Empty `projectId` is omitted, model names map to the `ConversationService` tier aliases (`flash`, `flash_lite`, `pro`), failed launches release their reservation automatically, duplicate launches print a clear `ALREADY LAUNCHED` message, and the `antigravity.start-session` tool card clearly describes launching a visible IDE left-sidebar session.

**No console window flashes from `gorilla-tidy` on Windows (PR #818)**
- Before: Running `gorilla-tidy` on Windows could flash console windows for child `git` and `gh` processes.
- After: Child `git` and `gh` processes on Windows are spawned with `CREATE_NO_WINDOW`.

**`gorilla-tidy` Windows emerge recipe suffix (PR #817)**
- Before: The `gorilla-tidy` emerge recipe did not declare the platform program suffix.
- After: The recipe declares the binary with the system's program suffix (`.exe` on Windows).
