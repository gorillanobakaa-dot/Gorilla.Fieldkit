---
name: fieldkit-hog
description: "Find and safely free what eats memory, CPU, heat or disk (fieldkit hog, fieldkit power): idle local models, leaks, leftover processes, console hoards, unexpected shutdowns; who started a program, why it crashed, who locks a file, who talks on the network (fieldkit who). Use when a machine is slow, a big program appeared that nobody started, a program crashed, fans scream, RAM is high, or before a long build. Windows, Linux, macOS."
license: AGPL-3.0-or-later
compatibility: "Needs the fieldkit command (Gorilla Fieldkit, github.com/gorillanobakaa-dot/Gorilla.Fieldkit; Python 3.11+ with PyYAML) on Windows, Linux, macOS. Works offline; no network access unless a step says so."
---

# fieldkit hog - the resource watchdog

Deterministic: every rule is a number in `fieldkit/hog/thresholds.json` (override in `state/hog/thresholds.json`).

```
fieldkit hog check [--json]     one pass, changes nothing; exit 0 OK, 1 WARN, 2 ACT (`hog watch`, run by the timer: 0 or 3 = findings)
fieldkit hog act [--dry-run]    one pass, then the safe actions
fieldkit hog log                what it did: when, why, RAM before -> after
fieldkit hog doctor             psutil, lms, the schedule, the room hook
fieldkit procs check|reap [--json]   every process tree Fieldkit started: zombies, orphans, CPU share, age; reap stops only Fieldkit's own orphans (PID + creation time); `hog` and the keeper run it
fieldkit hog install [--apply]  run `hog watch` every 5 min (Windows task as you / systemd user timer / launchd agent)
fieldkit hog register PID --cap 3h --why "link listener"   a long-lived process YOU started, so it is cleaned up
```

What it does on its own (`watch`, `act`, and the preflight before `fieldkit guard` and `thermal monitor`):
- unloads an LM Studio / Ollama model idle more than 15 min (5 min when RAM is at 90%); a model generating now,
  or one with no log evidence, is left alone;
- stops a REGISTERED process whose session ended, or that is past the cap it was registered with; never by name, never anything the owner
  started (the registry holds pid + creation time; the room hook fills it).

Everything else (RAM, leaks, pile-ups, pinned CPU, heat, disk) is reported, not acted on.

Pile-up (rule `pileup`): a live parent holding more than 20 children of one class (conhost, bash, python, node,
powershell, cmd), or 10+ of them started over 12 h before its newest one, is one WARN line naming the parent, its
own parent, the count, their memory and the fix, e.g. `Claude (claude.exe 16824, started 2026-10-25 14:44:53,
parent claude.exe 17880) holds 33 consoles since 2026-10-25 14:44:53, 283 MB: restart Claude Desktop (or end that
claude session) when no session is working`. Do what the line says; the hog never stops them (not registered).
Numbers and fix texts: `pileup_*` in thresholds.json. Use it instead of a hand-written conhost census. Each action is one line in the ROOM
log, so every session sees it, and the prompt hook shows one line when the last watch found something.

Do not unload or kill by hand when the hog covers it: `fieldkit hog act`.

## Slow hooks: Python recompiling on every call
`fieldkit pycache audit [--timing]` (stale/missing .pyc, the bytecode .pth, cold vs warm import time of the hook modules;
exit 3 = fix with `fieldkit pycache warm --install-pth`), `fieldkit pycache profile MODULE[:FUNC]` (where a hook's
time goes), `fieldkit pycache compare --worktree` (main checkout vs a fresh worktree). Use before blaming Python's start.
## Process churn: who keeps starting consoles (fieldkit hog churn)

Born 2026-11-22: 60,000 console hosts, 1,000+ new per hour, because the room hook shelled out on every prompt.
Every console program a Windows hook starts gets its own conhost; a hook that runs per prompt or per tool call must
start nothing.

```
fieldkit hog churn hooks [--event E]   run the room hook once per event, count the processes it starts; exit 1 over budget
fieldkit hog churn trace [--secs 60]   new conhost/powershell/git/gh/netsh/typeperf machine-wide, grouped by starter, per hour
fieldkit hog churn scan                static: every process-starting call the room hook can reach; exit 1 on a NEW one
```

Budget (`churn_budget` in thresholds.json): 0 children per event, SessionStart up to 8. A NEW scan hit is fixed by
an in-process read (a file, ctypes, a cache); only a call gated to run rarely (SessionStart, cache miss) goes into
`fieldkit/hog/churn_allow.yaml`, with the reason. The test `tests/test_hog_churn.py` fails on a new hit, so a
regression cannot merge. When Task Manager fills with "Console Window Host" again: `churn trace` names the starter,
`churn hooks` says whether it is a hook, `churn scan` names the line.

## The machine thermal governor is never down (fieldkit thermal ensure)

`fieldkit thermal ensure` says GOVERNOR UP / STARTED / DOWN and whether its keeper is installed; it starts the
governor (`thermal watch --forever`) when it is down. `fieldkit thermal ensure --install` installs the keeper (a user
task on Windows, a systemd user timer on Linux) that runs ensure at logon, every 5 minutes and on resume. While the
governor is down, `fieldkit guard` and the goal supervisor refuse heavy work. Its brake pauses the processes of
guarded jobs when it is hot and resumes them when it cools; the power plan is never changed. Run it first when the
laptop is hot, went down, or woke from sleep.

## The laptop shut down or slept by itself (fieldkit power incidents, power drift)

`fieldkit power incidents --since YYYY-MM-DD` lists every unexpected shutdown, cutoff and sleep from the system log
(Windows: Get-WinEvent; Linux: journalctl; macOS: pmset -g log), each with its class (heat, power-plan reset, program
sleep request (PROCESS), battery, button/lid, standby (REASON), unexpected cut (cause unknown)), the thermal journal's
peak CPU C in the 5 minutes before and the battery state. Exit 3 and a defect row in ZERO-OPEN-PROBLEMS.md for each
unknown cause. `fieldkit power drift` fails when ibmpmsvc.exe (Lenovo) asked for sleep on AC during work in the last 7
days or the sleep button on AC is not "do nothing"; `--apply` fixes the button without admin and records before/after;
what needs admin goes through the elevate tool (skill fieldkit-admin-unattended), never to the owner. `fieldkit power audit` says whether the machine can name who started a program (Security 4688, command lines, read access): PASS, SIGN-OUT (one new logon) or FAIL; `--write-fix` writes one self-elevating script (one UAC) for the missing steps, `--callers powercfg.exe` lists who started it.

## The one run guard (fieldkit/core/preflight.py)

Every Fieldkit-managed heavy run goes through it, so nothing is started by hand: `fieldkit guard -- CMD` and go
builds (with the thermal governor), `fieldkit mutate`, `fieldkit pipeline run`, autopilot jobs (runbook steps,
goals), the leak gate, and the pre-commit suite. Before: the checks (the hog reclaims, then refuses below 10% free
RAM; a job or the gate waits up to 10 min first). During: RAM and CPU temperature sampled, the hog's safe actions
every 5 min. After: ONE line, e.g. `run guard cargo: 12.0 min, peak RAM 30.1/63.7 GB, peak CPU 71 C, reclaimed
21.0 GB, 40 s capped`.

```
python -m fieldkit.core.preflight --label "my build" -- CMD ...    any other heavy command under the guard
fieldkit hog preflight                                           the checks alone, now
```
A new check (e.g. a test budget): `preflight.register("name", fn)` or a `"module:function"` in `preflight.STEPS`;
`fn(ctx) -> ("ok"|"warn"|"stop", "one line")`, ctx = {label, kind}. A check that raises is a warning, never a stop.

### "The laptop shuts down / restarts by itself": `fieldkit power investigate`

Follow these steps in order; do not skip one.

1. Run `fieldkit power investigate` (add `--since YYYY-MM-DD` to look further back than 7 days). It reads the cuts, the
   thermal journal, the battery, the BIOS and model, the vendor power daemons, what was installed, and fan control.
2. Read the table top to bottom. Each row is one suspect: a verdict (`suspect`, `unproven`, `ruled out`,
   `not-this-platform`, `no data`) and, under it, the evidence line the tool printed. The first row is the best suspect.
3. Quote the evidence lines in your report. Say which rows were `not-this-platform` or `no data`: those were NOT checked.
4. Give the owner only the "owner steps" the tool printed, one at a time (Lenovo F10 hardware diagnostics, another
   charger and cable, a day with the fan control stopped and its undo line). Never stop the fan control yourself
   when the owner did not order it; stopping a service needs admin (skill fieldkit-admin-unattended).
5. After the owner's test day, run it again with `--since` the day the test started and compare the cut count. A cut
   while fan control was stopped clears the EC writer; a cut on another charger clears the charger.

The rules, so you can explain a verdict: a cut below 50 C or below 40 % load is not heat, not load; battery health
(full charge / design) below 70 % is a suspect; 10 or more power-plan writes a day by ipf_uf.exe, WUDFHost.exe or
powercfg.exe is a suspect; a driver or firmware installed since the first cut minus 7 days is a suspect; TPFanControl
running at a cut is a suspect (it writes the embedded controller); hardware (charger, cable, board) is what is left.
Exit 3 means a cut is still unexplained.

## Kernel limits (rules.limits, born 2026-11-23)

802 Windows Terminal windows filled the desktop heap: nothing could open a window and a screenshot took 10 minutes,
while RAM and commit charge looked fine. `fieldkit hog check` and the watch now also measure, every round:

```
desktop_heap   visible top-level windows                       warn 300    act 600
gui_objects    USER or GDI objects of one process (quota 10k)  warn 7000   act 9000
handles        open handles of one process                     warn 50k    act 150k
processes      all processes                                   warn 700    act 1200
process_storm  copies of one program (same_name_exempt list)   warn 100    act 250
thrash         pages read back from the pagefile per second    warn 1000   act 4000
```

Any of them at warn makes the preflight refuse heavy jobs. Thresholds live in `fieldkit/hog/thresholds.json`, a local
override in `state/hog/thresholds.json`. Desktop heap has no public counter: the window count is the proxy. A part
that cannot be measured (macOS has no window or GUI count) is left out, never guessed.

Terminal floods: `fieldkit hog consoles` also counts each terminal's windows; a Windows Terminal holding 20+ windows for
60 seconds is a flood (the check fails) and the watch stops it by PID.

## Who owns the consoles (fieldkit hog consoles, fieldkit.proc)

Rule since 2026-11-22: fieldkit starts no child process except through `fieldkit.proc` (`from fieldkit import proc as
fkproc`; `fkproc.run/Popen/check_output`), Rust `#[cfg(windows)]` `creation_flags` helpers, or Go `SysProcAttr` helpers. On Windows one hidden console is made once and everything
below it shares it (2026-12-07). Never start a program with DETACHED_PROCESS when it starts other programs: each of those opens a window. `tests/test_no_console_spawn.py` fails CI on any raw spawn across Python, Rust, and Go; `fieldkit/proc_allow.yaml` lists the rare exception with a reason.

```
fieldkit hog consoles                  console hosts by owner + idle orphan shells; exit 1 if a fieldkit process owns one
fieldkit hog consoles --reap           also stop empty hosts, idle orphan shells, and terminal floods (60s+ old), by PID
fieldkit hog consoles --scan-repo DIR  run the cross-language static no-console gate (Python, Rust, Go) on a repo
fieldkit hog consoles --flash [SECS]   windows flash on the screen: the program, the known cause and the fix
```

### Terminal windows flash and nobody can work

1. While they flash, run `fieldkit hog consoles --flash`. It opens nothing and stops nothing.
2. It names the program, its PID, the cause and the repair. If the program is yours, stop it by that PID.
3. Do the repair it names, then run the same job again with `--flash` beside it: 0 windows is the proof.
4. "unknown": find the cause, add it to `fieldkit/hog/window_causes.yaml` with a case in `tests/test_hog_flash.py`.

Found on 2026-12-08: `fieldkit stranger` tested an old local `main`, whose programs were started detached, and the python.exe
of the new virtual environment opened a window for each one. `stranger` now tests what is on GitHub when the local
branch is behind, and stops itself at the third window.

Hosts owned by claude.exe, bash.exe or Windows services are not ours and are not a failure.

## Many commands or many files: one console (fieldkit many)

Never start a process per file in a loop. On 2026-12-07 one such loop opened about 410 terminal windows.

```
fieldkit many LIST.txt                             one command per line; - reads stdin
fieldkit many --files FILES.txt -- PROG {}         one command, many files, as few calls as fit
fieldkit many --files FILES.txt --one -- PROG {}   PROG takes one file only
fieldkit many ... --plan                           the calls, the workers and the ceilings; starts nothing
```

It picks how many run at once (cores, memory, heat, other heavy jobs) and lowers that during the run. It stops only what
it started. Exit 0: all ended with 0. Exit 3: something failed; the summary names it and its output file. Exit 2:
refused, nothing started. Heavy work: `fieldkit guard -- fieldkit many ...`. In Fieldkit's own code:
`fieldkit.many.run(calls)`.

Starting it from a program that has no console (Windows): give `fieldkit.exe` a hidden console (CREATE_NO_WINDOW, what
`fieldkit.proc` does), never DETACHED_PROCESS. `fieldkit.exe` is a launcher: detached, the Python it starts gets one visible
window before any Fieldkit code runs (measured 2026-12-07).

## Questions, one command each (fieldkit who)

Never hand-write PowerShell or `ps` pipelines for these; each answer comes first in one line.

| Question | Command | Short |
|---|---|---|
| Who started this program, when and why (agent session, model server API call, autostart, history) | `fieldkit who NAME\|PID` | `fk who` |
| Why did it crash (crash records, local dumps; `--arm NAME` waits for the next one with ProcDump) | `fieldkit who crashed [NAME]` | `fk crashed` |
| Who locks this file or folder | `fieldkit who locks PATH` | `fk locks` |
| The computer is slow or loud: who started the most programs in the last minutes, what each Fieldkit loop paid, which question was asked again and again (`fk hog check` names this command in its loop warnings) | `fieldkit who storm [--minutes N] [--at HH:MM]` | `fk storm` |
| The computer is slow right after it starts: everything that starts with it, what is new since you last looked, and Fieldkit's own jobs that start at logon against the rule (`fk storm` names this command near the computer's start) | `fieldkit who startup [--all] [--seen]` | `fk startup` |
| What is using the processor and disk now, and whose it is (also: are local models busy) | `fieldkit who busy` | `fk busy` |
| Where did the memory go (RAM, biggest programs, local models loaded) | `fieldkit who memory` | `fk memory` |
| Who talks on the network | `fieldkit who talks [PID]` | `fk talkers` |
| Keep a record of starts for later (event-driven, months, a few MB; `--cost` shows its CPU use) | `fieldkit who record` | `fk who-record` |
| Which admin programs are here, and is their license accepted | `fieldkit who tools` | `fk who-tools` |
| The Sysinternals license: accepted or not, and by whom (the mandate or the person) | `fieldkit who license` | `fk who-license` |

A Sysinternals tool runs only after a person accepted its license; never pass `-accepteula` and never write the
registry value yourself. The person accepts ONCE, on the mandate's approve screen (the line `sysinternals-license`);
`fieldkit mandate start` then runs `fieldkit who license accept`, which refuses without that line. Missing programs
come the same way: the line `sysinternals-installed` runs `fieldkit who tools install` (winget, Microsoft's package). `fieldkit exam` refuses to load a local model above 70% RAM or larger
than the free memory, and unloads what it loaded.

