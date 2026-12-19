"""The cheap read-only CLI smokes of e2e.yml, run here before a push (plan G12.11, owner 2026-12-19).

e2e.yml runs ~40 `python -m fieldkit ...` lines that only print and must exit 0. They cost seconds, so the preflight
gate `e2e-cli-smoke` runs the list `e2e_smoke:` in preflight.yaml and names the first that fails, instead of CI.
Exit code 3 (findings) counts as a pass only when the CI step accepts it: the list holds exactly the CI commands.
"""
import subprocess
import sys
from pathlib import Path

def commands(root):
    from ..core import settings
    data = settings.read_file(Path(root) / "fieldkit" / "method" / "preflight.yaml") or {}
    return [str(c) for c in data.get("e2e_smoke") or []]

def gate(root):
    """None (pass) or one line naming the first smoke that fails."""
    import shlex
    for c in commands(root):
        argv = [sys.executable, "-m", "fieldkit"] + shlex.split(c)
        try:
            r = subprocess.run(argv, cwd=root, capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            return f"e2e smoke `fieldkit {c}` timed out (60 s); CI runs it in e2e.yml"
        if r.returncode:
            tail = (r.stderr or r.stdout).strip().splitlines()[-1:] or [""]
            return f"e2e smoke `fieldkit {c}` exits {r.returncode}: {tail[0][:160]} (CI runs it in e2e.yml)"
    return None
