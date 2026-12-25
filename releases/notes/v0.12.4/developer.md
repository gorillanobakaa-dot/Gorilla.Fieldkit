# Fieldkit 0.12.4 (draft): startup audit, Sysinternals under the mandate, first-screen questions

Draft. Not published.

## 1. Startup storm and startup list

`fieldkit who storm` groups process-start records (Windows event 4688, Linux auditd) by parent and command shape and adds what each Fieldkit loop paid. `fieldkit who startup` reads Run keys, Startup folders, scheduled tasks and services (autostart files, systemd units and `@reboot` lines on Linux), with Autoruns when its licence is accepted, and compares with an accepted baseline. Both are read-only towards the system. Missing audit records give exit 3.

## 2. Sysinternals in the mandate

`fieldkit who license` and `fieldkit who tools` act only under a labelled line of the signed owner-wide mandate. Accept refuses without the line; undo removes only what Fieldkit recorded. Install uses winget and is read back from disk. Windows only (`platforms_why` on both cards).

## 3. Questions on the first screen (pull requests open, not merged)

Commands that ask for an approval print the question before the details; `tests/test_asking.py` is the gate. Include this section in the release only after the pull requests are merged.

## Not verified

The Linux reader of `who storm` on a live host with auditd; old-hardware timing.
