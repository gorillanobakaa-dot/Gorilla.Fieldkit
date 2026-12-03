## What this is

Fieldkit is a toolbox that runs on your own computer and does the repeatable parts of software work. Version v0.10.27 enforces `dual_track.py` release-note generation in `fieldkit release-page` (including step-by-step install instructions for non-technical readers), fixes rotated-session `PreInvocation`/`PostInvocation` termination in Antigravity IDE using `errorMessage.userMessage`, and hardens IDE session sidebar visibility by propagating `environmentId`, setting `archived: false`, and verifying `ListConversations`.

## Should you download it?

Download it if you run Antigravity IDE with Fieldkit rotation hooks and want follow-up prompts on rotated sessions stopped immediately with a clear successor notice, or if you publish releases with `fieldkit release-page` and want `dual_track.py` enforced automatically.

## Why this matters

Previously, a rotated Antigravity session could still send follow-up prompts to the model before `PreToolUse` blocked tools, and a release page could be composed from short hand-written notes without `dual_track.py`. Version v0.10.27 closes both gaps with deterministic checks and unit tests.
