"""G19.143: a command that asks shows at most asking.MOST lines before its first question, and a NEW asker is checked.

COVERED names the files whose real command runs here under asking.counting(most=...). UNCOVERED is the frozen list of
the older askers whose real command is not run here yet (plan row G19.143), each with its own reason: it only shrinks. A file that calls
asking.read, pick, question, yes or secret and is on neither list fails: cover it with a run under counting.
"""
import ast
from pathlib import Path

import pytest

from fieldkit import asking
from fieldkit.lifecycle import choice

ROOT = Path(__file__).resolve().parents[1] / "fieldkit"
ASKS = {"read", "pick", "question", "yes", "secret"}
COVERED = {"lifecycle/choice.py": "test_the_model_menu_asks_on_the_first_screen",
           "session/cli.py": "test_the_session_menu_asks_on_the_first_screen",
           "send/cli.py": "test_the_send_guide_asks_on_the_first_screen",
           "kits/scriptdir.py": "test_the_script_menu_asks_on_the_first_screen",
           "planclose.py": "test_the_plan_close_review_asks_on_the_first_screen",
           "aiclean/cleaner.py": "test_the_cleaner_asks_on_the_first_screen"}
UNCOVERED = {
    "academic/menu.py": "run(read=...) takes the key reader, but its menu rows come from the live academic tool registry: cover with a fake registry (next)",
    "autopilot/goal.py": "_asked(gid, reg, text, say, isatty) approves a goal in the live goal registry: needs a fake registry",
    "autopilot/inbox.py": "_ask_send(plan, say) sends the inbox plan to GitHub on yes: needs a fake plan and no network",
    "bugreport/core.py": "ask_yes(question) reads the real keyboard (no ask argument): needs an injection point first",
    "buildh/nightpack.py": "arm(...) pre-approves a night run and writes the approval: needs a fake task store",
    "buildh/releasepublish.py": "send(tag, ...) publishes a release on yes: needs fake runner and popen",
    "capture/profiles.py": "wait_to_close_console reads a line from stdin to hold a window open: no question to count",
    "capture/slate.py": "cmd(a) moves capture items to the trash on WIPE: needs a fake capture store",
    "core/heldfile.py": "main(argv) closes a holder program on yes: needs a fake holder",
    "desk/findstart.py": "start(record_id, ...) runs the chosen tool after the pick: needs the card registry faked",
    "desk/size_screen.py": "recycle_screen(root, w, ...) recycles files on yes: needs a temp folder and a fake bin",
    "desk/trashmenu.py": "recycle_dir(path, ...) recycles a folder on y: needs a temp folder and a fake bin",
    "front.py": "first(listing) starts the search program (finder.find_binary) and offers Zero: needs both faked",
    "github/__init__.py": "_ask_profile(cat, ids) is reached only through the GitHub setup flow: needs its profile files faked",
    "github/engine.py": "undo(snapshot, ...) puts GitHub settings back on y: needs a fake snapshot and gh",
    "github/standing.py": "welcome(...) reads and writes the standing record: needs a temp state folder",
    "handoff.py": "prompt_choice needs sys.stdin.isatty() true and has no ask argument: needs an injection point first",
    "kits/blast_radius.py": "main() overwrites a file on yes after parsing the command line: needs a temp file",
    "kits/firefox_scripts/capture_call_log.py": "ask(question, screen) is called after a Firefox profile is started: needs the browser faked",
    "kits/firefox_scripts/compare_browsers_media.py": "main() asks before it starts browsers: needs the browsers faked",
    "kits/firefox_scripts/verify_address_bar.py": "main() asks before it types into the screen: needs the keyboard driver faked",
    "kits/firefox_scripts/webrtc_selftest.py": "main() asks before it starts a browser call: needs the browser faked",
    "kits/hdmi_harness/cli.py": "menu(cfg) reads the keyboard with no ask argument: needs an injection point first",
    "kits/prompt_audit/prompt_deps.py": "ensure(key, ...) asks before an install: needs a fake installer",
    "lifecycle/modelexception.py": "allow(model, why, confirm=...) signs a model exception: needs the signing key faked",
    "lifecycle/modelpolicy.py": "sign(src, confirm=...) signs the model policy: needs the signing key faked",
    "lifecycle/ownerproof.py": "_tty_read(prompt) reads the owner passphrase: a secret prompt, one line above it by design",
    "mandate/mandate.py": "_typed_yes(prompt, isatty, screen, full) signs a mandate: needs the signing key faked",
    "mandate/upkeep.py": "asked(new, everything) signs a mandate renewal: needs the signing key faked",
    "method/shipdoctor.py": "loosen(slug, ask=...) changes GitHub settings on yes: needs a fake setter",
    "method/undo.py": "main(argv) puts a change back on a typed number: needs the undo journal faked",
    "pager.py": "browse(lines, ask=...) asks for the next page key: a page break, not a question above a first screen",
    "peers/link.py": "_owner_says(text, d, confirm, isatty, say) approves a peer note: needs a fake peer record",
    "review.py": "_typed(prompt, ask, say, full) answers an inbox item: needs fake inbox items",
    "session_selection.py": "guide(args) asks for providers while it builds a session list: needs the session store faked",
    "winadmin/cli.py": "main(argv, ask=...) runs a Windows admin command on the pick: needs a fake run",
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
    new = sorted(found - set(COVERED) - set(UNCOVERED))
    assert not new, f"a command asks a person and no test runs it under asking.counting(most=asking.MOST + 1): {new}"
    assert not set(COVERED) & set(UNCOVERED), "a covered file is taken off UNCOVERED"
    assert set(UNCOVERED) <= found, f"gone or no longer asking: take off UNCOVERED {sorted(set(UNCOVERED) - found)}"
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


def _under_the_limit(run):
    with asking.counting(asking.MOST + 1):
        run()
    with pytest.raises(AssertionError, match="before the first question"):
        with asking.counting(0):
            run()


def test_the_session_menu_asks_on_the_first_screen():
    from fieldkit.session import cli
    rows = [{"agent": "claude", "updated": "2026-12-26 03:00:00", "title": "t", "id": "x"}]
    _under_the_limit(lambda: cli.menu(rows=rows, input_fn=lambda p: "1" if "Session" in p else "x", interactive=True))


def test_the_send_guide_asks_on_the_first_screen():
    import io
    from fieldkit.send import cli

    def gone(prompt):
        raise EOFError
    rows = [{"id": "x", "title": "t", "agent": "claude", "model": "m", "device": "here", "updated": "2026-12-26"}]
    _under_the_limit(lambda: cli.main([], rows=rows, input_fn=gone, stdin=io.StringIO("")))


def test_the_script_menu_asks_on_the_first_screen():
    from fieldkit.kits import scriptdir
    _under_the_limit(lambda: scriptdir.menu(".", ["one", "two"], read=lambda p: "0"))


def test_the_plan_close_review_asks_on_the_first_screen():
    from fieldkit import planclose
    blocks = {"G1.1": ["G1.1: a row", "  written 2026-12-26; state: OPEN", "  proof: no commit names it"]}
    _under_the_limit(lambda: planclose.ask_each(blocks, ask=lambda p: "A", say=print))


def test_the_cleaner_asks_on_the_first_screen(tmp_path, monkeypatch):
    import argparse
    import sys
    from fieldkit.aiclean import cleaner

    class Keyboard:                                     # a person at a terminal: the cleaner asks only then
        def isatty(self):
            return True
    monkeypatch.setattr(sys, "stdin", Keyboard())
    monkeypatch.setattr("builtins.input", lambda prompt="": "1")
    a = argparse.Namespace(lang=None, yes=False)        # its first question: which language
    _under_the_limit(lambda: cleaner.pick_language(a, str(tmp_path / "map")))
