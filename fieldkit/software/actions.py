"""P79 wave 3: plan and run install, upgrade and uninstall through the package manager this computer has.

The commands are data (actions.yaml). `plan` only builds the command; `run` starts it, and the CLI calls `run` only
with --apply, so the default is a dry run. The plan names the undo verb so a person or small model can reverse it.
"""
from __future__ import annotations

import subprocess
from pathlib import Path


from . import probe
from fieldkit.core.settings import load_yaml

TABLE = Path(__file__).with_name("actions.yaml")
VERBS = ("install", "upgrade", "uninstall")
UNDO = {"install": "uninstall", "uninstall": "install", "upgrade": None}

def plan(verb: str, name: str, env=None) -> dict:
    """-> {ok, verb, name, manager, argv, undo} or {ok: False, error}."""
    env = env or probe.Env()
    if verb not in VERBS or not probe.NAME_OK.match(name or ""):
        return {"ok": False, "error": "give a verb (install, upgrade, uninstall) and one program name"}
    rows = load_yaml(TABLE.read_text(encoding="utf-8")).get(env.fam, [])
    for r in rows:
        if env.which(r["manager"]):
            argv = [a.replace("{name}", name) for a in r[verb]]
            return {"ok": True, "verb": verb, "name": name, "manager": r["manager"], "argv": argv, "undo": UNDO[verb]}
    return {"ok": False, "error": f"no package manager found here (looked for {', '.join(r['manager'] for r in rows)})"}

def run(p: dict, env=None) -> int:
    env = env or probe.Env()
    try:
        return env.run(p["argv"], capture_output=True, text=True, timeout=1800, moving=True).returncode
    except (OSError, subprocess.SubprocessError):       # it cannot start, or it stood still for half an hour
        return -1


LEFTOVERS = Path(__file__).with_name("leftovers.yaml")


def verify(verb: str, name: str, env=None) -> dict:
    """After install/upgrade the program must be found; after uninstall it must be gone. -> {ok, installed, line}."""
    env = env or probe.Env()
    r = probe.find(name, env=env)
    want = verb != "uninstall"
    sure = r["installed"] or not r.get("unchecked")         # "gone" needs every place looked at
    return {"ok": r["installed"] == want and sure, "installed": r["installed"], "line": probe.answer_line(r)}


def leftovers(name: str, env=None) -> list[str]:
    """Folders named like the program in the places programs leave files (leftovers.yaml). Read only."""
    env = env or probe.Env()
    if not probe.NAME_OK.match(name or ""):
        return []
    key = name.lower()
    found = []
    for base in load_yaml(LEFTOVERS.read_text(encoding="utf-8")).get(env.fam, []):
        b = env.expand(base)
        if not b or "\0" in b:
            continue
        try:
            for c in Path(b).iterdir():
                if c.is_dir() and c.name.lower() == key:
                    found.append(str(c))
        except OSError:
            continue
    return sorted(found)
