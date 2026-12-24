"""P52: every tool-router refusal keeps the one-line shape: a header line naming the route, then one indented line."""
import pytest

from fieldkit.autopilot import say, toolrouter as tr

ROWS = [{"route": n, "use": u, "example": e} for n, _p, u, e in tr.ROUTES]
ROWS += [tr.SHIP_PUSH, tr.SHIP_MERGE, tr.WRONG_CHECKOUT, tr.HEAVY_GUARD, tr.OLD_FOLDER_WAIT, tr.PLAIN_LOAD]


@pytest.mark.parametrize("row", ROWS, ids=lambda r: r["route"])
def test_every_refusal_is_a_header_and_one_line(row):
    lines = say.line(row, "").splitlines()
    assert lines[0].startswith("TOOL ROUTER: ") and f"({row['route']})" in lines[0], lines
    assert len(lines[0]) <= 240, lines[0]
    body = [x for x in lines[1:] if x.strip()]
    assert body and body[0].startswith("  "), lines
    assert len(body) <= 2, lines            # the command, and at most one `then` line


def test_the_check_can_fail():
    bad = {"route": "x", "use": "a. b", "example": "e", "command": "a\nb\nc\nd"}
    assert len([x for x in say.line(bad, "").splitlines()[1:] if x.strip()]) > 2
