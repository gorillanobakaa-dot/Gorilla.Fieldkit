"""A loop that starts a program per file is refused with the `fieldkit many` line that does the same (2026-12-07)."""
import pytest

from fieldkit.autopilot import loops, shell_hook, toolrouter
from fieldkit.hog import rules

FK = loops.FK
LOOPS = {
    'for f in *.py; do python check.py "$f"; done': f"printf '%s\\n' *.py | {FK} many --files - --one -- python check.py {{}}",
    "for f in $(git ls-files); do ruff check $f & done; wait": f"git ls-files | {FK} many --files - --one -- ruff check {{}}",
    "for i in {1..600}; do node job.js ${i}; done": f"printf '%s\\n' {{1..600}} | {FK} many --files - --one -- node job.js {{}}",
    'cd src && for f in *.c; do\n  clang-format "$f"\ndone': f"cd src && printf '%s\\n' *.c | {FK} many --files - --one -- clang-format {{}}",
    'while read -r f; do python x.py "$f"; done < list.txt': f"{FK} many --files list.txt --one -- python x.py {{}}",
    'git ls-files | while read f; do python x.py "$f"; done': f"git ls-files | {FK} many --files - --one -- python x.py {{}}",
    "git ls-files | xargs -n 1 python x.py": f"git ls-files | {FK} many --files - --one -- python x.py",
    "git ls-files | xargs -P 8 -I{} python x.py {} --fix": f"git ls-files | {FK} many --files - --one -- python x.py {{}} --fix",
    # more than one plain command, or PowerShell: refused, told in words
    'for f in *.py; do python a.py "$f" && python b.py "$f"; done': None,
    'for f in *.py; do python a.py "$f" > "$f.out"; done': None,
    "foreach ($f in $files) { python x.py $f }": None,
    "$files | ForEach-Object { Start-Process python $_ }": None,
    "$files | ForEach-Object -Parallel { node x.js $_ }": None,
    "bash -c 'for f in *.py; do python check.py $f; done'": None,
}


@pytest.mark.parametrize("cmd", LOOPS)
def test_loop_is_refused_with_the_line_to_copy(cmd):
    r = toolrouter.route(cmd)
    assert r is loops.ROUTE, r
    text = toolrouter.message(r, cmd)
    want = LOOPS[cmd]
    assert text.endswith("Copy this:\n  " + want) if want else "fieldkit many" in text, text


@pytest.mark.parametrize("cmd", [c for c in LOOPS.values() if c])
def test_the_line_to_copy_is_allowed(cmd):
    assert toolrouter.route(cmd) is None


@pytest.mark.parametrize("cmd", [
    "for b in main dev; do git log -1 $b; done",
    'for f in *.txt; do echo "$f"; done',
    'for f in *.txt; do mv "$f" "old-$f"; done',
    "git ls-files | xargs ruff check",
    'git tag -a v1 -m "for f in *.py; do python x.py $f; done"',
    "$files | ForEach-Object { $_.Name }",
    "$files | ForEach-Object { Write-Output $_ }",
    "python -c \"for f in x: print(f)\"",
    "for f in *.py; do python x.py $f; done  # toolrouter-ok: three files",
])
def test_small_and_harmless_loops_pass(cmd):
    assert toolrouter.route(cmd) is None


def test_the_other_agents_get_the_same_refusal():
    decision, why = shell_hook.verdict('for f in *.py; do python check.py "$f"; done')
    assert decision == "deny" and "fieldkit many" in why


def test_hog_names_the_process_whose_children_each_have_a_console():
    def table(n):
        rows = [[1, 0, 1.0, "python.exe", 1]]
        for i in range(n):
            rows += [[100 + i, 1, 2.0, "ruff.exe", 1], [5000 + i, 100 + i, 3.0, "conhost.exe", 1]]
        return {"table": rows}
    cfg = {"pileup_max_children": 20}
    assert rules.scattered_consoles(table(20), cfg) == []
    found = rules.scattered_consoles(table(21), cfg)
    one = {"table": table(1)["table"] + [[9000 + i, 100, 3.0, "conhost.exe", 1] for i in range(40)]}
    assert rules.scattered_consoles(one, cfg) == []                  # one child with many is pileup's
    assert len(found) == 1 and "21 programs" in str(found[0]) and "fieldkit many" in str(found[0])
