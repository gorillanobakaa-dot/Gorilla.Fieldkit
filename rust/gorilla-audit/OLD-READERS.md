# Old Python session readers: who still needs each one (G17.29)

Written by `python rust/gorilla-audit/parity_callers.py` from `parity.yaml` and the code; run it again before a removal.
`stays` = a `keep-python` function or a file outside the command needs it. `candidate` = only its own command needs it.
**No line is removable today**, candidates included: a new install is not proven to have the Rust program
(docs/plan/rows/G17.29.md).

| command | rust rows | stays | candidate | no code |
|---|---|---|---|---|
| relapse | 36 | 36 | 0 | 0 |
| relapse-verify | 3 | 0 | 0 | 3 |
| cost | 31 | 18 | 13 | 0 |
| session-cost | 63 | 63 | 0 | 0 |
| rotate | 62 | 62 | 0 | 0 |
| agent-sessions | 82 | 82 | 0 | 0 |
| sessions | 2 | 2 | 0 | 0 |
| handoff | 68 | 68 | 0 | 0 |
| harvest | 39 | 39 | 0 | 0 |
| capture | 19 | 19 | 0 | 0 |
| roundup | 26 | 26 | 0 | 0 |
| teach | 2 | 0 | 0 | 2 |
| metrics | 15 | 15 | 0 | 0 |
| refusals | 17 | 17 | 0 | 0 |
| kpi | 14 | 14 | 0 | 0 |
| sessions-read | 1 | 0 | 0 | 1 |
| sessions-where | 1 | 0 | 0 | 1 |
| id | 1 | 0 | 0 | 1 |
| all | 482 | 461 | 13 | 8 |

## relapse

- `fieldkit/desk/relapse.py` is named by 6 card(s), workflow(s) or page(s): `fieldkit/build/signatures/ci-gates.yaml`, `rust/gorilla-audit/adapters/gorilla-opencode.yaml`, `rust/gorilla-audit/src/relapse_w3.rs`, `tests/session_cost_mutations.yaml`, `tests/testmap.yaml`, `tests/worklist_mutations.yaml`

| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `opt:--baseline` | `desk.relapse._rust_args` | - | 0 | stays | keep-python needs it: `relapse._rust_args`; needed by `main`, used in `fieldkit/desk/audit.py` |
| `opt:--dest` | `desk.relapse._options`, `desk.relapse._rust_args` | - | 0 | stays | keep-python needs it: `relapse._rust_args`; needed by `main`, used in `fieldkit/desk/audit.py` |
| `opt:--format` | `desk.relapse._rust_args`, `desk.relapse.main` | `fieldkit/desk/audit.py` | 3 | stays | keep-python needs it: `relapse._rust_args`; used outside the command |
| `opt:--from` | `desk.relapse._options` | - | 0 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `opt:--help` | `desk.relapse.main` | `fieldkit/desk/audit.py` | 3 | stays | used outside the command |
| `opt:--json` | `desk.relapse._rust_args`, `desk.relapse.cost`, `desk.relapse.export` and 3 more | `fieldkit/desk/audit.py` | 3 | stays | keep-python needs it: `relapse._rust_args`; used outside the command |
| `opt:--ledger` | `desk.relapse.main` | `fieldkit/desk/audit.py` | 3 | stays | used outside the command |
| `opt:--mistakes` | `desk.relapse._rust_args` | - | 0 | stays | keep-python needs it: `relapse._rust_args`; needed by `main`, used in `fieldkit/desk/audit.py` |
| `opt:--out` | `desk.relapse._options`, `desk.relapse.cost`, `desk.relapse.main` | `fieldkit/desk/audit.py` | 3 | stays | used outside the command |
| `opt:--prices` | `desk.relapse._options`, `desk.relapse._rust_args`, `desk.relapse.main` | `fieldkit/desk/audit.py` | 3 | stays | keep-python needs it: `relapse._rust_args`; used outside the command |
| `opt:--to` | `desk.relapse._options` | - | 0 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `opt:--week` | `desk.relapse._options` | - | 0 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse._clip` | `desk.relapse._clip` | - | 0 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse._day` | `desk.relapse._day` | - | 0 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse._options` | `desk.relapse._options` | - | 0 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse._rest` | `desk.relapse._rest` | - | 0 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse.cost` | `desk.relapse.cost` | - | 1 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse.export` | `desk.relapse.export` | - | 1 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse.folder` | `desk.relapse.folder` | - | 0 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse.lines` | `desk.relapse.lines` | - | 0 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse.main` | `desk.relapse.main` | `fieldkit/desk/audit.py` | 3 | stays | used outside the command |
| `fn:relapse.result` | `desk.relapse.result` | - | 0 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse.screen` | `desk.relapse.screen` | - | 2 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse.todo` | `desk.relapse.todo` | - | 1 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse.week` | `desk.relapse.week` | - | 2 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse.week_table` | `desk.relapse.week_table` | - | 1 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `fn:relapse.work_lines` | `desk.relapse.work_lines` | - | 0 | stays | needed by `main`, used in `fieldkit/desk/audit.py` |
| `verb:todo` | `desk.relapse._rust_args`, `desk.relapse.main`, `desk.relapse.screen` | `fieldkit/desk/audit.py` | 3 | stays | keep-python needs it: `relapse._rust_args`; used outside the command |
| `verb:export` | `desk.relapse._rust_args`, `desk.relapse.export`, `desk.relapse.main` and 1 more | `fieldkit/desk/audit.py` | 3 | stays | keep-python needs it: `relapse._rust_args`; used outside the command |
| `verb:verify` | `desk.relapse._rust_args`, `desk.relapse.main`, `desk.relapse.screen` | `fieldkit/desk/audit.py` | 3 | stays | keep-python needs it: `relapse._rust_args`; used outside the command |
| `verb:open` | `desk.relapse._rust_args`, `desk.relapse.export`, `desk.relapse.main` and 1 more | `fieldkit/desk/audit.py` | 3 | stays | keep-python needs it: `relapse._rust_args`; used outside the command |
| `verb:debts` | `desk.relapse.main`, `desk.relapse.screen` | `fieldkit/desk/audit.py` | 3 | stays | used outside the command |
| `verb:PATH (scan a log)` | `desk.relapse.main` | `fieldkit/desk/audit.py` | 3 | stays | used outside the command |
| `output:--json (last result as data)` | `desk.relapse.main` | `fieldkit/desk/audit.py` | 3 | stays | used outside the command |
| `output:WORKLIST.md / worklist.json` | `desk.relapse.main` | `fieldkit/desk/audit.py` | 3 | stays | used outside the command |
| `output:export/*.csv + README.md` | `desk.relapse.main` | `fieldkit/desk/audit.py` | 3 | stays | used outside the command |

## relapse-verify


| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `verb:verify: count again with a second reader, exit 3 if they differ` | - | - | 0 | no code | no Python code of its own: nothing to remove |
| `output:VERIFY.md` | - | - | 0 | no code | no Python code of its own: nothing to remove |
| `output:MANIFEST.json (SHA-256 of every file read and written)` | - | - | 0 | no code | no Python code of its own: nothing to remove |

## cost

- `fieldkit/tokens/cost_daily.py` is named by 8 card(s), workflow(s) or page(s): `docs/plan/closed/2026-12-11--2026-12-26/rows/G19.19.md`, `fieldkit/desk/tools.yaml`, `rust/gorilla-audit/src/meter/daily.rs`, `tests/cost_cable_keep_mutations.yaml`, `tests/cost_cable_mutations.yaml`, `tests/tokens_mutations.yaml` and 2 more
- `fieldkit/tokens/cost_report.py` is named by 5 card(s), workflow(s) or page(s): `rust/gorilla-audit/src/meter.rs`, `tests/cost_cable_mutations.yaml`, `tests/tokens_mutations.yaml`, `tests/unpriced_parity_mutations.yaml`, `tests/unpriced_upper_bound_mutations.yaml`

| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `opt:--bill` | `tokens.cost_report.main` | - | 1 | candidate | only its own command needs it |
| `opt:--date` | `tokens.cost_daily.main` | - | 4 | candidate | only its own command needs it |
| `opt:--json` | `tokens.cost_daily.main`, `tokens.cost_daily.measure_day`, `tokens.cost_report.main` and 1 more | `fieldkit/lifecycle/board.py`, `fieldkit/metrics.py` | 6 | stays | keep-python needs it: `cost_daily.answer`; used outside the command |
| `opt:--mine` | `tokens.cost_report.main` | - | 1 | candidate | only its own command needs it |
| `opt:--peer` | `tokens.cost_daily.main`, `tokens.cost_report.main` | - | 5 | candidate | only its own command needs it |
| `opt:--since` | `tokens.cost_daily.main`, `tokens.cost_report.main` | - | 5 | candidate | only its own command needs it |
| `opt:--until` | `tokens.cost_report.main` | - | 1 | candidate | only its own command needs it |
| `fn:cost_daily._cut` | `tokens.cost_daily._cut` | - | 0 | stays | keep-python needs it: `cost_daily.answer`; needed by `measure_day`, used in `fieldkit/lifecycle/board.py` |
| `fn:cost_daily._plan` | `tokens.cost_daily._plan` | - | 0 | stays | keep-python needs it: `cost_daily.answer`; needed by `measure_day`, used in `fieldkit/lifecycle/board.py` |
| `fn:cost_daily._title` | `tokens.cost_daily._title` | - | 0 | stays | keep-python needs it: `cost_daily.answer`; needed by `measure_day`, used in `fieldkit/lifecycle/board.py` |
| `fn:cost_daily.board_row` | `tokens.cost_daily.board_row` | - | 0 | stays | keep-python needs it: `cost_daily.answer`; needed by `measure_day`, used in `fieldkit/lifecycle/board.py` |
| `fn:cost_daily.first_prompt` | `tokens.cost_daily.first_prompt` | - | 0 | stays | keep-python needs it: `cost_daily.answer`; needed by `measure_day`, used in `fieldkit/lifecycle/board.py` |
| `fn:cost_daily.line` | `tokens.cost_daily.line` | - | 3 | stays | keep-python needs it: `cost_daily.answer`; needed by `measure_day`, used in `fieldkit/lifecycle/board.py` |
| `fn:cost_daily.main` | `tokens.cost_daily.main` | - | 4 | candidate | only its own command needs it |
| `fn:cost_daily.measure_day` | `tokens.cost_daily.measure_day` | `fieldkit/lifecycle/board.py` | 2 | stays | keep-python needs it: `cost_daily.answer`; used outside the command |
| `fn:cost_daily.peer_candidates` | `tokens.cost_daily.peer_candidates` | - | 0 | candidate | only its own command needs it |
| `fn:cost_daily.peer_numbers` | `tokens.cost_daily.peer_numbers` | - | 2 | candidate | only its own command needs it |
| `fn:cost_daily.window` | `tokens.cost_daily.window` | - | 0 | stays | keep-python needs it: `cost_daily.answer`; needed by `measure_day`, used in `fieldkit/lifecycle/board.py` |
| `fn:cost_report.combine` | `tokens.cost_report.combine` | `fieldkit/metrics.py` | 2 | stays | used outside the command |
| `fn:cost_report.days_in` | `tokens.cost_report.days_in` | - | 0 | stays | keep-python needs it: `cost_daily.answer`; needed by `measure`, used in `fieldkit/metrics.py` |
| `fn:cost_report.main` | `tokens.cost_report.main` | - | 1 | candidate | only its own command needs it |
| `fn:cost_report.measure` | `tokens.cost_report.measure` | `fieldkit/metrics.py` | 1 | stays | keep-python needs it: `cost_daily.answer`; used outside the command |
| `fn:cost_report.peer_candidates` | `tokens.cost_report.peer_candidates` | `fieldkit/metrics.py` | 0 | stays | used outside the command |
| `fn:cost_report.peer_days` | `tokens.cost_report.peer_days` | - | 0 | stays | needed by `peer_numbers`, used in `fieldkit/metrics.py` |
| `fn:cost_report.peer_numbers` | `tokens.cost_report.peer_numbers` | `fieldkit/metrics.py` | 2 | stays | used outside the command |
| `fn:cost_report.text` | `tokens.cost_report.text` | - | 3 | candidate | only its own command needs it |
| `verb:daily` | `tokens.cost_daily.answer`, `tokens.cost_daily.main` | `fieldkit/peers/link.py` | 4 | stays | keep-python needs it: `cost_daily.answer`; used outside the command |
| `verb:report` | `tokens.cost_daily.answer`, `tokens.cost_daily.main`, `tokens.cost_report.main` and 1 more | `fieldkit/peers/link.py` | 6 | stays | keep-python needs it: `cost_daily.answer`; used outside the command |
| `verb:session` | `tokens.cost_daily.line`, `tokens.cost_daily.main`, `tokens.cost_daily.measure_day` | `fieldkit/lifecycle/board.py` | 6 | stays | keep-python needs it: `cost_daily.answer`; used outside the command |
| `output:one line for the owner (text)` | `tokens.cost_daily.main`, `tokens.cost_report.main` | - | 5 | candidate | only its own command needs it |
| `output:--json one object` | `tokens.cost_daily.main`, `tokens.cost_report.main` | - | 5 | candidate | only its own command needs it |

## session-cost

- `fieldkit/tokens/session_cost.py` is named by 14 card(s), workflow(s) or page(s): `docs/plan/closed/2026-12-11--2026-12-26/rows/G19.26.md`, `fieldkit/tokens/surfaces.yaml`, `releases/notes/v0.10.18/developer.md`, `releases/notes/v0.10.18/page.md`, `rust/gorilla-audit/src/meter.rs`, `rust/gorilla-audit/src/meter/antigravity.rs` and 8 more
- hook: cost guard: brake and idle retire (`fieldkit/lifecycle/costguard.py`, keep-python)
- hook: autopilot budget and checkpoint (`fieldkit/autopilot/budget.py`, keep-python)

| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `opt:--abbrev-ref` | `tokens.session_cost.Antigravity` | `fieldkit/antigravity/hooks.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/lifecycle/costguard.py` and 2 more | 3 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `opt:--assume` | `tokens.session_cost.main`, `tokens.session_cost.report` | `fieldkit/tokens/cost_daily.py` | 2 | stays | used outside the command |
| `opt:--calls` | `tokens.session_cost.main` | `fieldkit/tokens/cost_daily.py` | 1 | stays | used outside the command |
| `opt:--doctor` | `tokens.session_cost.main` | `fieldkit/tokens/cost_daily.py` | 1 | stays | used outside the command |
| `opt:--interval` | `tokens.session_cost.main` | `fieldkit/tokens/cost_daily.py` | 1 | stays | used outside the command |
| `opt:--json` | `tokens.session_cost.main` | `fieldkit/tokens/cost_daily.py` | 1 | stays | used outside the command |
| `opt:--list` | `tokens.session_cost.main` | `fieldkit/tokens/cost_daily.py` | 1 | stays | used outside the command |
| `opt:--live` | `tokens.session_cost.main` | `fieldkit/tokens/cost_daily.py` | 1 | stays | used outside the command |
| `opt:--polls` | `tokens.session_cost.main` | `fieldkit/tokens/cost_daily.py` | 1 | stays | used outside the command |
| `opt:--since` | `tokens.session_cost.main`, `tokens.session_cost.when` | `fieldkit/tokens/cost_daily.py`, `fieldkit/tokens/cost_report.py` | 2 | stays | used outside the command |
| `opt:--source` | `tokens.session_cost.main` | `fieldkit/tokens/cost_daily.py` | 1 | stays | used outside the command |
| `opt:--until` | `tokens.session_cost.main` | `fieldkit/tokens/cost_daily.py` | 1 | stays | used outside the command |
| `opt:--warn-usd` | `tokens.session_cost.main` | `fieldkit/tokens/cost_daily.py` | 1 | stays | used outside the command |
| `fn:session_cost._activity_mtime` | `tokens.session_cost.Antigravity` | `fieldkit/antigravity/hooks.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/lifecycle/costguard.py` and 2 more | 3 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost._call` | `tokens.session_cost.Codex`, `tokens.session_cost._call` | `fieldkit/lifecycle/costguard.py` | 2 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost._con` | `tokens.session_cost.GorillaOpenCode` | - | 2 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `ADAPTERS`, used in `fieldkit/tokens/rotate.py` |
| `fn:session_cost._get` | `tokens.session_cost._get` | - | 0 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `Antigravity`, used in `fieldkit/antigravity/hooks.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/lifecycle/costguard.py` and 2 more |
| `fn:session_cost._git_branch` | `tokens.session_cost.Antigravity` | `fieldkit/antigravity/hooks.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/lifecycle/costguard.py` and 2 more | 3 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost._ints` | `tokens.session_cost._ints` | - | 0 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `Antigravity`, used in `fieldkit/antigravity/hooks.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/lifecycle/costguard.py` and 2 more |
| `fn:session_cost._k` | `tokens.session_cost._k` | - | 0 | stays | needed by `main`, used in `fieldkit/tokens/cost_daily.py` |
| `fn:session_cost._live_target` | `tokens.session_cost._live_target` | - | 0 | stays | needed by `main`, used in `fieldkit/tokens/cost_daily.py` |
| `fn:session_cost._new_lines` | `tokens.session_cost._new_lines` | - | 1 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `Generic`, used in `fieldkit/lifecycle/costguard.py` |
| `fn:session_cost._opencode_data` | `tokens.session_cost._opencode_data` | `fieldkit/agentsessions/adapters.py`, `fieldkit/buildh/recorder.py`, `fieldkit/handoff.py` and 1 more | 1 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost._parse_ts` | `tokens.session_cost._parse_ts` | `fieldkit/tokens/cost_report.py` | 1 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost._pb` | `tokens.session_cost._pb` | - | 0 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `Antigravity`, used in `fieldkit/antigravity/hooks.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/lifecycle/costguard.py` and 2 more |
| `fn:session_cost._read_transcript_calls` | `tokens.session_cost.Antigravity` | `fieldkit/antigravity/hooks.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/lifecycle/costguard.py` and 2 more | 3 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost._repo_root` | `tokens.session_cost._repo_root` | - | 0 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `Antigravity`, used in `fieldkit/antigravity/hooks.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/lifecycle/costguard.py` and 2 more |
| `fn:session_cost._transcript_for` | `tokens.session_cost.Antigravity` | `fieldkit/antigravity/hooks.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/lifecycle/costguard.py` and 2 more | 3 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost._varint` | `tokens.session_cost._varint` | - | 0 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `Antigravity`, used in `fieldkit/antigravity/hooks.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/lifecycle/costguard.py` and 2 more |
| `fn:session_cost._zstd_reader` | `tokens.session_cost._zstd_reader` | `fieldkit/harvest/read.py` | 2 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.adapters_for` | `tokens.session_cost.adapters_for` | `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/aiprocs.py`, `fieldkit/lifecycle/roundup.py` and 6 more | 1 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.canonical_model` | `tokens.session_cost.canonical_model` | `fieldkit/lifecycle/costguard.py`, `fieldkit/tokens/explore_savings.py` | 1 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.cost_words` | `tokens.session_cost.cost_words` | - | 1 | stays | needed by `main`, used in `fieldkit/tokens/cost_daily.py` |
| `fn:session_cost.dearest_rate` | `tokens.session_cost.dearest_rate` | - | 0 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `price_call`, used in `fieldkit/lifecycle/costguard.py`, `fieldkit/lifecycle/subslots.py`, `fieldkit/tokens/explore_savings.py` and 1 more |
| `fn:session_cost.doctor` | `tokens.session_cost.doctor` | - | 0 | stays | needed by `main`, used in `fieldkit/tokens/cost_daily.py` |
| `fn:session_cost.dollars` | `tokens.session_cost.dollars` | `fieldkit/lifecycle/aiprocs.py`, `fieldkit/lifecycle/board.py`, `fieldkit/tokens/cost_daily.py` and 1 more | 1 | stays | used outside the command |
| `fn:session_cost.facts` | `tokens.session_cost.Antigravity`, `tokens.session_cost.Codex`, `tokens.session_cost.Generic` and 1 more | `fieldkit/antigravity/hooks.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/lifecycle/costguard.py` and 2 more | 4 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.files` | `tokens.session_cost.ClaudeCode` | `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/board.py`, `fieldkit/lifecycle/costguard.py` and 8 more | 9 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.in_window` | `tokens.session_cost.in_window` | - | 1 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `measure`, used in `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/aiprocs.py`, `fieldkit/lifecycle/routing.py` and 2 more |
| `fn:session_cost.is_file` | `tokens.session_cost._Row` | - | 0 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `ADAPTERS`, used in `fieldkit/tokens/rotate.py` |
| `fn:session_cost.live` | `tokens.session_cost.live` | - | 1 | stays | needed by `main`, used in `fieldkit/tokens/cost_daily.py` |
| `fn:session_cost.load_prices` | `tokens.session_cost.load_prices` | - | 0 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `prices`, used in `fieldkit/lifecycle/costguard.py`, `fieldkit/lifecycle/subslots.py`, `fieldkit/tokens/explore_savings.py` and 1 more |
| `fn:session_cost.main` | `tokens.session_cost.main` | `fieldkit/tokens/cost_daily.py` | 1 | stays | used outside the command |
| `fn:session_cost.measure` | `tokens.session_cost.measure` | `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/aiprocs.py`, `fieldkit/lifecycle/routing.py` and 2 more | 3 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.newest` | `tokens.session_cost.newest` | - | 0 | stays | needed by `main`, used in `fieldkit/tokens/cost_daily.py` |
| `fn:session_cost.owns` | `tokens.session_cost.Antigravity`, `tokens.session_cost.ClaudeCode`, `tokens.session_cost.Codex` and 3 more | `fieldkit/antigravity/hooks.py`, `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py` and 10 more | 11 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.price_call` | `tokens.session_cost.price_call` | `fieldkit/lifecycle/costguard.py`, `fieldkit/lifecycle/subslots.py`, `fieldkit/tokens/explore_savings.py` and 1 more | 3 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.prices` | `tokens.session_cost.prices` | `fieldkit/lifecycle/costguard.py`, `fieldkit/lifecycle/subslots.py`, `fieldkit/tokens/explore_savings.py` and 1 more | 2 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.rate` | `tokens.session_cost.rate` | `fieldkit/tokens/explore_savings.py` | 1 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.read` | `tokens.session_cost.Antigravity`, `tokens.session_cost.ClaudeCode`, `tokens.session_cost.Codex` and 3 more | `fieldkit/antigravity/hooks.py`, `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py` and 10 more | 11 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.report` | `tokens.session_cost.report` | - | 1 | stays | needed by `main`, used in `fieldkit/tokens/cost_daily.py` |
| `fn:session_cost.resolve` | `tokens.session_cost.resolve` | `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/lifecycle/board.py` and 4 more | 3 | stays | used outside the command |
| `fn:session_cost.sessions` | `tokens.session_cost.Antigravity`, `tokens.session_cost.ClaudeCode`, `tokens.session_cost.Codex` and 3 more | `fieldkit/antigravity/hooks.py`, `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py` and 10 more | 11 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.stat` | `tokens.session_cost._Row` | - | 0 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `ADAPTERS`, used in `fieldkit/tokens/rotate.py` |
| `fn:session_cost.stem` | `tokens.session_cost._CodexPath` | - | 0 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `Codex`, used in `fieldkit/lifecycle/costguard.py` |
| `fn:session_cost.summarize` | `tokens.session_cost.summarize` | - | 2 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `measure`, used in `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/aiprocs.py`, `fieldkit/lifecycle/routing.py` and 2 more |
| `fn:session_cost.title` | `tokens.session_cost.Antigravity`, `tokens.session_cost.ClaudeCode`, `tokens.session_cost.Codex` and 3 more | `fieldkit/antigravity/hooks.py`, `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py` and 10 more | 11 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.touched_since` | `tokens.session_cost.touched_since` | `fieldkit/lifecycle/aiprocs.py`, `fieldkit/lifecycle/routing.py`, `fieldkit/tokens/cost_daily.py` and 1 more | 0 | stays | keep-python needs it: `session_cost.unpriced_models_since`; used outside the command |
| `fn:session_cost.upper_bound` | `tokens.session_cost.upper_bound` | - | 0 | stays | keep-python needs it: `session_cost.unpriced_models_since`; needed by `price_call`, used in `fieldkit/lifecycle/costguard.py`, `fieldkit/lifecycle/subslots.py`, `fieldkit/tokens/explore_savings.py` and 1 more |
| `fn:session_cost.warning` | `tokens.session_cost.warning` | - | 0 | stays | needed by `main`, used in `fieldkit/tokens/cost_daily.py` |
| `fn:session_cost.when` | `tokens.session_cost.when` | `fieldkit/tokens/cost_daily.py`, `fieldkit/tokens/cost_report.py` | 2 | stays | used outside the command |
| `output:one JSON object per session (NDJSON)` | `tokens.session_cost.main` | `fieldkit/tokens/cost_daily.py` | 1 | stays | used outside the command |
| `output:text table` | `tokens.session_cost.main` | `fieldkit/tokens/cost_daily.py` | 1 | stays | used outside the command |

## rotate

- `fieldkit/tokens/rotate.py` is named by 50 card(s), workflow(s) or page(s): `docs/LONG-HORIZON-TIMERS.md`, `docs/plan/evidence/G15.5-old-reports.md`, `docs/plan/closed/2026-12-11--2026-12-26/rows/G18.32.25.md`, `docs/plan/closed/2026-12-11--2026-12-26/rows/G19.23.md`, `fieldkit/cookbook/enforcement.yaml`, `fieldkit/desk/tools.yaml` and 44 more
- `fieldkit/tokens/rotate_stop.py` is named by 9 card(s), workflow(s) or page(s): `docs/plan/closed/2026-12-11--2026-12-26/rows/G18.32.9.md`, `docs/plan/closed/2026-12-11--2026-12-26/rows/G19.24.md`, `rules/proofs.yaml`, `rust/gorilla-audit/src/rotate_w4.rs`, `rust/gorilla-audit/src/rotate_w4f.rs`, `rust/gorilla-audit/src/rotate_w4m.rs` and 3 more
- `fieldkit/tokens/rotate_window.py` is named by 4 card(s), workflow(s) or page(s): `docs/plan/closed/2026-12-11--2026-12-26/rows/G19.25.md`, `rust/gorilla-audit/src/rotate_w4l.rs`, `tests/rotate_mutations.yaml`, `tests/rotate_window_cwd_mutations.yaml`
- hook: rotate stop hook (Claude Code Stop) (`fieldkit/hookd/server.py`, keep-python)
- hook: rotate check at session start and per turn (`fieldkit/hookd/client.py`, keep-python)
- hook: Antigravity PreInvocation / PostInvocation (`fieldkit/antigravity/hooks.py`, keep-python)

| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `opt:--short` | `tokens.rotate._worktree_branch` | - | 1 | stays | keep-python needs it: `rotate.handover`; needed by `handover`, used in `fieldkit/antigravity/session_start.py`, `fieldkit/tokens/budget.py` |
| `opt:--verify` | `tokens.rotate._worktree_head` | - | 1 | stays | keep-python needs it: `rotate.handover`; needed by `handover`, used in `fieldkit/antigravity/session_start.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate._activity_mtime` | `tokens.rotate._activity_mtime` | - | 1 | stays | keep-python needs it: `rotate.sessions`; needed by `sessions`, used in `fieldkit/lifecycle/roundup.py` |
| `fn:rotate._ago_h` | `tokens.rotate._ago_h` | - | 2 | stays | keep-python needs it: `rotate.finished`; needed by `finished`, used in `fieldkit/tokens/budget.py`, `fieldkit/zero/command.py` |
| `fn:rotate._cell` | `tokens.rotate._cell` | - | 1 | stays | keep-python needs it: `rotate.handover`; needed by `handover`, used in `fieldkit/antigravity/session_start.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate._cumulative_done` | `tokens.rotate._cumulative_done` | - | 2 | stays | keep-python needs it: `rotate.handover`; needed by `handover`, used in `fieldkit/antigravity/session_start.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate._earlier_learned` | `tokens.rotate._earlier_learned` | - | 3 | stays | keep-python needs it: `rotate.handover`; needed by `handover`, used in `fieldkit/antigravity/session_start.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate._facts` | `tokens.rotate._facts` | - | 1 | stays | keep-python needs it: `rotate.measure`; needed by `measure`, used in `fieldkit/antigravity/hooks.py`, `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py` and 5 more |
| `fn:rotate._fmt` | `tokens.rotate._fmt` | - | 0 | stays | keep-python needs it: `rotate_stop._measure_new`; needed by `judged`, used in `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:rotate._fresh_meter` | `tokens.rotate._fresh_meter` | - | 2 | stays | keep-python needs it: `rotate.measure`; needed by `measure`, used in `fieldkit/antigravity/hooks.py`, `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py` and 5 more |
| `fn:rotate._has_lifecycle_rule` | `tokens.rotate._has_lifecycle_rule` | - | 1 | stays | keep-python needs it: `rotate.handover`; needed by `handover`, used in `fieldkit/antigravity/session_start.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate._inherit_work_for_session` | `tokens.rotate._inherit_work_for_session` | - | 1 | stays | keep-python needs it: `rotate.handover`; needed by `handover`, used in `fieldkit/antigravity/session_start.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate._is_archived` | `tokens.rotate._is_archived` | - | 1 | stays | keep-python needs it: `rotate.check`; needed by `check`, used in `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate._journal_rows` | `tokens.rotate._journal_rows` | - | 1 | stays | keep-python needs it: `rotate.takeover`; needed by `reserve_launch`, used in `fieldkit/antigravity/session_start.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate._latest_work` | `tokens.rotate._latest_work` | - | 2 | stays | keep-python needs it: `rotate.takeover`; needed by `reserve_launch`, used in `fieldkit/antigravity/session_start.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate._load` | `tokens.rotate._SourceDefaults` | - | 0 | stays | keep-python needs it: `rotate_stop._measure_new`; needed by `config`, used in `fieldkit/autopilot/job.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate._load_meter` | `tokens.rotate._load_meter` | - | 1 | stays | keep-python needs it: `rotate.measure`; needed by `measure`, used in `fieldkit/antigravity/hooks.py`, `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py` and 5 more |
| `fn:rotate._meter_file` | `tokens.rotate._meter_file` | - | 1 | stays | keep-python needs it: `rotate.measure`; needed by `measure`, used in `fieldkit/antigravity/hooks.py`, `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py` and 5 more |
| `fn:rotate._note_drop` | `tokens.rotate._note_drop` | - | 2 | stays | keep-python needs it: `rotate.measure`; needed by `measure`, used in `fieldkit/antigravity/hooks.py`, `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py` and 5 more |
| `fn:rotate._pr_cache_file` | `tokens.rotate._pr_cache_file` | - | 1 | stays | keep-python needs it: `rotate.pr_state`; needed by `finished`, used in `fieldkit/tokens/budget.py`, `fieldkit/zero/command.py` |
| `fn:rotate._stem` | `tokens.rotate._stem` | - | 1 | stays | keep-python needs it: `rotate.measure`; needed by `measure`, used in `fieldkit/antigravity/hooks.py`, `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py` and 5 more |
| `fn:rotate._surface_data` | `tokens.rotate._surface_data` | - | 5 | stays | keep-python needs it: `rotate_stop._measure_new`; needed by `surface`, used in `fieldkit/antigravity/hooks.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate._table` | `tokens.rotate._table` | - | 1 | stays | keep-python needs it: `rotate.main` |
| `fn:rotate._taken_over_ids` | `tokens.rotate._taken_over_ids` | - | 2 | stays | keep-python needs it: `rotate.check`; needed by `archived_ids`, used in `fieldkit/lifecycle/nextorder.py`, `fieldkit/lifecycle/prwake.py` |
| `fn:rotate._title_from_transcript` | `tokens.rotate._title_from_transcript` | `fieldkit/peers/link_inbox.py`, `fieldkit/tokens/cost_daily.py`, `fieldkit/zero/anchor.py` | 1 | stays | keep-python needs it: `rotate.measure`; used outside the command |
| `fn:rotate._under` | `tokens.rotate._under` | - | 1 | stays | keep-python needs it: `rotate.check`; needed by `check`, used in `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate._user_text` | `tokens.rotate._user_text` | `fieldkit/lifecycle/board.py` | 1 | stays | keep-python needs it: `rotate.measure`; used outside the command |
| `fn:rotate._worktree_branch` | `tokens.rotate._worktree_branch` | - | 1 | stays | keep-python needs it: `rotate.handover`; needed by `handover`, used in `fieldkit/antigravity/session_start.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate._worktree_head` | `tokens.rotate._worktree_head` | - | 1 | stays | keep-python needs it: `rotate.handover`; needed by `handover`, used in `fieldkit/antigravity/session_start.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate.agent_rule` | `tokens.rotate.agent_rule` | `fieldkit/antigravity/hooks.py`, `fieldkit/antigravity/session_start.py` | 3 | stays | keep-python needs it: `rotate_stop._measure_new`; used outside the command |
| `fn:rotate.archived_ids` | `tokens.rotate.archived_ids` | `fieldkit/lifecycle/nextorder.py`, `fieldkit/lifecycle/prwake.py` | 3 | stays | keep-python needs it: `rotate.check`; used outside the command |
| `fn:rotate.caller` | `tokens.rotate.caller` | `fieldkit/tokens/budget.py`, `fieldkit/zero/anchor.py` | 2 | stays | keep-python needs it: `rotate.preflight_check`; used outside the command |
| `fn:rotate.can_compact` | `tokens.rotate.can_compact` | `fieldkit/antigravity/hooks.py`, `fieldkit/antigravity/session_start.py` | 2 | stays | keep-python needs it: `rotate_stop._measure_new`; used outside the command |
| `fn:rotate.cfg_for_source` | `tokens.rotate.cfg_for_source` | `fieldkit/antigravity/hooks.py`, `fieldkit/tokens/budget.py` | 4 | stays | keep-python needs it: `rotate_stop._measure_new`; used outside the command |
| `fn:rotate.compact_act` | `tokens.rotate.compact_act` | - | 1 | stays | keep-python needs it: `rotate.preflight_check`; needed by `preflight_check`, used in `fieldkit/core/preflight.py` |
| `fn:rotate.compact_line` | `tokens.rotate.compact_line` | - | 2 | stays | keep-python needs it: `rotate._zero_lines`; needed by `hook_line`, used in `fieldkit/autopilot/room.py` |
| `fn:rotate.config` | `tokens.rotate.config` | `fieldkit/autopilot/job.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/tokens/budget.py` | 1 | stays | keep-python needs it: `rotate_stop._measure_new`; used outside the command |
| `fn:rotate.coordination_dir` | `tokens.rotate.coordination_dir` | `fieldkit/lifecycle/board.py`, `fieldkit/lifecycle/permanence.py`, `fieldkit/lifecycle/sweep.py` and 3 more | 1 | stays | keep-python needs it: `rotate.handover`; used outside the command |
| `fn:rotate.ctx_lines` | `tokens.rotate.ctx_lines` | `fieldkit/antigravity/hooks.py`, `fieldkit/tokens/budget.py` | 4 | stays | keep-python needs it: `rotate_stop._measure_new`; used outside the command |
| `fn:rotate.get` | `tokens.rotate._SourceDefaults` | - | 0 | stays | keep-python needs it: `rotate_stop._measure_new`; needed by `config`, used in `fieldkit/autopilot/job.py`, `fieldkit/lifecycle/antigravity_harness.py`, `fieldkit/tokens/budget.py` |
| `fn:rotate.judged` | `tokens.rotate.judged` | `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py` | 9 | stays | keep-python needs it: `rotate_stop._measure_new`; used outside the command |
| `fn:rotate.next_step` | `tokens.rotate.next_step` | - | 2 | stays | keep-python needs it: `rotate._hook_line_core`; needed by `hook_line`, used in `fieldkit/autopilot/room.py` |
| `fn:rotate.owner_turn` | `tokens.rotate.owner_turn` | `fieldkit/autopilot/replysize.py` | 2 | stays | keep-python needs it: `rotate._hook_line_core`; used outside the command |
| `fn:rotate.rotation_done_line` | `tokens.rotate.rotation_done_line` | - | 2 | stays | keep-python needs it: `rotate._hook_line_core`; needed by `hook_line`, used in `fieldkit/autopilot/room.py` |
| `fn:rotate.rule_present` | `tokens.rotate.rule_present` | - | 2 | stays | keep-python needs it: `rotate.agents_status` |
| `fn:rotate.rule_text` | `tokens.rotate.rule_text` | - | 3 | stays | keep-python needs it: `rotate.main`; needed by `install_rule`, used in `fieldkit/rules.py` |
| `fn:rotate.start_text` | `tokens.rotate.start_text` | `fieldkit/tokens/budget.py` | 3 | stays | keep-python needs it: `rotate.main`; used outside the command |
| `fn:rotate.surface` | `tokens.rotate.surface` | `fieldkit/antigravity/hooks.py`, `fieldkit/tokens/budget.py` | 3 | stays | keep-python needs it: `rotate_stop._measure_new`; used outside the command |
| `fn:rotate.verdict` | `tokens.rotate.verdict` | - | 2 | stays | keep-python needs it: `rotate_stop._measure_new`; needed by `judged`, used in `fieldkit/autopilot/budget.py`, `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:rotate.warn_line` | `tokens.rotate.warn_line` | - | 2 | stays | keep-python needs it: `rotate._hook_line_core`; needed by `hook_line`, used in `fieldkit/autopilot/room.py` |
| `fn:rotate.window_of` | `tokens.rotate.window_of` | `fieldkit/antigravity/hooks.py` | 4 | stays | keep-python needs it: `rotate_stop._measure_new`; used outside the command |
| `fn:rotate_stop._handover_call` | `tokens.rotate_stop._handover_call` | - | 1 | stays | needed by `stop_refusal`, used in `fieldkit/autopilot/toolrouter.py` |
| `fn:rotate_stop._said_dir` | `tokens.rotate_stop._said_dir` | - | 1 | stays | keep-python needs it: `rotate_stop.repair_mark`; needed by `stop_refusal`, used in `fieldkit/autopilot/toolrouter.py` |
| `fn:rotate_stop._successor` | `tokens.rotate_stop._successor` | - | 1 | stays | needed by `stop_refusal`, used in `fieldkit/autopilot/toolrouter.py` |
| `fn:rotate_stop.permanent_zero` | `tokens.rotate_stop.permanent_zero` | `fieldkit/antigravity/hooks.py`, `fieldkit/lifecycle/nextorder.py`, `fieldkit/tokens/budget.py` and 1 more | 3 | stays | keep-python needs it: `rotate_stop._measure_new`; used outside the command |
| `fn:rotate_stop.read_mark` | `tokens.rotate_stop.read_mark` | - | 2 | stays | keep-python needs it: `rotate_stop.repair_mark`; needed by `stop_refusal`, used in `fieldkit/autopilot/toolrouter.py` |
| `fn:rotate_stop.stop_refusal` | `tokens.rotate_stop.stop_refusal` | `fieldkit/autopilot/toolrouter.py` | 5 | stays | used outside the command |
| `fn:rotate_stop.zero_session` | `tokens.rotate_stop.zero_session` | - | 1 | stays | keep-python needs it: `rotate_stop._measure_new`; needed by `permanent_zero`, used in `fieldkit/antigravity/hooks.py`, `fieldkit/lifecycle/nextorder.py`, `fieldkit/tokens/budget.py` and 1 more |
| `fn:rotate_window.agy_session` | `tokens.rotate_window.agy_session` | `fieldkit/antigravity/session_start.py` | 1 | stays | used outside the command |
| `fn:rotate_window.first_record` | `tokens.rotate_window.start_claude` | `fieldkit/tokens/budget.py` | 1 | stays | keep-python needs it: `rotate_window.start_claude`; used outside the command |
| `fn:rotate_window.wait_for` | `tokens.rotate_window.wait_for` | `fieldkit/antigravity/session_start.py` | 1 | stays | keep-python needs it: `rotate_window.start_claude`; used outside the command |
| `verb:surface` | `tokens.rotate_window.start_claude` | `fieldkit/tokens/budget.py` | 1 | stays | keep-python needs it: `rotate_window.start_claude`; used outside the command |

## agent-sessions

- `fieldkit/agentsessions/cli.py` is named by 0 card(s), workflow(s) or page(s): none
- `fieldkit/agentsessions/core.py` is named by 0 card(s), workflow(s) or page(s): none
- `fieldkit/agentsessions/adapters.py` is named by 0 card(s), workflow(s) or page(s): none
- hook: task / board rows read the session list (`fieldkit/lifecycle/board.py`, rust)

| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `opt:--agent` | `agentsessions.cli.build_parser`, `agentsessions.cli.pick` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--all` | `agentsessions.cli.build_parser`, `agentsessions.cli.run` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--chatgpt` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--cwd` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--database` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--days` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--depth` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--dir` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--home` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--into` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--json` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--limit` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--max-chars` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--out` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--project` | `agentsessions.cli.build_parser`, `agentsessions.cli.run` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--text` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `opt:--wide` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:cli._same_folder` | `agentsessions.cli._same_folder` | - | 1 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:cli.build_parser` | `agentsessions.cli.build_parser` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:cli.current_ids` | `agentsessions.cli.current_ids` | - | 1 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:cli.local_time` | `agentsessions.cli.local_time` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:cli.main` | `agentsessions.cli.main` | `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` | 1 | stays | used outside the command |
| `fn:cli.matches` | `agentsessions.cli.matches` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:cli.messages_of` | `agentsessions.cli.messages_of` | - | 1 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:cli.norm` | `agentsessions.cli._same_folder` | - | 1 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:cli.pick` | `agentsessions.cli.pick` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:cli.provider_of` | `agentsessions.cli.provider_of` | - | 1 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:cli.publish` | `agentsessions.cli.publish` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:cli.run` | `agentsessions.cli.run` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:cli.say` | `agentsessions.cli.say` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:cli.sessions_of` | `agentsessions.cli.sessions_of` | `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` | 1 | stays | used outside the command |
| `fn:cli.shown` | `agentsessions.cli.table_rows` | `fieldkit/send/core.py` | 1 | stays | used outside the command |
| `fn:cli.table_rows` | `agentsessions.cli.table_rows` | `fieldkit/send/core.py` | 1 | stays | used outside the command |
| `fn:cli.walk` | `agentsessions.cli.table_rows` | `fieldkit/send/core.py` | 1 | stays | used outside the command |
| `fn:core._vscdb_histories` | `agentsessions.core._vscdb_histories` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.app_data` | `agentsessions.core.Ctx` | `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` | 1 | stays | used outside the command |
| `fn:core.block_messages` | `agentsessions.core.block_messages` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.close` | `agentsessions.core.Snapshots` | - | 0 | stays | needed by `Ctx`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.entry_pairs` | `agentsessions.core.entry_pairs` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.first` | `agentsessions.core.first` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.get` | `agentsessions.core.Snapshots` | - | 0 | stays | needed by `Ctx`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.history_messages` | `agentsessions.core.history_messages` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.is_history` | `agentsessions.core._vscdb_histories` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.iso` | `agentsessions.core.iso` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.jsonl` | `agentsessions.core.jsonl` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.load_json` | `agentsessions.core.load_json` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.mtime_iso` | `agentsessions.core.mtime_iso` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.pretty` | `agentsessions.core.pretty` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.render` | `agentsessions.core.render` | - | 1 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:core.row` | `agentsessions.core.Session` | - | 1 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.safe` | `agentsessions.core.safe` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `fn:core.sqlite_rows` | `agentsessions.core.sqlite_rows` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.text_of` | `agentsessions.core.text_of` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.vscdb_messages` | `agentsessions.core.vscdb_messages` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:core.vscdb_sessions` | `agentsessions.core.vscdb_sessions` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters._cli_rows` | `agentsessions.adapters.Kiro` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters._dig` | `agentsessions.adapters._dig` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters._json` | `agentsessions.adapters._json` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters._row` | `agentsessions.adapters.ClaudeCode`, `agentsessions.adapters.IbmBob` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters._rows` | `agentsessions.adapters.IbmBob` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters._title_from` | `agentsessions.adapters._title_from` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters.agent_root` | `agentsessions.adapters.Kiro` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters.app_records` | `agentsessions.adapters.app_records` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters.base` | `agentsessions.adapters.Codex` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters.cli_root` | `agentsessions.adapters.Kiro` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters.db` | `agentsessions.adapters.GorillaOpenCode`, `agentsessions.adapters.IbmBob` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters.discover` | `agentsessions.adapters.Adapter`, `agentsessions.adapters.ChatGPT`, `agentsessions.adapters.ClaudeCode` and 5 more | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters.file_history` | `agentsessions.adapters.file_history` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters.messages` | `agentsessions.adapters.Adapter`, `agentsessions.adapters.ChatGPT`, `agentsessions.adapters.ClaudeCode` and 5 more | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters.path` | `agentsessions.adapters.ChatGPT` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters.root` | `agentsessions.adapters.ClaudeCode` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters.stores` | `agentsessions.adapters.Adapter`, `agentsessions.adapters.ChatGPT`, `agentsessions.adapters.ClaudeCode` and 5 more | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters.task_roots` | `agentsessions.adapters.IbmBob` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `fn:adapters.workspace_name` | `agentsessions.adapters.workspace_name` | - | 0 | stays | needed by `sessions_of`, used in `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` |
| `verb:list` | `agentsessions.cli.build_parser`, `agentsessions.cli.run`, `agentsessions.core.block_messages` | - | 0 | stays | needed by `main`, `sessions_of`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/send/core.py`, `fieldkit/session_review.py` and 2 more |
| `verb:table` | `agentsessions.cli.build_parser`, `agentsessions.cli.main`, `agentsessions.cli.run` and 1 more | `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` | 1 | stays | used outside the command |
| `verb:read` | `agentsessions.adapters.app_records`, `agentsessions.cli.build_parser`, `agentsessions.cli.run` and 1 more | - | 0 | stays | needed by `main`, `sessions_of`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/send/core.py`, `fieldkit/session_review.py` and 2 more |
| `verb:agents` | `agentsessions.cli.build_parser`, `agentsessions.cli.current_ids`, `agentsessions.cli.run` and 1 more | `fieldkit/send/core.py`, `fieldkit/sessioncontrol/engine.py` | 1 | stays | used outside the command |
| `verb:current` | `agentsessions.adapters.IbmBob`, `agentsessions.cli.build_parser`, `agentsessions.cli.run` | - | 0 | stays | needed by `main`, `sessions_of`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/send/core.py`, `fieldkit/session_review.py` and 2 more |
| `verb:export` | `agentsessions.adapters.ChatGPT`, `agentsessions.cli.build_parser`, `agentsessions.cli.run` | - | 0 | stays | needed by `main`, `sessions_of`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/send/core.py`, `fieldkit/session_review.py` and 2 more |
| `verb:export-all` | `agentsessions.cli.build_parser`, `agentsessions.cli.run` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |
| `verb:find` | `agentsessions.cli.build_parser`, `agentsessions.cli.run` | - | 0 | stays | needed by `main`, used in `fieldkit/lifecycle/__init__.py`, `fieldkit/session_review.py`, `fieldkit/sessioncontrol/cli.py` |

## sessions

- `fieldkit/lifecycle/__init__.py` is named by 22 card(s), workflow(s) or page(s): `docs/plan/closed/2026-12-11--2026-12-26/rows/G14.104.md`, `docs/plan/closed/2026-12-11--2026-12-26/rows/G18.115.md`, `fieldkit/desk/tools.yaml`, `fieldkit/hog/churn_allow.yaml`, `fieldkit/method/preflight.yaml`, `releases/notes/v0.11.1/page.md` and 16 more

| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `verb:roundup` | `lifecycle.main` | `fieldkit/plan.py` | 4 | stays | keep-python needs it: `__init__.main`; used outside the command |
| `verb:agent-sessions` | `lifecycle.main` | `fieldkit/plan.py` | 4 | stays | keep-python needs it: `__init__.main`; used outside the command |

## handoff

- `fieldkit/handoff.py` is named by 10 card(s), workflow(s) or page(s): `docs/HANDOFF.md`, `fieldkit/desk/tools.yaml`, `fieldkit/method/preflight.yaml`, `releases/notes/v0.10.17/developer.md`, `releases/notes/v0.10.17/page.md`, `rust/gorilla-audit/src/handoff_w5b.rs` and 4 more

| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `opt:--approve` | `handoff.build_parser`, `handoff.dispatch` | - | 0 | stays | keep-python needs it: `handoff.dispatch`, `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--day` | `handoff.build_parser` | - | 0 | stays | keep-python needs it: `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--dry-run` | `handoff.build_parser` | - | 0 | stays | keep-python needs it: `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--economy` | `handoff.build_parser` | - | 0 | stays | keep-python needs it: `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--file` | `handoff.build_parser`, `handoff.fetch_share_link` | - | 0 | stays | keep-python needs it: `handoff.fetch_share_link`, `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--json` | `handoff.build_parser`, `handoff.say` | - | 0 | stays | keep-python needs it: `handoff.main`, `handoff.write_card_hook`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--light-model` | `handoff.build_parser` | - | 0 | stays | keep-python needs it: `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--limit` | `handoff.build_parser` | - | 0 | stays | keep-python needs it: `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--list` | `handoff._run`, `handoff.build_parser` | - | 0 | stays | keep-python needs it: `handoff._run`, `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--model` | `handoff.build_command`, `handoff.build_parser`, `handoff.make_policy_hook` | - | 0 | stays | keep-python needs it: `handoff._run`, `handoff.dispatch`, `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--no-economy` | `handoff.build_parser`, `handoff.make_policy_hook` | - | 0 | stays | keep-python needs it: `handoff._run`, `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--offset` | `handoff.build_parser` | - | 0 | stays | keep-python needs it: `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--project` | `handoff.build_parser` | - | 0 | stays | keep-python needs it: `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--prompt` | `handoff.build_command` | - | 0 | stays | keep-python needs it: `handoff.dispatch`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--provider` | `handoff.build_parser`, `handoff.privacy_gate_hook` | - | 0 | stays | keep-python needs it: `handoff.main`, `handoff.privacy_gate_hook`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--thinking` | `handoff.build_parser` | - | 0 | stays | keep-python needs it: `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `opt:--use-card` | `handoff._run`, `handoff.build_parser`, `handoff.privacy_gate_hook` | - | 0 | stays | keep-python needs it: `handoff._run`, `handoff.main`, `handoff.privacy_gate_hook`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff._base_result` | `handoff._base_result` | - | 0 | stays | keep-python needs it: `handoff.dispatch`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff._claude_id` | `handoff._claude_id` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff._content_text` | `handoff._content_text` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff._find_msg_list` | `handoff._find_msg_list` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff._home_variants` | `handoff._home_variants` | - | 0 | stays | keep-python needs it: `handoff.write_card_hook`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff._iter_opencode_sessions` | `handoff._iter_opencode_sessions` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff._new_card_id` | `handoff._new_card_id` | - | 0 | stays | keep-python needs it: `handoff.fetch_share_link`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff._now` | `handoff._now` | - | 1 | stays | keep-python needs it: `handoff.fetch_share_link`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff._parse_sqlite` | `handoff._parse_sqlite` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff._private_terms_re` | `handoff._private_terms_re` | - | 1 | stays | keep-python needs it: `handoff.write_card_hook`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff._say_policy` | `handoff._say_policy` | - | 0 | stays | keep-python needs it: `handoff.dispatch`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff._short` | `handoff._short` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff._slug` | `handoff._slug` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.add` | `handoff.Collector` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.agent_transcript` | `handoff.agent_transcript` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.approval_hook` | `handoff.approval_hook` | - | 0 | stays | keep-python needs it: `handoff._launch`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.build_card_from_brain_only` | `handoff.build_card_from_brain_only` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.build_card_from_file` | `handoff.build_card_from_file` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.build_card_from_text` | `handoff.build_card_from_text` | - | 0 | stays | keep-python needs it: `handoff.fetch_share_link`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.build_command` | `handoff.build_command` | - | 0 | stays | keep-python needs it: `handoff.dispatch`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.build_parser` | `handoff.build_parser` | - | 0 | stays | keep-python needs it: `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.build_registry` | `handoff.build_registry` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.codex_titles` | `handoff.codex_titles` | `fieldkit/session_review.py` | 0 | stays | keep-python needs it: `handoff._run`; used outside the command |
| `fn:handoff.configured_private_terms` | `handoff.configured_private_terms` | - | 1 | stays | keep-python needs it: `handoff.write_card_hook`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.economy_rules` | `handoff.economy_rules` | - | 0 | stays | keep-python needs it: `handoff.write_card_hook`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.enforcement` | `handoff.enforcement` | - | 0 | stays | keep-python needs it: `handoff.dispatch`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.extract_record` | `handoff.extract_record` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.find_brain_dir` | `handoff.find_brain_dir` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.find_local_json` | `handoff.find_local_json` | `fieldkit/core/contain.py`, `fieldkit/method/mustinclude.py` | 1 | stays | keep-python needs it: `handoff.write_card_hook`; used outside the command |
| `fn:handoff.find_sessions` | `handoff.find_sessions` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.finish` | `handoff.finish` | - | 0 | stays | keep-python needs it: `handoff.main`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.hook` | `handoff.approval_hook`, `handoff.make_policy_hook`, `handoff.make_validate_hook` and 1 more | - | 0 | stays | keep-python needs it: `handoff._launch`, `handoff._run`, `handoff.privacy_gate_hook`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.iter_session_files` | `handoff.iter_session_files` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.lmstudio_models` | `handoff.lmstudio_models` | - | 1 | stays | keep-python needs it: `handoff.dispatch_lmstudio`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.load_config` | `handoff.load_config` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.make_policy_hook` | `handoff.make_policy_hook` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.make_validate_hook` | `handoff.make_validate_hook` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.parse_file` | `handoff.parse_file` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.pick_session` | `handoff.pick_session` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.read_haystack` | `handoff.read_haystack` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.redact` | `handoff.redact` | - | 1 | stays | keep-python needs it: `handoff.write_card_hook`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.redact_hook` | `handoff.redact_hook` | - | 1 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.register` | `handoff.HookRegistry` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.result` | `handoff.Collector` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.run` | `handoff.HookRegistry` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.say` | `handoff.say` | - | 0 | stays | keep-python needs it: `handoff.write_card_hook`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.score_title` | `handoff.score_title` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.session_id` | `handoff.session_id` | - | 0 | stays | keep-python needs it: `handoff.write_card_hook`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.storage_roots` | `handoff.storage_roots` | - | 0 | stays | keep-python needs it: `handoff._run`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.tilde` | `handoff.tilde` | - | 0 | stays | keep-python needs it: `handoff.write_card_hook`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |
| `fn:handoff.to_markdown` | `handoff.HandoffCard` | - | 1 | stays | keep-python needs it: `handoff.write_card_hook`; needed by `main`, used in `fieldkit/lifecycle/antigravity_harness.py` |

## harvest

- `fieldkit/harvest/cli.py` is named by 0 card(s), workflow(s) or page(s): none
- `fieldkit/harvest/discover.py` is named by 3 card(s), workflow(s) or page(s): `fieldkit/desk/tools.yaml`, `rust/gorilla-audit/src/harvest_w5b.rs`, `tests/harvest_mutations.yaml`
- `fieldkit/harvest/index.py` is named by 2 card(s), workflow(s) or page(s): `fieldkit/desk/tools.yaml`, `rust/gorilla-audit/src/harvest_w5c.rs`
- `fieldkit/harvest/read.py` is named by 0 card(s), workflow(s) or page(s): none

| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `opt:--format` | `harvest.cli.main` | - | 0 | stays | keep-python needs it: `cli.main` |
| `opt:--root` | `harvest.cli.main` | - | 0 | stays | keep-python needs it: `cli.main` |
| `fn:cli.cmd_read` | `harvest.cli.cmd_read` | - | 0 | stays | keep-python needs it: `cli.main` |
| `fn:discover._head` | `harvest.discover._head` | - | 1 | stays | keep-python needs it: `discover.run` |
| `fn:discover._is_link` | `harvest.discover._is_link` | - | 0 | stays | keep-python needs it: `discover.run` |
| `fn:discover._key` | `harvest.discover._key` | - | 0 | stays | keep-python needs it: `discover.run` |
| `fn:discover._outermost` | `harvest.discover._outermost` | - | 1 | stays | keep-python needs it: `discover.run` |
| `fn:discover._under_hint` | `harvest.discover._under_hint` | - | 1 | stays | keep-python needs it: `discover.run` |
| `fn:discover.add` | `harvest.discover.walk` | - | 0 | stays | keep-python needs it: `discover.run` |
| `fn:discover.candidates` | `harvest.discover.candidates` | - | 0 | stays | keep-python needs it: `discover.run` |
| `fn:discover.default_roots` | `harvest.discover.default_roots` | - | 1 | stays | keep-python needs it: `discover.run` |
| `fn:discover.discover` | `harvest.discover.discover` | - | 2 | stays | keep-python needs it: `discover.run` |
| `fn:discover.extra_roots` | `harvest.discover.extra_roots` | - | 1 | stays | keep-python needs it: `discover.run` |
| `fn:discover.index` | `harvest.discover.index` | - | 0 | stays | keep-python needs it: `discover.run` |
| `fn:discover.is_secret` | `harvest.discover.is_secret` | - | 1 | stays | keep-python needs it: `discover.run` |
| `fn:discover.load_saved` | `harvest.discover.load_saved` | - | 0 | stays | keep-python needs it: `discover.run` |
| `fn:discover.marker` | `harvest.discover.marker` | - | 1 | stays | keep-python needs it: `discover.run` |
| `fn:discover.scan_dir` | `harvest.discover.scan_dir` | - | 1 | stays | keep-python needs it: `discover.run` |
| `fn:discover.skip_dir` | `harvest.discover.skip_dir` | - | 1 | stays | keep-python needs it: `discover.run` |
| `fn:discover.state_dir` | `harvest.discover.state_dir` | - | 1 | stays | keep-python needs it: `discover.run` |
| `fn:discover.summary` | `harvest.discover.summary` | - | 2 | stays | keep-python needs it: `cli.cmd_discover` |
| `fn:discover.walk` | `harvest.discover.walk` | - | 0 | stays | keep-python needs it: `discover.run` |
| `fn:index._first_para` | `harvest.index._first_para` | - | 1 | stays | keep-python needs it: `index.index_file`; needed by `index_file`, used in `fieldkit/harvest/__init__.py` |
| `fn:index._leading_comments` | `harvest.index._leading_comments` | - | 1 | stays | keep-python needs it: `index.index_file`; needed by `index_file`, used in `fieldkit/harvest/__init__.py` |
| `fn:index._other` | `harvest.index._other` | - | 1 | stays | keep-python needs it: `index.index_file`; needed by `index_file`, used in `fieldkit/harvest/__init__.py` |
| `fn:index._powershell` | `harvest.index._powershell` | - | 1 | stays | keep-python needs it: `index.index_file`; needed by `index_file`, used in `fieldkit/harvest/__init__.py` |
| `fn:index._tokens` | `harvest.index._tokens` | - | 0 | stays | needed by `find`, used in `fieldkit/harvest/__init__.py` |
| `fn:index.find` | `harvest.index.find` | `fieldkit/harvest/__init__.py` | 1 | stays | used outside the command |
| `fn:index.to_markdown` | `harvest.index.to_markdown` | `fieldkit/harvest/__init__.py` | 1 | stays | used outside the command |
| `fn:read._json` | `harvest.read._json` | - | 0 | stays | keep-python needs it: `cli.main` |
| `fn:read._kind` | `harvest.read._kind` | - | 0 | stays | keep-python needs it: `cli.main` |
| `fn:read._lines` | `harvest.read._lines` | - | 1 | stays | keep-python needs it: `cli.main` |
| `fn:read._text` | `harvest.read._text` | - | 0 | stays | keep-python needs it: `cli.main` |
| `fn:read.read` | `harvest.read.read` | - | 3 | stays | keep-python needs it: `cli.main` |
| `fn:read.read_claude` | `harvest.read.read_claude` | - | 0 | stays | keep-python needs it: `cli.main` |
| `fn:read.read_codex` | `harvest.read.read_codex` | - | 0 | stays | keep-python needs it: `cli.main` |
| `fn:read.read_copilot` | `harvest.read.read_copilot` | - | 0 | stays | keep-python needs it: `cli.main` |
| `fn:read.read_gemini` | `harvest.read.read_gemini` | - | 0 | stays | keep-python needs it: `cli.main` |
| `verb:--find` | `harvest.cli.main` | - | 0 | stays | keep-python needs it: `cli.main` |

## capture

- `fieldkit/capture/cli.py` is named by 5 card(s), workflow(s) or page(s): `fieldkit/capture/mutations.yaml`, `rust/gorilla-audit/src/capture_w5b.rs`, `tests/capture/capture_held_back_mutations.yaml`, `tests/parity_map_mutations.yaml`, `tests/testmap.yaml`
- hook: capture hook (journal before processing) (`fieldkit/capture/hook.py`, keep-python)

| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `opt:--closed` | `capture.cli.main` | - | 7 | stays | keep-python needs it: `cli.main` |
| `opt:--json` | `capture.cli.main` | - | 7 | stays | keep-python needs it: `cli.main` |
| `opt:--list` | `capture.cli.main` | - | 7 | stays | keep-python needs it: `cli.main` |
| `opt:--list-apps` | `capture.cli.main` | - | 7 | stays | keep-python needs it: `cli.main` |
| `opt:--peer` | `capture.cli.cmd_ledger`, `capture.cli.cmd_status`, `capture.cli.main` | - | 8 | stays | keep-python needs it: `cli.main` |
| `opt:--strict` | `capture.cli.cmd_scan`, `capture.cli.main` | - | 7 | stays | keep-python needs it: `cli.cmd_scan`, `cli.main` |
| `opt:--top` | `capture.cli.main` | - | 7 | stays | keep-python needs it: `cli.main` |
| `fn:cli._emit` | `capture.cli._emit` | - | 0 | stays | keep-python needs it: `cli.main` |
| `fn:cli._not_built` | `capture.cli._not_built` | - | 0 | stays | keep-python needs it: `cli.main` |
| `fn:cli._sz` | `capture.cli.store_size` | - | 2 | stays | keep-python needs it: `cli.main` |
| `fn:cli.cmd_corrections` | `capture.cli.cmd_corrections` | - | 1 | stays | keep-python needs it: `cli.main` |
| `fn:cli.cmd_coverage` | `capture.cli.cmd_coverage` | - | 1 | stays | keep-python needs it: `cli.main` |
| `fn:cli.cmd_find` | `capture.cli.cmd_find` | - | 1 | stays | keep-python needs it: `cli.main` |
| `fn:cli.cmd_ledger` | `capture.cli.cmd_ledger` | - | 1 | stays | keep-python needs it: `cli.main` |
| `fn:cli.cmd_requests` | `capture.cli.cmd_requests` | - | 1 | stays | keep-python needs it: `cli.main` |
| `fn:cli.cmd_status` | `capture.cli.cmd_status` | - | 1 | stays | keep-python needs it: `cli.main` |
| `fn:cli.cmd_verify` | `capture.cli.cmd_verify` | - | 1 | stays | keep-python needs it: `cli.main` |
| `fn:cli.cmd_workflow` | `capture.cli.cmd_workflow` | - | 1 | stays | keep-python needs it: `cli.main` |
| `fn:cli.store_size` | `capture.cli.store_size` | - | 2 | stays | keep-python needs it: `cli.main` |

## roundup

- `fieldkit/lifecycle/roundup.py` is named by 11 card(s), workflow(s) or page(s): `fieldkit/desk/tools.yaml`, `fieldkit/method/preflight.yaml`, `rules/proofs.yaml`, `rules/rules.yaml`, `rust/gorilla-audit/src/roundup_w5.rs`, `rust/gorilla-audit/src/roundup_w5b.rs` and 5 more
- hook: roundup of open sessions (Zero loop) (`fieldkit/lifecycle/roundup.py`, keep-python)

| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `opt:--all` | `lifecycle.roundup.main` | `fieldkit/lifecycle/__init__.py` | 1 | stays | keep-python needs it: `roundup.main`; used outside the command |
| `opt:--json` | `lifecycle.roundup.main` | `fieldkit/lifecycle/__init__.py` | 1 | stays | keep-python needs it: `roundup.main`; used outside the command |
| `opt:--source` | `lifecycle.roundup.main` | `fieldkit/lifecycle/__init__.py` | 1 | stays | keep-python needs it: `roundup.main`; used outside the command |
| `fn:roundup._allow_file` | `lifecycle.roundup._allow_file` | - | 0 | stays | keep-python needs it: `roundup.main`; needed by `main`, used in `fieldkit/lifecycle/__init__.py` |
| `fn:roundup._clip` | `lifecycle.roundup._clip` | - | 0 | stays | keep-python needs it: `roundup.main`; needed by `main`, used in `fieldkit/lifecycle/__init__.py` |
| `fn:roundup._epoch` | `lifecycle.roundup._epoch` | - | 2 | stays | keep-python needs it: `roundup.gather_others`; needed by `gather_others`, used in `fieldkit/lifecycle/brevity.py` |
| `fn:roundup._fallback_line` | `lifecycle.roundup._fallback_line` | - | 2 | stays | keep-python needs it: `roundup.fanout_refusal`; needed by `fanout_refusal`, used in `fieldkit/autopilot/toolrouter.py` |
| `fn:roundup._is_up` | `lifecycle.roundup._is_up` | - | 1 | stays | keep-python needs it: `roundup.fanout_refusal`; needed by `fanout_refusal`, used in `fieldkit/autopilot/toolrouter.py` |
| `fn:roundup._key` | `lifecycle.roundup._key` | - | 2 | stays | keep-python needs it: `roundup.main`; needed by `main`, used in `fieldkit/lifecycle/__init__.py` |
| `fn:roundup._midnight` | `lifecycle.roundup._midnight` | - | 1 | stays | keep-python needs it: `roundup.allow`; needed by `main`, used in `fieldkit/lifecycle/__init__.py` |
| `fn:roundup._msg_text` | `lifecycle.roundup._msg_text` | `fieldkit/lifecycle/brevity.py` | 1 | stays | keep-python needs it: `roundup.gather_others`; used outside the command |
| `fn:roundup._out_dir` | `lifecycle.roundup._out_dir` | - | 0 | stays | keep-python needs it: `roundup.main`; needed by `main`, used in `fieldkit/lifecycle/__init__.py` |
| `fn:roundup._text` | `lifecycle.roundup._text` | - | 0 | stays | keep-python needs it: `roundup._fold_line`; needed by `main`, used in `fieldkit/lifecycle/__init__.py` |
| `fn:roundup._when` | `lifecycle.roundup._when` | - | 0 | stays | keep-python needs it: `roundup.main`; needed by `main`, used in `fieldkit/lifecycle/__init__.py` |
| `fn:roundup.allow_line` | `lifecycle.roundup.allow_line` | `fieldkit/autopilot/room.py` | 2 | stays | keep-python needs it: `roundup.main`; used outside the command |
| `fn:roundup.allow_state` | `lifecycle.roundup.allow_state` | - | 1 | stays | keep-python needs it: `roundup.main`; needed by `fanout_refusal`, used in `fieldkit/autopilot/toolrouter.py` |
| `fn:roundup.brief` | `lifecycle.roundup.brief` | - | 1 | stays | keep-python needs it: `roundup.handover`; needed by `main`, used in `fieldkit/lifecycle/__init__.py` |
| `fn:roundup.gather_desktop` | `lifecycle.roundup.gather_desktop` | - | 0 | stays | keep-python needs it: `roundup.gather`; needed by `main`, used in `fieldkit/lifecycle/__init__.py` |
| `fn:roundup.hidden_section` | `lifecycle.roundup.hidden_section` | - | 1 | stays | keep-python needs it: `roundup.main`; needed by `main`, used in `fieldkit/lifecycle/__init__.py` |
| `fn:roundup.last_report_any` | `lifecycle.roundup.last_report_any` | - | 2 | stays | keep-python needs it: `roundup.gather_others`; needed by `gather_others`, used in `fieldkit/lifecycle/brevity.py` |
| `fn:roundup.read_transcript` | `lifecycle.roundup.read_transcript` | - | 3 | stays | keep-python needs it: `roundup.gather`; needed by `main`, used in `fieldkit/lifecycle/__init__.py` |
| `fn:roundup.render` | `lifecycle.roundup.render` | - | 2 | stays | keep-python needs it: `roundup.main`; needed by `main`, used in `fieldkit/lifecycle/__init__.py` |
| `fn:roundup.retire` | `lifecycle.roundup.retire` | - | 2 | stays | keep-python needs it: `roundup.main`; needed by `main`, used in `fieldkit/lifecycle/__init__.py` |
| `fn:roundup.send_target` | `lifecycle.roundup.send_target` | - | 1 | stays | keep-python needs it: `roundup.fanout_refusal`; needed by `fanout_refusal`, used in `fieldkit/autopilot/toolrouter.py` |
| `fn:roundup.station_of` | `lifecycle.roundup.station_of` | - | 1 | stays | keep-python needs it: `roundup.fanout_refusal`; needed by `fanout_refusal`, used in `fieldkit/autopilot/toolrouter.py` |
| `fn:roundup.up_chain_targets` | `lifecycle.roundup.up_chain_targets` | - | 1 | stays | keep-python needs it: `roundup.fanout_refusal`; needed by `fanout_refusal`, used in `fieldkit/autopilot/toolrouter.py` |

## teach


| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `verb:propose` | - | - | 0 | no code | no Python code of its own: nothing to remove |
| `output:teaching log .md` | - | - | 0 | no code | no Python code of its own: nothing to remove |

## metrics

- `fieldkit/metrics.py` is named by 4 card(s), workflow(s) or page(s): `fieldkit/desk/tools.yaml`, `fieldkit/method/preflight.yaml`, `rust/gorilla-audit/src/counters_w2c.rs`, `tests/testmap.yaml`

| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `opt:--json` | `metrics.collect`, `metrics.github`, `metrics.lines` and 1 more | - | 2 | stays | keep-python needs it: `metrics.collect`, `metrics.github`, `metrics.lines` and 1 more |
| `opt:--offline` | `metrics.collect`, `metrics.main` | - | 1 | stays | keep-python needs it: `metrics.collect`, `metrics.main` |
| `opt:--since` | `metrics.main` | - | 1 | stays | keep-python needs it: `metrics.main` |
| `opt:--until` | `metrics.main` | - | 1 | stays | keep-python needs it: `metrics.main` |
| `fn:metrics._dt` | `metrics._dt` | - | 1 | stays | keep-python needs it: `metrics.main` |
| `fn:metrics._inside` | `metrics._inside` | - | 0 | stays | keep-python needs it: `metrics.github` |
| `fn:metrics._n` | `metrics._n` | - | 0 | stays | keep-python needs it: `metrics.lines` |
| `fn:metrics._text` | `metrics._text` | - | 0 | stays | keep-python needs it: `metrics.collect` |
| `fn:metrics.net_part` | `metrics.net_part` | - | 2 | stays | keep-python needs it: `metrics.collect` |
| `fn:metrics.read_transcript` | `metrics.read_transcript` | - | 0 | stays | keep-python needs it: `metrics.collect` |
| `fn:metrics.rotations` | `metrics.rotations` | - | 2 | stays | keep-python needs it: `metrics.collect` |
| `fn:metrics.tasks_part` | `metrics.tasks_part` | - | 2 | stays | keep-python needs it: `metrics.collect` |
| `fn:metrics.transcript_files` | `metrics.transcript_files` | - | 0 | stays | keep-python needs it: `metrics.collect` |
| `fn:metrics.transcripts` | `metrics.transcripts` | - | 2 | stays | keep-python needs it: `metrics.collect` |
| `state:state/rotate/handovers.jsonl` | `metrics.collect`, `metrics.lines` | - | 2 | stays | keep-python needs it: `metrics.collect`, `metrics.lines` |

## refusals

- `fieldkit/refusals.py` is named by 11 card(s), workflow(s) or page(s): `docs/plan/closed/2026-12-11--2026-12-26/rows/G18.32.22.md`, `docs/plan/closed/2026-12-11--2026-12-26/rows/G18.32.7.md`, `fieldkit/desk/tools.yaml`, `fieldkit/method/preflight.yaml`, `fieldkit/refusals_policy.yaml`, `releases/notes/v0.9.2/developer.md` and 5 more

| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `opt:--json` | `refusals.main` | - | 0 | stays | keep-python needs it: `refusals.main` |
| `fn:refusals._epoch_t` | `refusals._epoch_t` | - | 0 | stays | keep-python needs it: `refusals.main`; needed by `open_count`, used in `fieldkit/sitrep/gather.py` |
| `fn:refusals._fixture_res` | `refusals._fixture_res` | - | 0 | stays | keep-python needs it: `refusals.main`; needed by `open_count`, used in `fieldkit/sitrep/gather.py` |
| `fn:refusals._load` | `refusals._load` | - | 1 | stays | keep-python needs it: `refusals.unsent`; needed by `sync_quiet`, used in `fieldkit/zero/net.py` |
| `fn:refusals._open_rows` | `refusals._open_rows` | - | 0 | stays | keep-python needs it: `refusals.record`; needed by `record`, used in `fieldkit/autopilot/claude_hook.py`, `fieldkit/autopilot/goal.py`, `fieldkit/lifecycle/__init__.py` and 5 more |
| `fn:refusals._rows` | `refusals._rows` | - | 1 | stays | keep-python needs it: `refusals.unsent`; needed by `sync_quiet`, used in `fieldkit/zero/net.py` |
| `fn:refusals._shown` | `refusals._shown` | - | 0 | stays | keep-python needs it: `refusals.main`; needed by `open_count`, used in `fieldkit/sitrep/gather.py` |
| `fn:refusals.blocking_defect` | `refusals.blocking_defect` | `fieldkit/lifecycle/tasks.py` | 2 | stays | used outside the command |
| `fn:refusals.defects` | `refusals.defects` | `fieldkit/lifecycle/board.py`, `fieldkit/sitrep/gather.py` | 1 | stays | keep-python needs it: `refusals.main`; used outside the command |
| `fn:refusals.hook_text` | `refusals.hook_text` | `fieldkit/autopilot/room.py` | 1 | stays | used outside the command |
| `fn:refusals.is_fixture` | `refusals.is_fixture` | - | 1 | stays | keep-python needs it: `refusals.main`; needed by `open_count`, used in `fieldkit/sitrep/gather.py` |
| `fn:refusals.lost` | `refusals.lost` | `fieldkit/overhead.py` | 1 | stays | used outside the command |
| `fn:refusals.of_job` | `refusals.of_job` | - | 1 | stays | keep-python needs it: `refusals._list_job` |
| `fn:refusals.open_count` | `refusals.open_count` | `fieldkit/sitrep/gather.py` | 0 | stays | keep-python needs it: `refusals.main`; used outside the command |
| `fn:refusals.policy` | `refusals.policy` | - | 0 | stays | keep-python needs it: `refusals.main`; needed by `sync_quiet`, used in `fieldkit/zero/net.py` |
| `fn:refusals.state` | `refusals.state` | `fieldkit/autopilot/override.py`, `fieldkit/method/honesty.py` | 2 | stays | keep-python needs it: `refusals.unsent`; used outside the command |
| `fn:refusals.summary` | `refusals.summary` | - | 2 | stays | keep-python needs it: `refusals.main`; needed by `open_count`, used in `fieldkit/sitrep/gather.py` |

## kpi

- `fieldkit/github/kpi.py` is named by 12 card(s), workflow(s) or page(s): `docs/plan/closed/2026-12-11--2026-12-26/rows/G18.120.md`, `docs/plan/closed/2026-12-11--2026-12-26/rows/G18.60.md`, `docs/plan/closed/2026-12-11--2026-12-26/rows/G18.85.md`, `docs/plan/closed/2026-12-11--2026-12-26/rows/G19.97.md`, `fieldkit/desk/tools.yaml`, `fieldkit/method/preflight.yaml` and 6 more

| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `opt:--json` | `github.kpi.main` | `fieldkit/method/shipdoctor.py` | 2 | stays | keep-python needs it: `kpi.main`; used outside the command |
| `opt:--line` | `github.kpi.main` | `fieldkit/method/shipdoctor.py` | 2 | stays | keep-python needs it: `kpi.main`; used outside the command |
| `opt:--state` | `github.kpi.main` | `fieldkit/method/shipdoctor.py` | 2 | stays | keep-python needs it: `kpi.main`; used outside the command |
| `fn:kpi._err` | `github.kpi._err` | - | 0 | stays | keep-python needs it: `kpi.with_oldest_green`; needed by `main`, used in `fieldkit/method/shipdoctor.py` |
| `fn:kpi.config` | `github.kpi.config` | - | 2 | stays | keep-python needs it: `kpi.run`; needed by `rule_kpi`, used in `fieldkit/lifecycle/keeper.py` |
| `fn:kpi.home` | `github.kpi.home` | `fieldkit/github/refusalrate.py`, `fieldkit/method/cireuse.py` | 0 | stays | keep-python needs it: `kpi.spawn`; used outside the command |
| `fn:kpi.idle_cause` | `github.kpi.idle_cause` | - | 0 | stays | keep-python needs it: `kpi.run`; needed by `main`, used in `fieldkit/method/shipdoctor.py` |
| `fn:kpi.judge` | `github.kpi.judge` | - | 0 | stays | keep-python needs it: `kpi.run`; needed by `main`, used in `fieldkit/method/shipdoctor.py` |
| `fn:kpi.line` | `github.kpi.line` | - | 1 | stays | keep-python needs it: `kpi.main`; needed by `saved_line`, used in `fieldkit/github/ghnow.py`, `fieldkit/reports/jobstate.py` |
| `fn:kpi.render` | `github.kpi.render` | - | 0 | stays | keep-python needs it: `kpi.main`; needed by `main`, used in `fieldkit/method/shipdoctor.py` |
| `fn:kpi.saved` | `github.kpi.saved` | `fieldkit/sitrep/gather.py` | 0 | stays | keep-python needs it: `kpi.main`; used outside the command |
| `fn:kpi.saved_line` | `github.kpi.saved_line` | `fieldkit/github/ghnow.py`, `fieldkit/reports/jobstate.py` | 2 | stays | used outside the command |
| `fn:kpi.unknown` | `github.kpi.values` | - | 1 | stays | keep-python needs it: `kpi.run`; needed by `main`, used in `fieldkit/method/shipdoctor.py` |
| `fn:kpi.values` | `github.kpi.values` | - | 1 | stays | keep-python needs it: `kpi.run`; needed by `main`, used in `fieldkit/method/shipdoctor.py` |

## sessions-read


| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `alias:agent-sessions read ID: one session as readable text` | - | - | 0 | no code | no Python code of its own: nothing to remove |

## sessions-where


| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `alias:agent-sessions agents: where each agent keeps sessions` | - | - | 0 | no code | no Python code of its own: nothing to remove |

## id


| row | Python function | callers outside the command | test files | verdict | reason |
|---|---|---|---|---|---|
| `alias:agent-sessions current: the id of this session` | - | - | 0 | no code | no Python code of its own: nothing to remove |
