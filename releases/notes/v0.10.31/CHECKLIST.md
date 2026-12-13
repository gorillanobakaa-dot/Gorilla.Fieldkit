# v0.10.31 and Gorilla OpenCode v0.1.173: what still blocks the tag

Generated against Fieldkit `b2a4bc4c` and Gorilla OpenCode `b6610e33`.
Proven in main: 106 rows. Not proven: 27 rows. "Not proven" can also mean the work merged but the list never
recorded the commit; add the merge commit to the list row, then run the ancestor check again.

Before tagging: every row below is closed, the two notes files are re-read and extended with rows merged since.

| Repository | Change | Why not proven |
|---|---|---|
| Fieldkit | Fast PR checks, full suite on main + permanent template for every repo | no merge commit named in the list |
| Fieldkit | Unhobbling 3-9 (rotation window, trim report, ledger, memory, archive gate, find sub-verbs, next-order known) | no merge commit named in the list |
| Fieldkit | Liveness never kills system, Explorer or TPFanControl; still stops console floods | no merge commit named in the list |
| Fieldkit | Safe direct delete of worktrees on GitHub, Explorer separate-process setting, warnings, one recycle at a time | no merge commit named in the list |
| Fieldkit | Original plan rows C6-C9, D8, E8-E10 | no merge commit named in the list |
| Fieldkit | Next-order stop hook: plan rows only for the pool; one release ends all offers | no merge commit named in the list |
| Fieldkit | New-user install: wheel package data, doctor finds patch beside git, plain start and end, ONE summary + ONE yes/no, CI runs the real path (E10 test 1) | no merge commit named in the list |
| Fieldkit | ENDEX archives pinned and idle sessions in one plan; archive gate: broadcasts/old notes do not block, ENDEX record accepted, full local ids match | no merge commit named in the list |
| Fieldkit | `fk status` leads to the sitrep with % done; status words find sitrep and progress; pages print no label to type back (E10 test 2) | no merge commit named in the list |
| Fieldkit | `fk undo`: one action journal; ideas and review/inbox choices undoable | no merge commit named in the list |
| Fieldkit | `fk undo` PR 2: menu "Type U to undo" (U row, language, tool runs, default terminal, recycle through the agent) | no merge commit named in the list |
| Fieldkit | `fk undo` PR 3: a direct `fieldkit size recycle/move/copy` goes into the journal with its own undo | no merge commit named in the list |
| Fieldkit | `fk undo` PR 4: undo is the number 9 in the menu (no letter), every change ends with "Type: fk undo 1", CI ratchet on cards with no inverse | no merge commit named in the list |
| Fieldkit | long-horizon timer audit: no kill/cancel/takeover on time alone, check + docs/LONG-HORIZON-TIMERS.md | no merge commit named in the list |
| Fieldkit | main-red fix: nettriage NEXT lines name 'fieldkit kit nettriage'; find e2e accepts both menu row wordings | no merge commit named in the list |
| Fieldkit | fk what/fk man reachability test 2 min to ~13 s (man.py reads once, front.rank scans once per query) | no merge commit named in the list |
| Fieldkit | fk find menu: no dead-end entries; "Read how to use it" shows a build recipe as plain steps; walk test over the whole menu; no doubled title | PR open: 1202 |
| OpenCode | Gorilla OpenCode tool list cost is constant: only shell, edit, view and tool_search send a schema; all other tools and MCP servers are one stub line each; Fieldkit enters through discover only; one constant harness line; CI gate with 1,419 tools on 10 servers, +1,000 tools change the request by at most 50 tokens | no merge commit named in the list |
| Fieldkit | Archive gates honor fk override archive-gate; sitrep gate reads after compaction; router knows every merged command | no merge commit named in the list |
| Fieldkit | Fieldkit 1233 (28beef56) fan-out guard: 5 sessions per 15 min | no merge commit named in the list |
| Fieldkit | Heat budget follows temperature; a refused job start is saved and started later, never dropped | PR open: 1243 |
| Fieldkit | Limits no longer drop work: worktree add has no time limit, live jobs never called failed, CI checks only the PR own lines | PR open: 1244 |
| Fieldkit | fk gh speed: merges per day against the goal, queue time, CI wall, slots in use, red runs by cause | PR open: 1248 |
| Fieldkit | Measured faults are recorded with a status and every measurement is kept | PR open: 1256, 1248 |
| Fieldkit | Full tests on main run one at a time and cover merges in batches | no merge commit named in the list |
| Fieldkit | One GitHub runner-limit source, fk gh limits, saturation probe | PR open: 1250 |
| Fieldkit | Mandate covers GitHub repairs + merge sweeper | no merge commit named in the list |

## Dry run of the release page (2026-12-13)

`fieldkit release-page compose` refused these drafts: both tracks must be rendered by the dual-track tools
(`dual-track-release-prep`, then `dual-track-release-render`) and the plain track needs a "How to install"
section. Do that at tag time, from the rows then in main, using these drafts as the source.
