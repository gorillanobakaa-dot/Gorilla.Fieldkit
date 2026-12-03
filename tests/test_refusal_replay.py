"""Replay of refused calls from session 646b6edb (findings H1-H5, 2026-12-03): a refusal carries a command built
from the call, or says in words what to do. It never prints an example as a command."""
import pytest

from fieldkit.autopilot import say, toolrouter as tr

EXAMPLES = ("pytest", "vctip.exe", "*.py", "needle", "log.txt")


@pytest.mark.parametrize("route", [tr.HEAVY_GUARD, tr.SIZE_FIND_ROUTE, tr.PFIND_ROUTE, tr.READ_ROUTE])
@pytest.mark.parametrize("cmd", [
    "", "cd /tmp/gorilla-web && cargo check 2>&1", "cd /tmp/gorilla-web; cargo check 2>&1", "ls -R",
    "Get-ChildItem -Recurse | Select-Object FullName", "find . -type d", "cat a b",
])
def test_no_refusal_prints_an_example(route, cmd):
    text = tr.message(route, cmd)
    for word in EXAMPLES:
        assert word in cmd or word not in text, (word, text)
    assert len(text.splitlines()) == 2


@pytest.mark.parametrize("row", tr.ROUTES, ids=[r[0] for r in tr.ROUTES])
def test_no_route_row_falls_back_to_an_invented_argument(row):
    got = say.exact_command(row[0], "", row[3])
    assert got is None or got in say.COMPLETE | {say.FK + " ship push", say.FK + " size ."}, got


def test_a_chained_cargo_check_is_never_answered_with_pytest():
    text = tr.message(tr.HEAVY_GUARD, "cd /tmp/gorilla-web; cargo check 2>&1")
    assert "No exact command" in text and "fieldkit guard --" in text and "pytest" not in text
