# v0.10.23, in plain language

**Date:** 2026-12-01

---

## Why this release exists

On 2026-12-01 an Antigravity report waited unread for 30 minutes, because messages reached the coordinating Claude session only when that session next did something. Version v0.10.23 wakes the session when the message arrives and shows when each message was sent.

## What you will notice

**Messages show when they were sent (PR #808)**
- Before: A delivered message gave no hint of its age.
- After: Each message carries `sent HH:MM (N min ago)` in local time.

**Idle Claude sessions wake up (PR #808)**
- Before: A message sat unread until the receiving Claude Desktop session's next prompt or tool call.
- After: Sending to a Claude Desktop session triggers the existing wake relay, so the session reads the message at once.

**Codex model table and cheapest-first policy (PR #807)**
- Before: The economy policy allowed only one expensive Codex model.
- After: `docs/models/codex-models.md` lists Codex/ChatGPT models with prices and tiers, and the policy allows four low-cost models, cheapest first.
