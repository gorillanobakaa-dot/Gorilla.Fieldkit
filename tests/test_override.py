"""fieldkit override: one logged pass past a broken workflow gate, never past a hard line (owner order 2026-12-11)."""
import json
import re
from pathlib import Path

import pytest

from fieldkit.autopilot import override, toolrouter

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = {"tool_name": "mcp__ccd_session_mgmt__archive_session", "tool_input": {"session_id": "x"}, "session_id": "S1"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_OVERRIDES_DIR", str(tmp_path / "ov"))
    monkeypatch.setenv("FIELDKIT_REFUSALS_DIR", str(tmp_path / "ref"))
    from fieldkit.autopilot import inbox
    FILED.clear()
    monkeypatch.setattr(inbox, "add", lambda *a, **k: FILED.append(a) or {"n": len(FILED)})   # never the real inbox
    return tmp_path / "ov"


FILED = []


def test_every_core_hard_line_is_listed_as_hardline():
    """Each bullet of rules/CORE.md HARD LINES names a word of core_hard_lines, whose gates are all class hardline."""
    d = override.data()
    text = (ROOT / "rules" / "CORE.md").read_text(encoding="utf-8")
    block = text.split("HARD LINES", 1)[1].split("\n\n", 1)[0]
    bullets = [b for b in re.split(r"\n- ", block)[1:]]
    assert len(bullets) >= 5
    for b in bullets:
        hit = [m for m in d["core_hard_lines"] if m["words"].lower() in b.lower()]
        assert hit, f"HARD LINES bullet not covered in gates.yaml: {b[:60]}"
        for m in hit:
            for g in m["gates"]:
                assert override.gate_class(g, d) == "hardline", g


def test_fast_reader_agrees_with_the_yaml_parser():
    """The hook reads gates.yaml without the YAML parser (hook speed bar); both readers must give the same gates."""
    f, d = override.fast(), override.data()
    assert f["defaults"] == d["defaults"] and f["groups"] == d["groups"]
    assert [(g["id"], g["class"]) for g in f["gates"]] == [(g["id"], g.get("class")) for g in d["gates"]]


def test_a_refused_call_loads_no_yaml_for_the_override_check():
    import subprocess
    import sys
    code = ("import sys;from fieldkit.autopilot import override;override.gate_class('archive-sitrep');"
            "override.allows('archive-sitrep','x',{'session_id':'s'});print('yaml' in sys.modules)")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, cwd=str(ROOT))
    assert r.stdout.strip().splitlines()[-1] == "False", r.stderr


def test_router_gate_ids_are_in_the_yaml():
    ids = {g["id"] for g in override.data()["gates"]}
    for gate, _ in toolrouter.GATES:
        assert gate in ids


def test_unlisted_gate_is_workflow_listed_hardline_is_not():
    assert override.gate_class("brand-new-gate") == "workflow"
    assert override.gate_class("secrets-read") == "hardline"
    assert override.gate_class("archive-sitrep") == "workflow"


def test_grant_refuses_hard_lines_and_empty_reasons(home):
    ok, msg, _ = override.grant("secrets-read", "I really need to read the credentials now", session="S1")
    assert not ok and "HARD LINE" in msg
    ok, msg, _ = override.grant("hold", "push while the hold is set please", session="S1")
    assert not ok
    ok, msg, _ = override.grant("archive-gate", "bug", session="S1")
    assert not ok and "--why" in msg
    assert not (home / "passes").exists() or not list((home / "passes").glob("*.json"))


def test_pass_is_one_shot_logged_and_opens_one_repair(home, tmp_path):
    ok, _, p = override.grant("archive-sitrep", "owner approved 2026-12-11; gate bug", session="S1")
    assert ok
    assert override.allows("archive-sitrep", "ARCHIVE REFUSED (SITREP): x", ARCHIVE)
    assert not override.allows("archive-sitrep", "ARCHIVE REFUSED (SITREP): x", ARCHIVE)     # spent
    rows = [json.loads(x) for x in (home / "ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 1
    r = rows[0]
    assert r["gate"] == "archive-sitrep" and r["session"] == "S1" and "SITREP" in r["refusal"]
    assert r["why"].startswith("owner approved") and r["status"] == "open"
    problems = (tmp_path / "ref" / "coordination" / "ZERO-OPEN-PROBLEMS.md").read_text(encoding="utf-8")
    assert problems.count("override repair: archive-sitrep") == 1
    override.grant("archive-sitrep", "owner approved 2026-12-11; gate bug", session="S1")
    assert override.allows("archive-sitrep", "again", ARCHIVE)
    problems = (tmp_path / "ref" / "coordination" / "ZERO-OPEN-PROBLEMS.md").read_text(encoding="utf-8")
    assert problems.count("override repair: archive-sitrep") == 1          # one repair per gate, not per use
    reps = json.loads((home / "repairs.json").read_text(encoding="utf-8"))
    assert reps["archive-sitrep"]["uses"] == 2


def test_pass_of_another_session_does_not_match(home):
    override.grant("archive-sitrep", "owner approved 2026-12-11; gate bug", session="OTHER")
    assert not override.allows("archive-sitrep", "x", ARCHIVE)


def test_expired_pass_does_not_match(home):
    override.grant("archive-sitrep", "owner approved 2026-12-11; gate bug", session="S1", now=1000.0)
    assert not override.allows("archive-sitrep", "x", ARCHIVE, now=1000.0 + 16 * 60)


def test_hardline_gate_never_allows_even_with_a_forged_pass(home):
    (home / "passes").mkdir(parents=True)
    (home / "passes" / "x.json").write_text(json.dumps(
        {"id": "x", "gates": ["secrets-read"], "session": "", "uses": 5, "expires": 9e12}), encoding="utf-8")
    assert not override.allows("secrets-read", "TOOL ROUTER: a credential file", ARCHIVE)


def test_router_lets_archive_through_with_group_pass(home, monkeypatch):
    """One archive trips two archive gates: the archive-gate group pass covers both, spent once."""
    monkeypatch.setattr(toolrouter, "GATES", (("archive-sitrep", lambda c: "ARCHIVE REFUSED (SITREP): bug"),
                                              ("archive-unread", lambda c: "REFUSED (UNREAD): bug")))
    monkeypatch.setattr(toolrouter, "_claims", lambda c: None)
    monkeypatch.setattr(toolrouter, "_checkout", lambda c: None)
    deny = toolrouter.verdict(ARCHIVE)
    reason = deny["hookSpecificOutput"]["permissionDecisionReason"]
    assert "fieldkit override archive-sitrep" in reason                      # the refusal names its way out
    override.grant("archive-gate", "owner approved 2026-12-11 15:00; gate bug", session="S1")
    assert toolrouter.verdict(ARCHIVE) is None
    assert toolrouter.verdict(ARCHIVE) is not None                           # one call, one use
    rows = (home / "ledger.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(rows) == 2                                                    # both gates logged


def test_router_hard_line_refusal_has_no_override_hint(monkeypatch):
    monkeypatch.setattr(toolrouter, "GATES", (("owner-files", lambda c: "The model exceptions are the owner's"),))
    monkeypatch.setattr(toolrouter, "_claims", lambda c: None)
    monkeypatch.setattr(toolrouter, "_checkout", lambda c: None)
    reason = toolrouter.verdict({"tool_name": "Write", "tool_input": {}})["hookSpecificOutput"]["permissionDecisionReason"]
    assert "fieldkit override" not in reason


def test_brake_files_one_item_and_never_blocks(home):
    d = override.data()
    d["defaults"]["brake_per_day"] = 2
    for i in range(5):
        override.grant("fanout", "message storm is wrong here, gate bug", session=f"S{i}", d=d)
        assert override.allows("fanout", "refused", {"session_id": f"S{i}"}, d=d)     # never blocks
    assert len(FILED) == 1                                                       # ONE item, not one per use
    assert "fanout" in FILED[0][0]


def test_close_marks_rows_and_repair(home, tmp_path):
    override.grant("fanout", "message storm is wrong here, gate bug", session="S1")
    override.allows("fanout", "refused", {"session_id": "S1"})
    assert override.close("fanout", "abcdef1234") == 1
    r = override.report()
    assert r["gates"]["fanout"]["open"] == 0 and r["gates"]["fanout"]["repair"] == "done"
    assert "DONE (abcdef123)" in (tmp_path / "ref" / "coordination" / "ZERO-OPEN-PROBLEMS.md").read_text(encoding="utf-8")


def test_next_order_lease_takeover_with_pass(home, tmp_path, monkeypatch):
    from fieldkit.lifecycle import nextorder
    monkeypatch.setenv("FIELDKIT_NEXTORDER_HOME", str(tmp_path / "no"))
    monkeypatch.setattr(nextorder, "lease_live", lambda *a, **k: True)
    pol = {}
    assert nextorder.take("row-1", "A", 100.0, pol)[0]
    assert not nextorder.take("row-1", "B", 101.0, pol)[0]
    override.grant("next-order", "holder A is a dead session, lease stuck", session="B")
    assert nextorder.take("row-1", "B", 102.0, pol)[0]


def test_shell_hook_route_refusal_passes_hard_line_does_not(home, monkeypatch):
    from fieldkit.autopilot import shell_hook
    cmd = "find / -name foo"
    assert shell_hook.verdict(cmd)[0] == "deny"
    override.grant("tool-router", "pfind is broken on this box today", session="S9")
    assert shell_hook.verdict(cmd, session="S9")[0] == "allow"
    override.grant("tool-router", "pfind is broken on this box today", session="S9")
    assert shell_hook.verdict("git push --force origin main", session="S9")[0] == "deny"


def test_cli(home, capsys):
    assert override.main(["archive-gate", "--why", "owner approved 2026-12-11; gate bug", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"]
    assert override.main(["secrets-read", "--why", "a reason that is long enough"]) == 1
    assert override.main(["gates"]) == 0
    assert override.main(["report"]) == 0
    assert override.main(["close", "fanout"]) == 2


def test_hook_rewording_keeps_the_way_out(monkeypatch, capsys):
    """say.guard_line rewrites a known refusal to two lines; the override line must survive it."""
    import io
    monkeypatch.setattr(toolrouter, "GATES", (("archive-sitrep", lambda c: "ARCHIVE REFUSED (SITREP): none shown. Do this."),))
    monkeypatch.setattr(toolrouter, "_claims", lambda c: None)
    monkeypatch.setattr(toolrouter, "_checkout", lambda c: None)
    toolrouter.hook(io.StringIO(json.dumps(ARCHIVE)))
    reason = json.loads(capsys.readouterr().out)["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason.startswith("ARCHIVE REFUSED: ") and "fieldkit override archive-sitrep --why" in reason


def test_archive_group_covers_zero_retire_and_is_spent_once(home, monkeypatch):
    """Zero archiving itself trips zero-retire after the others: the group pass covers it, so no gate is left over."""
    monkeypatch.setattr(toolrouter, "GATES", tuple((g, lambda c, g=g: f"REFUSED {g}") for g in
                                                   ("archive-nested", "archive-permanence", "zero-retire",
                                                    "archive-sitrep", "archive-unread")))
    monkeypatch.setattr(toolrouter, "_claims", lambda c: None)
    monkeypatch.setattr(toolrouter, "_checkout", lambda c: None)
    assert toolrouter.verdict(ARCHIVE) is not None
    override.grant("archive-gate", "owner ordered this archive; the gate is broken", session="S1")
    assert toolrouter.verdict(ARCHIVE) is None
    assert toolrouter.verdict(ARCHIVE) is not None


def test_hard_line_never_passed_by_archive_group(home, monkeypatch):
    ok, msg, _ = override.grant("hardlines", "I am sure this push is right", session="S1")
    assert not ok and "REFUSED" in msg


def test_two_hook_layers_share_one_pass_for_the_same_message(home):
    """P103: SendMessage and ccd send_message both run the cost guard; a 1-use pass must open both, not only the first."""
    override.grant("cold-wake", "owner approved this wake", uses=1, session="S1", root=home)
    a = {"tool_name": "SendMessage", "session_id": "S1", "tool_input": {"to": "local_x", "message": "hi"}}
    b = {"tool_name": "mcp__ccd_session__send_message", "session_id": "S1", "tool_input": {"session_id": "local_x", "prompt": "hi"}}
    assert override.allows("cold-wake", "r", a, root=home)
    assert override.allows("cold-wake", "r", b, root=home)


def test_the_shared_pass_is_not_a_second_use_for_another_message(home):
    override.grant("cold-wake", "owner approved this wake", uses=1, session="S1", root=home)
    a = {"tool_name": "SendMessage", "session_id": "S1", "tool_input": {"to": "local_x", "message": "hi"}}
    c = {"tool_name": "SendMessage", "session_id": "S1", "tool_input": {"to": "local_x", "message": "other"}}
    assert override.allows("cold-wake", "r", a, root=home)
    assert not override.allows("cold-wake", "r", c, root=home)


def test_a_lost_repair_record_never_files_a_second_problem_row(home, tmp_path):
    """The ZERO-OPEN-PROBLEMS row is the memory: repairs.json lost, the gate still has ONE open row."""
    for _ in range(2):
        override.grant("archive-sitrep", "owner approved 2026-12-11; gate bug", session="S1")
        assert override.allows("archive-sitrep", "x", ARCHIVE)
        (home / "repairs.json").unlink()
    problems = (tmp_path / "ref" / "coordination" / "ZERO-OPEN-PROBLEMS.md").read_text(encoding="utf-8")
    assert problems.count("override repair: archive-sitrep") == 1


def test_one_fanout_pass_opens_both_hook_layers_of_one_message(home, tmp_path, monkeypatch):
    """P111: the fan-out gate refuses a sixth session at SendMessage AND at the forwarded ccd send_message; one pass opens both."""
    from fieldkit.lifecycle import roundup
    monkeypatch.setattr(roundup, "_fanout_file", lambda: tmp_path / "fanout.json")
    monkeypatch.setattr(roundup, "allow_state", lambda now=None: None)
    monkeypatch.setattr(roundup, "FANOUT_MAX", 1)
    monkeypatch.setattr(toolrouter, "GATES", (("fanout", toolrouter._fanout),))
    monkeypatch.setattr(toolrouter, "_claims", lambda c: None)
    monkeypatch.setattr(toolrouter, "_checkout", lambda c: None)
    monkeypatch.setattr(toolrouter, "_joblease", lambda c: None)
    monkeypatch.setattr(toolrouter, "_rest", lambda c, s: None)
    first = {"tool_name": "SendMessage", "session_id": "S1", "tool_input": {"to": "one", "message": "x"}}
    assert toolrouter.verdict(first) is None
    a = {"tool_name": "SendMessage", "session_id": "S1", "tool_input": {"to": "two", "message": "hi"}}
    b = {"tool_name": "mcp__ccd_session_mgmt__send_message", "session_id": "S1", "tool_input": {"session_id": "two", "prompt": "hi"}}
    assert toolrouter.verdict(a) is not None and toolrouter.verdict(b) is not None     # both refused
    override.grant("fanout", "owner ordered a broadcast to all sessions", uses=1, session="S1", root=home)
    assert toolrouter.verdict(a) is None
    assert toolrouter.verdict(b) is None                                               # the second layer shares the pass


def test_group_pass_lifts_the_real_sitrep_refusal(home):
    """P113: the real sitrep gate (not a stand-in) is let through by an archive-gate group pass, as by its own name."""
    call = dict(ARCHIVE, transcript_path="C:/no/such/transcript.jsonl")
    assert "SITREP" in (toolrouter._sitrep(call) or "")
    assert "archive-sitrep" in override.covers("archive-gate")
    override.grant("archive-gate", "owner approved 2026-12-13; sitrep gate bug", session="S1")
    assert toolrouter._passed("archive-sitrep", toolrouter._sitrep(call), call, toolrouter._Spent())
    assert not toolrouter._passed("archive-sitrep", "x", call, toolrouter._Spent())      # one use


def test_every_archive_group_member_is_a_known_gate():
    d = override.data()
    ids = {g["id"] for g in d["gates"]}
    assert set(d["groups"]["archive-gate"]) <= ids


def test_the_antigravity_archive_reads_the_override_its_refusal_advertises(home, monkeypatch):
    """G15.46 item 3: `fieldkit override archive-gate` printed PASS but the Antigravity archive path never read it."""
    from fieldkit.lifecycle import antigravity_harness as h, nested
    monkeypatch.setattr(nested, "_zero_station", lambda: "")

    def post(url, body, csrf, timeout=15.0):
        if url.endswith("/ListConversations"):
            return {"conversations": [{"id": "busy-1", "annotations": {"title": "b"},
                                       "state": {"runState": "RUN_STATE_RUNNING", "updateTime": "2020-01-01T00:00:00Z"}}]}
        return {}
    env = {"ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:1", "ANTIGRAVITY_CSRF_TOKEN": "t", "ANTIGRAVITY_CONVERSATION_ID": "me"}
    with pytest.raises(ValueError, match="ARCHIVE REFUSED"):
        h.archive_conversations(["busy-1"], env=env, http_post=post)
    ok, _, _ = override.grant("archive-gate", "owner approved this archive, the gate is wrong", session="me", agent="antigravity")
    assert ok
    assert h.archive_conversations(["busy-1"], env=env, http_post=post)["ok"]


def test_every_module_that_advertises_the_archive_override_reads_it():
    """Each file that ends a refusal with the override line is served by the tool router (which reads passes) or reads
    them itself."""
    served = {"toolrouter.py", "nested.py", "permanence.py", "sitrepgate.py", "unread_ledger.py", "retire.py",
              "archive_override.py"}
    for f in (ROOT / "fieldkit").rglob("*.py"):
        t = f.read_text(encoding="utf-8")
        if "archive_override" in t and f.name not in served:
            assert "override.allows" in t or "_override_passes" in t, f"{f.name} advertises an override it never reads"


def test_every_archive_check_of_the_router_is_a_workflow_gate_in_the_archive_group():
    """F28: each archive check the router runs is covered by the logged `archive-gate` override it advertises."""
    names = [g for g, _ in toolrouter.GATES if g.startswith("archive-") or g == "zero-retire"]
    assert {"archive-nested", "archive-permanence", "archive-sitrep", "archive-unread", "zero-retire"} <= set(names)
    group = override.covers("archive-gate")
    for g in names:
        assert g in group, f"{g} refuses an archive but the archive-gate override does not cover it"
        assert override.gate_class(g) == "workflow"


def test_the_findings_alarm_says_how_old_each_finding_is():
    """G19.514: the alarm names the age in days and says it is an old fault, not today's speed."""
    import calendar
    import time
    from fieldkit.github import kpi
    now = calendar.timegm(time.strptime("2026-12-28", "%Y-%m-%d"))
    said = kpi._findings_words(["F27"], now)
    assert "F27 (12 days old)" in said and "not today's speed" in said
    assert kpi._findings_words([], now) == "none overdue"
