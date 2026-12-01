## What this is

Fieldkit is a toolbox that runs on your own computer and does the repeatable parts of software work. Version v0.10.22 fixes Antigravity successor launches (`fieldkit antigravity start-session`) so a rotated session keeps the parent's model instead of switching to Neon, opens a visible titled window on Windows, Linux, and macOS, prints a clear `STARTED:` summary line, and documents the hotfix release rule in core rules.

## Should you download it?

Download it if you run Antigravity or `agy` with automatic 300k-token rotation on Windows, Linux, or macOS and want successor sessions to stay on the parent model (or Hydrogen by default) in a window you can immediately see.

## Why this matters

Rotated sessions no longer silently jump to a more expensive Neon model, no longer disappear into a background tab, and always report their surface, model, process ID, title, and location on one final line.
