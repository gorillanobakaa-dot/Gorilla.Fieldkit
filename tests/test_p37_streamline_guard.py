"""Plan P37 (owner 2026-11-12): the streamlining already built must stay built.

Targets: 0 wide local test runs (the pre-commit hook runs no pytest unless the owner set FIELDKIT_LOCAL_TESTS or
FIELDKIT_FULL_SUITE), 0 unknown commands reaching the owner (inbox and the tool router look each one up in the live
command tree). Each test fails when the mechanism is removed or weakened.
"""
import re
from pathlib import Path

from fieldkit.lifecycle.worktrees import make as REAL_MAKE      # conftest stubs worktrees.make and core.warm_background
from fieldkit.pycache import core as _pycore                     # per test: take the real ones before that runs

REAL_WARM = _pycore.warm_background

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


# Stage 2: prepare first and compile once. A job worktree is warmed (bytecode) before the job runs, the warm drops
# PYTHONDONTWRITEBYTECODE, and the .pth that keeps .pyc writing on stays in the hot-path data.

def test_new_job_worktree_is_warmed(tmp_path, monkeypatch):
    from fieldkit.lifecycle import worktrees
    from fieldkit.pycache import core
    warmed = []
    monkeypatch.setattr(core, "warm_background", lambda p: warmed.append(Path(p)) or True)
    repo = tmp_path / "repo"

    def run(cmd, **kw):
        if "--git-common-dir" in cmd:
            return 0, str(repo / ".git")
        if "worktree" in cmd and "add" in cmd:
            Path(cmd[-2]).mkdir(parents=True)
        return 0, ""

    monkeypatch.setattr(worktrees, "_git", lambda r, *a, **kw: run(list(a)))
    path, _ = REAL_MAKE(repo, "p37", root=tmp_path / "scratch", fetch=False)
    assert path is not None and warmed == [path]


def test_warm_drops_dont_write_bytecode(tmp_path, monkeypatch):
    from fieldkit.pycache import core
    (tmp_path / "fieldkit").mkdir()
    (tmp_path / "fieldkit" / "__init__.py").write_text("", encoding="utf-8")
    seen = {}
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    monkeypatch.setattr(core.proc, "Popen", lambda cmd, env=None, **kw: seen.update(cmd=cmd, env=env))
    assert REAL_WARM(tmp_path) is True
    assert "'fieldkit.compileonce'" in " ".join(seen["cmd"]) and "PYTHONDONTWRITEBYTECODE" not in seen["env"]


def test_bytecode_pth_keeps_writing_on():
    import yaml
    pth = yaml.safe_load((ROOT / "fieldkit" / "pycache" / "hotpath.yaml").read_text(encoding="utf-8"))["pth"]
    assert pth["marker"] in pth["line"] and "dont_write_bytecode = False" in pth["line"]


# P37 stage 3: the keeper moves work on with no model turn. A free slot and an open plan row start the next job from
# plain code (slot_fill), and a merged PR flips the plan row (plan_flip): neither waits for a model to be awake.
MOVERS = ("slot_fill", "plan_flip", "queue_start")
MODEL_SDKS = re.compile(r"^\s*(?:import|from)\s+(anthropic|openai|google\.generativeai|google\.genai|litellm)\b", re.M)


def mover_problems(cfg_rules, table, sources):
    """-> why the keeper would NOT move work on by itself ([] = it does).

    cfg_rules: keeper.yaml `rules`; table: keeper.RULES; sources: {name: text} of the rule modules."""
    out = []
    for name in MOVERS:
        if not (cfg_rules.get(name) or {}).get("enabled"):
            out.append(f"{name} is not enabled in keeper.yaml")
        if not callable(table.get(name)):
            out.append(f"{name} is not in keeper.RULES")
    for name, text in sources.items():
        m = MODEL_SDKS.search(text)
        if m:
            out.append(f"{name} imports a model client ({m.group(1)}): moving work would need a model turn")
    return out


def _live():
    import yaml
    from fieldkit.lifecycle import keeper
    cfg = yaml.safe_load((ROOT / "fieldkit" / "lifecycle" / "keeper.yaml").read_text(encoding="utf-8"))
    srcs = {n: (ROOT / "fieldkit" / "lifecycle" / n).read_text(encoding="utf-8") for n in ("keeper.py", "slotfill.py")}
    return cfg.get("rules") or {}, keeper.RULES, srcs


def test_keeper_moves_work_on_with_no_model_turn():
    assert mover_problems(*_live()) == []


def test_mover_check_can_fail():
    rules, table, srcs = _live()
    off = {**rules, "slot_fill": {**rules["slot_fill"], "enabled": False}}
    assert any("slot_fill" in p for p in mover_problems(off, table, srcs))
    gone = {k: v for k, v in table.items() if k != "plan_flip"}
    assert any("plan_flip" in p for p in mover_problems(rules, gone, srcs))
    model = {**srcs, "slotfill.py": srcs["slotfill.py"] + "\nimport anthropic\n"}
    assert any("model client" in p for p in mover_problems(rules, table, model))
