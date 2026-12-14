"""P79 wave 3: plan and run install, upgrade and uninstall through the package manager this computer has.

The commands are data (actions.yaml). `plan` only builds the command; `run` starts it, and the CLI calls `run` only
with --apply, so the default is a dry run. The plan names the undo verb so a person or small model can reverse it.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from . import probe

TABLE = Path(__file__).with_name("actions.yaml")
VERBS = ("install", "upgrade", "uninstall")
UNDO = {"install": "uninstall", "uninstall": "install", "upgrade": None}

def plan(verb: str, name: str, env=None) -> dict:
    """-> {ok, verb, name, manager, argv, undo} or {ok: False, error}."""
    env = env or probe.Env()
    if verb not in VERBS or not probe.NAME_OK.match(name or ""):
        return {"ok": False, "error": "give a verb (install, upgrade, uninstall) and one program name"}
    rows = yaml.safe_load(TABLE.read_text(encoding="utf-8")).get(env.fam, [])
    for r in rows:
        if env.which(r["manager"]):
            argv = [a.replace("{name}", name) for a in r[verb]]
            return {"ok": True, "verb": verb, "name": name, "manager": r["manager"], "argv": argv, "undo": UNDO[verb]}
    return {"ok": False, "error": f"no package manager found here (looked for {', '.join(r['manager'] for r in rows)})"}

def run(p: dict, env=None) -> int:
    env = env or probe.Env()
    code, _ = env.out(p["argv"], timeout=1800)
    return code
