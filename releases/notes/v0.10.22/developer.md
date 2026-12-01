# v0.10.22, for developers
**Date:** 2026-12-01

---

## Summary

Covers `v0.10.21..origin/main`, pull requests 803, 804, and 805: 4 files changed, 221 insertions, 29 deletions. It fixes Antigravity successor model inheritance and visible cross-OS window launching in `fieldkit/antigravity/session_start.py`, adds unit tests in `tests/test_agents_bridge.py`, and records the `--hotfix` release rule in `rules/rules.yaml` and `rules/CORE.md`.

## Known alternatives considered

Not available in the source material.

## Architecture impact

- `fieldkit/antigravity/session_start.py` sets `DEFAULT_MODEL = "gemini-4-hydrogen"`, checks `ANTIGRAVITY_MODEL`/`AGY_MODEL`, `session_choice`, transcript logs, and `~/.gemini/antigravity-cli/settings.json` in `_detect_session_model`, and restricts Neon selection to explicit `--model` arguments in `resolve_model`.
- `launch_visible_argv` standardizes visible titled (`agy: <title>`) terminal launches across Windows (`Start-Process -ArgumentList @(...)` + `-EncodedCommand` + `AppActivate`), Linux (`gnome-terminal`, `konsole`, `xfce4-terminal`, `x-terminal-emulator`, `xterm`), and macOS (`osascript` with `Terminal` `activate` and `custom title`).
- `format_started_line` standardizes the final `STARTED:` line in `main()`.

## Toolchain

```
Python; no build step
```

## Resource deltas

- No new runtime dependencies; successor sessions stay on Hydrogen unless another model is inherited (Carbon) or passed explicitly (Neon).

## Code changes

| File | Change | Old Behavior | New Behavior |
|---|---|---|---|
| `fieldkit/antigravity/session_start.py` | modified | Auto-selected Neon or fell back to Carbon; opened Windows Terminal tab without foreground focus; lacked Linux/macOS window titles and `STARTED:` line; hardcoded `$env:ANTIGRAVITY_CONVERSATION_ID`. | Inherits parent model with `gemini-4-hydrogen` fallback and no auto-Neon; omits `--effort` for Hydrogen; launches visible `agy: <title>` windows on Windows, Linux, and macOS; prints IDE open hint and final `STARTED:` line; adapts env var syntax per OS (PRs #804, #805). |
| `tests/test_agents_bridge.py` | modified | Tested Windows `wt.exe` tab launch only. | Covers parent hydrogen inheritance, missing-model hydrogen fallback, no-auto-neon, no `--effort` with hydrogen, `STARTED: surface=` for CLI/IDE, Linux/macOS window titles, macOS `activate`, and OS-specific env var syntax (PRs #804, #805). |
| `rules/rules.yaml`, `rules/CORE.md` | modified | Release rule omitted the hotfix path. | Documents `fieldkit ship release TAG --hotfix WHY` (logged, up to 10 per repo and OS in 24 h) for owner-ordered or broken-release fixes (PR #803). |
