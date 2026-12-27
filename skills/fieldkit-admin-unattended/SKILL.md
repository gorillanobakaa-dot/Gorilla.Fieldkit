---
name: fieldkit-admin-unattended
description: Run anything that needs administrator rights on the owner's Windows laptop without keeping them at the keyboard, with the elevate tool. Use whenever a step needs admin or elevation (installing or replacing a service or driver, Program Files, HKLM, Stop-Service, firewall, scheduled tasks as SYSTEM), when a command fails with access denied, when you are about to ask the owner to paste a command into an admin PowerShell, or when the owner says they are busy, on the other machine, or should not be tied to the laptop.
license: AGPL-3.0-or-later
compatibility: "Needs the fieldkit command (Gorilla Fieldkit, github.com/gorillanobakaa-dot/Gorilla.Fieldkit; Python 3.11+ with PyYAML). Works offline; no network access unless a step says so."
---

# Admin steps without the owner at the keyboard

Tool: `Documents\Scripts\Fieldkit\local\kits\Elevate\elevate.py` (card `elevate`). The owner's rule (2026-10-13): do the work yourself;
the owner is not a monkey waiting for a banana. The only thing an AI session cannot do is click Yes on UAC.

1. `python elevate.py check` (short name `fk admin-run`, full `fieldkit kit elevate`). The session is normally at medium integrity. Never try to raise it any other way.
2. Put ALL the admin work into one `.ps1` that is safe on its own:
   - fail closed: refuse unexpected input (pin SHA-256s of files it installs);
   - back up before it changes anything, and roll back by itself on failure;
   - log everything (`Start-Transcript`) and end with one clear marker line, e.g. `=== FINAL VERDICT: PASS`.
   Parse it before handing it over:
   `powershell -NoProfile -Command "[System.Management.Automation.Language.Parser]::ParseFile(...)"`.
3. `python elevate.py run SCRIPT.ps1`: an AI session has no terminal, so the door (fieldkit.core.adminask) asks NOBODY, prints the
   command for the owner's own terminal and exits 4. Queue it: `fieldkit inbox add TITLE WHY "python elevate.py run SCRIPT.ps1" --kind hardline`.
   At a real terminal the UAC prompt appears on the laptop screen. Tell the owner in ONE line:
   "a UAC prompt is on the laptop: click Yes when you pass". Nothing else to type.
4. Wait in the background (a background shell loop or `elevate.py wait LOG --marker ...`), carry on with other work,
   then report the verdict from the log.

If the owner must type something after all: PowerShell syntax only (`$env:X = "1"`, `$HOME\...`, `cd` first),
one line, tested. Never Bash (`X=1 cmd`) or cmd (`%USERPROFILE%`) syntax: both failed in their admin window.

## Weekly step for Zero: the scorecard audit

Unattended and without administrator rights: `fk scorecard --schedule --apply` sets up one weekly run of
`fieldkit models scorecard` (Gorilla Scorecard Audit). It only reads records and writes its report under
`state/reports/model-scorecard/`. Remove it with `fk scorecard --unschedule --apply`.
