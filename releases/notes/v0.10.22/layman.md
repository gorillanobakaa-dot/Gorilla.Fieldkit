# v0.10.22, in plain language

**Date:** 2026-12-01

---

## Why this release exists

When an Antigravity session reached the 300k-token rotation limit, the successor launcher could silently pick a Neon model even when the parent ran Hydrogen, and the new session could open where the owner could not see it. Version v0.10.22 fixes model inheritance, opens a visible titled window on Windows, Linux, and macOS, prints a clear `STARTED:` status line, and records the hotfix release rule in the shared core rules.

## What you will notice

**Successor keeps the parent model (PR #804)**
- Before: When no `--model` flag was passed, `start-session` could automatically choose `gemini-4-neon-medium` or fall back to `gemini-4-carbon-medium`.
- After: `resolve_model` reads the parent model from environment variables, session choice, transcript, or `~/.gemini/antigravity-cli/settings.json`, falls back to `gemini-4-hydrogen` when unknown, never selects Neon automatically (only when `--model gemini-4-neon` is passed explicitly), and never passes `--effort` with Hydrogen.
- Affects: everyone using Antigravity auto-rotation or `fieldkit antigravity start-session`

**Visible titled windows and clear `STARTED:` output (PRs #804 and #805)**
- Before: On Windows, launching into a Windows Terminal tab could hide the new session; on Linux, terminals other than `gnome-terminal` had no `agy:` window title; on macOS, Terminal.app was not explicitly activated or titled; and CLI/IDE runs did not print one consistent final status line.
- After: Windows opens a new foreground PowerShell window via `Start-Process` with an argument list (`-ArgumentList @(...)`), titled `agy: <job title>`, and brings it to the front (`AppActivate`). Linux sets the `agy: <job title>` title across `gnome-terminal`, `konsole`, `xfce4-terminal`, `x-terminal-emulator`, and `xterm`. macOS activates `Terminal.app` and sets its custom title via `osascript`. IDE launches print the conversation ID and `open Antigravity > Agent panel > conversation <title>`. Every run ends with `STARTED: surface=<ide|cli> model=<model> pid=<pid or -> title=<title> where=<window or IDE conversation>`. The takeover prompt also uses `$env:ANTIGRAVITY_CONVERSATION_ID` on Windows and `$ANTIGRAVITY_CONVERSATION_ID` on Linux and macOS.
- Affects: Antigravity and `agy` users on Windows, Linux, and macOS

**Hotfix release rule in core rules (PR #803)**
- Before: The 24-hour release window rule did not state the logged hotfix path for owner-ordered or broken-release fixes.
- After: `rules/rules.yaml` and `rules/CORE.md` state that owner-ordered or broken-release fixes use `fieldkit ship release TAG --hotfix WHY` (logged, up to 10 per repository and OS in 24 hours).
- Affects: agents and maintainers publishing Fieldkit releases
