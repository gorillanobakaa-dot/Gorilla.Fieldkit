# v0.10.23, for developers
**Date:** 2026-12-01

---

## Summary

Covers `v0.10.22..origin/main`, pull requests 807 and 808: 6 files changed, 203 insertions, 11 deletions.

## Known alternatives considered

Not available in the source material.

## Architecture impact

- `fieldkit/zero/net.py` records `sent_at` (local ISO time) on each sent entry and, for Claude Desktop recipients, calls `fieldkit.peers.ear_wake` (`wake_text`, `load_woken`, `save_woken`) to relay a WAKE.
- `fieldkit/zero/channels.py` adds `_sent_stamp(entry, now=None)`, which formats `sent HH:MM (N min ago)` from `ts`, `sent_at` or `at`.
- `fieldkit/economy/policy.yaml` sets Codex `allowed_models` to gpt-6-luna, gpt-5.6-luna, gpt-6.1-terra and gpt-6.2-sol; `fieldkit/lifecycle/models.yaml` gains the matching route table.
- `docs/models/codex-models.md` is new: a sourced price and tier table.

## Tests

`tests/test_zero_net.py` covers the sent stamp and the wake path (30 lines added).
