## What this is

Fieldkit is a toolbox that runs on your own computer and does the repeatable parts of software work. Version v0.10.25 fixes visible Antigravity IDE left-sidebar session launches (`fieldkit antigravity start-session`), eliminates hidden Windows console windows from `gorilla-tidy` child processes, and fixes the `gorilla-tidy` Windows binary suffix in its emerge recipe.

## Should you download it?

Download it if you rotate Antigravity IDE sessions into pinned left-sidebar successors or run `fieldkit tidy` on Windows and want silent background `git`/`gh` child calls without console window flashes.

## Why this matters

Session rotation inside Antigravity IDE now creates and pins the successor conversation directly in the left sidebar without HTTP 400 errors, releases failed launch locks automatically so retries work, and keeps Windows `gorilla-tidy` runs free of stray console windows.
