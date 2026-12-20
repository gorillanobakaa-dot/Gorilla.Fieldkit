"""Every command the code prints in a NEXT:, hint or warning runs (G15.46: `fk ci main` was a usage error)."""
from pathlib import Path

from fieldkit.core import cmdtree

ROOT = Path(__file__).resolve().parents[1]


def test_no_printed_command_is_unknown():
    found = cmdtree.printed_findings(ROOT / "fieldkit")
    assert found == [], "a command printed by the code does not run:\n" + "\n".join(found)


def test_the_incident_and_its_fix():
    assert cmdtree.printed_problem("fk ci main")                 # ship ci-wait takes a PR number, not `main`
    assert cmdtree.printed_problem("fk nosuchname")
    assert cmdtree.printed_problem("fieldkit nosuchverb now")
    assert cmdtree.printed_problem("fk mainred") == ""
    assert cmdtree.printed_problem("fieldkit ship ci-wait 12 --sha abc") == ""
    assert cmdtree.printed_problem("fk man lessons") == ""
