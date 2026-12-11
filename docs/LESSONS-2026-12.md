# Lessons of 8 to 11 December 2026: what went wrong, why, and what stops it now

Four days of long unattended runs went wrong in avoidable ways and cost a lot of money in model tokens. This page
says each fault in plain words, why it happened, and what in Fieldkit now stops it, so a new user who installs
Fieldkit never goes through it. Every row names its guard: a test, a check or a triage signature that fails if the
fault comes back. `fieldkit triage --set long-run LOG` recognizes the machine and GitHub faults from a log.

## The big faults

1. **Every pull request waited and nothing merged.**
   Why: the GitHub setting "require branches to be up to date before merging" was on. Each merge made every other
   pull request out of date, so only one could merge per CI run (computer term: a serialized merge queue).
   Now: the Long Horizon profile that `fk github setup` offers no longer turns it on, and `fieldkit ship doctor`
   (run by `ship push` in the background) checks every repository of the signed-in account (`@me`) and asks the
   owner once, through the inbox, to switch it off. Guard: tests/test_shipdoctor.py with mutation proof; signature
   `github-branch-behind-strict`.

2. **The home-made merge dispatcher jammed, and kept running from old code.**
   Why: Fieldkit had its own batch merger. It blamed the wrong pull request, rebuilt merged ones, and a checkout that
   was not updated kept starting it after it was switched off.
   Now: GitHub's own auto-merge does the merging; the dispatcher's repository list is empty by default (data, not
   code). Guard: a mutation test fails if any repository is put back on the dispatcher; the clean-install test checks
   it on Windows and Linux. Run `fk sync` at session start so no checkout runs old code.

3. **Zero (the coordinating session) lost its seat for being quiet.**
   Why: a quiet session was taken for a dead one (computer term: liveness by heartbeat alone).
   Now: idle is not dead. A seat moves only on proof that the process is gone. The rule LONG HORIZON is written for
   every agent by `fieldkit rules install`. Guard: tests/test_zero_idle.py.

4. **A 36 GB local model filled the memory and stalled the computer.**
   Why: LM Studio loads any model a request names, on the spot (just-in-time loading), however big.
   Now: in LM Studio switch off Just-in-Time model loading (Developer > Server Settings), or let it unload unused
   models after a short time, and set model loading guardrails to Strict. Agents never load a local model unless
   the owner named it. Guard: signature `lmstudio-model-too-big-for-ram` names the cause and the fix.

5. **The cleanup of leftover processes stopped system programs: Explorer crashed 13 times and the fan control was
   a target.**
   Why: Windows reuses process numbers. The cleanup took a reused parent number for its own and stopped what ran
   under it (computer term: PID reuse).
   Now: a protected list (Explorer, the fan control, Windows services and more, as data in
   `fieldkit/core/protected_processes.yaml`), a check of each process's start time against its parent's, never a
   process of another user, and a bad record is set aside instead of acted on. Guard: tests/test_contain_ppid_reuse.py
   with mutation proof; signature `explorer-killed-by-cleanup`.

6. **Windows kept no crash record, so the Explorer crashes could not be diagnosed.**
   Why: the "light" services profile of `fieldkit wintweak` switched off Windows Error Reporting (WerSvc).
   Now: wintweak never switches it off. On a computer where it is already off: `fieldkit wintweak services --undo --profile light`.
   Guard: tests/test_wintweak.py refuses WerSvc in any list.

7. **Explorer ran the desktop and every folder window in one process, so one crash took everything down.**
   Now: the install offers Windows' "launch folder windows in a separate process" setting once, with undo
   (pending, in its own pull request).

8. **The archive gate and the end-of-turn order went in circles.**
   Why: the end-of-session report the gate asked for could not pass the gate's own check, and the next-order hook
   handed out the same plan rows again and again.
   Now: what `sitrep gather` writes passes `sitrep check`, and the next order is never offered twice. Guard:
   tests/test_sitrep_gather_gate.py, tests/test_nextorder_router.py.

9. **The find tool missed tools that existed.**
   Now: the words people use reach the right sub-command. Guard: tests/test_find_subverbs.py and the golden queries.

10. **`fieldkit models allow --help` was read as a model name.**
    Now: it prints the help. The owner chooses how long a premium model is allowed (until 23:59 by default, or
    `--hours`, `--days`, `--until-revoked`). Guard: tests/test_model_exception.py.

## The rule behind all of them

Before any hook, loop, timer or automatic action, ask what it does to a run of months with 1,000 pull requests.
Never act on silence alone; act on proof. Each fault above was diagnosed by hand once; its signature or test means
it is never diagnosed by hand again.

The full table, row by row, with how each fix reaches a new user, is kept with the owner's release checklist.
