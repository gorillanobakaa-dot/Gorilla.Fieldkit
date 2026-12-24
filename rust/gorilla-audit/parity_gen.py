"""Regenerate rust/gorilla-audit/parity.yaml from the code (G17.29, stage D0).

    python rust/gorilla-audit/parity_gen.py          # rewrite parity.yaml, keeping every hand-set field
    python rust/gorilla-audit/parity_gen.py --add    # only put in the rows the code has and the map lacks (a small diff)
    python rust/gorilla-audit/parity_gen.py --settle NEW LIKE  # row NEW takes status, reason and proof of row LIKE (a helper cut out of it)
    python rust/gorilla-audit/parity_gen.py --check  # exit 1 when parity.yaml is out of date with the code

What is read from the code, never typed: every option ("--word" literal) of each old reader's modules, every function
(a routine), every state path ("state/...") it writes or reads, and every file that calls it (the risk list).
What is typed by a person (kept across runs, matched by id): status, rust, flag, wave, why, proof.
status is `rust` (the Rust verb does it, proof given), `gap` (not yet; wave says when) or `keep-python` (needs a reason).
"""
import ast
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name("parity.yaml")

# command -> (modules, caller pattern, default wave, what the old name is)
COMMANDS = {
    "relapse": (["fieldkit/desk/relapse.py"], r"desk import relapse|desk\.relapse|fieldkit relapse|fk relapse", 3),
    "relapse-verify": ([], r"relapse verify", 3),
    "cost": (["fieldkit/tokens/cost_daily.py", "fieldkit/tokens/cost_report.py"], r"cost_daily|cost_report|fieldkit cost|fk cost", 1),
    "session-cost": (["fieldkit/tokens/session_cost.py"], r"session[-_]cost", 1),
    "rotate": (["fieldkit/tokens/rotate.py", "fieldkit/tokens/rotate_stop.py", "fieldkit/tokens/rotate_window.py"], r"tokens\.rotate|tokens import rotate|from \. import rotate|fieldkit rotate|fk rotate|rotate_stop", 4),
    "agent-sessions": (["fieldkit/agentsessions/cli.py", "fieldkit/agentsessions/core.py", "fieldkit/agentsessions/adapters.py"], r"agent[-_]sessions|agentsessions", 2),
    "sessions": (["fieldkit/lifecycle/__init__.py"], r"fieldkit sessions|fk sessions|lifecycle\.main", 2),
    "handoff": (["fieldkit/handoff.py"], r"fieldkit handoff|import handoff|fk handoff|from \.handoff|fieldkit\.handoff", 5),
    "harvest": (["fieldkit/harvest/cli.py", "fieldkit/harvest/discover.py", "fieldkit/harvest/index.py", "fieldkit/harvest/read.py"], r"fieldkit harvest|fk harvest|fieldkit\.harvest|from \.harvest|harvest import", 5),
    "capture": (["fieldkit/capture/cli.py"], r"fieldkit capture|capture\.cli|fk capture", 5),
    "roundup": (["fieldkit/lifecycle/roundup.py"], r"roundup", 5),
    "teach": (["fieldkit/teach/__init__.py", "fieldkit/teach/propose.py"], r"fieldkit teach|fk teach|fieldkit\.teach|from \.teach|import teach", 5),
    "metrics": (["fieldkit/metrics.py"], r"fieldkit metrics|fk metrics|import metrics|fieldkit\.metrics", 2),
    "refusals": (["fieldkit/refusals.py"], r"refusals", 2),
    "kpi": (["fieldkit/github/kpi.py"], r"github\.kpi|fieldkit kpi|fk kpi|import kpi", 2),
    "sessions-read": ([], r"sessions-read|agent-sessions read", 2),
    "sessions-where": ([], r"sessions-where|agent-sessions agents", 2),
    "id": ([], r"agent-sessions current|fk id\b|fieldkit id\b", 2),
}

# Capabilities that are not a "--word" or a function: sub-verbs, outputs, aliases. (kind, what, wave)
EXTRA = {
    "relapse": [("verb", "todo", 3), ("verb", "export", 3), ("verb", "verify", 3), ("verb", "open", 3), ("verb", "debts", 3),
                ("verb", "PATH (scan a log)", 3), ("output", "--json (last result as data)", 3),
                ("output", "WORKLIST.md / worklist.json", 3), ("output", "export/*.csv + README.md", 3)],
    "relapse-verify": [("verb", "verify: count again with a second reader, exit 3 if they differ", 3),
                       ("output", "VERIFY.md", 3), ("output", "MANIFEST.json (SHA-256 of every file read and written)", 3)],
    "cost": [("verb", "daily", 1), ("verb", "report", 1), ("verb", "firstcall", 1), ("verb", "reads", 1), ("verb", "session", 1),
             ("verb", "goal", 1), ("verb", "guard", 1), ("verb", "audit", 1), ("verb", "economy", 1),
             ("opt", "--bill", 1), ("opt", "--mine", 1), ("opt", "--peer", 1), ("opt", "--since", 1),
             ("opt", "--until", 1), ("output", "one line for the owner (text)", 1), ("output", "--json one object", 1)],
    "session-cost": [("opt", "--source", 1), ("opt", "--list", 1), ("opt", "--live", 1), ("opt", "--interval", 1),
                     ("opt", "--warn-usd", 1), ("opt", "--calls", 1), ("opt", "--assume", 1), ("opt", "--doctor", 1),
                     ("opt", "--since", 1), ("opt", "--until", 1), ("opt", "--json", 1),
                     ("output", "one JSON object per session (NDJSON)", 1), ("output", "text table", 1)],
    "sessions-read": [("alias", "agent-sessions read ID: one session as readable text", 2)],
    "sessions-where": [("alias", "agent-sessions agents: where each agent keeps sessions", 2)],
    "id": [("alias", "agent-sessions current: the id of this session", 2)],
    "agent-sessions": [("verb", v, 2) for v in ("list", "table", "read", "agents", "current", "export", "export-all", "find")],
    "rotate": [("verb", v, 4) for v in ("check", "handover", "takeover", "successor", "stop-hook", "surface", "measure")]
              + [("output", "state/rotate/meters, verdicts.jsonl, handovers.jsonl", 4)],
    "handoff": [("output", "handoff card .md", 5), ("verb", "launch into another agent", 5)],
    "capture": [("output", "append-only journal", 5)],
    "roundup": [("output", "one brief per open session + summary", 5)],
    "teach": [("verb", "propose", 5), ("output", "teaching log .md", 5)],
    "harvest": [("output", "harvest.json + HARVEST.md", 5), ("verb", "discover", 5), ("verb", "--find", 5)],
    "metrics": [("output", "long-horizon text report", 2)],
    "refusals": [("output", "state/refusals.jsonl + defect rows", 2)],
    "kpi": [("output", "state.json + kpi.json", 2)],
    "sessions": [("verb", v, 2) for v in ("friction", "task", "roundup", "hidden", "procs", "board", "tag", "agent-sessions")],
}

# Done in Rust today (each is re-checked against the built program's help by tests/test_session_parity.py).
# id -> (rust verb, flag that must appear in that verb's help or "", proof)
MAPPED = {
    "relapse:verb:debts": ("relapse", "debts", "relapse debts DIR --ledger FILE"),
    "relapse:verb:PATH (scan a log)": ("relapse", "scan", "relapse scan PATH --out DIR"),
    "cost:opt:--date": ("cost-daily", "--date", "tests/test_session_parity_w1b.py::test_cost_daily_json_is_the_same"),
    "session-cost:opt:--since": ("session-cost", "--since", "tests/test_session_parity_w1.py::test_session_cost_json_is_the_same_for_one_list_calls_assume_window_and_warning"),
    "session-cost:opt:--until": ("session-cost", "--until", "tests/test_session_parity_w1.py::test_session_cost_json_is_the_same_for_one_list_calls_assume_window_and_warning"),
    # wave 2b (G17.29): proven field by field on synthetic stores by tests/test_session_parity_w2b.py
    "sessions-read:alias:agent-sessions read ID: one session as readable text": ("session-read", "--depth", "tests/test_session_parity_w2b.py::test_read_same_agent_id_and_messages"),
    "sessions-where:alias:agent-sessions agents: where each agent keeps sessions": ("session-where", "--home", "tests/test_session_parity_w2b.py::test_where_same_agents_labels_presence_and_paths"),
    "id:alias:agent-sessions current: the id of this session": ("session-id", "--cwd", "tests/test_session_parity_w2b.py::test_id_from_the_environment_matches"),
    # wave 5 (G17.29): teach, proven field by field on fixtures by tests/test_session_parity_w5.py
    "teach:fn:__init__._text": ("teach", "--max-chars", "tests/test_session_parity_w5.py::test_teach_log_is_the_same_text"),
    "teach:fn:__init__.calls": ("teach", "--since", "tests/test_session_parity_w5.py::test_teach_log_is_the_same_text"),
    "teach:fn:__init__.render": ("teach", "--title", "tests/test_session_parity_w5.py::test_teach_log_is_the_same_text"),
    "teach:fn:__init__.write": ("teach", "--max-chars", "tests/test_session_parity_w5.py::test_teach_log_json_counts_and_refusals"),
    "teach:fn:propose._portable": ("teach", "--home", "tests/test_session_parity_w5.py::test_teach_propose_gives_the_same_drafts_field_by_field"),
    "teach:fn:propose._verify_line": ("teach", "propose", "tests/test_session_parity_w5.py::test_teach_propose_gives_the_same_drafts_field_by_field"),
    "teach:fn:propose.parse": ("teach", "propose", "tests/test_session_parity_w5.py::test_teach_propose_gives_the_same_drafts_field_by_field"),
    "teach:fn:propose.program": ("teach", "propose", "tests/test_session_parity_w5.py::test_program_word_is_the_same"),
    "teach:fn:propose.propose": ("teach", "propose", "tests/test_session_parity_w5.py::test_teach_propose_gives_the_same_drafts_field_by_field"),
    "teach:fn:propose.write": ("teach", "--name", "tests/test_session_parity_w5.py::test_teach_propose_name_and_refusals"),
    "teach:verb:propose": ("teach", "propose", "tests/test_session_parity_w5.py::test_teach_propose_gives_the_same_drafts_field_by_field"),
    "teach:output:teaching log .md": ("teach", "--max-chars", "tests/test_session_parity_w5.py::test_teach_log_is_the_same_text"),
}

# Hooks, loops and timers that call an old reader. If the old reader goes, each of these breaks until its row says rust.
HOOKS = [
    ("rotate stop hook (Claude Code Stop)", "rotate", "fieldkit/hookd/server.py", "fieldkit.tokens.rotate --stop-hook", 4),
    ("rotate check at session start and per turn", "rotate", "fieldkit/hookd/client.py", "OK / WARN / ROTATE verdicts", 4),
    ("Antigravity PreInvocation / PostInvocation", "rotate", "fieldkit/antigravity/hooks.py", "rotate.measure + session_cost.Antigravity", 4),
    ("cost guard: brake and idle retire", "session-cost", "fieldkit/lifecycle/costguard.py", "reads session_cost per session", 1),
    ("capture hook (journal before processing)", "capture", "fieldkit/capture/hook.py", "append-only journal", 5),
    ("autopilot budget and checkpoint", "session-cost", "fieldkit/autopilot/budget.py", "dollars of the running session", 1),
    ("roundup of open sessions (Zero loop)", "roundup", "fieldkit/lifecycle/roundup.py", "reads sessions from disk", 5),
    ("task / board rows read the session list", "agent-sessions", "fieldkit/lifecycle/board.py", "agentsessions adapters", 2),
]
SCAN_DIRS = ["fieldkit", "hooks", ".claude", "skills", "docs", "scripts", ".github"]
HAND = ("status", "rust", "flag", "wave", "why", "proof", "proven_by")

# G17.29 wave 3 (relapse, relapse-verify): each row is proven by a field-by-field test of the old Python reader against the Rust verb.
MAPPED.update({
    'relapse:opt:--dest': ('relapse', '--dest', 'tests/test_session_parity_w3.py::test_the_tables_are_the_same_byte_for_byte'),
    'relapse:opt:--format': ('relapse', '--format', 'tests/test_session_parity_w3.py::test_the_work_list_for_a_model_is_the_same_field_by_field'),
    'relapse:opt:--from': ('relapse', '--from', 'tests/test_session_parity_w3.py::test_the_week_against_the_audited_week_is_the_same'),
    'relapse:opt:--help': ('relapse', '', 'tests/test_session_parity_w3.py::test_every_word_table_of_the_python_readers_is_in_the_rust_file'),
    'relapse:opt:--json': ('relapse', '--format', 'tests/test_session_parity_w3.py::test_json_and_open_are_the_same'),
    'relapse:opt:--ledger': ('relapse', '--ledger', 'tests/test_session_parity_w3.py::test_every_branch_of_the_work_list_and_the_tables_is_the_same_on_a_hand_made_result'),
    'relapse:opt:--out': ('relapse', '--out', 'tests/test_session_parity_w3.py::test_the_scan_of_the_fixture_has_work_to_compare'),
    'relapse:opt:--prices': ('relapse', '--prices', 'tests/test_session_parity_w3.py::test_counting_again_gives_the_same_numbers_and_the_same_hashes'),
    'relapse:opt:--to': ('relapse', '--to', 'tests/test_session_parity_w3.py::test_the_week_against_the_audited_week_is_the_same'),
    'relapse:opt:--week': ('relapse', '--week', 'tests/test_session_parity_w3.py::test_the_week_against_the_audited_week_is_the_same'),
    'relapse:fn:relapse._clip': ('relapse', 'show', 'tests/test_session_parity_w3.py::test_the_screen_is_the_same'),
    'relapse:fn:relapse._day': ('relapse', 'show', 'tests/test_session_parity_w3.py::test_the_screen_is_the_same'),
    'relapse:fn:relapse._rest': ('relapse', 'show', 'tests/test_session_parity_w3.py::test_the_screen_is_the_same'),
    'relapse:fn:relapse.cost': ('relapse', 'cost', 'tests/test_session_parity_w3.py::test_the_screen_is_the_same'),
    'relapse:fn:relapse.export': ('relapse', 'export', 'tests/test_session_parity_w3.py::test_the_tables_are_the_same_byte_for_byte'),
    'relapse:fn:relapse.folder': ('relapse', 'show', 'tests/test_session_parity_w3.py::test_the_screen_is_the_same'),
    'relapse:fn:relapse.lines': ('relapse', 'show', 'tests/test_session_parity_w3.py::test_the_screen_is_the_same'),
    'relapse:fn:relapse.main': ('relapse', 'show', 'tests/test_session_parity_w3.py::test_the_screen_is_the_same'),
    'relapse:fn:relapse.result': ('relapse', 'json', 'tests/test_session_parity_w3.py::test_json_and_open_are_the_same'),
    'relapse:fn:relapse.screen': ('relapse', 'show', 'tests/test_session_parity_w3.py::test_the_screen_is_the_same'),
    'relapse:fn:relapse.todo': ('relapse', 'todo', 'tests/test_session_parity_w3.py::test_the_work_list_for_a_person_is_the_same'),
    'relapse:fn:relapse.week': ('relapse', 'week', 'tests/test_session_parity_w3.py::test_the_week_against_the_audited_week_is_the_same'),
    'relapse:fn:relapse.week_table': ('relapse', 'week', 'tests/test_session_parity_w3.py::test_the_week_against_the_audited_week_is_the_same'),
    'relapse:fn:relapse.work_lines': ('relapse', 'show', 'tests/test_session_parity_w3.py::test_every_branch_of_the_work_list_and_the_tables_is_the_same_on_a_hand_made_result'),
    'relapse:verb:todo': ('relapse', 'todo', 'tests/test_session_parity_w3.py::test_the_work_list_for_a_person_is_the_same'),
    'relapse:verb:export': ('relapse', 'export', 'tests/test_session_parity_w3.py::test_the_tables_are_the_same_byte_for_byte'),
    'relapse:verb:verify': ('relapse', 'verify', 'tests/test_session_parity_w3.py::test_counting_again_gives_the_same_numbers_and_the_same_hashes'),
    'relapse:verb:open': ('relapse', 'open', 'tests/test_session_parity_w3.py::test_json_and_open_are_the_same'),
    'relapse:output:--json (last result as data)': ('relapse', 'json', 'tests/test_session_parity_w3.py::test_json_and_open_are_the_same'),
    'relapse:output:WORKLIST.md / worklist.json': ('relapse', 'todo', 'tests/test_session_parity_w3.py::test_the_work_list_for_a_model_is_the_same_field_by_field'),
    'relapse:output:export/*.csv + README.md': ('relapse', 'export', 'tests/test_session_parity_w3.py::test_the_tables_are_the_same_byte_for_byte'),
    'relapse-verify:verb:verify: count again with a second reader, exit 3 if they differ': ('relapse', 'verify', 'tests/test_session_parity_w3.py::test_a_ledger_that_does_not_match_the_log_is_caught_by_both'),
    'relapse-verify:output:VERIFY.md': ('relapse', 'verify', 'tests/test_session_parity_w3.py::test_counting_again_gives_the_same_numbers_and_the_same_hashes'),
    'relapse-verify:output:MANIFEST.json (SHA-256 of every file read and written)': ('relapse', 'verify', 'tests/test_session_parity_w3.py::test_counting_again_gives_the_same_numbers_and_the_same_hashes'),
})

# G17.29 wave 4 (rotate): the rule of rotate.py runs from rust/gorilla-audit/src/rotate_w4.rs, proven field by field.
MAPPED.update({
    'rotate:fn:rotate.verdict': ('rotate verdict', '--context', 'tests/test_session_parity_w4.py::test_the_verdict_is_the_same_over_every_source_model_place_and_size'),
    'rotate:fn:rotate._fmt': ('rotate verdict', '--usd', 'tests/test_session_parity_w4.py::test_every_dollar_line_is_the_same'),
    'rotate:fn:rotate.judged': ('rotate verdict', '--entrypoint', 'tests/test_session_parity_w4.py::test_the_verdict_is_the_same_over_every_source_model_place_and_size'),
    'rotate:fn:rotate.can_compact': ('rotate verdict', '--no-compact', 'tests/test_session_parity_w4.py::test_a_claude_code_that_cannot_compact_can_rotate'),
    'rotate:fn:rotate.window_of': ('rotate window', '--model', 'tests/test_session_parity_w4.py::test_window_and_lines_are_the_same'),
    'rotate:fn:rotate.ctx_lines': ('rotate lines', '--model', 'tests/test_session_parity_w4.py::test_window_and_lines_are_the_same'),
    'rotate:fn:rotate.surface': ('rotate surface', '--entrypoint', 'tests/test_session_parity_w4.py::test_the_surface_and_the_shared_line_are_the_same'),
    'rotate:fn:rotate.agent_rule': ('rotate surface', '--source', 'tests/test_session_parity_w4.py::test_the_surface_and_the_shared_line_are_the_same'),
})


# G17.29 wave 2c (metrics, refusals, kpi): each row is proven by a field-by-field test of the old Python reader against the Rust verb.
MAPPED.update({
    'metrics:opt:--json': ('metrics transcripts', '--json', 'tests/test_session_parity_w2c.py::test_transcripts_are_counted_the_same_field_by_field'),
    'metrics:opt:--offline': ('metrics transcripts', '--offline', 'tests/test_session_parity_w2c.py::test_a_bad_window_is_refused_the_same_way'),
    'metrics:opt:--since': ('metrics transcripts', '--since', 'tests/test_session_parity_w2c.py::test_transcripts_are_counted_the_same_field_by_field'),
    'metrics:opt:--until': ('metrics transcripts', '--until', 'tests/test_session_parity_w2c.py::test_transcripts_are_counted_the_same_field_by_field'),
    'metrics:fn:metrics._dt': ('metrics transcripts', '--since', 'tests/test_session_parity_w2c.py::test_every_date_shape_python_reads_is_read_alike'),
    'metrics:fn:metrics._inside': ('metrics transcripts', '--until', 'tests/test_session_parity_w2c.py::test_transcripts_are_counted_the_same_field_by_field'),
    'metrics:fn:metrics._n': ('metrics report', '--transcripts', 'tests/test_session_parity_w2c.py::test_the_report_lines_are_the_same_text'),
    'metrics:fn:metrics._text': ('metrics transcripts', '--json', 'tests/test_session_parity_w2c.py::test_transcripts_are_counted_the_same_field_by_field'),
    'metrics:fn:metrics.read_transcript': ('metrics transcripts', '--json', 'tests/test_session_parity_w2c.py::test_transcripts_are_counted_the_same_field_by_field'),
    'metrics:fn:metrics.transcript_files': ('metrics transcripts', '--json', 'tests/test_session_parity_w2c.py::test_transcripts_are_counted_the_same_field_by_field'),
    'metrics:fn:metrics.transcripts': ('metrics transcripts', '--json', 'tests/test_session_parity_w2c.py::test_transcripts_are_counted_the_same_field_by_field'),
    'metrics:fn:metrics.rotations': ('metrics rotations', '--handovers', 'tests/test_session_parity_w2c.py::test_rotations_count_the_same'),
    'metrics:state:state/rotate/handovers.jsonl': ('metrics rotations', '--handovers', 'tests/test_session_parity_w2c.py::test_rotations_count_the_same'),
    'refusals:opt:--json': ('refusals list', '--json', 'tests/test_session_parity_w2c.py::test_the_refusals_list_is_the_same_json_byte_for_byte'),
    'refusals:fn:refusals._rows': ('refusals list', '--state', 'tests/test_session_parity_w2c.py::test_the_refusals_list_is_the_same_text'),
    'refusals:fn:refusals._shown': ('refusals list', '--policy', 'tests/test_session_parity_w2c.py::test_fixture_rows_and_bursts_are_dropped_the_same'),
    'refusals:fn:refusals._load': ('refusals list', '--state', 'tests/test_session_parity_w2c.py::test_the_refusals_list_is_the_same_text'),
    'refusals:fn:refusals.defects': ('refusals list', '--state', 'tests/test_session_parity_w2c.py::test_the_refusals_list_is_the_same_text'),
    'refusals:fn:refusals.hook_text': ('refusals hook', '--state', 'tests/test_session_parity_w2c.py::test_the_room_hook_line_is_the_same'),
    'refusals:fn:refusals.open_count': ('refusals hook', '--state', 'tests/test_session_parity_w2c.py::test_the_room_hook_line_is_the_same'),
    'refusals:fn:refusals.is_fixture': ('refusals list', '--policy', 'tests/test_session_parity_w2c.py::test_every_fixture_pattern_of_the_policy_is_understood_by_the_rust_matcher'),
    'refusals:fn:refusals.summary': ('refusals list', '--json', 'tests/test_session_parity_w2c.py::test_the_refusals_list_is_the_same_json_byte_for_byte'),
    'refusals:fn:refusals.state': ('refusals list', '--state', 'tests/test_session_parity_w2c.py::test_the_refusals_list_is_the_same_text'),
    'kpi:opt:--json': ('kpi', '--json', 'tests/test_session_parity_w2c.py::test_the_kpi_table_the_line_and_the_json_are_the_same'),
    'kpi:opt:--line': ('kpi', '--line', 'tests/test_session_parity_w2c.py::test_the_kpi_table_the_line_and_the_json_are_the_same'),
    'kpi:fn:kpi._err': ('kpi judge', '--facts', 'tests/test_session_parity_w2c.py::test_the_nine_kpis_are_judged_the_same'),
    'kpi:fn:kpi.config': ('kpi judge', '--config', 'tests/test_session_parity_w2c.py::test_the_nine_kpis_are_judged_the_same'),
    'kpi:fn:kpi.home': ('kpi', '--state', 'tests/test_session_parity_w2c.py::test_the_kpi_table_the_line_and_the_json_are_the_same'),
    'kpi:fn:kpi.idle_cause': ('kpi judge', '--facts', 'tests/test_session_parity_w2c.py::test_the_judging_reaches_every_status_and_every_cause'),
    'kpi:fn:kpi.judge': ('kpi judge', '--now', 'tests/test_session_parity_w2c.py::test_the_nine_kpis_are_judged_the_same'),
    'kpi:fn:kpi.values': ('kpi judge', '--working', 'tests/test_session_parity_w2c.py::test_the_nine_kpis_are_judged_the_same'),
    'kpi:fn:kpi.unknown': ('kpi judge', '--facts', 'tests/test_session_parity_w2c.py::test_the_nine_kpis_are_judged_the_same'),
    'kpi:fn:kpi.line': ('kpi', '--line', 'tests/test_session_parity_w2c.py::test_the_kpi_table_the_line_and_the_json_are_the_same'),
    'kpi:fn:kpi.render': ('kpi', '--tz-minutes', 'tests/test_session_parity_w2c.py::test_the_kpi_table_the_line_and_the_json_are_the_same'),
    'kpi:fn:kpi.saved': ('kpi', '--state', 'tests/test_session_parity_w2c.py::test_the_kpi_table_the_line_and_the_json_are_the_same'),
})

# keep-python: the reason a person can judge (the owner reads these).
KEEP = {
    'kpi:opt:--tz-minutes': 'it is only the bridge: fieldkit/github/kpi.py passes this flag to the Rust verb; it goes when the old reader goes',
    'refusals:opt:--policy': 'it is only the bridge: fieldkit/refusals.py passes this flag to the Rust verb; it goes when the old reader goes',
    'refusals:opt:--state': 'it is only the bridge: fieldkit/refusals.py passes this flag to the Rust verb; it goes when the old reader goes',
    'metrics:opt:--limit': 'it is the gh call (PRs and CI runs, an argument of `gh`, not an option of fk metrics): it needs the network or the cable by design (gh, the link); the Rust verbs are offline readers',
    'metrics:opt:--state': 'it is the gh call (PRs and CI runs, an argument of `gh`, not an option of fk metrics): it needs the network or the cable by design (gh, the link); the Rust verbs are offline readers',
    'metrics:fn:metrics._gh': 'it is the gh call (PRs and CI runs, an argument of `gh`, not an option of fk metrics): it needs the network or the cable by design (gh, the link); the Rust verbs are offline readers',
    'metrics:fn:metrics.github': 'it is the gh call (PRs and CI runs, an argument of `gh`, not an option of fk metrics): it needs the network or the cable by design (gh, the link); the Rust verbs are offline readers',
    'refusals:opt:--command': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:opt:--test': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals._counted': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals._evaluate': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals._open_row': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals._pytest': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals._save': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.chunks': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.close': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.ingest': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.key_of': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.machine': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.parse_note': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.push': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.record': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.row_id': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.sync': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.sync_quiet': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.test_exists': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.unsent': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.is_readonly': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:fn:refusals.is_stop': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'refusals:output:state/refusals.jsonl + defect rows': 'it is on the WRITING side (a refusal is recorded, a defect opened or closed, a pass saved or sent to Zero); the Rust verbs only read, and the writer stays Python',
    'kpi:opt:--compute': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given (--traffic also reads GitHub)",
    'kpi:opt:--traffic': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given (--traffic also reads GitHub)",
    'kpi:fn:kpi.alarm_text': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.batches': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.blocked': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.collect': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.findings': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.free_slots': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.gh': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.held_by_cap': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.idle': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.keeper_due': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.ledger': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.limit': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.live': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.main_red': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.main_red_from_speed': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.model_budget': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.read_batches': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.read_blocked': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.read_budget': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.read_findings': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.read_free_slots': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.read_idle': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.read_live': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.read_main_red': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.read_pending': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.read_speed': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.rule_kpi': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.run': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.send_zero': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.spawn': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:fn:kpi.speed': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
    'kpi:output:state.json + kpi.json': "it is the computing pass (reads GitHub, the keeper's ports, the cost guard and sessions); the Rust verb reads what that pass saved and judges facts it is given",
}

# G17.29 last 24: the rule that settled each row is the one the rotate verbs already follow (see rotate:verb:check): the Rust program
# READS and never writes, starts nothing and stops nothing. A row that writes, starts or acts stays in Python with the reason; a row
# that is only a helper of a reader that is already proven in Rust points at that proof.
KEEP.update({
    'capture:opt:--check': 'it asks the operating system: `capture state --check` reads switch.json AND the scheduler (schtasks on Windows, systemctl --user on Linux, see fieldkit/capture/switch.py state); the Rust capture verbs read the journal only',
    'capture:opt:--device': 'it STARTS the audit on another computer: capture audit --device opens the cable probe or ssh to that peer (fieldkit/capture/audit.py remote)',
    'capture:opt:--via': 'it STARTS the audit on another computer: --via only picks the road (cable, ssh) that capture audit --device then opens (fieldkit/capture/audit.py remote)',
    'capture:opt:--find': 'it follows a WRITE: capture scripts --find calls scripthub.index first, which rewrites state/capture/scripts/index.json on every call (fieldkit/capture/scripthub.py)',
    'capture:opt:--intent': 'it WRITES and may call a model: capture distill recipes --intent aligns a group into fieldkit/method/workflows/*.yaml with --apply and names it with a model with --name (fieldkit/capture/cli.py _one_recipe)',
    'capture:fn:cli._held_back': 'it decides for _write_recipe whether a recipe is WRITTEN over the file; its only caller writes (fieldkit/capture/cli.py)',
    'capture:fn:cli._procedure': 'it WRITES: with --apply it marks the episodes and writes fieldkit/method/workflows/INTENT.procedure.yaml (fieldkit/capture/cli.py)',
    'capture:fn:cli._write_recipe': 'it WRITES fieldkit/method/workflows/INTENT.yaml (fieldkit/capture/cli.py)',
    'capture:fn:cli._one_recipe': 'it WRITES and may call a model: with --apply it writes fieldkit/method/workflows/INTENT.yaml and .procedure.yaml and marks the episodes; with --name it asks a model (fieldkit/capture/cli.py)',
    'rotate:opt:--accept': 'it is an option of rotate handover, which WRITES (see rotate:verb:handover): it only sets the accept line of the brief for a successor started as a job',
    'rotate:opt:--plan': 'it is an option of rotate handover, which WRITES (see rotate:verb:handover): it only sets the plan row of the brief for a successor started as a job',
    'rotate:fn:rotate._honesty': 'its only caller is rotate handover, which WRITES (see rotate:verb:handover); it runs fieldkit/method/honesty.py, the honesty checker, which has no Rust twin',
    'rotate:fn:rotate._root': 'it only returns fieldkit.core.settings.ROOT for the writers that keep state/rotate (_state_root, state_dir); the Rust verbs take the folder from their own arguments',
    'rotate:fn:rotate.agents_status': 'its only caller is rotate doctor, which WRITES a probe file into state/rotate and asks fieldkit/autopilot/room.py doctor() whether the room hook is wired (no Rust twin)',
    'rotate:fn:rotate.permanence_reasons': 'its only caller is the Stop hook (rotate:verb:stop-hook), which WRITES and STARTS; it runs git and gh through fieldkit/lifecycle/permanence.py, which has no Rust twin',
    'rotate:fn:rotate.sessions': 'it only READS (lists the sessions whose activity falls in the last N hours), but it has three callers that need the Python list: rotate.check (appends verdicts.jsonl), rotate.finished (returns the finished side sessions as two lists, retires nothing; used by the `rotate finished` verb, budget.archive_candidates and zero/command.py) and roundup.gather_others (fieldkit/lifecycle/roundup.py, the roundup for Codex, Antigravity, OpenCode and other non-Claude agents); agent-sessions list has no hours filter and no test compares the two, so no equivalence is claimed',
    'rotate:fn:rotate.ask_ceiling': 'it WRITES: it files the owner question about a paused brain through inbox.add (fieldkit/tokens/rotate.py); its only caller is rotate._hook_line_core, reached through rotate.hook_line from the room hook (autopilot/room.py); rotate check never calls it',
    'rotate:fn:rotate_stop._ceiling_call': 'it only READS (a pattern match on the command text, writes nothing), but its only caller is rotate_stop.stop_refusal, and the Rust stop-refusal gate does NOT port the ceiling rule: it answers exit 4 (ask Python) for every mark with a ceiling at ROTATE and for a permanent Zero whose seat holds an active ceiling, so Python decides all ceiling cases (tests/test_session_parity_w4m.py::test_a_spending_ceiling_is_answered_by_python); stop_refusal and _ceiling_call must stay in Python',
    'roundup:fn:roundup._fold_line': 'it only READS (one transcript line into the facts, in memory), but its only callers are roundup.read_transcript (inside the loop that reads a transcript from the saved offset, and which WRITES the per-transcript cache transcript-facts.json); the Rust sitreps verb does not call it, and no test compares it with a Rust twin, so no equivalence is claimed',
    'roundup:fn:roundup._head': 'it only READS (a hash of the first 512 bytes), but its only caller is roundup.read_transcript, which uses it to decide whether the saved offset in transcript-facts.json still holds; that cache is written by Python only, so the check stays beside it',
    'roundup:fn:roundup._read_json': 'it only READS (a JSON file into a dict, {} when missing or bad), but its only caller is roundup.read_transcript, which loads its own cache transcript-facts.json and writes it back in the same call; the cache stays in Python, so this reader stays with it',
    'rotate:fn:rotate.start_missing': 'its only caller is rotate handover, which WRITES (see rotate:verb:handover); it reads the whole command tree through fieldkit/lifecycle/brieflint.py (no Rust twin)',
    'roundup:fn:roundup.hidden_rows': 'it only GATHERS the hidden desktop sessions from the process table (fieldkit/lifecycle/hidden.py summary_rows, no Rust twin); the Rust renderer takes them as roundup sitreps --hidden FILE.json (wave 5)',
})

# G17.29: two helpers of the refusals list that Rust does inside `refusals list`, proven by the burst and fixture test.
MAPPED.update({
    'refusals:fn:refusals._epoch_t': ('refusals list', '--policy', 'tests/test_session_parity_w2c.py::test_fixture_rows_and_bursts_are_dropped_the_same'),
    'refusals:fn:refusals._fixture_res': ('refusals list', '--policy', 'tests/test_session_parity_w2c.py::test_fixture_rows_and_bursts_are_dropped_the_same'),
})

# Hooks that stay in Python: the same rule. The hook still starts through the Rust front (rust/gorilla-hook), which calls the Python
# decision and falls back to fieldkit/hookd/client.py; a session never runs without its check.
HOOK_KEEP = {
    "rotate stop hook (Claude Code Stop)": "it WRITES and STARTS: the Stop hook runs the keeper tick, the auto-report and the next-order and asks gh for each PR (see rotate:verb:stop-hook); the Rust front rust/gorilla-hook already carries it to the resident Python decision and falls back to the Python client",
    "rotate check at session start and per turn": "the decision WRITES: rotate check appends verdicts.jsonl (see rotate:verb:check); the Rust verdict (rotate verdict) is proven, and the Python entry fieldkit/hookd/client.py stays the one that runs it",
    "Antigravity PreInvocation / PostInvocation": "it WRITES: both calls run rotate.measure, which keeps state/rotate/meters/ID.json (see rotate:verb:measure), and the hook keeps its own state file (fieldkit/antigravity/hooks.py)",
    "cost guard: brake and idle retire": "it ACTS: the brake and the idle retire write retired.json and the hand-over of a session (fieldkit/lifecycle/costguard.py retire); the numbers it reads (session-cost) are Rust and proven in wave 1",
    "capture hook (journal before processing)": "it WRITES: the hook appends to the journal and fsyncs it before anything else (fieldkit/capture/hook.py, store.py); the Rust capture verbs only read the journal",
    "autopilot budget and checkpoint": "it WRITES: hook_pre and hook_post rewrite the job's meter.json on every call (fieldkit/autopilot/budget.py); the dollars it reads (session-cost) are Rust and proven in wave 1",
    "roundup of open sessions (Zero loop)": "the Zero loop runs fieldkit roundup, whose handover, retire and allow WRITE files (fieldkit/lifecycle/roundup.py); the read-only sitreps part is Rust (roundup sitreps) and proven in wave 5",
}

# What the Rust program does today (checked against `gorilla-audit relapse --help`; the test re-checks every one).
RUST = {
    "relapse": ("relapse scan", "the Rust verb is the engine of fk relapse"),
}


def read(p):
    try:
        return (ROOT / p).read_text(encoding="utf-8")
    except OSError:
        return ""


def options(text):
    return sorted(set(re.findall(r"""["'](--[a-z][a-z0-9-]+)["'=\s]""", text)) | set(re.findall(r"""["'](--[a-z][a-z0-9-]+)=""", text)))


def routines(path):
    try:
        tree = ast.parse(read(path))
    except SyntaxError:
        return []
    out = []
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("__"):
            out.append(n.name)
    return sorted(set(out))


def states(text):
    return sorted(set(re.findall(r"""["'](state/[A-Za-z0-9_./*-]+)""", text)))


_TEXTS = None


def _texts():
    """Every text file of the scan folders, read once (the 18 commands share it)."""
    global _TEXTS
    if _TEXTS is None:
        _TEXTS = {}
        for d in SCAN_DIRS:
            base = ROOT / d
            if not base.is_dir():
                continue
            for p in base.rglob("*"):
                if "__pycache__" in p.parts or p.suffix not in (".py", ".yaml", ".yml", ".json", ".md", ".sh", ".ps1"):
                    continue
                try:
                    if p.is_file():
                        _TEXTS[p.relative_to(ROOT).as_posix()] = p.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    pass
    return _TEXTS


def callers(pattern, own):
    rx = re.compile(pattern)
    mine = {Path(m).as_posix() for m in own}
    return sorted(rel for rel, t in _texts().items()       # a plan row is a note, and one comes with nearly every PR
                  if rel not in mine and not rel.startswith("docs/plan/") and rx.search(t))


sys.path.insert(0, str(Path(__file__).resolve().parent))
from parity_w5 import KEEP_W5, MAPPED_W5  # noqa: E402 - wave 5, the rest: handoff, roundup, harvest
MAPPED.update(MAPPED_W5)
KEEP.update(KEEP_W5)


def build(old, with_callers=True):
    old_entries = {}
    for c in (old.get("commands") or {}).values():
        for e in c.get("entries", []):
            old_entries[e["id"]] = e
    cmds = {}
    for name, (mods, pat, wave) in COMMANDS.items():
        present = [m for m in mods if (ROOT / m).is_file()]
        text = "\n".join(read(m) for m in present)
        entries = []

        def add(eid, kind, what, extra=None):
            e = {"id": eid, "kind": kind, "what": what, "status": "gap", "wave": wave, **(extra or {})}
            for k in HAND:
                if k in old_entries.get(eid, {}):
                    e[k] = old_entries[eid][k]
            if eid in MAPPED:
                v, f, pr = MAPPED[eid]
                e.update(status="rust", rust=v, flag=f, proof=pr)
                if any(s in pr for s in ("_w1.py", "_w2b", "_w2c.py")) or re.search(r"_w5[a-z]?\.py", pr):
                    e["proven_by"] = pr
            if eid in KEEP:
                e.update(status="keep-python", why=KEEP[eid])
            entries.append(e)

        for o in options(text):
            add(f"{name}:opt:{o}", "option", o)
        for m in present:
            for r in routines(m):
                add(f"{name}:fn:{Path(m).stem}.{r}", "routine", f"{m}::{r}")
        for kind, what, w in EXTRA.get(name, []):
            add(f"{name}:{kind}:{what}", "option" if kind == "opt" else kind, what, {"wave": w})
        for s in states(text):
            add(f"{name}:state:{s}", "state", s)
        seen = set()
        entries = [e for e in entries if not (e["id"] in seen or seen.add(e["id"]))]
        cmds[name] = {"modules": mods, "modules_present": present, "wave": wave,
                      "callers": callers(pat, mods) if with_callers else [], "entries": entries}
    for e in (old.get("extra") or []):
        pass
    return cmds


def hook_entry(n, c, f, w, wv, old):
    """A hook is a gap until its row says rust (typed by a person, kept across runs, matched by name)."""
    e = {"name": n, "command": c, "file": f, "file_exists": (ROOT / f).is_file(), "what": w, "status": "gap", "wave": wv}
    kept = next((h for h in (old.get("hooks") or []) if h.get("name") == n), {})
    if kept.get("status") == "rust" and kept.get("proof") and kept.get("proven_by"):
        e.update(status="rust", proof=kept["proof"], proven_by=kept["proven_by"])
    elif n in HOOK_KEEP:
        e.update(status="keep-python", why=HOOK_KEEP[n])
    return e


def differences(a, b):
    """Plain sentences for every place parity.yaml and a fresh generation differ (empty = same)."""
    out = [f"top-level {k} differs: {str(a.get(k))[:200]} vs {str(b.get(k))[:200]}" for k in b if k != "commands" and a.get(k) != b.get(k)]
    for name in b["commands"]:
        ca, cb = a["commands"].get(name, {}), b["commands"][name]
        out += [f"{name}: {k} differs: {ca.get(k)} vs {cb.get(k)}" for k in cb if k != "entries" and ca.get(k) != cb.get(k)]
        ia = {e["id"]: e for e in ca.get("entries", [])}
        ib = {e["id"]: e for e in cb["entries"]}
        out += [f"{i} is {'only in parity.yaml' if i in ia else 'only in the code'}" for i in sorted(set(ia) ^ set(ib))]
        out += [f"{i} differs: {ia[i]} vs {ib[i]}" for i in sorted(set(ia) & set(ib)) if ia[i] != ib[i]]
    return out


def add_missing(text, new):
    """-> (the map's text with each row the code has and the map lacks, the ids put in). Every other line stays as it is,
    so two branches that each add an option do not rewrite the same file (2026-12-22: a whole rewrite moved 420 lines
    for one new function)."""
    lines, added = text.splitlines(keepends=True), []
    start = re.compile(r"^(\s*)- id: (.+?)\s*$")

    def where():
        return {m.group(2).strip("'\""): (i, m.group(1)) for i, line in enumerate(lines) if (m := start.match(line))}

    for c in new["commands"].values():
        prev = None
        for e in c["entries"]:
            at = where()
            if e["id"] in at:
                prev = e["id"]
                continue
            known = [x["id"] for x in c["entries"] if x["id"] in at]
            if not known:
                continue                                   # a command with no row yet: the full rewrite writes it
            i, pad = at[prev or known[0]]
            if prev:                                       # after the row before it: skip that row's own lines
                i += 1
                while i < len(lines) and lines[i].startswith(pad + "  "):
                    i += 1
            block = yaml.safe_dump([e], sort_keys=False, allow_unicode=True, width=140)
            lines[i:i] = [pad + x for x in block.splitlines(keepends=True)]
            added.append(e["id"])
            prev = e["id"]
    return "".join(lines), added


KNOWN = ("--add", "--check")


def settle(text, new, like):
    """parity.yaml's text with the status fields of row `like` given to row `new`; no other line moves."""
    rows = {}
    for rid in (new, like):
        rows[rid] = re.search(r"^    - id: " + re.escape(rid) + r"\n(?:      .*\n)+", text, re.M)
        if not rows[rid]:
            raise KeyError(rid)
    fields = re.compile(r"^      status: .*\n(?:      .*\n)*", re.M)
    row = rows[new].group(0)
    return text.replace(row, fields.sub(lambda m: fields.search(rows[like].group(0)).group(0), row))


def _settle_main(names):
    try:
        new, like = names
        text = settle(OUT.read_text(encoding="utf-8"), new, like)
    except (ValueError, KeyError) as e:
        print(f"parity_gen: --settle takes two row ids of parity.yaml, NEW and LIKE ({e}). Nothing was written.", file=sys.stderr)
        return 2
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"parity.yaml: {new} is settled like {like}")
    return 0


def main(argv):
    if argv[:1] == ["--settle"]:
        return _settle_main(argv[1:])
    # 2026-12-22: `parity_gen.py --help` rewrote parity.yaml (16 lines): every word it did not know meant "generate"
    if any(a in ("-h", "--help") for a in argv):
        print(__doc__.strip())
        return 0
    unknown = [a for a in argv if a not in KNOWN]
    if unknown:
        print(f"parity_gen: unknown option {unknown[0]}: it takes --add, --check, --help, or nothing. Nothing was written.",
              file=sys.stderr)
        return 2
    old = yaml.safe_load(OUT.read_text(encoding="utf-8")) if OUT.is_file() else {}
    old = old or {}
    new = {"schema": 1,
           "about": "G17.29 stage D0. Every capability of the 18 old session commands and where it lives in rust/gorilla-audit. "
                    "status: rust | gap (wave says when) | keep-python (why says why). Regenerate: python rust/gorilla-audit/parity_gen.py",
           "waves": {1: "cost options: window, bill, peer, live, guard, doctor (fk cost, fk session-cost); proof = same numbers as the old reader",
                     2: "read-only readers: agent-sessions list/read/where/current/export, sessions, metrics, refusals, kpi",
                     3: "relapse screen verbs in Python today: todo, export, verify, open, --json",
                     4: "rotate: check, handover, takeover, stop hook, Antigravity hooks (highest risk: every session runs them)",
                     5: "writers and launchers: handoff, capture, roundup, teach, harvest"},
           "hooks": [hook_entry(n, c, f, w, wv, old) for n, c, f, w, wv in HOOKS],
           "commands": build(old, "--check" not in argv)}
    text = yaml.safe_dump(new, sort_keys=False, allow_unicode=True, width=140)
    if "--check" in argv:
        # callers are information for the risk list and drift with every other PR: they are not compared
        def core(d):
            d = yaml.safe_load(yaml.safe_dump(d))
            for c in d["commands"].values():
                c.pop("callers", None)
            return d
        msgs = differences(core(yaml.safe_load(OUT.read_text(encoding="utf-8"))), core(new))
        for m in msgs:
            print("parity: " + m, file=sys.stderr)
        if msgs:
            print("parity: NEXT: python rust/gorilla-audit/parity_gen.py --add   (puts in only the missing rows), then --settle NEW LIKE", file=sys.stderr)
        return 1 if msgs else 0
    if "--add" in argv:
        text, added = add_missing(OUT.read_text(encoding="utf-8"), new)
        OUT.write_text(text, encoding="utf-8", newline="\n")
        print(f"parity.yaml: {len(added)} row(s) put in" + "".join(f"\n  {a}" for a in added))
        return 0
    OUT.write_text(text, encoding="utf-8", newline="\n")
    n = sum(len(c["entries"]) for c in new["commands"].values())
    print(f"parity.yaml: {len(new['commands'])} commands, {n} entries")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
