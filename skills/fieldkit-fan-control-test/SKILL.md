---
name: fieldkit-fan-control-test
description: Build, install, test and roll back Gorilla TPFanControl (the owner's ThinkPad fan control fork, Windows) without keeping the owner at the keyboard, with the fan-compile-test and elevate tools. Use when the owner asks whether a new fan control build works, to test Compile mode or Gorilla mode, to install a gorilla.N build on the ThinkPad, to check fan speed or CPU temperature under load, before pushing anything in the Gorilla.FanControl repository, or after a thermal shutdown or overheating during a long build.
license: AGPL-3.0-or-later
compatibility: "Needs the fieldkit command (Gorilla Fieldkit, github.com/gorillanobakaa-dot/Gorilla.Fieldkit; Python 3.11+ with PyYAML). Works offline; no network access unless a step says so."
---

# Testing Gorilla TPFanControl on the ThinkPad

Tools: `fan_compile_test.py` (card `fan-compile-test`) and `elevate.py` (card `elevate`), both in `Documents\Scripts`.
Repository: `Documents\Gorilla.FanControl` (public, remote TPFanCtrl2). Installed copy: `C:\Program Files\Gorilla TPFanControl`.
Never push an untested fan build: a fan control bug cooks the laptop (2026-10-02: hardware thermal reset).
Watch the processor temperature with `fieldkit thermal` while a build or test runs.

## 1. Build exactly the commit

```
python fan_compile_test.py build      # clean tree only; Win32, toolset v143 (v145 is not installed: MSB8020)
```
It copies the exe to `C:\fkb-t\fanbuild\TPFanControl-gorilla4.exe` and pins its SHA-256 in `install-gorilla4.ps1`.
A failed build pins nothing. Check with `fan_compile_test.py doctor --exe <that exe>`.

## 2. One click from the owner, nothing else

The session runs at medium integrity; installing a service needs admin. Never ask the owner to paste commands.
```
python elevate.py run "%USERPROFILE%\Documents\Scripts\Fieldkit\local\kits\FanCompileTest\run-compile-test.ps1"
```
(from Bash/Python; in PowerShell use `$HOME\...`). Tell the owner: "a UAC prompt is on the laptop screen; click Yes when
you pass". `run-compile-test.ps1` then: installs (refuses a build whose SHA-256 differs; keeps gorilla.3 as
`.gorilla3.bak` once), sets `Active=5` (Compile mode) byte-for-byte, watches 2 min, stresses 15 min (own worker
processes, stopped by PID at 90 C or when status.txt goes quiet for 15 s), and **rolls back to gorilla.3 unless PASS**.
Wait for it in the background, not by polling the owner:
```
until grep -aq "FINAL VERDICT" results/run-*.log; do sleep 30; done      # or elevate.py wait LOG --marker "FINAL VERDICT"
```
Keep the machine idle while it runs: on 2026-10-13 a concurrent zip pack heated the CPU and blurred the first run.
The CSV is written at the end; for a live view read `C:\ProgramData\TPFanControl\status.txt`
(`ts;mode;cpu;max;load;fan;rpm`; mode 5 = Compile, fan 0x40 = full speed, 0x80 = BIOS).

## 3. Verdict lines and what they mean

- `the fan never ran below level 4 in Compile mode`: the floor.
- `under sustained load the fan was at level 5 or more`: needs `stress`.
- `full speed followed every hot or rising sample within 3 samples`: CPU >= CompileTarget (70) or +3 C in a sample.
  On 2026-10-13 this FAILED (0/17, 90 C at level 7): the spin-up staircase waited for 4000 rpm and an L15 Gen 3 tops
  out at ~3490 rpm, so no mode (Smart, Manual, Gorilla, Compile) ever reached full speed. Fixed in 1dcd0bb.
- Second run (1dcd0bb): full speed engaged, 64 C peak at 74% load, but 5/10 rises "missed" - judged from our 1 s
  polling, which is not what the engine samples. From 2ed0086 the status line also carries the engine's last
  decision (`want`, `why`, `t`, `prev`, `n`), and the verdict judges the engine by its own samples: "the engine chose
  full speed on every hot or rising sample it saw" (logic) and "the fan followed the engine's decision" (EC).
  The status line is written BEFORE each cycle decides: a line shows the previous decision.
- Run 4 aborted at 90 C: the full Fieldkit test suite was running at the same time. Never run anything heavy during
  a fan test. Run 5 (2ed0086, idle machine): PASS - 7/7 engine decisions right, 185/185 followed, peak 73 C at 78%
  load. gorilla.4 installed and pushed 2026-10-13 (1640a52..2ed0086). Wait on the run's OWN log path (the one
  `elevate.py run` prints): `ls -t results/*.log` picked the previous run's finished log once.
- The owner's own screen found what a PASS missed (01:50): Compile hunting under a SPIKY load, Gorilla's knobs
  shown in Compile, Compile never saved (mode 5 refused in three places), cut-off text, placeholder rpm labels. Since
  then the full run has: calibration (real FanLevelRpm), the UI check (the window writes
  %LOCALAPPDATA%\TPFanControl\ui-check.txt; TPFanControl.log exists only with Log2File=1), steady AND bursty stress,
  and a hunting check (full speed >= 25 s, <= 6 changes per minute). 4c370a4 passed all of it and was pushed
  2026-10-13; L15 measured: 0 1758 2182 2588 2782 2992 3188 3488 4538 rpm.
- 70 C (CompileTarget) is where full speed STARTS, not a ceiling. The ceiling is the build guard: fieldkit guard /
  every build-harness build refuses unless the fan is in Compile/Gorilla mode and runs the governor at
  thermal.build_target 67 (about 70 C).
- PASS -> push at once with `fieldkit ship push --auto`: the owner-wide mandate covers pushes, so no yes per push, and the run goes on. (If `fieldkit mandate status --repo .` does not name this repository, the yes stays for it: one inbox item, then continue.) FAIL/ABORT -> the script already rolled back; fix from the CSV.

## 4. Known facts about this laptop

- L15 Gen 3 level rpm: 0 1765 2179 2586 2790 2999 3197 3423, full 3445-3525. Full speed is barely above level 7: the
  heat limit is the cooler, not the fan logic.
- Two TPFanControl processes: the service (SYSTEM, no path visible unelevated) and the tray window.
- Admin test in PowerShell: `IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)`. Never
  `IsInRole('Administrator')`: that names a group that does not exist and is always False.
