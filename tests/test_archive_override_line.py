"""Every archive refusal ends with the override line (owner 2026-12-12: no session is held hostage by a hook)."""
from fieldkit.autopilot import toolrouter
from fieldkit.lifecycle import archive_override, nested, permanence, sitrepgate
from fieldkit.peers import unread_ledger as ul
from fieldkit.zero import retire

LINE = 'Broken gate? fk override archive-gate --why "..."'
ARCH = "mcp__ccd_session_mgmt__archive_session"


def _call():
    return {"tool_name": ARCH, "tool_input": {"session_id": "self"}, "session_id": "abcd1234-0000",
            "transcript_path": "C:/no/such/transcript.jsonl"}


def test_the_line_is_one_constant():
    assert archive_override.LINE == LINE
    assert archive_override.tail("x").endswith(LINE)
    assert archive_override.tail(archive_override.tail("x")).count(LINE) == 1


def test_sitrep_refusal(monkeypatch):
    assert sitrepgate.archive_refusal(_call()).endswith(LINE)


def test_sitrep_gate_broken_refusal(monkeypatch):
    monkeypatch.setattr(sitrepgate, "archive_refusal", lambda c: 1 / 0)
    assert toolrouter._sitrep(_call()).endswith(LINE)


def test_nested_refusal(monkeypatch):
    monkeypatch.setattr(nested, "verdict", lambda *a, **k: ["NESTED: x"])
    why = nested.pretool(_call(), recs={"local_p": {"cliSessionId": "abcd1234-0000"}}, zero_cli="a522dfa2", now=0)
    assert why.endswith(LINE)


def test_permanence_refusal():
    bad = [{"kind": "UNCOMMITTED", "blocking": True, "root": "r", "branch": "b", "detail": "d", "next": "n", "age_h": 0}]
    assert permanence.archive_refusal(_call(), scan_fn=lambda session: bad).endswith(LINE)


def test_unread_refusal(monkeypatch):
    monkeypatch.setattr(ul, "station_of_session", lambda sid: "claude:abcd1234@x")
    monkeypatch.setattr(ul, "open_rows", lambda me, ids: [{"id": "M-1", "from": "zero"}])
    monkeypatch.setattr(ul, "blocking", lambda rows, seen=None: (rows, []))
    why = ul.archive_refusal(_call())
    assert why and "ARCHIVE REFUSED (UNREAD)" in why and why.endswith(LINE)


def test_zero_retire_refusal(monkeypatch):
    from fieldkit.zero import net
    monkeypatch.setattr(net, "load_net", lambda: {})
    monkeypatch.setattr(retire, "_target_station", lambda call, n: "claude:abcd1234@x")
    monkeypatch.setattr(retire, "verdict", lambda me: {"ok": False, "reason": "no successor"})
    why = retire.pretool(_call())
    assert why and why.endswith(LINE)
