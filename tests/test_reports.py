"""The comms and reports harness (fieldkit/reports): one schema, a checker per type that fails on a missing part,
the net sitrep in step with fieldkit zero, the battle rhythm, and the one finish gate."""
import os
import re

import pytest

from fieldkit import reports
from fieldkit.reports import rhythm

TYPES = ["sitrep", "brief", "order", "state", "aar"]


def test_every_type_is_in_the_one_schema_with_its_three_names():
    assert sorted(reports.types()) == sorted(TYPES)
    for r in reports.type_rows():
        assert r["plain"] and r["military"] and r["it_term"], r["type"]


@pytest.mark.parametrize("t", TYPES)
def test_each_example_passes_and_each_empty_template_fails(t):
    assert reports.check(reports.example(t), t)["ok"], reports.check(reports.example(t), t)
    if t != "sitrep":
        d = reports.check(reports.template(t), t)
        assert not d["ok"] and any("FILL:" in p for p in d["problems"])


@pytest.mark.parametrize("t", [t for t in TYPES if t != "sitrep"])
def test_each_required_section_missing_is_a_fail(t):
    text = reports.example(t)
    for s in reports.types()[t]["sections"]:
        if not s.get("min"):
            continue
        cut = re.sub(r"(?ms)^## " + re.escape(s["heading"]) + r"\n.*?(?=^## |\Z)", "", text)
        assert cut != text, (t, s["heading"])
        d = reports.check(cut, t)
        assert not d["ok"] and any(f"missing section: '{s['heading']}'" in p for p in d["problems"]), (t, s)


def test_detect_reads_the_type_line_and_the_headings():
    assert reports.detect(reports.example("aar")) == "aar"
    no_line = reports.example("order").replace("<!-- report: order -->", "")
    assert reports.detect(no_line) == "order"
    assert reports.detect(reports.example("sitrep")) == "sitrep"
    assert reports.detect("# nothing\n\nhello\n") is None


def test_unknown_type_fails():
    assert not reports.check("x", "memo")["ok"]


def test_type_rules_can_fail():
    o = reports.example("order")
    bad = o.replace("so that the owner can verify every job by hand", "now")
    assert any("does not say why" in p for p in reports.check(bad, "order")["problems"])
    bad = o.replace("- Send a sitrep to Zero every 30 minutes and when the job ends.", "- Nothing special.")
    assert any("'Reporting'" in p for p in reports.check(bad, "order")["problems"])
    a = reports.example("aar").replace("1. Zero: check", "1. Check")
    assert any("name who does it" in p for p in reports.check(a, "aar")["problems"])
    b = reports.example("brief").replace("- L15: finish", "- finish")
    assert any("name the station first" in p for p in reports.check(b, "brief")["problems"])
    two = reports.example("order").replace("by hand.", "by hand. Then rest.")
    assert any("more than one sentence" in p for p in reports.check(two, "order")["problems"])


def test_state_rules_can_fail():
    s = reports.example("state")
    assert any("not one of" in p for p in reports.check(s.replace("| not verified |", "| maybe |"), "state")["problems"])
    assert any("no absolute path" in p
               for p in reports.check(s.replace("/srv/jobs/example/check.py", "check.py"), "state")["problems"])
    no_ev = s.replace("C:\\jobs\\example\\schema.yaml exists |", "- |")
    assert any("no evidence" in p for p in reports.check(no_ev, "state")["problems"])


def test_reader_rules_apply_to_every_type():
    b = reports.example("brief").replace("Agree who does what", "Touch base on who does what")
    assert any("idiom" in p for p in reports.check(b, "brief")["problems"])
    long = " ".join(["word"] * 30) + "."
    a = reports.example("aar").replace("- Short job orders with a clear done line.", f"- {long}")
    assert any("30-word sentence" in p for p in reports.check(a, "aar")["problems"])


def test_the_net_sitrep_is_the_same_format_as_fieldkit_zero():
    from fieldkit.zero import net
    req, opt = reports.net_fields()
    assert tuple(req) == tuple(net.SITREP)
    assert tuple(opt) == tuple(net.SITREP4)
    assert tuple(reports.schema()["net"]["states"]) == tuple(net.STATES)
    assert reports.schema()["net"]["max_chars"] == net.SITREP_MAX


FULL = {"job": "j", "state": "WORKING", "branch": "b", "waiting": "-", "not_verified": "-", "shared": "-",
        "started": "s", "done": "d", "now": "n", "left": "l"}


def test_rhythm_flags_late_missing_incomplete_and_skips_off_or_expired():
    now = 100_000.0
    st = {"ok": {"lease_until": now + 60, "sitrep_at": now - 60, "sitrep": FULL},
          "late": {"lease_until": now + 60, "sitrep_at": now - 3 * 3600, "sitrep": FULL},
          "missing": {"lease_until": now + 60},
          "incomplete": {"lease_until": now + 60, "sitrep_at": now - 60, "sitrep": dict(FULL, left="")},
          "off": {"lease_until": now + 60, "off": True},
          "gone": {"lease_until": now - 1}}
    got = {r["station"]: r["status"] for r in rhythm.judge(st, now, interval_min=30, grace_min=10)}
    assert got == {"ok": "OK", "late": "LATE", "missing": "MISSING", "incomplete": "INCOMPLETE"}


def test_finish_gate_collects_reasons_and_fails_closed(monkeypatch):
    from fieldkit.lifecycle import finishgate
    assert finishgate.reasons(None) == []
    monkeypatch.setattr(finishgate, "REASONS", [("x", "fieldkit.no_such_module_here", "f")])
    r = finishgate.reasons("sid")
    assert r and "broken" in r[0]
    assert finishgate.refusal("sid", "stop").startswith("STOP REFUSED")


def test_stop_session_is_refused_on_a_finish_reason(monkeypatch):
    from fieldkit.lifecycle import finishgate, sitrepgate
    monkeypatch.setattr(finishgate, "reasons", lambda sid: ["a stale state file"] if sid == "s1" else [])
    call = {"tool_name": "mcp__ccd_session_mgmt__stop_session", "tool_input": {"session_id": "self"},
            "session_id": "s1"}
    assert "STOP REFUSED" in sitrepgate.stop_refusal(call)
    assert sitrepgate.stop_refusal(dict(call, session_id="s2")) is None
    assert sitrepgate.stop_refusal(dict(call, tool_name="Bash")) is None


def test_the_tool_router_carries_the_stop_gate(monkeypatch):
    from fieldkit.autopilot import toolrouter
    from fieldkit.lifecycle import finishgate
    monkeypatch.setattr(finishgate, "reasons", lambda sid: ["a stale state file"])
    call = {"tool_name": "mcp__ccd_session_mgmt__stop_session", "tool_input": {}, "session_id": "s1"}
    assert "STOP REFUSED" in (toolrouter._jobstate_stop(call) or "")


def test_doctor_holds_on_the_real_files():
    assert reports.doctor() == {"ok": True, "problems": []}


def test_sources_page_names_every_doctrine_source():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "docs", "COMMS-AND-REPORTS-SOURCES.md"), encoding="utf-8") as fh:
        text = fh.read()
    for pub in ("FM 6-0", "ATP 6-0.5", "FM 7-0", "TC 25-20", "ACP 125"):
        assert pub in text, pub
