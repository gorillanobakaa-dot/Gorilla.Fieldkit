"""Every question of every command goes through fieldkit/asking.py (owner 2026-12-25)."""
import ast
from pathlib import Path

from fieldkit import asking, pager

ROOT = Path(__file__).resolve().parents[1] / "fieldkit"
PIPE = {"capture/audit.py"}          # reads a line of JSON from another program, not from a person


def bypasses(source):
    """-> the lines that ask a person past the helper: `input` or `getpass.getpass` used, or a line read from stdin."""
    tree, found = ast.parse(source), []
    for scope in ast.walk(tree):
        if isinstance(scope, ast.Name) and scope.id == "input" and isinstance(scope.ctx, ast.Load):
            found.append(scope)
        if isinstance(scope, ast.Attribute) and isinstance(scope.value, ast.Name):
            if (scope.value.id, scope.attr) in (("getpass", "getpass"), ("builtins", "input")):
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
        if name == "asking.py" or name in PIPE:
            continue
        lines = bypasses(path.read_text(encoding="utf-8"))
        if lines:
            wrong[name] = lines
    assert not wrong, f"ask with fieldkit/asking.py, not input or getpass: {wrong}"


def test_the_gate_can_fail():
    for bad in ("x = input('Type yes: ')", "def f(ask=input):\n    pass", "import getpass\ngetpass.getpass('p')",
                "a = ask or input"):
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
