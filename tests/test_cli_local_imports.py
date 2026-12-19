"""Every function in fieldkit/cli.py that calls fkproc imports it first (fk dual-track, searchfox and audio crashed with
NameError: name 'fkproc' is not defined, found 2026-12-19 while writing the v0.11.0 release notes)."""
import ast
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "fieldkit" / "cli.py"


def _missing(src):
    tree = ast.parse(src)
    top = {a.asname or a.name for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    bad = []
    for f in tree.body:
        if not isinstance(f, ast.FunctionDef):
            continue
        local = {a.asname or a.name for n in ast.walk(f) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        uses = any(isinstance(n, ast.Name) and n.id == "fkproc" for n in ast.walk(f))
        if uses and "fkproc" not in local | top:
            bad.append(f.name)
    return bad


def test_every_fkproc_user_imports_it():
    assert _missing(CLI.read_text(encoding="utf-8")) == []


def test_the_check_can_fail():
    assert _missing("def f():\n    fkproc.run(['x'])\n") == ["f"]
