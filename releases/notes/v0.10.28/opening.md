## What this is

Fieldkit is a toolbox that runs on your own computer and does the repeatable parts of software work. Version `v0.10.28` fixes an infinite `Stop` hook loop on rotated Antigravity sessions, resolves short eight-character session prefixes to full conversation UUIDs across all hooks, and adds the sidebar chat title to close-tab and rotation notices.

## Should you download it?

Download it if you run Antigravity IDE with `300k` session rotation hooks and want rotated chats to stop cleanly without repeating `Stop` turns or showing raw eight-character session IDs instead of sidebar chat names.

## Why this matters

Previously, when `start_session()` saved a short-prefix rotation marker, `PreInvocation`, `PostInvocation`, and `Stop` hooks missed the marker and looped `Stop` turns at `300k+` tokens, while handover messages gave only a short ID that forced you to click through open tabs in the sidebar. Version `v0.10.28` resolves both issues.
