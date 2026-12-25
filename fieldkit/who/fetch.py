"""who tools install: put the Sysinternals programs on this computer, under the mandate's line and only under it.

    fieldkit who tools install      install what is missing (refused without the mandate line sysinternals-installed)

`fieldkit who tools` says which admin programs are missing. A new computer has none of them, and a person who cannot
follow an installer should not have to: the mandate lists ONE labelled line (machine prerequisite
`sysinternals-installed`), the person says yes once on the approve screen, and `fieldkit mandate start` runs this.
It asks winget for Microsoft's own package (who.yaml `winget.sysinternals`) with the one command line Fieldkit
already has for winget (kits/env_bootstrap.command), then looks for the programs again: the answer is what is on the
disk, not winget's exit code. Who learns what: Microsoft's package source sees that this computer asked for the
package. No winget here: nothing is tried, and the answer names Microsoft's download page.
Linux has other programs for these questions (who.yaml `*-linux`); there is nothing to install by this line.
"""
from __future__ import annotations

import shutil
import subprocess

from fieldkit import proc as fkproc

from . import license

ENTRY = "sysinternals-installed"           # the id of the mandate's line (fieldkit/mandate/owner-wide.prereqs.yaml)
DOWNLOAD = "https://learn.microsoft.com/en-us/sysinternals/downloads/sysinternals-suite"


def missing(cfg=None, find=None) -> list:
    """The licensed (Sysinternals) programs of who.yaml that are not on this computer."""
    from . import answers
    find = find or answers.find_tool
    return [name for name in license.keys(cfg) if not find(name, cfg)]


def present(cfg=None, find=None) -> bool:
    """The mandate's check: every Sysinternals program of who.yaml is here. Nothing to install off Windows."""
    return license.system() != "win32" or not missing(cfg, find)


def _winget(cfg, run) -> str:
    """Start the one winget line; -> '' or why it did not run to its end. The disk decides, not this."""
    from ..kits import env_bootstrap
    from . import answers
    pkg = (cfg or answers.config())["winget"]["sysinternals"]
    try:
        r = (run or fkproc.run)(env_bootstrap.command("winget", pkg), capture_output=True, text=True, timeout=1800, moving=True)
    except (OSError, subprocess.SubprocessError) as x:
        return f"winget did not run: {x}"
    return f"winget exit {r.returncode}" if r.returncode else ""


def install(cfg=None, mandate=None, find=None, run=None, which=shutil.which) -> dict:
    """Install what is missing, ONLY under a mandate in force that carries the line.
    -> {status: installed|present|failed|refused|no-winget|not-this-platform, missing: [names], why}."""
    if license.system() != "win32":
        return {"status": "not-this-platform", "missing": [], "why": "the Sysinternals programs are for Windows"}
    todo = missing(cfg, find)
    if not todo:
        return {"status": "present", "missing": [], "why": "every program is here"}
    name = license.covered(entry=ENTRY) if mandate is None else mandate
    if not name:
        return {"status": "refused", "missing": todo,
                "why": f"no mandate in force carries the line {ENTRY}: installing is yours to allow, on the "
                       "mandate's approve screen"}
    if not which("winget"):
        return {"status": "no-winget", "missing": todo,
                "why": f"winget is not on this computer; Microsoft's download page: {DOWNLOAD}"}
    why = _winget(cfg, run)
    left = missing(cfg, find)                                   # the disk read back, not winget's word
    return {"status": "failed" if left else "installed", "missing": left, "mandate": name, "why": why if left else ""}


def words(r) -> list:
    line = f"TOOLS: {r['status']}" + (f"; missing: {', '.join(r['missing'])}" if r["missing"] else "") + \
        (f" ({r['why']})" if r.get("why") else "")
    nxt = {"refused": license.RENEW + "   (your one yes on that screen allows the install)",
           "no-winget": "fieldkit who tools   (after you put the programs in a folder on PATH)",
           "failed": "fieldkit who tools   (what is here now)",
           "installed": "fieldkit who license   (the license, under the same yes)"}.get(r["status"])
    return [line] + ([f"NEXT: {nxt}"] if nxt else [])


def main(sub, as_json=False, out=print) -> int:
    if sub != "install":
        out("who tools [install]")
        return 2
    r = install()
    if as_json:
        import json
        out(json.dumps(r, indent=1))
    else:
        for line in words(r):
            out(line)
    return 3 if r["status"] in ("refused", "failed", "no-winget") else 0
