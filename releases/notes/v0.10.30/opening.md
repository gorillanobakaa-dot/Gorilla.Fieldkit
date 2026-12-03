## What this is

Fieldkit is a toolbox that runs on your own computer and does the repeatable parts of software work. Version `v0.10.30` adds one-command finished-session archiving with GitHub PR verification and dry-run preview to `fieldkit antigravity sweep`, keeps sibling `Fieldkit-installed` worktrees synced and `.pyc`-precompiled during `fieldkit installed sync`, and hardens the Antigravity `Stop` hook loop breaker when `conversationId` is absent.

## Should you download it?

Download it if you manage multiple Antigravity IDE sessions and want a single deterministic command (`fieldkit antigravity sweep --archive-done --include-finished --check-gh`) to archive finished and superseded sessions safely without leaving stale `Fieldkit-installed` hook code or uncompiled `.pyc` files behind after updates.

## Why this matters

Previously, `fieldkit installed sync` updated only the primary editable checkout while `guard.py` loaded `Fieldkit-installed` first, leaving Antigravity hooks on an older version after a release; and `fieldkit antigravity sweep` left recent finished sessions unarchived for 24 hours without checking GitHub PR status. Version `v0.10.30` closes both gaps and pre-compiles Python bytecode on every sync.
