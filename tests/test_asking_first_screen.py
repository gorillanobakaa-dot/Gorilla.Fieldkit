"""G19.143: a command that asks shows at most asking.MOST lines before its first question, and a NEW asker is checked.

COVERED names the files whose real command runs here under asking.counting(most=...). UNCOVERED is the frozen list of
the older askers whose real command is not run here yet (plan row G19.143): it only shrinks. A file that calls
asking.read, pick, question, yes or secret and is on neither list fails: cover it with a run under counting.
"""
import ast
from pathlib import Path

import pytest

from fieldkit import asking
from fieldkit.lifecycle import choice

ROOT = Path(__file__).resolve().parents[1] / "fieldkit"
ASKS = {"read", "pick", "question", "yes", "secret"}
COVERED = {"lifecycle/choice.py": "test_the_model_menu_asks_on_the_first_screen"}
UNCOVERED = {
    "academic/menu.py",
    "autopilot/goal.py",
    "autopilot/inbox.py",
    "bugreport/core.py",
    "buildh/nightpack.py",
    "buildh/releasepublish.py",
    "capture/profiles.py",
    "capture/slate.py",
    "core/heldfile.py",
    "desk/findstart.py",
    "desk/size_screen.py",
    "desk/trashmenu.py",
    "front.py",
    "github/__init__.py",
    "github/engine.py",
    "github/standing.py",
    "handoff.py",
    "kits/blast_radius.py",
    "kits/firefox_scripts/capture_call_log.py",
    "kits/firefox_scripts/compare_browsers_media.py",
    "kits/firefox_scripts/verify_address_bar.py",
    "kits/firefox_scripts/webrtc_selftest.py",
    "kits/hdmi_harness/cli.py",
    "kits/prompt_audit/prompt_deps.py",
    "kits/scriptdir.py",
    "lifecycle/modelexception.py",
    "lifecycle/modelpolicy.py",
    "lifecycle/ownerproof.py",
    "mandate/mandate.py",
    "mandate/upkeep.py",
    "method/shipdoctor.py",
    "method/undo.py",
    "pager.py",
    "peers/link.py",
    "review.py",
    "send/cli.py",
    "session/cli.py",
    "session_selection.py",
    "winadmin/cli.py",
}


def askers(source):
    """-> True when the source calls asking.read/pick/question/yes/secret, as asking.X or as a name imported from asking."""
    tree, names = ast.parse(source), set()
    for x in ast.walk(tree):
        if isinstance(x, ast.ImportFrom) and (x.module or "").split(".")[-1] == "asking":
            names |= {a.asname or a.name for a in x.names if a.name in ASKS}
    for x in ast.walk(tree):
        f = x.func if isinstance(x, ast.Call) else None
        if isinstance(f, ast.Attribute) and f.attr in ASKS and isinstance(f.value, ast.Name) and f.value.id in ("asking", "_asking"):
            return True
        if isinstance(f, ast.Name) and f.id in names:
            return True
    return False


def test_a_new_asker_is_covered_or_the_test_fails():
    found = {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*.py")
             if p.name != "asking.py" and askers(p.read_text(encoding="utf-8"))}
    new = sorted(found - set(COVERED) - UNCOVERED)
    assert not new, f"a command asks a person and no test runs it under asking.counting(most=asking.MOST + 1): {new}"
    assert not set(COVERED) & UNCOVERED, "a covered file is taken off UNCOVERED"
    assert UNCOVERED <= found, f"gone or no longer asking: take off UNCOVERED {sorted(UNCOVERED - found)}"
    assert set(COVERED) <= found and all(callable(globals().get(t)) for t in COVERED.values())


def test_the_scan_can_fail():
    assert askers("from . import asking\nasking.read('?')")
    assert askers("from .asking import yes\nyes('?')")
    assert not askers("x = ask.read('?')\nprint('asking')")


def _rows():
    return [{"agent": "codex", "installed": True, "usable": True, "providers": [
        {"provider": "openai", "usable": True, "private": False, "model_rows": [
            {"model": "gpt-5.5", "usable": True, "reasoning": ["low", "high"]}]}]}]


def test_the_model_menu_asks_on_the_first_screen():
    with asking.counting(asking.MOST + 1):          # the menu's own "more lines" line is one more
        r = choice.pick("code", rows=_rows(), interactive=True, ask=lambda p: "1", out=print)
    assert r["ok"]
    with pytest.raises(AssertionError, match="before the first question"):
        with asking.counting(0):                    # the same real command under a stricter limit fails
            choice.pick("code", rows=_rows(), interactive=True, ask=lambda p: "1", out=print)
