# Fieldkit v0.10.31

**Previous version:** v0.10.30

## Code changes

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
