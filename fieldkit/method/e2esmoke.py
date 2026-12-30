"""The cheap read-only CLI smokes of e2e.yml, run here before a push (plan G12.11, owner 2026-12-19).

e2e.yml runs ~40 `python -m fieldkit ...` lines that only print and must exit 0. They cost seconds, so the preflight
gate `e2e-cli-smoke` runs the list `e2e_smoke:` in preflight.yaml and names the first that fails, instead of CI.
Exit code 3 (findings) counts as a pass only when the CI step accepts it: the list holds exactly the CI commands.
"""
import sys
from pathlib import Path

def commands(root):
    from ..core import settings
    data = settings.read_file(Path(root) / "fieldkit" / "method" / "preflight.yaml") or {}
    return [str(c) for c in data.get("e2e_smoke") or []]

def gate(root):
    """None (pass) or one line naming the first smoke that fails (all run in one call: fieldkit.many, one console)."""
    import shlex
    from .. import many
    from .shippreflight import worker_limit
    cmds = commands(root)
    if not cmds:
        return None
    calls = [[sys.executable, "-m", "fieldkit"] + shlex.split(c) for c in cmds]
    rep = many.run(calls, cwd=str(root), timeout=60, workers=worker_limit())    # as wide as the checks around it: 1 on 2 cores
    for r in rep["failed"]:
        cmd = str(r.get("command", "")).split(" -m fieldkit ", 1)[-1]
        return f"e2e smoke `fieldkit {cmd}` is {r['status']} (exit {r.get('rc')}); CI runs it in e2e.yml"
    many.read_out(rep)                                 # after a failure the output stays, to be read
    return None
