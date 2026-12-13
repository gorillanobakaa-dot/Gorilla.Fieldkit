"""Gate: every subcommand has one plain line of help (master plan G8.8d).

A subcommand added without help= shows up as a bare word in --help, which tells a person nothing. There is no list of
exceptions: add the line where the subparser is made.
"""
import ast
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def missing_help(source):
    """Line numbers of the add_parser calls in SOURCE that give no help= (or an empty one)."""
    tree = ast.parse(source)
    # `module.add_parser(sub)` is a module's own registration function, not argparse's
    modules = {a.asname or a.name.split(".")[0] for n in ast.walk(tree)
               if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    lines = []
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "add_parser"):
            continue
        if isinstance(n.func.value, ast.Name) and n.func.value.id in modules:
            continue
        text = next((k.value for k in n.keywords if k.arg == "help"), None)
        if text is None or (isinstance(text, ast.Constant) and not str(text.value or "").strip()):
            lines.append(n.lineno)
    return sorted(lines)


def test_every_subcommand_has_a_help_line():
    listed = subprocess.run(["git", "ls-files", "-z", "*.py"], cwd=ROOT, capture_output=True, check=True).stdout
    bad = []
    for name in listed.decode("utf-8").split("\0"):
        if not name or name.startswith("tests/") or name.startswith("third_party/"):
            continue
        source = (ROOT / name).read_bytes()
        if b"add_parser" in source:
            bad += [f"{name}:{line}" for line in missing_help(source)]
    assert not bad, "add help=\"one plain line\" to these subcommands:\n" + "\n".join(bad)


def test_gate_refuses_a_subcommand_without_help():
    source = "sub.add_parser('a', help='x')\nsub.add_parser('b')\nsub.add_parser('c', help='')\n"
    assert missing_help(source) == [2, 3]


def test_gate_ignores_a_module_registration_function():
    assert missing_help("from . import churn\nchurn.add_parser(sub)\n") == []
