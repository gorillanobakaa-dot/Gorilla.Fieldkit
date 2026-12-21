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
    (["cost", "--week"], "fieldkit.tokens.cost_daily", ["report", "--since"]),
    (["cost", "--day"], "fieldkit.tokens.cost_daily", ["daily", "--date", date.today().isoformat()]),
    (["cost"], "fieldkit.tokens.cost_daily", ["daily"]),
    (["cost", "abc"], "fieldkit.tokens.cost_daily", ["session", "abc"]),
    (["audit", "F.md"], "fieldkit.auditall", ["relapse", "F.md"]),
    (["verify"], "fieldkit.auditall", ["relapse", "verify"]),
    (["send", "abc", "hi"], "fieldkit.send.cli", ["abc", "hi"]),
    (["control"], "fieldkit.sessioncontrol.cli", []),
]


@pytest.mark.parametrize("argv,module,args", CASES)
def test_verb_reaches_its_tool(calls, argv, module, args):
    assert cli.main(argv) == 0
    assert calls[0][0] == module
    assert calls[0][2][:len(args)] == args


def test_every_route_row_is_tested():
    assert {c[0][0] for c in CASES} == set(core.ROUTES)


def test_week_window_is_seven_days_back():
    assert core.route("cost", ["--week"], today=date(2026, 12, 21))[2] == ["report", "--since", "2026-12-14"]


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
