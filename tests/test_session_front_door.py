"""fieldkit session: the front door routes each verb to today's tool (G17.29 stage A). Fakes every tool."""
import json
from datetime import date

import pytest

from fieldkit.session import cli, core

ROWS = [{"id": "aaaa1111", "agent": "claude", "updated": "2026-12-21T10:00:00", "title": "Zero"},
        {"id": "bbbb2222", "agent": "codex", "updated": "2026-12-20T10:00:00", "title": "Other"}]


@pytest.fixture
def calls(monkeypatch):
    log = []
    monkeypatch.setattr(core, "run_target", lambda m, f, a: log.append((m, f, a)) or 0)
    return log


CASES = [
    (["list"], "fieldkit.agentsessions.cli", ["table"]),
    (["find", "zero", "control"], "fieldkit.agentsessions.cli", ["find", "zero", "control"]),
    (["read", "abc"], "fieldkit.agentsessions.cli", ["read", "abc"]),
    (["export", "abc", "--md"], "fieldkit.agentsessions.cli", ["export", "abc"]),
    (["export", "abc", "--json"], "fieldkit.auditall", ["relapse", "export", "abc", "--json"]),
    (["cost", "--week"], "fieldkit.desk.relapse", ["cost", "--week"]),
    (["cost"], "fieldkit.desk.relapse", ["cost", "--week"]),
    (["cost", "--from", "2026-12-01"], "fieldkit.desk.relapse", ["cost", "--from", "2026-12-01"]),
    (["cost", "abc"], "fieldkit.cli", ["session-cost", "abc"]),
    (["audit", "F.md"], "fieldkit.auditall", ["relapse", "F.md"]),
    (["verify"], "fieldkit.auditall", ["relapse", "verify"]),
    (["send", "abc", "hi"], "fieldkit.send.cli", ["abc", "hi"]),
    (["control"], "fieldkit.sessioncontrol.cli", []),
    (["models"], "fieldkit.desk.relapse", ["models"]),
    (["keep"], "fieldkit.desk.relapse", ["archive"]),
    (["where"], "fieldkit.agentsessions.cli", ["agents"]),
    (["id"], "fieldkit.agentsessions.cli", ["current"]),
    (["review", "find", "x"], "fieldkit.cli", ["session-review", "find", "x"]),
    (["selection"], "fieldkit.cli", ["session-review", "select"]),
    (["hidden", "--json"], "fieldkit.cli", ["sessions", "hidden", "--json"]),
    (["sessions", "sweep"], "fieldkit.cli", ["sessions", "sweep"]),
    (["rotate", "check"], "fieldkit.cli", ["rotate", "check"]),
    (["handoff"], "fieldkit.cli", ["handoff"]),
    (["harvest", "x"], "fieldkit.cli", ["harvest", "x"]),
    (["capture", "state"], "fieldkit.cli", ["capture", "state"]),
    (["roundup", "sitreps"], "fieldkit.cli", ["roundup", "sitreps"]),
    (["teach", "--out", "d"], "fieldkit.cli", ["teach", "--out", "d"]),
    (["metrics"], "fieldkit.cli", ["metrics"]),
    (["refusals", "list"], "fieldkit.cli", ["refusals", "list"]),
    (["kpi", "--line"], "fieldkit.cli", ["kpi", "--line"]),
]


@pytest.mark.parametrize("argv,module,args", CASES)
def test_verb_reaches_its_tool(calls, argv, module, args):
    assert cli.main(argv) == 0
    assert calls[0][0] == module
    assert calls[0][2][:len(args)] == args


def test_every_route_row_is_tested():
    assert {c[0][0] for c in CASES} == set(core.ROUTES)


def test_day_is_one_date_for_the_one_reader():
    assert core.route("cost", ["--day"], today=date(2026, 12, 21))[2] == ["cost", "--from", "2026-12-21", "--to", "2026-12-21"]


# every command of the capability inventory (G17.29 round 2): old name -> the verb that reaches it
INVENTORY = {"audit relapse": "audit", "audit relapse verify": "verify", "cost": "cost", "session-cost": "cost",
             "rotate": "rotate", "agent-sessions": "list", "sessions": "sessions", "handoff": "handoff",
             "harvest": "harvest", "capture": "capture", "roundup": "roundup", "teach": "teach", "metrics": "metrics",
             "refusals": "refusals", "kpi": "kpi", "sessions-read": "read", "sessions-where": "where", "id": "id"}


def test_every_inventory_command_is_reachable():
    import pathlib
    import re
    brief = pathlib.Path(__file__).resolve().parents[1] / "state" / "briefs" / "session-harness-capability-inventory.md"
    if brief.exists():                                   # the owner's copy, when this checkout has it
        found = {m.replace("fieldkit ", "", 1) for m in re.findall(r"^## (fieldkit [^\n]*?) --help", brief.read_text("utf-8"), re.M)}
        assert found <= set(INVENTORY), f"inventory commands with no verb: {found - set(INVENTORY)}"
    for old, verb in INVENTORY.items():
        assert verb in core.ROUTES, old


def test_typo_names_closest_and_exits_2(calls, capsys):
    assert cli.main(["lst"]) == 2
    assert "Closest verb: list" in capsys.readouterr().err
    assert not calls


def test_verb_help_has_line_example_old_name(capsys):
    assert cli.main(["cost", "--help"]) == 0
    out = capsys.readouterr().out
    assert "example: fk session cost" in out and "old name:" in out and "fk session-cost" in out


def test_menu_json(capsys):
    assert cli.menu(as_json=True, rows=ROWS) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["ok"] and len(d["sessions"]) == 2 and d["actions"][0]["verb"] == "read"


def test_menu_without_screen_lists_numbers_and_does_not_ask(capsys):
    def boom(_):
        raise AssertionError("asked")
    assert cli.menu(rows=ROWS, input_fn=boom, interactive=False) == 0
    out = capsys.readouterr().out
    assert "1. claude" in out and "2. codex" in out and "NEXT:" in out


def test_menu_interactive_routes_the_choice(calls, capsys):
    answers = iter(["2", "1"])
    assert cli.menu(rows=ROWS, input_fn=lambda _: next(answers), interactive=True) == 0
    assert calls[0][2] == ["read", "bbbb2222"]


def test_menu_bad_number_exits_2(capsys):
    assert cli.menu(rows=ROWS, input_fn=lambda _: "9", interactive=True) == 2


def test_the_help_of_a_verb_names_its_old_name_and_control_gets_no_extra_word(calls):
    assert "old name: fk agent-sessions find" in cli.verb_help("find")
    assert cli.main(["control"]) == 0 and calls[0][2] == []
