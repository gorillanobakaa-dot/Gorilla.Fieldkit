# Fieldkit 0.11.0: unattended-run hardening, single job-model decision, portable install parity, and a lost-card integration gate

**Version:** 0.11.0
**Date:** 2026-12-19

---

## Summary

Version 0.11.0 collects the fixes merged between `v0.10.30` (3 December 2026) and 19 December 2026, about 880 pull requests. The fixes come from 16 days of unattended runs. Each fix ships with a test. Scope: job lifecycle (stop only on proof, queue instead of drop), thermal and Windows Update restart protection (`fk update-no-restart`), one model decision per job (`jobmodel.decide`, difficulty normal, hard or extreme), short `fk` aliases with `fk man` pages, an action journal behind `fk undo`, report templates in seven languages, multi-agent adapters, the `fk portable` completeness check, and test selection on pull requests. The release gate itself gains two fixes: `cmd_audio`, `cmd_searchfox` and `cmd_dual_track` import `fkproc` locally, and `osparity.check` builds the platform index from the cards when the git-ignored `platform_index.json` is absent. The integration check gains the change kind `packages_lost_card` and the card field `packages:`.

## Known alternatives considered

For the 12 packages that lost their card in card merges (14 to 17 December), one job re-added the old cards. That undoes the approved merges: `tests/test_merge_plan.py` and `tests/test_merge_sessions.py` assert the old ids are gone. The release instead lets the absorbing card own the package through `packages:`.

## Architecture impact

Card schema: a card can list extra packages it owns in `packages:`. Integration check: `check_package_card` accepts that list, and `changed_names` re-checks a package whose card a change removes. Job model: `jobmodel.decide` is the single place that chooses the model; a standing permission raises the ceiling only.

## Toolchain

```
Python 3.11 or newer; no compiled parts in the core. Build and release: `fieldkit emerge run fieldkit --mode release --var tag=v0.11.0`, then `fieldkit ship gh-release v0.11.0`.
```

## Resource deltas

Not available in the source material.

## Code changes

| File | Change | Old Behavior | New Behavior |
|------|--------|--------------|--------------|
| ``fieldkit/cli.py`` | modified | `cmd_audio`, `cmd_searchfox` and `cmd_dual_track` raise `NameError: fkproc` | Each imports `fieldkit.proc as fkproc` locally |
| ``fieldkit/desk/osparity.py`` | modified | `check` reads the git-ignored `platform_index.json`; on a clean tree the release parity row fails | `_platform_index` builds the index from the cards with `platform_gate.build_index` when the file is absent |
| ``fieldkit/integration/core.py`` | modified | A pull request re-checks only packages it adds; a card merge leaves packages without a card unseen | Change kind `packages_lost_card` re-checks them; `check_package_card` accepts a card's `packages:` list |
| ``fieldkit/integration/surfaces.yaml`` | modified | Package capability changes: `packages_added` only | Adds `packages_lost_card` on `fieldkit/desk/tools.yaml` |
| ``fieldkit/desk/tools.yaml`` | modified | 12 packages have no owning card | Cards `plan`, `hog`, `sessions`, `sitrep`, `build-harness`, `cost`, `models`, `network` and `wintweak` list them in `packages:` |
| ``pyproject.toml`, `fieldkit/__init__.py`` | modified | Version `0.10.30` | Version `0.11.0` |

## Subsystem changes

**OTHER:** Lifecycle: stop only on proof; queued jobs replace dropped jobs; thermal admission waits instead of killing.

**OTHER:** Windows: `fk update-no-restart` sets the Windows Update no-auto-restart policy, with `--undo` and a backup.

**OTHER:** Models: `jobmodel.decide`, difficulty levels, `fk hard`, `fk scorecard`.

**OTHER:** Install: `fk portable` and clean-machine CI jobs on Windows, Linux and macOS.

**OTHER:** CI: pull requests run `testcost`-selected tests; the full suite runs on `main` and nightly.

## Test coverage

- **Added:** `tests/test_cli_local_imports.py` (every `fkproc` user imports it; the check can fail), `tests/test_osparity.py::test_index_is_built_from_the_cards_when_the_generated_file_is_absent`, `tests/test_integration.py::test_a_package_whose_card_is_merged_away_is_checked_again`, `tests/test_integration.py::test_a_merged_card_may_own_the_folded_package`, plus the tests of each merged pull request.
- **Removed:** Not available in the source material.
- **Notes:** Tests run in GitHub CI on Linux and Windows. A full `fieldkit integration check --repo .` reports `494 capabilities checked, all built in`.

## Security posture

No telemetry is added. `fk update-no-restart` changes a Windows policy only in an elevated window and records a backup for `--undo`. No new network services.

## Deployment

**Prerequisites:**
- Python 3.11 or newer
- Git, or the release zip

```bash
# fetch
git fetch --tags origin
# Expected: The tag `v0.11.0` is listed by `git tag -l v0.11.0`
# install
git checkout v0.11.0
# Expected: `HEAD is now at` the `v0.11.0` commit
# verify
python -m fieldkit --version
# Expected: `0.11.0`
# verify_active
fk portable
# Expected: Every component listed as present; exit status `0`
# rollback
git checkout v0.10.30
# Expected: `python -m fieldkit --version` prints `0.10.30`
```

**Rollback:**
  1. Check out the previous tag
     `git checkout v0.10.30`
  2. Undo the Windows restart policy if you applied it
     `fk update-no-restart --undo`

## Known issues

**[medium]** `fk` is not recognized after `fieldkit sync --apply` (deferred to 0.11.1)
- Cause: The runtime repair reinstalls the editable package and removes `fk.exe` while it runs
- Remedy: Run `python -m fieldkit` until the launcher returns; open a new terminal

## Claim sources

| Claim | Basis | Evidence |
|-------|-------|----------|
| About 880 pull requests merged since v0.10.30 | 📄 stated in input | about 880 changes since v0.10.30 |
| Re-adding the old cards would undo the approved merges | 📄 stated in input | test_duplicate_sessions_cards_removed |
| The `fk` launcher loss comes from the sync runtime repair | 🤖 model inference | *(none — model judgment)* |
| The `packages:` list keeps the integration gate as strict as before | 🤖 model inference | *(none — model judgment)* |


---
**How to verify this document:**
`📄 stated in input` — the model's phrasing of something your source text said.
Find the matching line in the original to verify.
`🤖 model inference` — the model's own judgment or synthesis. Treat as opinion,
not measurement. Re-run on the same input and check whether specific numbers
stay consistent between runs.

*Auto-generated DITA-structured technical release notes.*
## Full list of changes

### One line per fix, 3 to 13 December 2026

- Keeper never starts model jobs in a loop.
- Terminals in use are never closed.
- LONG HORIZON rule: idle is not dead.
- Zero seat never taken for idleness.
- End-of-turn next-order hook.
- GitHub merges natively, dispatcher off, settings profiles.
- Hooks quiet, caps enforced (unhobbling 1).
- Router refuses only boundary crossings (unhobbling 2).
- `fk who / crashed / locks / memory / talkers`, exam RAM guard.
- `fk override GATE --why` for workflow gates: one logged pass, one repair per gate, abuse brake; hard lines never.
- Bake-in of 12-08..12-11: Long Horizon profile never strict, ship doctor for any account, wintweak light keeps WerSvc, signatures for strict / LM Studio JIT / Explorer kills, `models allow --help` not a model name; docs/LESSONS-2026-12.md.
- Inbox 415: Antigravity sandbox uses a non-editable wheel.
- Inbox 433: red main warns instead of refusing pushes.
- --override for workflow gates + repair ledger.
- Default console = Windows Terminal.
- Plain decision screen: numbered choices, Enter = recommended, jargon refused.
- E8/E9 live results in the plan rows.
- next-order offers plan rows only to pool sessions.
- Security log 1 GB via `fieldkit who setup` (preview, undo, one UAC).
- CPU/heat emergency (capture hook limit, hookd cache, dispatch tick off, anchor lock limit, thermal budget on job start).
- install fault 1: wheel carries package data (cmdtree.json), no traceback.
- install faults 2-6: patch next to git, end with the menu command, less text, CI e2e, says what Fieldkit is.
- E10 status: fk status leads to sitrep + plan % block.
- E10 menu: Show it now, plain help, sitrep gather with 25 s per-source limit.
- install fault 7: one summary screen, one Y/n/d, detect existing deps.
- One vision and philosophy document (PHILOSOPHY.md, VISION.md, cookbook check); carries 1049, 1099.
- winonly baseline: the `cmd` argv site is keyed on `_main` (every PR that ran the winonly test was red).
- One job runs once (job lease, one writer per worktree), one wake per session; task rationale in 3 sentences.
- keeper: a queued CI run is never cancelled as stuck; in-progress after 90 min.
- core rule LONG HORIZON: every project, every change; no kill/cancel/takeover on time alone.
- heat 6-10: kill-on-close, incremental privacy scan, below-normal priority, dupes asks where.
- cost guard: no wake or send past the spend limit; cold-wake gate in the tool router.
- held rationales fixed.
- domain harness cards + kit nettriage fix.
- fast path G3/G4: generated files no longer committed, ci_e2e select.
- stage G router rows (explore on haiku, verdict spawn rewrite).
- mandate auto inbox: hard-line items by mandate.
- delete a worktree that is on GitHub safely (w3).
- first run after a clone: the generated-files notice only on a terminal, so --json readers and e2e stay pure.
- stage G rows 2.
- flaky list and stall alarm (keeper).
- integration fix: a PR with integration gaps is sent back; mergeable files tie no PRs together; cards-distill test rename.
- main red 0b51fde6: wifiradios NEXT names a real command; find e2e on a fresh clone has no traceback.
- fk gh / fk ci now: read-only GitHub sitrep (runners used/free per OS, queue, PRs, last hour, verdict; sitrep section).
- 1105 who admin toolkit.
- fresh install: the fk menu skips a plain sentence for a command this install lacks, never a traceback.
- fk gh pr / fk gh log: one verdict per PR, why a check failed (first error, failing tests, known cause).
- fk gh core: one cached reader, rate ledger, every repository you can push to.
- fk gh runs / branches / --since 48h/7d: queue wait per system, main red to green, branches left over.
- fk gh rerun / update / close: proof-only actions, once per head, logged.
- fk gh merge: rules line, router hint for hand-made GitHub reads, CI board main runs through the core, a red rollup past 100 checks is never GREEN, throttling audit (docs/GITHUB-HARNESS.md 8).
- Main runs never cancel each other (own concurrency group per main/tag/schedule run).
- sync --apply takes the newest commit whose required checks are green, however deep.
- zero send to a busy session queues the note, never forks a second worker.
- Actions cache under 10 GB: pip cache keyed on the dependencies, only main saves; fk gh cache (size per key family, logged prune of what no workflow makes); cache line in fk gh.
- Hook timing test measures best of 3.
- 1183 inbox decisions test width pin.
- 1140 thermal budget (defer new jobs while hot).
- fk gh cache line shows the busiest repositories, not the first three by name.
- GITHUB-HARNESS part 2 status: shard budget kept 16+16 with numbers, cache before/after.
- Hook timing test measures best of 3 runs: runner noise no longer reds PRs.
- fk what/fk man reachability test builds the index once (was 2+ min, crashed its CI worker).
- 1153 long-horizon timer audit.
- 1135 status and find menu (findings 1-26).
- 1154 domain harness for every card + wifi-radios.
- 1194 card domain() cached per process.
- peers send reaches checked-in sessions by bare id, claude:ID or local_ID through the zero send path; honest miss message with a fallback.
- main red fix: dispatch watchdog no longer kills a later test's git (exit 15), cookbook test stops writing into the repo, triage names the right cause.
- Main red: a leftover dispatch watchdog in one test killed the next tests git (exit 15); cookbook test stops writing into the checkout; triage stops naming passed tests as the cause.
- Test leak guard: every test fails if it leaves a thread, child process, env var, cwd or signal handler behind; triage family "leftover from another test"; METHODS entry.
- fk undo group 8: sync --apply, installed and network-connect journaled with real inverses.
- fk undo group 9: agents/sessions/tasks marked cannot-be-undone with reasons; strikes unpark and antigravity-harness revive as real inverses.
- main green again after the leak guard: 29 leaking tests fixed at the source (env, threads, timers, child processes), triage names a leak before registry drift, a change to tests/conftest.py or the leak guard runs the whole suite in its PR; the leak guard rationale waits in docs/rationale-pending until it has a card.
- GitHub "require branches up to date" off in every repo by standing owner decision; gh-doctor applies it without an inbox item; templates default off.
- GitHub profile on install/upgrade: full audit of every GitHub setting (YAML with long-horizon verdicts, `fk github audit`), a new user's first install shows ONE plain choice screen, the saved choice is applied to every repo; unattended with no choice files one inbox item.
- Main red after the leak guard: tests restore env, threads and children; triage names a leak first; conftest/leakguard changes run the whole suite in the PR.
- fk undo groups 12-13 (anchor, marks record, assignment sources, citations, rule files) journaled.
- fk undo groups 10, 11, 14 (goal inverse, inbox add, keep-both, blast-radius, Office scrub, skill lists, locale repair).
- Heavy jobs switch Gorilla TPFanControl to Compile mode and back; governor lowers the cap before it pauses (pause only at 90 C or a fan fault); a pause never fails a timed step.
- fk undo complete: groups 15-18 + second pass (tidy, hog relaunch, costguard, night-pack disarm, videokit, gorilla-audit journaled); baseline empty, CI ratchet complete.
- Archive gates honor fk override archive-gate; sitrep after compaction counts; archiver own checked sitrep counts; router knows newer verbs.
- GitHub speed profile on install/upgrade + full settings audit.
- Every archive refusal ends with the fk override archive-gate line.
- Installed Fieldkit copy follows main by itself after green merges (hooks were a day stale).
- Rental inventory skill rename + purpose + profile close.
- One home per project (cookbook entry names its tools; no tool in two homes).
- Red-main fix job and stall alarm can start at all.
- Pull request checks use at most 8 shards per system.
- A free job slot is filled with master plan rows; a refused row waits a day, never dropped.
- The GitHub speed profile never requires checks that pull requests do not report.
- Main green again: rationale and undo marks for exam cards.
- A finished headless job is never marked "died" (exit 0 + done line).
- Workers never reach the owner: question tools route to Zero.
- F1 audit leaves out backups, vaults, third-party; F5 each project's harness runs; F6 tool overlaps.

### Code changes

| Change | Pull requests | Commit in main |
|---|---|---|
| Keeper never starts model jobs in a loop | 934 | 8b881868 |
| Terminals in use are never closed | 930 | 9b6c1668 |
| LONG HORIZON rule: idle is not dead | 1079 | eceb42b5 |
| Zero seat never taken for idleness | 1080 | 1d9e3579 |
| End-of-turn next-order hook | 1075 | e8d0afff |
| GitHub merges natively, dispatcher off, settings profiles | 1086 | 435186a5 |
| Hooks quiet, caps enforced (unhobbling 1) | 1090 | a1412578 |
| Router refuses only boundary crossings (unhobbling 2) | 1095 | 085c59c8 |
| `fk who / crashed / locks / memory / talkers`, exam RAM guard | 1105 | da6538cd |
| `fk override GATE --why` for workflow gates: one logged pass, one repair per gate, abuse brake; hard lines never | 1122, 433 | 68cef88e |
| Bake-in of 12-08..12-11: Long Horizon profile never strict, ship doctor for any account, wintweak light keeps WerSvc, signatures for strict / LM Studio JIT / Explorer kills, `models allow --help` not a model name; docs/LESSONS-2026-12.md | 1118 | 939fb338 |
| Inbox 415: Antigravity sandbox uses a non-editable wheel | 1123 | a9eecdb8 |
| Inbox 433: red main warns instead of refusing pushes | 1122 | 68cef88e |
| --override for workflow gates + repair ledger | 1122 | 68cef88e |
| Default console = Windows Terminal | 1120 | eea2779a |
| Plain decision screen: numbered choices, Enter = recommended, jargon refused | 1126 | cefef415 |
| E8/E9 live results in the plan rows | 1127, 1128 | 11812734, 2788f0c4 |
| next-order offers plan rows only to pool sessions | 1129 | f67774e9 |
| Security log 1 GB via `fieldkit who setup` (preview, undo, one UAC) | 1105 | da6538cd |
| CPU/heat emergency (capture hook limit, hookd cache, dispatch tick off, anchor lock limit, thermal budget on job start) | 1134, 1136, 1137, 1139, 1140, 1147 | 511f09db, 7f654981 |
| install fault 1: wheel carries package data (cmdtree.json), no traceback | 1130 | 0d7eb3a8 |
| install faults 2-6: patch next to git, end with the menu command, less text, CI e2e, says what Fieldkit is | 1132 | 0e03cbdb |
| E10 status: fk status leads to sitrep + plan % block | 1133 | 7e5e7f7a |
| E10 menu: Show it now, plain help, sitrep gather with 25 s per-source limit | 1135 | 22bbf79a |
| install fault 7: one summary screen, one Y/n/d, detect existing deps | 1150 | 11a6a1be |
| One vision and philosophy document (PHILOSOPHY.md, VISION.md, cookbook check); carries 1049, 1099 | 1124, 1138 | b33e4cec |
| winonly baseline: the `cmd` argv site is keyed on `_main` (every PR that ran the winonly test was red) | 1146 | 0f7a58db |
| One job runs once (job lease, one writer per worktree), one wake per session; task rationale in 3 sentences | 1141, 1057 | 1c12ef04, dec8f66b |
| keeper: a queued CI run is never cancelled as stuck; in-progress after 90 min | 1151 | fd2fc699 |
| core rule LONG HORIZON: every project, every change; no kill/cancel/takeover on time alone | 1152 | dbfc2378 |
| heat 6-10: kill-on-close, incremental privacy scan, below-normal priority, dupes asks where | 1147 | f60d5860 |
| cost guard: no wake or send past the spend limit; cold-wake gate in the tool router | 1058 | b235a0f9 |
| held rationales fixed | 1071 | 1e8527ac |
| domain harness cards + kit nettriage fix | 1154, 1117 | 3f3f65d3 |
| fast path G3/G4: generated files no longer committed, ci_e2e select | 1155, 1089 | c5cce12e, f58d393c |
| stage G router rows (explore on haiku, verdict spawn rewrite) | 1119 | 56583123, 6873fc15 |
| mandate auto inbox: hard-line items by mandate | 1092 | 11e84008, 99d7d5be |
| delete a worktree that is on GitHub safely (w3) | 1148 | 7f08eb8b, aaef8661 |
| first run after a clone: the generated-files notice only on a terminal, so --json readers and e2e stay pure | 1159 | 3c31b6fe |
| stage G rows 2 | 1149 | 58773ef2, caec4576 |
| flaky list and stall alarm (keeper) | 1074 | 152c47f9, bde6434a |
| integration fix: a PR with integration gaps is sent back; mergeable files tie no PRs together; cards-distill test rename | 1094 | 0b51fde6, f3939e2d |
| main red 0b51fde6: wifiradios NEXT names a real command; find e2e on a fresh clone has no traceback | 1161 | eb14fca7 |
| fk gh / fk ci now: read-only GitHub sitrep (runners used/free per OS, queue, PRs, last hour, verdict; sitrep section) | 1163 | 8e50fe68 |
| 1105 who admin toolkit | - | da6538cd |
| fresh install: the fk menu skips a plain sentence for a command this install lacks, never a traceback | 1166 | ac98bea0 |
| fk gh pr / fk gh log: one verdict per PR, why a check failed (first error, failing tests, known cause) | 1164 | 9d85f174, a48a9a48 |
| fk gh core: one cached reader, rate ledger, every repository you can push to | 1165 | 8ae58591, b9f763c7 |
| fk gh runs / branches / --since 48h/7d: queue wait per system, main red to green, branches left over | 1167 | 3030fefb, a5b6378b |
| fk gh rerun / update / close: proof-only actions, once per head, logged | 1168 | 5cb609e9 |
| fk gh merge: rules line, router hint for hand-made GitHub reads, CI board main runs through the core, a red rollup past 100 checks is never GREEN, throttling audit (docs/GITHUB-HARNESS.md 8) | 1169 | c3adde98 |
| Main runs never cancel each other (own concurrency group per main/tag/schedule run) | 1175 | a38c67ca |
| sync --apply takes the newest commit whose required checks are green, however deep | 1176 | bf3a1b60 |
| zero send to a busy session queues the note, never forks a second worker | 1177 | ec3c4cc7 |
| Actions cache under 10 GB: pip cache keyed on the dependencies, only main saves; fk gh cache (size per key family, logged prune of what no workflow makes); cache line in fk gh | 1178 | ffa2ec4f |
| Hook timing test measures best of 3 | 1195 | 8a39c611 |
| 1183 inbox decisions test width pin | - | 650e042f |
| 1140 thermal budget (defer new jobs while hot) | - | 511f09db |
| fk gh cache line shows the busiest repositories, not the first three by name | 1187 | 1ac58c8b |
| GITHUB-HARNESS part 2 status: shard budget kept 16+16 with numbers, cache before/after | 1186 | 10a77ddd |
| Hook timing test measures best of 3 runs: runner noise no longer reds PRs | 1184 | 9407c3e5 |
| fk what/fk man reachability test builds the index once (was 2+ min, crashed its CI worker) | 1188 | cf6f9403 |
| 1153 long-horizon timer audit | - | 5b64e46f |
| 1135 status and find menu (findings 1-26) | - | 22bbf79a |
| 1154 domain harness for every card + wifi-radios | - | 3f3f65d3 |
| 1194 card domain() cached per process | - | 90df89f2 |
| peers send reaches checked-in sessions by bare id, claude:ID or local_ID through the zero send path; honest miss message with a fallback | 1195 | 8a39c611 |
| main red fix: dispatch watchdog no longer kills a later test's git (exit 15), cookbook test stops writing into the repo, triage names the right cause | 1197 | ed8c2661 |
| Main red: a leftover dispatch watchdog in one test killed the next tests git (exit 15); cookbook test stops writing into the checkout; triage stops naming passed tests as the cause | 1197 | ed8c2661 |
| Test leak guard: every test fails if it leaves a thread, child process, env var, cwd or signal handler behind; triage family "leftover from another test"; METHODS entry | 1199 | 6fdabfad |
| fk undo group 8: sync --apply, installed and network-connect journaled with real inverses | 1201 | 0886b455, c9c658c8 |
| fk undo group 9: agents/sessions/tasks marked cannot-be-undone with reasons; strikes unpark and antigravity-harness revive as real inverses | 1203 | 76617a32, d7c7141b |
| main green again after the leak guard: 29 leaking tests fixed at the source (env, threads, timers, child processes), triage names a leak before registry drift, a change to tests/conftest.py or the leak guard runs the whole suite in its PR; the leak guard rationale waits in docs/rationale-pending until it has a card | 1206 | aea2b0bb |
| GitHub "require branches up to date" off in every repo by standing owner decision; gh-doctor applies it without an inbox item; templates default off | 1212 | a93ab319 |
| GitHub profile on install/upgrade: full audit of every GitHub setting (YAML with long-horizon verdicts, `fk github audit`), a new user's first install shows ONE plain choice screen, the saved choice is applied to every repo; unattended with no choice files one inbox item | 1216, 1218, 453 | 917a6ba7, b99df8e4 |
| Main red after the leak guard: tests restore env, threads and children; triage names a leak first; conftest/leakguard changes run the whole suite in the PR | 1206 | aea2b0bb |
| fk undo groups 12-13 (anchor, marks record, assignment sources, citations, rule files) journaled | 1207, 1209 | 367ff730, 694138f4 |
| fk undo groups 10, 11, 14 (goal inverse, inbox add, keep-both, blast-radius, Office scrub, skill lists, locale repair) | 1204, 1205, 1211 | 20f040a8, c8da7bc3 |
| Heavy jobs switch Gorilla TPFanControl to Compile mode and back; governor lowers the cap before it pauses (pause only at 90 C or a fan fault); a pause never fails a timed step | 1220 | 8cf33496 |
| fk undo complete: groups 15-18 + second pass (tidy, hog relaunch, costguard, night-pack disarm, videokit, gorilla-audit journaled); baseline empty, CI ratchet complete | 1213, 1217 | 18b90381, 676d4f66 |
| Archive gates honor fk override archive-gate; sitrep after compaction counts; archiver own checked sitrep counts; router knows newer verbs | 1219 | f1ba2e91 |
| GitHub speed profile on install/upgrade + full settings audit | 1218 | 917a6ba7 |
| Every archive refusal ends with the fk override archive-gate line | 1221 | 53509d61 |
| Installed Fieldkit copy follows main by itself after green merges (hooks were a day stale) | 1222 | 5026bc40 |
| Rental inventory skill rename + purpose + profile close | 1208 | 0f3fe315 |
| One home per project (cookbook entry names its tools; no tool in two homes) | 1223 | 629095f2 |
| Red-main fix job and stall alarm can start at all | 1246 | 3ae04aaf |
| Pull request checks use at most 8 shards per system | 1247 | dbae6390 |
| A free job slot is filled with master plan rows; a refused row waits a day, never dropped | 1249 | e25c72ce |
| The GitHub speed profile never requires checks that pull requests do not report | 1255 | d31ac674 |
| Main green again: rationale and undo marks for exam cards | 1245 | e459ce84, f7b9b169 |
| A finished headless job is never marked "died" (exit 0 + done line) | 1254 | 857eeee8, 9b189ebe |
| Workers never reach the owner: question tools route to Zero | 1240 | 3bafb580, f74a02e8 |
| F1 audit leaves out backups, vaults, third-party; F5 each project's harness runs; F6 tool overlaps | 1236, 1239, 1238 | 5b508dab, 76d93fe8 |


### Changes merged 13 to 19 December 2026 (551 pull requests)

| Pull request | Merged | Title |
|---|---|---|
| 1202 | 2026-12-13 | find menu: no dead ends; a build recipe is read as plain steps; walk test over the whole menu |
| 1228 | 2026-12-13 | emerge: tests: ci stages trust the commit's GitHub CI instead of repeating the suite locally (W3) |
| 1231 | 2026-12-13 | fix/w3 ci stall not slow |
| 1241 | 2026-12-13 | feat/g9 19 estate lessons |
| 1242 | 2026-12-13 | feat/g9 21 brain xml |
| 1243 | 2026-12-13 | Heat budget: temperature alone decides; a refused start is saved and started by the keeper, never dropped (I-94) |
| 1244 | 2026-12-13 | fix/limits drop work |
| 1250 | 2026-12-13 | P59: one GitHub runner-limit source, fk gh limits, saturation probe |
| 1251 | 2026-12-13 | main green: rationale and undo marks for the docs and exam cards, a queue card (e2e, skill) for the slot-fill rationale, card debt list mended |
| 1256 | 2026-12-13 | feat/g12 10 findings loop |
| 1257 | 2026-12-13 | G11.12: macOS end-to-end run for the LM Studio preset tuner |
| 1258 | 2026-12-13 | Give every subcommand one help line and refuse one without it (G8.8d) |
| 1259 | 2026-12-13 | G11.6/7/16/18: late reports and unnamed jobs are findings, fan-out refusal names the target station, interruption cause logged |
| 1260 | 2026-12-13 | Pick the program suffix on Windows by itself (plan row F5) |
| 1261 | 2026-12-13 | G11.2: a watchdog page is filed in the owner inbox once per lapsed lease |
| 1262 | 2026-12-13 | fk gh findings: hidden roadblocks found (cost per day, fix) and a workflow scan that catches them again (P59) |
| 1263 | 2026-12-13 | Draft the v0.10.31 release notes and the list of what still blocks the tag (G7.6) |
| 1264 | 2026-12-13 | ci: main pushes of the full suite share one queue, so merges are tested in batches; mainred names the range |
| 1265 | 2026-12-13 | feat/g12 2 kpi |
| 1266 | 2026-12-13 | P59 GitHub repairs under the signed approval |
| 1267 | 2026-12-13 | fk gh: one account total, a peak from job times, FULL and STALL verdicts |
| 1268 | 2026-12-13 | feat/g11 20 chain |
| 1269 | 2026-12-13 | feat/g12 3 utilisation |
| 1270 | 2026-12-13 | ci: shards balance on the records that exist (median for new files), merged from every run; plan shows spread (P59) |
| 1271 | 2026-12-13 | ci: PR shards fail fast; main, tags and the gate run every shard (inbox 465) |
| 1272 | 2026-12-13 | costguard: a warm session may be woken up to 400k tokens; cold stays at 100k (owner yes, inbox 470) |
| 1273 | 2026-12-13 | ci rationale: how_it_works back to 3 sentences (main red since 2af86b11) |
| 1274 | 2026-12-13 | brain rationale: how_it_works back to 3 sentences (main red) |
| 1275 | 2026-12-13 | testcost: a changed explanation card always runs the card rules (also: rows add tests, never replace) |
| 1276 | 2026-12-13 | G11.2: a seat change pushed over the cable is acked by the listener; past the deadline it is pushed again and reported |
| 1277 | 2026-12-13 | G11.2: a rotated pairing key keeps the old one for verifying lines signed before |
| 1278 | 2026-12-13 | main green: ci_now e2e expects the FULL verdict of the account total |
| 1279 | 2026-12-13 | e2e: queue.py shadowed the stdlib queue module (main red on macOS); renamed fk_queue.py + a guard |
| 1280 | 2026-12-13 | G11.2: the PACE comms ladder (cable, SSH, the signed log, the owner inbox) |
| 1281 | 2026-12-13 | G11.2: health names heat, a lost model login and a usage limit |
| 1282 | 2026-12-13 | Single-tool repositories live in Documents/Gorilla.Toolbox: ${TOOLBOX} variable |
| 1283 | 2026-12-13 | G11.2: Zero ledger and open jobs replicate to the other computer and are merged on takeover |
| 1284 | 2026-12-13 | G11.2: the witness file on the SSH-only device gives the third vote of the failover quorum |
| 1285 | 2026-12-13 | testmap: any code change runs the repository-wide lints (counsel, next lines, one start) |
| 1286 | 2026-12-13 | models bench e2e: the macOS runner may lack the RAM for a small model; assert that measured reason |
| 1287 | 2026-12-13 | PACE: name the ladder function ladder(), not rungs(), so the counsel lint passes on main |
| 1288 | 2026-12-13 | feat/w3 inbox explain |
| 1289 | 2026-12-13 | ship release: read the version of Rust and Node projects too (Cargo.toml, package.json), not only Python |
| 1290 | 2026-12-13 | release verify: read a bare SHA256SUMS too (Rust tool releases), not only SHA256SUMS-<tag>.txt |
| 1291 | 2026-12-13 | test: dual_track release render survives a cp1252 pipe (fix in dual-track-doc-generator PR 4) |
| 1292 | 2026-12-13 | brain tools: give every subcommand a help line (main was red) |
| 1293 | 2026-12-13 | P23: every red-main cause is a library entry and a gate; a main-red fix without a signature is refused; the review names the top three causes |
| 1294 | 2026-12-13 | Plan rows P102-P121: the 20 ideas the owner accepted at the 2026-12-13 review |
| 1295 | 2026-12-13 | P59: tool cost class (quick/slow/heavy) in card data; gorilla-audit prints walk progress |
| 1296 | 2026-12-13 | gh speed: the Free and Pro runner limits come from limits.yaml |
| 1297 | 2026-12-13 | Brief lint: a row file in docs/plan/rows is a plan row (G4) |
| 1298 | 2026-12-13 | timers: add the CI stall watcher to the inventory (main was red) |
| 1299 | 2026-12-13 | hook: psutil, urllib and sqlite3 load lazily, the PreToolUse room step sheds ~40 ms (R7) |
| 1300 | 2026-12-13 | P102: done, the fix is on main (b2f0b841: peak from job times, FULL and STALL verdicts) |
| 1301 | 2026-12-13 | mandate: both owner-wide drafts keep Gorilla.Web, which the signed copy covers, so a renew from a draft drops no repo |
| 1302 | 2026-12-13 | unread ledger: retire open notes whose owner station is proven gone (P104) |
| 1303 | 2026-12-13 | gh supersede: cancel a queued main run a newer main run contains, on proof, logged (P105, I-100) |
| 1304 | 2026-12-13 | ship doctor: a required check name nothing reports is said (exit 3), never added, its removal offered to the owner |
| 1305 | 2026-12-13 | P108: session-choice gate splits commands outside quotes, so --again WHY with ; && / keeps later flags |
| 1306 | 2026-12-13 | routing: multi mode runs 6 jobs at once (owner 2026-12-13, was 3) |
| 1307 | 2026-12-13 | P108: row done (PR 1305) |
| 1308 | 2026-12-13 | P105: done, the fix is on main (PR 1303) |
| 1309 | 2026-12-13 | P103: the two hook layers of one message share its override pass |
| 1310 | 2026-12-13 | fix/main e7be2863 |
| 1311 | 2026-12-13 | P107: seat title guard tells Zero to restore a lost title each turn |
| 1312 | 2026-12-13 | P103: row done, the fix is on main (PR 1309) |
| 1313 | 2026-12-13 | archive gate: the owner's archive order typed in this turn passes, logged (owner 2026-12-13) |
| 1314 | 2026-12-13 | P109: sitrep state write passes its own check |
| 1315 | 2026-12-13 | P110 done: refused starts are saved and started by the keeper (8e0d5867, bdc7e9d3) |
| 1316 | 2026-12-13 | fk progress counts row files and the master plan (P59) |
| 1317 | 2026-12-13 | P111: test that one fanout pass opens both hook layers (fix was P103); row done |
| 1318 | 2026-12-13 | P112: keeper wakes Zero again every hour while slots sit empty with open rows; failed note retried |
| 1319 | 2026-12-13 | fix/main c1ecb67d |
| 1320 | 2026-12-13 | P113: test that the archive-gate group pass lifts the real sitrep refusal; mutation; row |
| 1321 | 2026-12-13 | fix/p114 stale tree verb |
| 1322 | 2026-12-13 | P115: test the sitrep gate reads a report shown after a compaction (fix 21efc497 already on main) |
| 1323 | 2026-12-13 | P116: peers unread lists each note once; Zero role backlog never blocks an archive (I-88) |
| 1324 | 2026-12-13 | P117: job windows are hidden by default (FIELDKIT_JOB_WINDOWS=visible to watch) |
| 1325 | 2026-12-13 | P119: row done, fix already on main (253c5872) |
| 1326 | 2026-12-14 | harvest: event schema, one YAML file per agent, and discovery of every store |
| 1327 | 2026-12-13 | fix main-c850bf00: two timing flakes (capture hook budget in test, zero hook wall bar 250 ms) |
| 1328 | 2026-12-13 | fix/p120 merged pr report |
| 1329 | 2026-12-13 | P121: row done (Gorilla.Opencode PR 277) |
| 1330 | 2026-12-13 | P118: row done (fix 667c2cbe); mutation proves the standing decision is not an inbox hardline |
| 1331 | 2026-12-13 | G13.13: duplicate plan row ids fail a check (planrows.check_plans, plan rows --dups); renumber G11.39 clash to G11.46 |
| 1332 | 2026-12-13 | G13.12: keeper rule stale_checkout: fast-forward a stale checkout to green main, tell Zero once if it stays stale (test + mutation plan) |
| 1333 | 2026-12-13 | fix main red 990bc886: ci-capture-hook-budget-flake gate names a real test file |
| 1334 | 2026-12-13 | Job windows start hidden and never take the foreground (owner 2026-12-13: windows flooded the desktop) |
| 1335 | 2026-12-13 | P106: screen guard refuses computer-use unless the owner-away flag is set; room logs it |
| 1336 | 2026-12-13 | feat/p59 fk update |
| 1337 | 2026-12-13 | P115, P117: row states name their merged fixes |
| 1338 | 2026-12-13 | feat/g12 9 runner threat model |
| 1339 | 2026-12-13 | G13.9: head chains keep the guard, size find --depth, a STOP writes the goal report |
| 1340 | 2026-12-13 | G13.6: ship jobs log every stage change; fk gh findings --ship-jobs shows merged, median time, stuck (F22) |
| 1341 | 2026-12-13 | feat/g13 10 when why elapsed second opinion |
| 1342 | 2026-12-13 | G12.1: triage no longer names a test failure a refused ship for printing the approval variable |
| 1343 | 2026-12-13 | G12.1: pre-commit checks the rationale rules, so a 4-sentence card is not found red in CI |
| 1344 | 2026-12-13 | G12.1: durations job skips (warning) instead of going red when the API budget is used up |
| 1345 | 2026-12-13 | G9.18: document the uk-data decision (licence, data stays local); G9.19-G9.21 already on main |
| 1346 | 2026-12-13 | P59: test PARKED/NOTED/OWNER rows skipped, one start per tick (slot_fill already on main: c3ee2f47, ad9cd82d, 9f93b365) |
| 1347 | 2026-12-13 | Close stale rows P32, P33, P36 with their merged commits; test for P36 merge-of-main judging (P32, P33, P36) |
| 1348 | 2026-12-13 | P59: stage G rows G1.2b, G1.6, G1.7 are DONE in Gorilla.Opencode main (PR 232, 234, 235) |
| 1350 | 2026-12-13 | P59: start admit and ledger write under one lock (job cap never passed), audit prints a ceiling not an answer, five findings closed with their commits |
| 1351 | 2026-12-13 | P59: one blank template writes every file a new command needs (fk integrate new; 2-rationale and 3-undo surfaces) |
| 1352 | 2026-12-13 | P59: goal._rj retries a transient Windows read error (heartbeat test read None); triage signature |
| 1353 | 2026-12-13 | F4: keeper rule combo_guard updates a green PR whose files main changed since its CI, so CI tests the combination before the merge |
| 1355 | 2026-12-14 | G7.5: findings from the two screenshots found, three not found |
| 1356 | 2026-12-13 | P59: anchor.Lock retries PermissionError (Windows delete pending) so parallel starts record their refusals; triage signature |
| 1357 | 2026-12-13 | P59: keeper fills every free slot in one pass (slot_fill and waiting_start loop under admit, a few seconds apart); tests |
| 1358 | 2026-12-13 | P57 P58: close F4, F6, F7 with evidence; drop a stray conflict marker (P59) |
| 1359 | 2026-12-13 | P59: stage G rows G0.3, G0.4, G2.1 are DONE on main (commits quoted in the row files) |
| 1360 | 2026-12-13 | Close P31 with its merged commit (P31) |
| 1361 | 2026-12-13 | Close P34 with its merged commit (P34) |
| 1362 | 2026-12-13 | Close P35 with its merged commit (P35) |
| 1363 | 2026-12-14 | G8.1: the 22 public tools with unknown safety get a class (irreversible when they change things), and a test keeps it so |
| 1364 | 2026-12-13 | fix/main fcd4c3cc |
| 1365 | 2026-12-13 | G8.6: owner-only refusals of review and inbox break between words in a person's window. Sweep of find, fk, review, inbox, sitrep at 80 and 200 columns found the review refusal as one 189-column line. Open: Romanian results mix English titles; cum se foloseste finds who memory (G3.3). |
| 1366 | 2026-12-13 | P59: slot filler reads open rows from the one master plan and docs/plan/rows; a moved plan wakes Zero once; tests + mutations |
| 1367 | 2026-12-13 | P59: stage G rows G2.2, G2.3, G2.4 are DONE on Gorilla.Opencode main (commits quoted in the row files) |
| 1368 | 2026-12-13 | fix/p59 1349 |
| 1369 | 2026-12-13 | fix/main 19cc7333 |
| 1370 | 2026-12-13 | G8.5: screen sweep of Gorilla OpenCode at 80x24, 120x40, 200x50: 10 findings with pictures |
| 1371 | 2026-12-13 | Slot filler: a row file with no text keeps the master plan text, titles are never the bare id; queued briefs may name their plan |
| 1372 | 2026-12-13 | G9.8: fk windows lists the one windows harness; test pins its parts |
| 1373 | 2026-12-13 | Keeper lock is cleared on proof its owner is gone, never on age (P59) |
| 1374 | 2026-12-13 | G9.2 row DONE, G9.7 row: only the first published pack left |
| 1375 | 2026-12-13 | G10.4 d: keep the shard log as an artifact when a job is cancelled; G11.46 closed (f196f1f3) |
| 1376 | 2026-12-13 | G12.7: local GitHub corpus (fk gh docs) and cause-effect rules the audit applies to settings together |
| 1377 | 2026-12-13 | main red 000e4762: test_who waits for the agent's connection instead of racing it |
| 1378 | 2026-12-13 | Slot filler: an undotted master plan row (F5) is a plan id, so its start is not refused |
| 1379 | 2026-12-13 | Slot filler: one job takes up to 3 rows of one repo, one PR per row (keeper.yaml rows_per_job: 3x the PRs, same six sessions) |
| 1380 | 2026-12-13 | Fix main red: sampler test stubs the all-sockets reader; signature for the leak |
| 1381 | 2026-12-13 | F5: agy-tools re-run green with the recipe picking the suffix itself |
| 1382 | 2026-12-13 | G10.4 d: a test that the shard log is uploaded with if: always() |
| 1383 | 2026-12-13 | fix/g12 6 watchdog margin |
| 1384 | 2026-12-13 | G12.5: split a failed merge batch to one culprit merge (mainred bisect); only that one goes back |
| 1385 | 2026-12-13 | G12.10: a finding open over 24 h is the findings KPI alarm to Zero (never forgotten), method 83 |
| 1386 | 2026-12-13 | P53 plan: 66 rows set DONE from the master plan, so progress counts the real 27 open rows (one unified plan) |
| 1387 | 2026-12-13 | G13.3 F3.4: hookd stats count calls over 100 ms and the slowest, shown in the CPU line |
| 1388 | 2026-12-13 | Plan flip: a batch job's PR sets DONE only the rows its note says are done (ROWS: line); the others stay open |
| 1389 | 2026-12-13 | Slot filler: a retry brief carries a Try N section, so it is never refused as the same brief already done |
| 1390 | 2026-12-13 | Slot filler: a retry passes again=WHY, so the finished first job of the row does not refuse it as AlreadyDone |
| 1391 | 2026-12-13 | G13.7 P3: e2e fixtures for a shallow clone and a SHA-256 repository |
| 1392 | 2026-12-13 | G10.4 d: Windows shards trace handles and desktop objects per test into a log uploaded with always() |
| 1393 | 2026-12-13 | G11.32a, G11.32b: room doctor --apply also wires the ownercmd Stop hook and the tokens.trim PostToolUse hook |
| 1394 | 2026-12-13 | G11.32c: decided the hook switch and capture hooks stay opt-in; rows G11.32a-c set DONE |
| 1395 | 2026-12-14 | G13.7 P3: e2e fixture for a partial clone (blob:none) |
| 1396 | 2026-12-13 | G11.38: row stays OPEN with the reason |
| 1397 | 2026-12-13 | main red 87f0819f: the Stop hook names a swallowed error on stderr; signature for the failure |
| 1398 | 2026-12-14 | Spend guard: Gemini 4 Hydrogen and Neon are cheap, Carbon and Argon premium (real prices, owner 2026-12-14) |
| 1399 | 2026-12-14 | Keeper: one job takes up to 20 plan rows (owner 2026-12-14, was 3) |
| 1400 | 2026-12-14 | GitHub runner limit: owner decision, live peak 40 is the measurement, working limit 34 (no probe) |
| 1401 | 2026-12-14 | Model policy: Gemini 4 tiers follow real prices (Hydrogen/Neon worker, Carbon/Argon mid); test follows |
| 1402 | 2026-12-14 | Slot fill: few open rows are split over every free slot (up to 20 per job), never one job holding all (owner 2026-12-14) |
| 1403 | 2026-12-14 | Vision guard: fieldkit ideas vision-check (fk vision) warns when an idea works against the project goal (G12.6) |
| 1404 | 2026-12-14 | Real data audit: price table gets Fable/Mythos 5.2, Gemini 4 Carbon/Neon/Hydrogen, GPT-6.x; gpt-5.5 and gpt-5.6-sol prices fixed; gpt-5.5 is premium; worker guard allows Hydrogen/Neon, not Carbon/Argon (G10.5) |
| 1405 | 2026-12-14 | feat/project starter kit |
| 1406 | 2026-12-14 | Slot fill: a row of another repository starts its job in that checkout (projects/*/project.yaml), not in Fieldkit |
| 1407 | 2026-12-14 | Doors: remote agent doors (Marionette 2828, remote debugging 9222/9223, prefs, env) proven refused on the installed build (G14.3) |
| 1408 | 2026-12-14 | metrics: read the net log once per report (was read twice, ~17 s each) (G14.1) |
| 1409 | 2026-12-14 | fix/g14 4 avifenc pin |
| 1410 | 2026-12-14 | Archive guard on every agent: Antigravity archive refuses the Zero seat and a running conversation (G14.10) |
| 1411 | 2026-12-14 | feat/g11 32 portable fieldkit |
| 1412 | 2026-12-14 | G14.12 CRLF check as a preflight stage, release tag cloned by default; G14.9 similar-rule lint |
| 1413 | 2026-12-14 | ci_os_jobs: gorilla-firefox OS check names are checks (ubuntu-latest) and checks (windows-latest) |
| 1414 | 2026-12-14 | Rules DONE: any mistake found is fixed unasked in the source, with its hook, loop, skill or setting in the install, so first installs and updates get it (owner 2026-12-14) |
| 1415 | 2026-12-14 | Inbox: refuse one-system commands, record system, skip items made for another system, show plain sentence first (G11.45) |
| 1416 | 2026-12-14 | G14.29: fieldkit antigravity export with no ID saves the newest session to the Desktop; fk ag-export |
| 1417 | 2026-12-14 | fix/g14 18 guard commit deadlock |
| 1418 | 2026-12-14 | sitrep check: no plan codes or bare PR numbers shown to the owner (G11.45 memory slice) |
| 1419 | 2026-12-14 | keeper: a blocked job ending with a ROWS line is finished, not restarted (G11.45) |
| 1420 | 2026-12-14 | ship: required check names of an unlisted repository are read from its base and workflows (G11.45) |
| 1421 | 2026-12-14 | jobcard: row names also come from master plan 1 and docs/plan/rows (G11.45) |
| 1422 | 2026-12-14 | triage: agent-shell signatures for the 8 recurring tool errors found in six months of transcripts (G11.45) |
| 1423 | 2026-12-14 | merge-driver: sweep stale .merge_file_* copies, ignore them, report them (G11.45) |
| 1424 | 2026-12-14 | ship commit: own unique message file, shared scratch name flagged (G11.45) |
| 1425 | 2026-12-14 | G11.45: mutate recovers a file a killed run left mutated; signature fixes must name real commands |
| 1426 | 2026-12-14 | feat/g11 45 parity install |
| 1427 | 2026-12-14 | fieldkit rules sync --repos: shared files for every Gorilla repo (G11.45) |
| 1428 | 2026-12-14 | G11.45: recycle keeps job reports, roll call drops gone stations, findings exit 3 |
| 1429 | 2026-12-14 | G11.45: memory gaps 1-10 (reply language, US spelling, LEFT check, subscription billing, scale curve, eol and keyboard hints, Codex memories) |
| 1430 | 2026-12-14 | fix/main 93f7743c rate |
| 1431 | 2026-12-14 | HARNESS-PLAN P76: six months of fixes reach every install (owner 2026-12-14) |
| 1432 | 2026-12-14 | fix/g14 28 link sync repo |
| 1433 | 2026-12-14 | G15.3: memory gaps (reply language, US spelling, LEFT check, subscription billing, scale curve, eol and keyboard hints, Codex memories); the guard-file slice is parked |
| 1434 | 2026-12-14 | power: sleep, hibernate, hybrid-sleep, off and Wake-on-LAN wake (G14.36) |
| 1435 | 2026-12-14 | fix/g15 7 mutate recover live |
| 1436 | 2026-12-14 | feat/g11 45 ci bootstrap |
| 1437 | 2026-12-14 | inbox add refuses a read-only status command as the approved action (G11.45 fault 2, W8) |
| 1438 | 2026-12-14 | G14.47: the keeper asks git about a stopped job's worktree once, not at every tick |
| 1439 | 2026-12-14 | fix/g14 35 link power |
| 1440 | 2026-12-14 | G11.45: the required-checks bootstrap runs its doctor step with ship's own gh login |
| 1441 | 2026-12-14 | G14.64: a brief limited to its own faults is never leased a plan row |
| 1442 | 2026-12-14 | Hard line 3 reads plan row files: a new item kept as a row file opens it, a DONE row file closes it (owner approved, inbox) |
| 1443 | 2026-12-14 | fix/g14 63 report open |
| 1444 | 2026-12-14 | Rental inventory photos test: point at kits/rental_inventory_photos so it stops being skipped (G14.81) |
| 1445 | 2026-12-14 | G15.6: config stage builds host tools with the prefix map |
| 1446 | 2026-12-14 | fix/g14 65 powertoys |
| 1447 | 2026-12-14 | Rental inventory photos README: new name, who it is for, right test path (G14.80, G14.81) |
| 1448 | 2026-12-14 | fk gh log reads every page of a run's jobs so a big matrix run's failed jobs are found (G14.106) |
| 1449 | 2026-12-14 | One source of truth: one master plan per project (plan row P77, owner 2026-12-14) |
| 1450 | 2026-12-14 | fix/g14 104 status waiting |
| 1451 | 2026-12-14 | Plan row P78: model selection for jobs harness (owner 2026-12-14) |
| 1452 | 2026-12-14 | Mutate recover skips notes of a run still alive (owner approved, inbox) |
| 1453 | 2026-12-14 | Fix main red 38d5cc88: powertoys card harness is windows; add lesson |
| 1454 | 2026-12-14 | feat/p77 one master plan |
| 1455 | 2026-12-14 | feat/p78 model profiles |
| 1457 | 2026-12-14 | P77: new-project roadmap template carries the master-plan marker so its own gate is green |
| 1458 | 2026-12-14 | P77 done: the rows the Desktop copy gained since the import, row P77 closed |
| 1459 | 2026-12-14 | Inbox one-system check ignores words inside quoted arguments (G15.7) |
| 1460 | 2026-12-14 | Plan row P79: Fieldkit as one base system (owner 2026-12-14) |
| 1461 | 2026-12-14 | Master plan rows G15.8 (done) and G15.11 (base system, P79) adopted from the owner copy |
| 1462 | 2026-12-14 | P79 phase 1: base-system audit done, wave rows P79.1-P79.9 in the master plan |
| 1463 | 2026-12-14 | P51: fk audit loss runs the patch loss audit (every audit is a fk audit subcommand) |
| 1464 | 2026-12-14 | fk master adopt: an id clash never overwrites a row (P77) |
| 1465 | 2026-12-14 | P49 G2: a headless worker starts at low effort, never the CLI default |
| 1466 | 2026-12-14 | Dependency: tiktoken, so prompt-tokens and audits count tokens exactly instead of guessing chars/4 |
| 1467 | 2026-12-14 | feat/p79 wave2 check fold |
| 1468 | 2026-12-14 | feat/p79 software wave1 |
| 1469 | 2026-12-14 | fix/r9 callers timeout |
| 1470 | 2026-12-14 | P49 G3: a start_session coder needs effort low or medium |
| 1471 | 2026-12-14 | P52: test that every tool-router refusal keeps the one-line shape |
| 1472 | 2026-12-14 | P49 G1: Zero check-in warns when an Opus session runs above medium effort |
| 1473 | 2026-12-14 | Master plan: progress 2026-12-14 noon (P79 audit done, waves started, G15 slices, G14.3 done) |
| 1474 | 2026-12-14 | fix/main 88856d7e |
| 1475 | 2026-12-14 | plan/progress 2026 12 14 pm |
| 1477 | 2026-12-14 | models report --roles: share of allowed starts by role and model (P49) |
| 1478 | 2026-12-14 | P39: tests: the choice menu is measured on the other computer in both directions, never a local guess |
| 1479 | 2026-12-14 | P51: one man page for fk audit lists every audit subcommand |
| 1480 | 2026-12-14 | models report --roles: count Opus starts above medium effort (P49 target 0) |
| 1481 | 2026-12-14 | Keeper never starts a row twice: no 5-minute stop of a pass (Windows PT0S, systemd infinity) and an update rewrites an older timer; the try is saved before the start; the ledger remembers starts; atomic state file; a job scored for Fable degrades to Sonnet instead of parking 20 rows for a day |
| 1482 | 2026-12-14 | feat/g15 10 software actions |
| 1483 | 2026-12-14 | X9 (d): CI shard heartbeat names the last test line, so a frozen Windows runner still shows where it stopped |
| 1484 | 2026-12-14 | Keeper triage: each row gets its model and effort at the start (sonnet medium; opus medium when its own text is risky); a failed try climbs at once (sonnet high, then opus high), never a day per rung; no row is parked or dropped (4 tries, then once a day); up to 50 rows per job; a refused row waits an hour; a fable-scored job runs on opus under the owner's allow, else sonnet |
| 1485 | 2026-12-14 | Lessons from main red a7726766: a card input named on/off/yes/no reads as a YAML boolean (quote it); a mended card left in card_debt.yaml (run card_debt --write) |
| 1486 | 2026-12-14 | A command is read-only only when every statement reads and nothing writes a file: hard-line refusals of 'git log; ship push' or 'echo >> F' no longer open read-only defects that block a brief forever (DefectOpen held plan rows); old such defects stop blocking |
| 1487 | 2026-12-14 | g/optimistic maxwell a83f6d |
| 1488 | 2026-12-14 | Keeper: a plan row with no definition is never started (Zero is told which); a row brief says a big row gets its first stage in one PR, never skipped as too big |
| 1489 | 2026-12-14 | task status --json lists saved waiting jobs (G14.104) |
| 1490 | 2026-12-14 | fk gh log RUN: read every attempt, then cancelled jobs, when the latest attempt shows none failed (G14.106) |
| 1491 | 2026-12-14 | task status shows 'ran N of M min' for running jobs (G14.103) |
| 1492 | 2026-12-14 | fieldkit ship gaps (fk unreleased): every owned repo's latest release and the commits since, read only from the cached GitHub reader; replaces Zero's hand-read release-gaps table (G15.6) |
| 1493 | 2026-12-14 | G14.72: owner-command check accepts bare fieldkit/fk from any folder |
| 1494 | 2026-12-14 | fk sessions procs: every AI process on this machine by provider, headless/background/visible, who started it, spend (G14.109) |
| 1495 | 2026-12-14 | Antigravity side session uses the owner's chosen model before the parent's (G14.46) |
| 1496 | 2026-12-14 | Keeper triage by kind of task, from the scorecard: PR/GitHub and Python repair rows start on opus medium (81%/71% first try vs sonnet medium 58%/49%), read-and-report on sonnet low (89%); tests and docs stay sonnet medium |
| 1497 | 2026-12-14 | Scale-curve self-test: best of 3 on larger sizes, plus signature for the red log line (main red 14b21326) |
| 1498 | 2026-12-14 | G14.51: rustproof --bench times the Python hook, the Python thin client and the Rust client on the same calls (median, p95, max) |
| 1499 | 2026-12-14 | I-44 step 0: pycache audit --out keeps hook startup ms as JSON; CI uploads it per OS as the baseline (G14.44) |
| 1500 | 2026-12-14 | feat/capture scripts g14 108 |
| 1501 | 2026-12-14 | G14.42: frog-proof check: every fk plain line and top-level help is one short line (I-42; completion and guard lines already on main) |
| 1502 | 2026-12-14 | G14.14: fieldkit update names the per-user Gorilla OpenCode updater (no sudo, no gh) |
| 1503 | 2026-12-14 | zero checkin starts the background Fieldkit update for every agent (G14.45) |
| 1504 | 2026-12-14 | audit: every old audit card names its fk audit subcommand, with a test (G14.43 stage 1) |
| 1505 | 2026-12-14 | I-44 step 1 in CI: e2e-hookd builds the Rust hook client, proves its verdicts and keeps its ms per call as the baseline; rustproof --bench --out/--budget-ms (G14.44) |
| 1506 | 2026-12-14 | G14.54 (I-56 point 6): the mandate expiry warning comes 7 days ahead; a renewal defaults to 30 days |
| 1507 | 2026-12-14 | G14.102: DONE protocol steps 1-3 only when code changed; fk sessions protocol --no-code prints only clean-up and exit; when-and-why lines already in rules/why.yaml (G13.10) |
| 1508 | 2026-12-14 | G15.11 (P79 wave 3, first slice): parity-helpers and parity-installed fold into parity modes; old names stay aliases |
| 1509 | 2026-12-14 | Plan: 14 rows DONE from merged PRs 1490-1501 (NOT verified until released) |
| 1510 | 2026-12-14 | dispatch lock: more takeover retries on Windows (fixes red main d3bd99eb) |
| 1511 | 2026-12-14 | scorecard --cost: dollars per finished job, Sonnet first or Opus at once |
| 1512 | 2026-12-14 | watchdog test: date the test process early too, so psutil keeps the child (red on PRs 1476, 1479); triage signature |
| 1513 | 2026-12-14 | G14.105 stage 1: fk capture stores, one read-only map of every agent's session stores on this disk (Codex, Antigravity, Claude, Gemini, Kiro, Copilot, Qwen, Bob, OpenCode) from profiles.yaml, stat only; a missing agent is a row |
| 1514 | 2026-12-14 | P18 stage 5: python -m fieldkit X and fieldkit X are one recipe step (replays: test 5->8, release 5->7, sync 4->6, research 3->4) |
| 1515 | 2026-12-14 | Unread hook: read the app's session store once per retire pass (78 s -> seconds; PreToolUse hooks timed out and actions ran unchecked) |
| 1516 | 2026-12-14 | Plan: owner rows G15.12-G15.15 (calm voice every install, slow hook, real-money scorecard, main CI) + 4 rows DONE |
| 1517 | 2026-12-14 | G14.93: sitrep state write imports a README filled from its own template |
| 1519 | 2026-12-14 | P79 wave 7 stage 1: fk build and fk ff front doors for the build family |
| 1520 | 2026-12-14 | fix/g14 94 again flags |
| 1521 | 2026-12-14 | scorecard: real dollars per finished job lead the default run, for any user without the ledger |
| 1522 | 2026-12-14 | fix/g15 15 main ci flake |
| 1523 | 2026-12-14 | fix/p79 5 watchdog fold |
| 1524 | 2026-12-14 | fix/g15 15 main ci triage sync |
| 1526 | 2026-12-14 | g/hungry dubinsky ab3a75 |
| 1527 | 2026-12-14 | G7.5b: emerge re-runs a failed test stage once before the owner's inbox |
| 1529 | 2026-12-14 | fix/card debt after safety classes |
| 1530 | 2026-12-14 | P79.9 stage 1: command lines can declare platforms; bad ones fail, single-system hints are listed |
| 1531 | 2026-12-14 | fix/main 579ffa2e |
| 1532 | 2026-12-14 | P79.3 (wave 3, second slice): mandate-doctor, -renew, -receive and -prereqs fold into mandate modes; old names stay aliases |
| 1533 | 2026-12-14 | G14.97: fk gh counts a job busy only when a runner holds it |
| 1534 | 2026-12-14 | P79.4 (wave 4, first slice): tidy-status/prove/plan/run/verify fold into tidy modes; old names stay aliases (72 -> 67 cards) |
| 1535 | 2026-12-14 | Triage: every kind starts on sonnet medium by real $ per finished job (fk scorecard: $1.87 vs opus $10.45, retries included); rows G15.13/G15.14 done |
| 1536 | 2026-12-14 | P79.1: fk software verify and leftovers; --apply verifies after install/upgrade/uninstall |
| 1537 | 2026-12-14 | main red d1ce8aa8: title keyword lists are sets, not a powershell command line to the Windows-only gate |
| 1538 | 2026-12-14 | Plan: G15.16 release page explains every default in dual track (owner) |
| 1539 | 2026-12-14 | main red d8b4b536: find_plain lines for software verify and leftovers; a package cli.py change also runs test_desk_finder |
| 1540 | 2026-12-14 | fix/main software plain lines |
| 1541 | 2026-12-14 | fix/g15 15 main run wait |
| 1542 | 2026-12-14 | fk review printed nothing in a Windows console: launchers written for pythonw.exe |
| 1543 | 2026-12-14 | Rotation: one share-of-window rule for every agent; Antigravity compacts itself and is never locked for size |
| 1544 | 2026-12-14 | Plan: 4 fresh-install gaps as rows + 5 rows DONE; gaps rows --write puts ~ for the home folder |
| 1545 | 2026-12-14 | fk gaps sees a bare speech hook in every agent; the calm voice hook is shipped, not a gap |
| 1546 | 2026-12-14 | fix/g15 16 release defaults |
| 1547 | 2026-12-14 | fix/fk silent console |
| 1548 | 2026-12-14 | fix/p79 5 zero fold |
| 1549 | 2026-12-14 | fix/p79 6 sitrep state fold |
| 1550 | 2026-12-14 | sync: say why the CI walk stopped when a read fails below the tip |
| 1551 | 2026-12-14 | G14.32: opus starts at low effort; a failed try re-runs at high in a new job session (test_slotfill) |
| 1552 | 2026-12-14 | G14.33 stage 1: fixed read-only fleet probes update-status, git-status, file-read over the signed link (test_link_fleet) |
| 1553 | 2026-12-14 | G14.37: Antigravity rotates at the owner's 150k line into a visible /goal Carbon Medium successor |
| 1554 | 2026-12-14 | ship job: a published stage, proven by a public release that holds the merge commit (G14.39) |
| 1555 | 2026-12-14 | fix/g14 26 sensors windows |
| 1556 | 2026-12-14 | fix/g14 31 terminal font |
| 1557 | 2026-12-14 | fix/g14 36 power card |
| 1558 | 2026-12-14 | G14.27: every check-in (any agent) reports a deaf ear with the exact background relay-listen line; test_ear_at_checkin |
| 1559 | 2026-12-15 | Rules + vision: every tool FOUND, TESTED, the ONLY one (owner 2026-12-14); plan rows G15.17 tool check, G15.18 light hooks |
| 1560 | 2026-12-14 | Merge train: green PRs are tested once and merged together |
| 1561 | 2026-12-14 | g/who busy |
| 1562 | 2026-12-14 | Main red fixes: Rust hook proof replays a missed handshake; ci-wait --main takes a short sha |
| 1563 | 2026-12-14 | fix/g14 33 device keys |
| 1564 | 2026-12-14 | Inbox: say where a command goes - nothing to copy when a runs it, else every click to paste and run it (owner 2026-12-14) |
| 1565 | 2026-12-14 | P79.7 stage 2: pipeline-plan folds into pipeline plan mode; old name stays (test_pipeline_fold) |
| 1566 | 2026-12-14 | Plan: 9 rows DONE by their own merged PRs; G15.19 emergency: plan_flip marked 7 rows DONE by another row's PR (reverted) |
| 1567 | 2026-12-14 | g/youthful carson 509260 |
| 1568 | 2026-12-14 | Plan: G14.37 DONE by PR 1553 |
| 1569 | 2026-12-14 | fk queue: --help, refuse an option as a brief (add -h queued '-h'), --first puts an emergency at the front |
| 1570 | 2026-12-14 | G15.19: plan_flip closes a row only when the merged PR names it as a whole word |
| 1571 | 2026-12-14 | G15.18 follow-up: the upgrade reaches an installed copy that is itself a worktree, and keeps the hooks' chosen copy |
| 1573 | 2026-12-14 | Antigravity archive guard fails closed and reads server facts only |
| 1576 | 2026-12-14 | G15.18 fix: an update never writes a hook that names a missing file or moves one that works, and heals one that does; spool appends locked |
| 1577 | 2026-12-14 | batch batch-20261214-2326: 1 PRs |
| 1578 | 2026-12-15 | G14.30: the ask-first line says to cooperate once the other session confirms (inbox 506 owner-approved, PLAN ITEM P59) |
| 1579 | 2026-12-15 | G15.20: the keeper rechecks rows it closed while the plan says open; SLOTS IDLE counts by reason |
| 1581 | 2026-12-14 | batch run: an --only selection naming no open PR never reads or closes the live batch |
| 1584 | 2026-12-15 | prepare: Linux-only job skipped as not-this-platform; 27 rows died 4x at the start gate |
| 1587 | 2026-12-15 | batch batch-20261215-0006: 2 PRs |
| 1591 | 2026-12-15 | batch batch-20261215-0022: 2 PRs |
| 1592 | 2026-12-15 | fix/g15 21 part pr and queue retry |
| 1593 | 2026-12-15 | batch batch-20261215-0036: 2 PRs |
| 1595 | 2026-12-15 | batch batch-20261215-0052: 1 PRs |
| 1598 | 2026-12-15 | fix/plan verify closed 2 |
| 1599 | 2026-12-15 | batch batch-20261215-0131: 1 PRs |
| 1600 | 2026-12-15 | batch batch-20261215-0141: 1 PRs |
| 1601 | 2026-12-15 | G14.105: fk harvest read, stage B: claude-jsonl and codex-rollout files become events |
| 1603 | 2026-12-15 | batch batch-20261215-0211: 1 PRs |
| 1604 | 2026-12-15 | plan: P79 WAITING on its wave rows (the keeper kept writing a refused brief for the parent) |
| 1605 | 2026-12-15 | G15.22: installed commands read state from the live checkout (FIELDKIT_HOME), not package data |
| 1606 | 2026-12-15 | fix/main 7d59b434 |
| 1608 | 2026-12-15 | G15.23: installed fieldkit finds rules/ via the checkout; keeper runs git in the checkout |
| 1609 | 2026-12-15 | batch batch-20261215-0241: 1 PRs |
| 1611 | 2026-12-15 | fix/g15 24 capture rotate |
| 1612 | 2026-12-15 | batch batch-20261215-0256: 1 PRs |
| 1614 | 2026-12-15 | batch batch-20261215-0346: 1 PRs |
| 1615 | 2026-12-15 | G15.32: the plan-item lock accepts master-plan rows that have a row file (owner yes, inbox 513, 2026-12-15; proof in rules/proofs.yaml) |
| 1621 | 2026-12-15 | G15.35: the voice says Yo Gorilla again and names each session by its sidebar title, never an id |
| 1622 | 2026-12-15 | batch batch-20261215-0425: 2 PRs |
| 1625 | 2026-12-15 | batch batch-20261215-0447: 1 PRs |
| 1627 | 2026-12-15 | rules/g15 37 human and model ready |
| 1628 | 2026-12-15 | batch batch-20261215-0502: 1 PRs |
| 1630 | 2026-12-15 | feat/g15 36b bug report |
| 1631 | 2026-12-15 | G15.38: one source for principles, IMPROVE rule, fk rules show/profile, core files under size limit |
| 1633 | 2026-12-15 | batch batch-20261215-0557: 1 PRs |
| 1634 | 2026-12-15 | G15.35b: voice says the shortest line: half the name, machine only when remote, 60 characters |
| 1638 | 2026-12-19 | fix/g15 26 intent bridge |
| 1639 | 2026-12-15 | G15.34 stage 1: one shared output helper (fieldkit/readable.py); the pager highlights NEXT lines at a terminal, plain with NO_COLOR or a pipe |
| 1641 | 2026-12-15 | G15.25: stage 1, the plan for a tiny local model (stages, limits, privacy rule) |
| 1643 | 2026-12-15 | fix/main red six tests |
| 1644 | 2026-12-15 | G15.30 stage 1: every inbox item is one numbered, coloured message: what to press first, how, who, why, words |
| 1645 | 2026-12-15 | keeper: the brief's short line is cut at a word, never inside a command (row G15.17 refused for '(fieldkit in') |
| 1646 | 2026-12-15 | G15.38 slice 2: merge-the-parts and three more principles; brief lint warns on a new tool without overlaps |
| 1647 | 2026-12-15 | G15.31: inbox add checks the command against the command tree and the plan; the review never runs the review |
| 1648 | 2026-12-15 | fix/planids read origin main |
| 1649 | 2026-12-16 | G15.30 stage 2: every fk review item is the numbered, coloured message (press first, how, what, where, if you do it) |
| 1650 | 2026-12-15 | feat/g15 39 session control |
| 1651 | 2026-12-15 | keeper rule master_copy: the owner's master plan copy is rewritten whenever the rows change (it went 3 h stale) |
| 1652 | 2026-12-15 | G15.32: the plan-item lock accepts master-plan rows that have a row file (owner yes, inbox 513, 2026-12-15; proof in rules/proofs.yaml) |
| 1653 | 2026-12-15 | fk queue retry: the request goes through a file the keeper applies under its lock (a tick's save erased 26 resets) |
| 1654 | 2026-12-15 | G15.33: row DONE, evidence f70a7378 and e32a0661 on main |
| 1655 | 2026-12-15 | rules: add test 6 (dual use) to core rules, VISION wording (G15.37) |
| 1656 | 2026-12-15 | HARD LINE 1: a job report, idea or link note that names a ship command is a note, not a publish (worker reports were refused) |
| 1657 | 2026-12-15 | integration check: surface 6-only fails a tool card sharing another card's entry (ONLY ONE, G15.17); baseline for 3 old pairs |
| 1658 | 2026-12-15 | keeper: a batch holds rows of one repository; a row given its tries back starts with --again (was refused AlreadyDone) |
| 1659 | 2026-12-16 | P29: migrate preflight rev=WORKTREE reads patches applied but not committed (Linux pipeline), runbook section 5 |
| 1660 | 2026-12-15 | P38: the name-rule mutation matched nothing since the batch-name change; point it at the current line |
| 1662 | 2026-12-16 | P37 stage 2: guards that a new job worktree is warmed (prepare first), the warm drops PYTHONDONTWRITEBYTECODE, and the bytecode .pth line stays |
| 1666 | 2026-12-15 | batch batch-20261215-0926: 2 PRs |
| 1669 | 2026-12-15 | fix/main 3d211eae |
| 1670 | 2026-12-15 | batch batch-20261215-0942: 2 PRs |
| 1674 | 2026-12-15 | fix/main red tinymodel doc |
| 1675 | 2026-12-15 | Plan: G14.105, G15.17, G15.31, G15.32, G15.37 DONE by their merged PRs; G15.25/G15.34 stage notes (keeper flips stuck in the local checkout) |
| 1677 | 2026-12-15 | fk wheel: a failed force-reinstall is tried once more and says why; it had left every session without fieldkit |
| 1679 | 2026-12-15 | fix/g15 19 plan flip ship |
| 1681 | 2026-12-15 | goal-cost: warn before /goal (every agent) with measured dollars from one data file; fk goal.cost prices a session by what started each turn |
| 1684 | 2026-12-15 | batch batch-20261215-1151: 5 PRs |
| 1686 | 2026-12-15 | batch batch-20261215-1201: 5 PRs |
| 1693 | 2026-12-15 | batch batch-20261215-1227: 4 PRs |
| 1696 | 2026-12-15 | batch batch-20261215-1245: 4 PRs |
| 1702 | 2026-12-15 | batch batch-20261215-1318: 6 PRs |
| 1706 | 2026-12-15 | batch batch-20261215-1346: 2 PRs |
| 1707 | 2026-12-15 | batch batch-20261215-1401: 2 PRs |
| 1712 | 2026-12-15 | batch batch-20261215-1456: 1 PRs |
| 1722 | 2026-12-15 | batch batch-20261215-1543: 5 PRs |
| 1724 | 2026-12-16 | G15.5: every verb's help text prints without a crash (history audit gap G4) |
| 1726 | 2026-12-15 | batch batch-20261215-1609: 2 PRs |
| 1728 | 2026-12-15 | batch batch-20261215-1633: 2 PRs |
| 1734 | 2026-12-15 | batch batch-20261215-1721: 3 PRs |
| 1736 | 2026-12-15 | batch batch-20261215-1736: 1 PRs |
| 1738 | 2026-12-15 | batch batch-20261215-2223: 1 PRs |
| 1743 | 2026-12-15 | batch batch-20261215-2324: 1 PRs |
| 1744 | 2026-12-16 | batch batch-20261215-2351: 1 PRs |
| 1745 | 2026-12-16 | Anti-sabotage core: manifesto, SABOTAGE rule, weaken gate (G15.41) |
| 1746 | 2026-12-16 | wheel install: a running fk.exe is renamed out of pip's way and always put back if pip wrote none; the failure shows pip's real error |
| 1750 | 2026-12-16 | batch batch-20261216-0017: 2 PRs |
| 1752 | 2026-12-16 | plan row G15.47: pre-filled reports for everyone in 7 languages (owner 2026-12-16) |
| 1754 | 2026-12-16 | main red: every test gets its own ship journal (an unfinished pr-send record leaked between ship tests) |
| 1756 | 2026-12-16 | fix/g14 96 screen guard |
| 1758 | 2026-12-16 | feat/g15 46 roadblock register |
| 1759 | 2026-12-16 | batch batch-20261216-0137: 3 PRs |
| 1761 | 2026-12-16 | feat/g15 47 prefilled reports |
| 1763 | 2026-12-16 | batch batch-20261216-0211: 3 PRs |
| 1765 | 2026-12-16 | Keeper reads the gap rows fk gaps writes, so each new gap becomes a started row (G15.2) |
| 1766 | 2026-12-16 | batch batch-20261216-0235: 1 PRs |
| 1767 | 2026-12-16 | G13.7 P2: gorilla-audit memory ceiling, one worker per GiB of recorded RAM |
| 1768 | 2026-12-16 | G15.3: sitrep check refuses early W10 and peer-job suggestions (memories w10-final-goal-not-now, work-on-l15-only) |
| 1769 | 2026-12-16 | Plan: G7.5 table row back to main (fixes PR 1753 red) |
| 1770 | 2026-12-16 | Keeper reads the gap rows fk gaps writes, so each new gap becomes a started row (G15.2) |
| 1773 | 2026-12-16 | G15.42: journal the fourth GitHub write (main landing) before sending; after a crash read GitHub first |
| 1774 | 2026-12-16 | G15.38 slice 5: four more universal principles (no-parking, test-commands-first, whole-history, milestone-aar) |
| 1775 | 2026-12-16 | G15.5 slice: fk warns when run from another checkout than the code it runs (audit gap G5) |
| 1777 | 2026-12-16 | plan: park E8, G13.3, G7.6 - jobs retried them 13 times on blockers no job can lift (Linux laptop off, freeze recurrence, owner-only publish) |
| 1778 | 2026-12-16 | slot filler: every open row state is startable, only parking words are not (20 of the oldest rows - PLANNED, PARTIAL, IN PROGRESS, BUILT, TEST - were never picked) |
| 1779 | 2026-12-16 | G14.32: verified DONE on main (c6194e0d, c21f150e, 712856e8) |
| 1780 | 2026-12-16 | G14.33: verified DONE on main (stages c580ce93, 324e4214, 574a10ce, e0c5c017) |
| 1782 | 2026-12-16 | G15.34 stage 4: Next: and next: lines are highlighted like NEXT: (same words, same order) |
| 1784 | 2026-12-16 | stop by PID resets mouse/focus terminal modes (G14.69, I-71) |
| 1785 | 2026-12-16 | inbox: done with a failed command (exit not 0) keeps the item open and says what to do next (I-124) |
| 1786 | 2026-12-16 | plan: owner answers 2026-12-16 - F10 no (dropped), G8.7 yes, G11.38 yes (adapted per project) |
| 1787 | 2026-12-16 | Archive: an owner-ordered archive with a shown checked report lifts the RUNNING refusal (G8.7) |
| 1788 | 2026-12-16 | feat/g11 38 philosophy gate |
| 1789 | 2026-12-16 | docs: plain glossary in German, Romanian, Spanish, Italian, Portuguese and French, linked from the English one |
| 1790 | 2026-12-16 | Roles table: Gorilla OpenCode row, a table worker is never a seat MISMATCH, per-agent start tests (G13.11 part 1) |
| 1791 | 2026-12-16 | Record a ten-task Fieldkit discovery audit and search baseline |
| 1792 | 2026-12-16 | feat/g13 4 read guard |
| 1793 | 2026-12-16 | Recover missing analytics job data from partial GraphQL batches |
| 1794 | 2026-12-16 | rules: MODELS uses the roles table and never asks the owner (owner DA 2026-12-16) |
| 1795 | 2026-12-16 | task start: a held admit lock queues the start with a clear line instead of crashing with NameError (routing not imported); test + mutation |
| 1796 | 2026-12-16 | feat/g13 5 ownership helper |
| 1797 | 2026-12-16 | feat/g14 67 agent signin |
| 1798 | 2026-12-16 | Add an off-by-default local keep-warm proxy for the prompt cache (cost keepwarm) |
| 1799 | 2026-12-16 | antigravity guard: Orchestrator bookkeeping tools never stop an unattended /goal run (owner 2026-12-16); protected paths still denied, unknown tools still ask |
| 1800 | 2026-12-16 | Fold session cost into fieldkit cost (cost session); show keep-warm cost in cost daily |
| 1802 | 2026-12-16 | fix/main red front warning |
| 1803 | 2026-12-16 | feat/g13 11 zero offered |
| 1805 | 2026-12-16 | preflight: loop-gate and churn get 240 s; at 60 s they time out on a loaded laptop and refuse pushes with no finding (roadblock R-266e30) |
| 1806 | 2026-12-16 | batch batch-20261216-0917: 2 PRs |
| 1807 | 2026-12-16 | plan: carry 10 row marks the keeper wrote only into the local checkout (9 rows DONE by merged PRs, G15.46 PARTLY, G13.11 owner DA) |
| 1811 | 2026-12-16 | G15.2: already-done rows flip with evidence, no-evidence rows wait 24 h, E2E-refused batches split |
| 1814 | 2026-12-16 | feat/plan sprint1 marks |
| 1815 | 2026-12-16 | plan: sprint job 2 row marks (14 rows) |
| 1816 | 2026-12-16 | batch batch-20261216-1053: 5 PRs |
| 1817 | 2026-12-16 | plan: sprint job 3 marks on 14 rows |
| 1818 | 2026-12-16 | plan: sprint job 4 marks for 14 rows (triage against main) |
| 1819 | 2026-12-16 | plan: sprint job 5 marks (G14.30, G14.62, P40, P47 done; others partly/waiting) |
| 1820 | 2026-12-16 | fix(gates): command-tree build 56 s -> 6 s, generated build 209 s -> 25 s (parser built once, settings read once per walk) |
| 1821 | 2026-12-16 | zero offer: ask only a person at a real terminal (no pipe, autopilot, job or CI); fixes red main from PR 1803 where the e2e search sentence was read as the Y/N answer; tests, mutations, signature |
| 1822 | 2026-12-16 | batch batch-20261216-1258: 1 PRs |
| 1823 | 2026-12-16 | P22: llama-server fallback argv when lms is missing; G11.38 row state (build job 2) |
| 1824 | 2026-12-16 | G14.27: roll call lists every deaf station; hook restarts an ended ear |
| 1826 | 2026-12-16 | feat/g15 38 profile split |
| 1829 | 2026-12-16 | P55: a project folder without project.yaml or cookbook fails CI |
| 1830 | 2026-12-16 | plan: G13.11 DONE (PR 1794 + parts 1 and 10 merged); G15.34 back to PARTLY (command families remain) |
| 1831 | 2026-12-16 | batch batch-20261216-1445: 4 PRs |
| 1833 | 2026-12-16 | batch batch-20261216-1522: 1 PRs |
| 1834 | 2026-12-19 | P39: test that no stale model name is in the menu or tier data, with a mutation |
| 1837 | 2026-12-19 | feat/g14 67 signin |
| 1838 | 2026-12-16 | fix/keeper busy slots |
| 1839 | 2026-12-16 | batch batch-20261216-1613: 3 PRs |
| 1841 | 2026-12-18 | Plan rows: G15.7 done; G14.53 G14.76 G13.7 G11.38 G14.71 waiting with reasons |
| 1843 | 2026-12-16 | batch batch-20261216-1702: 3 PRs |
| 1844 | 2026-12-16 | G15.27 installed find 2 (repair of 1667, merged with main) |
| 1845 | 2026-12-19 | G15.3: rules/memory_trace.yaml traces 36 memory notes to their enforcer, held by a test and mutations |
| 1847 | 2026-12-16 | fix/g15 4 correction kinds |
| 1849 | 2026-12-16 | G15.3: trace every memory file into source (rules/memory_trace.yaml) with a test |
| 1852 | 2026-12-18 | feat/g11 36 batch2 |
| 1856 | 2026-12-16 | G15.30: explain review terms and show source records |
| 1857 | 2026-12-16 | P39: verify the recorded model choice per headless job type |
| 1858 | 2026-12-16 | P22: verify model load settings and correct llama-server fallback |
| 1859 | 2026-12-17 | G11.38: the keeper retries a queued brief that left no job and says why it skipped one; 4 slots, longer gate timeouts |
| 1861 | 2026-12-17 | feat/g15 48 fk send |
| 1862 | 2026-12-17 | Readable screens: one theme module, fk theme picker, contrast audit, cookbook docs (G15.49) |
| 1864 | 2026-12-18 | fix/g11 38 4gb budget |
| 1865 | 2026-12-17 | batch batch-20261217-0118: 4 PRs |
| 1869 | 2026-12-17 | batch batch-20261217-0420: 1 PRs |
| 1871 | 2026-12-17 | Old hardware is the target machine: a 2010 budget laptop (Celeron/i3, 2 cores, 2-4 GB, 5400 rpm disk, dusty fan), all limits at once; VISION part 1 table and core rule GOAL (7) (owner 2026-12-17) |
| 1872 | 2026-12-17 | Stream wake traffic once while preserving station and note priority |
| 1873 | 2026-12-17 | Hold the station claim through wake supervision and delivery |
| 1874 | 2026-12-17 | Resolve pending Zero acknowledgments once per idle wake |
| 1875 | 2026-12-17 | Compute the local suite key only when the hook can use it |
| 1876 | 2026-12-17 | Route automatic station subscriptions through one local ear service |
| 1877 | 2026-12-17 | Bound concurrent preflight scanners by local CPU and memory capacity |
| 1878 | 2026-12-17 | Reuse quiet watch findings and recheck before acting |
| 1879 | 2026-12-17 | pre-commit: run the privacy scan once and print that result (hook audit G11.38) |
| 1881 | 2026-12-17 | antigravity guard: judge where a file tool writes, not what its text says (owner 2026-12-17: overlap report refused for naming core/preflight.py); protected targets still denied; test |
| 1885 | 2026-12-18 | fix/main 6f79bb59 |
| 1887 | 2026-12-17 | merge dualtrack: 8 dual-track-* become aliases of dual-track; one card; test |
| 1892 | 2026-12-17 | merge/doctor |
| 1894 | 2026-12-17 | merge/speaker |
| 1897 | 2026-12-17 | G15.47: sitrep fill sentences in de, es, it, pt, fr (were English fallback); test fails on the old file |
| 1898 | 2026-12-19 | G15.3: trace the last two memory files (4 GB RAM, spoon-feed small models) |
| 1903 | 2026-12-17 | merge/hog |
| 1904 | 2026-12-18 | P22: models tune --check (GPU layers, flash attention, MTP/draft, lms to llama-server fallback) with tests; row files |
| 1907 | 2026-12-17 | ci-wait --main: wait on the repository's own push workflow (ci.yml in Gorilla.Opencode), not always tests.yml; test |
| 1910 | 2026-12-17 | merge/plan |
| 1913 | 2026-12-18 | P22: verify done against merged commits |
| 1915 | 2026-12-17 | fix/p54 merge cost |
| 1916 | 2026-12-17 | fix/p54 merge ci |
| 1917 | 2026-12-18 | fix/p54 merge network |
| 1918 | 2026-12-17 | merge/release |
| 1919 | 2026-12-18 | fix/p54 merge searchfox |
| 1920 | 2026-12-17 | merge/models |
| 1922 | 2026-12-17 | mac: default-browser and retire-app (P54); doctor reports a dangling browser handler |
| 1923 | 2026-12-17 | feat/mac drive |
| 1924 | 2026-12-17 | merge software: programs becomes alias of software; one card; test |
| 1925 | 2026-12-17 | merge mcp: mcp-probe, mcp-remote, mcp-eval become aliases of mcp; one card; test |
| 1926 | 2026-12-17 | merge catalog: hide tb-* and prog-* in tools list/find by default; --all shows them; test |
| 1927 | 2026-12-17 | merge sessions: agent-sessions, sessions-nested, session-review become aliases of sessions; one card; test |
| 1928 | 2026-12-17 | release build reuses green GitHub CI: tests=auto takes the CI proof for the release commit and runs the suite locally only without it; a remote ref (origin/main) is fetched and pinned to its SHA first (0.1.174 cloned a week-old origin/main and reran 4 min of tests CI had passed) |
| 1931 | 2026-12-17 | rotate successor: never reserve the launch on the self path (it only prints the start-session command, which reserves itself); Antigravity 4bc0670a got ALREADY LAUNCHED with no sidebar tab at 322k and 402k and stayed locked; test |
| 1932 | 2026-12-17 | merge/subcards v2 |
| 1933 | 2026-12-18 | feat/p54 installer rule 2 |
| 1934 | 2026-12-17 | P41d: the Gorilla OpenCode cookbook (docs/OPENCODE-COOKBOOK.md), linked from COOKBOOK-VISION |
| 1935 | 2026-12-18 | feat/installer no shadow |
| 1937 | 2026-12-19 | hog watch and keeper tick: cheap runs (one process scan, tail-only net log, cached scratch walk), loop cost counted by hog check, budget tests |
| 1938 | 2026-12-17 | merge/wintweak |
| 1940 | 2026-12-18 | feat/p54 release lessons |
| 1942 | 2026-12-18 | rules: no release needs one device (owner 2026-12-18); cookbook lesson 12 (0.1.175-0.1.179) |
| 1944 | 2026-12-18 | ship gh-release: sums file needs no install proof, LF page, drop local sums from draft (P59) |
| 1947 | 2026-12-18 | cookbook: Gorilla OpenCode 0.1.181-0.1.183 lessons |
| 1950 | 2026-12-18 | feat/p59 searchfox merge |
| 1951 | 2026-12-18 | merge gh: 14 gh-* cards become aliases of gh; one card; test; table for P59 |
| 1952 | 2026-12-19 | feat/g11 38 hook budget |
| 1953 | 2026-12-18 | feat/p59 network merge |
| 1954 | 2026-12-19 | feat/p59 merge build harness |
| 1962 | 2026-12-18 | master plan: the owner's copy lists only rows left; Gorilla OpenCode rows closed (0.1.184 published), G15.11 merged into P79, old plan files point at fk master (owner 2026-12-18) |
| 1963 | 2026-12-18 | main red fix eda2a800: distill counts card aliases as merge targets; darwin office-convert one step; fk ci main; signatures |
| 1964 | 2026-12-18 | G15.50: fk review lines carry KIND/PROJECT/DATE, project grouping, impact page, dry check before approve-all |
| 1965 | 2026-12-18 | fix/main red office convert darwin |
| 1966 | 2026-12-18 | G15.49 stage 2: cookbook layout on every text screen, fk theme audit screen rules, picker clamps and repaints in place |
| 1968 | 2026-12-18 | G15.46: guards read quoted text as data; raw git push behind a wrapper or script is caught |
| 1970 | 2026-12-18 | G15.46: installed check measures what RUNS (import path, site-packages copy, stale checkout); row edits no longer block fast-forward; keeper repair job; old-code warning in fk and review; carry rows G15.49/G15.50 |
| 1972 | 2026-12-18 | G15.49 stage 2: fk what and fk theme list on the shared layout, --json twins, tests |
| 1979 | 2026-12-18 | fix/main 934268a6 |
| 1981 | 2026-12-19 | G15.3: trace the 5 newest memory files into source |
| 1983 | 2026-12-18 | G15.26: task start/lint refuse a brief without THE REAL QUESTION line; G15.10 row state |
| 1985 | 2026-12-18 | P78: jobmodel.decide is the one model decision; difficulty levels normal/hard/extreme; a grant only raises the ceiling; fk hard |
| 1987 | 2026-12-19 | fix/g11 18 update no restart |
| 1989 | 2026-12-19 | fix/p78 jobmodel gaps |
| 1992 | 2026-12-19 | fix/main winonly kits |
| 1996 | 2026-12-19 | fix/main pattern bh card |
| 1998 | 2026-12-19 | fix/g15 25 tiny data repair |
| 1999 | 2026-12-19 | fix/g15 29 winadmin menu repair |
