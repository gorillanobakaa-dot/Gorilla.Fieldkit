"""A test that starts a real program and waits a few fixed seconds for it is a flaky test on a loaded CI machine
(2026-12-22, run 51171872160: a 6 s and 8 s deadline lost a 25-minute round). This check lists them (row G18.45).

A call is listed when it names a real Python (`sys.executable` or `PY`) and passes `timeout=` a number under SLOW_START.
Two ways out: pass the one named allowance (`timeout=SLOW_START`, 25 s), or, when the test only needs the program to
hang and nothing depends on how far it got, say so on the line: `# hang-only: WHY`."""
import ast
import pathlib

SLOW_START = 25
TESTS = pathlib.Path(__file__).parent


def findings(src, name="x.py"):
    lines, out = src.splitlines(), []
    for n in ast.walk(ast.parse(src)):
        if not isinstance(n, ast.Call):
            continue
        t = next((k.value for k in n.keywords if k.arg == "timeout"), None)
        if not (isinstance(t, ast.Constant) and isinstance(t.value, (int, float)) and t.value < SLOW_START):
            continue
        if not any((isinstance(m, ast.Attribute) and m.attr == "executable") or (isinstance(m, ast.Name) and m.id == "PY")
                   for a in n.args for m in ast.walk(a)):
            continue
        if any("# hang-only:" in lines[i] for i in range(n.lineno - 1, n.end_lineno)):
            continue
        out.append(f"{name}:{n.lineno}: timeout={t.value} for a real program: use SLOW_START or mark '# hang-only: WHY'")
    return out


def test_the_check_can_fail():
    bad = "import subprocess, sys\nsubprocess.run([sys.executable, 'x'], timeout=5)\n"
    assert findings(bad) and not findings(bad.replace("timeout=5", "timeout=SLOW_START"))
    assert not findings(bad.replace("timeout=5)", "timeout=5)  # hang-only: sleeps"))
    assert not findings(bad.replace("[sys.executable, 'x']", "['git']"))
    assert not findings(bad.replace("timeout=5", "timeout=60"))


def test_no_test_waits_a_few_seconds_for_a_program_to_start():
    found = []
    for f in sorted(TESTS.rglob("test_*.py")):
        try:
            found += findings(f.read_text(encoding="utf-8"), f.relative_to(TESTS).as_posix())
        except SyntaxError:
            pass
    assert not found, "\n".join(found)
