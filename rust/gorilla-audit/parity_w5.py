"""G17.29 wave 5, the rest: which capabilities of handoff, roundup and harvest run from gorilla-audit (Rust), each with the
test that runs the old Python reader and the Rust verb on the same fixture and compares them field by field, and which
stay in Python because they write, start or change something. parity_gen.py reads MAPPED_W5 and KEEP_W5."""

B = "tests/test_session_parity_w5b.py"
C = "tests/test_session_parity_w5c.py"

MAPPED_W5 = {}
KEEP_W5 = {}


def rust(prefix, names, verb, flag, proof):
    for n in names.split():
        MAPPED_W5[f"{prefix}{n}"] = (verb, flag, proof)


def keep(prefix, names, why):
    for n in names.split():
        KEEP_W5[f"{prefix}{n}"] = why


# ---------- handoff (fieldkit/handoff.py): the read side; a launch stays in Python ----------
LIST = f"{B}::test_list_same_rows"
FILT = f"{B}::test_list_filters_same"
PREV = f"{B}::test_dry_run_preview_same_card"
POL = f"{B}::test_dry_run_policy_and_command_same"
REFU = f"{B}::test_dry_run_refusals_same"
OTH = f"{B}::test_dry_run_other_stores_same_card"
FILE = f"{B}::test_dry_run_file_and_card_same"
HUM = f"{B}::test_human_text_is_the_same"

rust("handoff:opt:", "--list --json", "handoff", "--list", LIST)
rust("handoff:opt:", "--limit --offset --project", "handoff", "--limit", FILT)
rust("handoff:opt:", "--day", "handoff", "--day", f"{B}::test_list_day_filter_same")
rust("handoff:opt:", "--dry-run", "handoff", "--dry-run", PREV)
rust("handoff:opt:", "--approve --economy --no-economy --light-model --model --provider --thinking --prompt", "handoff", "--provider", POL)
rust("handoff:opt:", "--file --use-card", "handoff", "--file", FILE)

rust("handoff:fn:handoff.", "_home_variants tilde storage_roots session_id iter_session_files read_haystack", "handoff", "--list", LIST)
rust("handoff:fn:handoff.", "_iter_opencode_sessions", "handoff", "--list", f"{B}::test_list_opencode_rows_same")
rust("handoff:fn:handoff.", "score_title find_sessions", "handoff", "--dry-run", PREV)
rust("handoff:fn:handoff.", "codex_titles", "handoff", "--dry-run", PREV)
rust("handoff:fn:handoff.", "_content_text extract_record _short add result build_card_from_file to_markdown", "handoff", "--dry-run", PREV)
rust("handoff:fn:handoff.", "_find_msg_list _parse_sqlite parse_file agent_transcript find_brain_dir build_card_from_brain_only", "handoff", "--dry-run", OTH)
rust("handoff:fn:handoff.", "build_card_from_text", "handoff", "--file", FILE)
rust("handoff:fn:handoff.", "_new_card_id", "handoff", "--dry-run", f"{B}::test_card_id_has_the_python_shape")
rust("handoff:fn:handoff.", "_base_result _claude_id _slug economy_rules enforcement build_command make_policy_hook approval_hook", "handoff", "--provider", POL)
rust("handoff:fn:handoff.", "build_registry load_config", "handoff", "--provider", f"{B}::test_config_overrides_same")
rust("handoff:fn:handoff.", "make_validate_hook pick_session", "handoff", "--provider", f"{B}::test_ambiguity_and_validation_same")
rust("handoff:fn:handoff.", "finish", "handoff", "--json", REFU)
rust("handoff:fn:handoff.", "say _say_policy register hook run", "handoff", "--dry-run", HUM)
rust("handoff:fn:handoff.", "build_parser", "handoff", "--provider", f"{B}::test_bad_usage_and_launch_stay_in_python")

why_launch = "starts the other agent (or POSTs the card to LM Studio) and writes the kept card; the preview of what it would start is `handoff --dry-run` in Rust"
keep("handoff:fn:handoff.", "_launch dispatch dispatch_lmstudio", why_launch)
keep("handoff:fn:handoff.", "_run main", "its last step starts the other agent through _launch; --list and --dry-run run from the Rust verb, which `handoff` hands over to only for those")
keep("handoff:fn:handoff.", "write_card_hook", "writes the handoff card files (.json and .md) into ~/.agent-handoff/cards")
keep("handoff:fn:handoff.", "fetch_share_link", "makes a network request to chatgpt.com; the Rust verb opens no connection")
keep("handoff:fn:handoff.", "prompt_choice", "asks a person at a terminal to pick from a menu; the Rust verb never asks and errors where this asks, as the Python verb does when stdin is not a terminal")
KEEP_W5["handoff:output:handoff card .md"] = ("the kept card is a file written into ~/.agent-handoff/cards; its text is built by the Rust preview")
KEEP_W5["handoff:verb:launch into another agent"] = ("starts another agent: `fieldkit handoff` (Python) stays the one that launches")

# ---------- roundup (fieldkit/lifecycle/roundup.py): reading the rows, the briefs as text, the allowance ----------
SIT = f"{C}::test_sitreps_text_is_the_same"
rust("roundup:opt:", "--json", "roundup", "--json", f"{C}::test_sitreps_json_is_the_same_rows")
rust("roundup:fn:roundup.", "_clip _when render hidden_section", "roundup", "sitreps", SIT)
rust("roundup:fn:roundup.", "_key brief", "roundup", "briefs", f"{C}::test_briefs_and_finisher_are_the_same")
rust("roundup:fn:roundup.", "retire", "roundup", "retire", f"{C}::test_retire_lists_the_idle_briefed_sessions")
rust("roundup:fn:roundup.", "_allow_file allow_line allow_state", "roundup", "allow", f"{C}::test_allow_line_is_the_same")
rust("roundup:fn:roundup.", "_text read_transcript", "roundup", "transcript", f"{C}::test_transcript_facts_and_last_report_are_the_same")
rust("roundup:fn:roundup.", "_msg_text last_report_any", "roundup", "last-report", f"{C}::test_transcript_facts_and_last_report_are_the_same")
rust("roundup:fn:roundup.", "_fallback_line _is_up station_of", "roundup", "station", f"{C}::test_station_and_send_target_are_the_same")
rust("roundup:fn:roundup.", "send_target", "roundup", "send-target", f"{C}::test_station_and_send_target_are_the_same")

keep("roundup:opt:", "--off --session --until --up-chain", "opens or ends the owner's up-chain fan-out exception: writes allow.json and its log (owner only, at a terminal)")
keep("roundup:fn:roundup.", "allow allow_off _allow_log _log", "writes or deletes the owner's allowance file and appends its log")
keep("roundup:fn:roundup.", "fanout_refusal _fanout_file", "records every message a session sends in fanout.json and refuses the sixth: it writes on each call")
keep("roundup:fn:roundup.", "handover", "writes one brief file per open session and FINISHER.md; the text of each is built by `roundup briefs` in Rust")
keep("roundup:fn:roundup.", "main", "dispatches handover and allow --up-chain/--off, which write; sitreps, retire and allow (read) run from the Rust verb")
KEEP_W5["roundup:output:one brief per open session + summary"] = ("the brief files are written to disk by handover; their text is `roundup briefs` in Rust")

# ---------- harvest (fieldkit/harvest): the readers and the script-index ranking ----------
HR = f"{C}::test_read_claude_same_events_and_redaction"
rust("harvest:opt:", "--format", "harvest", "--format", HR)
rust("harvest:fn:cli.", "cmd_read", "harvest", "read", HR)
rust("harvest:fn:read.", "_json _kind _text read read_claude", "harvest", "read", HR)
rust("harvest:fn:read.", "read_codex", "harvest", "read", f"{C}::test_read_codex_same_events")
rust("harvest:fn:read.", "read_copilot", "harvest", "read", f"{C}::test_read_copilot_same_events")
rust("harvest:fn:read.", "read_gemini", "harvest", "read", f"{C}::test_read_gemini_same_events")
rust("harvest:fn:index.", "_tokens find", "harvest", "find", f"{C}::test_find_and_markdown_are_the_same")
rust("harvest:fn:index.", "to_markdown", "harvest", "markdown", f"{C}::test_find_and_markdown_are_the_same")
rust("harvest:verb:", "--find", "harvest", "find", f"{C}::test_find_and_markdown_are_the_same")
