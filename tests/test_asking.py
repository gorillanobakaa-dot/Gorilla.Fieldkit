"""Every question of every command goes through fieldkit/asking.py (owner 2026-12-25)."""
import ast
import re

import pytest
from pathlib import Path

from fieldkit import asking, pager

ROOT = Path(__file__).resolve().parents[1] / "fieldkit"
#: files that read standard input or a key and ask nothing there, each with why
ALLOWED = {
    "capture/audit.py": "a line of JSON from another program",
    "capture/profiles.py": "read through asking: the lambdas given to asking.read and asking.yes",
    "cookbook/cli.py": "a hook's JSON", "core/cmdtree.py": "`--file -`", "handoff.py": "`--file -`",
    "lifecycle/nextorder.py": "a hook's JSON", "lifecycle/pool.py": "`-`: a list from a pipe", "mandate/gate.py": "git's pre-push lines",
    "mandate/hooks/gorilla-opencode/hooks.py": "git's pre-push lines", "method/honesty.py": "`-`: a report",
    "method/lessons.py": "`-`: a text", "once.py": "piped text", "project/starter.py": "a hook's JSON",
    "zero/anchor.py": "`-`: a sitrep", "send/core.py": "piped text", "voice/hook.py": "a hook's JSON", "zero/hooks.py": "a hook's JSON",
    "pager.py": "the page key, not an answer",
    "inbox_index.py": "full-screen keys, emptied before the screen by its own flush",
    "psua/ui.py": "full-screen keys, emptied before the screen by asking.flush_typed",
    "ui/theme.py": "picker keys, emptied by asking.flush_typed", "sessioncontrol/pick.py": "picker keys, emptied by asking.flush_typed",
    "kits/hdmi_harness/fix.py": "keep or revert keys, emptied by asking.flush_typed",
    "aiclean/pick.py": "picker keys, emptied by asking.flush_typed",
}
KEYS = {"getwch", "getch", "get_wch"}


def bypasses(source):
    """-> the lines that ask a person past the helper: `input`, `getpass`, a line from stdin or a key read."""
    tree, found = ast.parse(source), []
    for scope in ast.walk(tree):
        if isinstance(scope, ast.Name) and scope.id == "input" and isinstance(scope.ctx, ast.Load):
            found.append(scope)
        if isinstance(scope, ast.Attribute):
            owner = scope.value.id if isinstance(scope.value, ast.Name) else getattr(scope.value, "attr", "")
            if (owner, scope.attr) in (("getpass", "getpass"), ("builtins", "input")) or scope.attr in KEYS or (
                    owner in ("stdin", "__stdin__") and scope.attr in ("read", "readline")):
                found.append(scope)
        if isinstance(scope, ast.ImportFrom) and scope.module == "getpass":
            found.append(scope)
    own = set()                      # a local variable or argument that happens to be named `input`
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            args = fn.args.args + fn.args.kwonlyargs + fn.args.posonlyargs
            body = fn.body if isinstance(fn.body, list) else [fn.body]
            inside = [n for part in body for n in ast.walk(part)]
            if any(a.arg == "input" for a in args) or any(
                    isinstance(n, ast.Name) and n.id == "input" and isinstance(n.ctx, ast.Store) for n in inside):
                own.update(map(id, inside))
    return [n.lineno for n in found if id(n) not in own]


def test_no_command_asks_past_the_helper():
    wrong = {}
    for path in ROOT.rglob("*.py"):
        name = path.relative_to(ROOT).as_posix()
        if name == "asking.py" or name in ALLOWED:
            continue
        lines = bypasses(path.read_text(encoding="utf-8"))
        if lines:
            wrong[name] = lines
    assert not wrong, f"ask with fieldkit/asking.py, not input or getpass: {wrong}"


def test_the_gate_can_fail():
    for bad in ("x = input('Type yes: ')", "def f(ask=input):\n    pass", "import getpass\ngetpass.getpass('p')",
                "a = ask or input", "from getpass import getpass", "import sys\nsys.stdin.readline()", "sys.__stdin__.read(1)",
                "import msvcrt\nmsvcrt.getwch()", "msvcrt.getch()", "screen.getch()", "screen.get_wch()"):
        assert bypasses(bad), bad
    assert not bypasses("def f(input=None):\n    return input") and not bypasses("asking.read('x')")


def answers(*typed):
    it, asked = iter(typed), []
    return (lambda prompt: asked.append(prompt) or next(it)), asked


def test_enter_alone_answers_nothing_and_list_shows_everything():
    ask, asked = answers("", "", "list", "yes")
    said = []
    assert asking.yes("Type yes: ", ["short"], ["every line"], ask=ask, say=said.append)
    assert said == ["short", "every line"] and len(asked) == 4
    assert not asking.yes("Type yes: ", ask=lambda p: "")          # a stuck key gives up, it never says yes


def test_only_the_asked_word_is_a_yes():
    for typed, got in (("yes", True), (" YES ", True), ("y", False), ("q", False), ("no", False)):
        assert asking.yes("?", ask=lambda p: typed) is got, typed
    assert not asking.yes("?", words=("WIPE",), exact=True, ask=lambda p: "wipe")
    assert asking.question("?", ask=lambda p: "", enter=True) == ""


def test_the_screen_is_short_and_says_that_there_is_more():
    out = asking.short([f"line {i}" for i in range(40)] + [])
    assert len(out) == asking.MOST + 1 and out[-1] == "... 26 more lines: type list"
    assert len(asking.short(["word " * 100])[0]) <= asking.WIDE


def test_keys_are_dropped_and_the_page_closed_before_every_question(monkeypatch):
    order = []
    monkeypatch.setattr(pager, "fresh_page", lambda: order.append("page"))
    monkeypatch.setattr(asking, "flush_typed", lambda: order.append("flush"))
    asking.read("?", lambda p: order.append("ask") or "x")
    assert order == ["page", "flush", "ask"]


def test_a_passphrase_is_asked_again_after_enter_alone():
    ask, asked = answers("", "secret words")
    assert asking.secret("Passphrase: ", ask=ask) == "secret words" and len(asked) == 2


SCRIPT_ASKS = re.compile(r"Read-Host|(?<![\w-])read(?![\w-])(?: -\w+)*(?: [A-Za-z_]\w*)?\s*(?:$|;|\||<(?!<)|\})|set /p", re.I)
#: shell scripts that wait for a person, each with what it asks
SCRIPTS = {
    "install.ps1": "Read-Typed: flushed, Enter asks again", "install.sh": "Enter asks again at a keyboard",
    "packaging/fk-launch.sh": "Everything? [Y/n]: the first line of the first start, at a keyboard only; Enter is yes",
    "launchers/github-setup.sh": "press Enter to close: no question", "launchers/review.sh": "press Enter to close: no question",
    "launchers/github-setup.command": "press Enter to close: no question",
    "launchers/review.command": "press Enter to close: no question",
}


def test_no_new_script_asks():
    root, found = ROOT.parent, set()
    for suffix in ("sh", "ps1", "command", "cmd", "bat"):
        for path in root.rglob(f"*.{suffix}"):
            name = path.relative_to(root).as_posix()
            if name.startswith((".", "state/", "tests/", "local/")):
                continue
            code = [x for x in path.read_text(encoding="utf-8", errors="replace").splitlines()
                    if not x.lstrip().startswith(("#", "::", "rem ", "echo ", "Write-Host"))]
            if any(SCRIPT_ASKS.search(x) for x in code):
                found.add(name)
    assert found <= set(SCRIPTS), f"a script asks a person: ask on the first screen and name it here: {found - set(SCRIPTS)}"
    assert SCRIPT_ASKS.search("read -r a </dev/tty") and SCRIPT_ASKS.search("$x = Read-Host") and SCRIPT_ASKS.search("read -r _")
    assert not SCRIPT_ASKS.search("read -r -d '' CSS <<END")


def test_a_menu_shows_few_lines_and_list_shows_all():
    ask, _ = answers("list", "3")
    said = []
    assert asking.pick("?", [f"row {i}" for i in range(30)], ask=ask, say=said.append) == "3"
    assert said[0].endswith("16 more lines: type list") and said[1].endswith("row 29")


def test_lines_before_the_first_question_are_counted():
    with asking.counting() as seen:
        print("a\nb")
        asking.read("?", lambda p: "x")
        print("after")
    assert seen.first == 2 and seen.lines == 3      # "a" and "b" before the question, "after" behind it


def test_a_screen_of_pages_before_the_first_question_fails():
    with asking.counting(asking.MOST + 1):       # the menu's own 'more lines' line is one more
        asking.pick("?", [f"row {i}" for i in range(40)], ask=lambda p: "1", say=print)   # cut to MOST: passes
        asking.question("?", screen=[f"row {i}" for i in range(40)], ask=lambda p: "1")
    with pytest.raises(AssertionError, match="before the first question"):
        with asking.counting(asking.MOST):
            print("\n".join(["page"] * (asking.MOST + 3)))
            asking.read("?", lambda p: "x")
