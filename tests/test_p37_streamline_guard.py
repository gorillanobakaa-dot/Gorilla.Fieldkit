"""Plan P37 (owner 2026-11-12): the streamlining already built must stay built.

Targets: 0 wide local test runs (the pre-commit hook runs no pytest unless the owner set FIELDKIT_LOCAL_TESTS or
FIELDKIT_FULL_SUITE), 0 unknown commands reaching the owner (inbox and the tool router look each one up in the live
command tree). Each test fails when the mechanism is removed or weakened.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "hooks" / "pre-commit"
GUARD = re.compile(r'^if \[ -z "\$FIELDKIT_LOCAL_TESTS" \] && \[ -z "\$FIELDKIT_FULL_SUITE" \]; then\s*$')


RUN = '"$PY" -m pytest'


def hook_problems(text):
    """-> what lets the hook run pytest by default ([] = narrow: no test runs unless the owner set a flag).

    Every `"$PY" -m pytest` line must be reached only when SKIP is empty (the guard's default branch sets SKIP=1), or
    sit in an elif/else branch of the guard (reached only with FIELDKIT_LOCAL_TESTS or FIELDKIT_FULL_SUITE set)."""
    lines = text.splitlines()
    guard = [i for i, ln in enumerate(lines) if GUARD.match(ln.strip())]
    if not guard:
        return ["no FIELDKIT_LOCAL_TESTS / FIELDKIT_FULL_SUITE guard in hooks/pre-commit"]
    g = guard[0]
    nxt = [ln.strip() for ln in lines[g + 1:] if ln.strip() and not ln.lstrip().startswith("#")][:1]
    out = [] if nxt == ["SKIP=1"] else ["the default branch of the guard does not set SKIP=1 first"]
    stack = []                                       # [header line index, in an elif/else branch]
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s.startswith("#"):
            continue
        opens = re.match(r"^(if|while)\b", s) and not re.search(r"\bfi\s*$|\bdone\s*$", s)
        if RUN in s:
            heads = [lines[h] for h, _ in stack] + [s]
            in_flag_branch = any(h == g and br for h, br in stack)
            if i < g:
                out.append(f"line {i + 1}: pytest runs before the guard")
            elif not in_flag_branch and not any('-z "$SKIP"' in h for h in heads):
                out.append(f"line {i + 1}: pytest runs without checking SKIP")
        if opens:
            stack.append([i, False])
        elif re.match(r"^(elif|else)\b", s) and stack:
            stack[-1][1] = True
        elif re.match(r"^(fi|done)\b", s) and stack:
            stack.pop()
    return out


def test_hook_runs_no_tests_by_default():
    assert hook_problems(HOOK.read_text(encoding="utf-8")) == []


def test_hook_check_catches_an_unguarded_pytest():
    bad = 'PY=python\n"$PY" -m pytest tests\n'
    assert hook_problems(bad)
    unguarded = HOOK.read_text(encoding="utf-8").replace(
        'if [ -z "$SKIP" ] && ! guarded "$PY" -m pytest', 'if ! guarded "$PY" -m pytest')
    assert any("without checking SKIP" in p for p in hook_problems(unguarded))
    no_skip = re.sub(r'(if \[ -z "\$FIELDKIT_LOCAL_TESTS" \][^\n]*\n)\s*SKIP=1\n', r"\1", HOOK.read_text(encoding="utf-8"))
    assert hook_problems(no_skip)


def test_unknown_command_never_reaches_the_owner():
    from fieldkit.autopilot import inbox
    from fieldkit.core import cmdtree
    assert inbox.command_unknown("sudo python -m fieldkit leakgate start")    # the 2026-11-12 sudoers incident
    assert cmdtree.verb_refusal("python -m fieldkit leakgate start")
    assert inbox.command_unknown("fieldkit cmd check x") == ""
