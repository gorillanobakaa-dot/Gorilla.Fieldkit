"""Fieldkit - deterministic tools, harnesses and orchestration for agents.

One Python codebase for Windows 11 and Debian. The model decides *what* to do;
Fieldkit does it the same way every time and reports in JSON so any agent
(Gorilla OpenCode, Claude Code, Codex, Gemini CLI) can read the result.

Harnesses:
    fieldkit.office  read, create, check and scrub Word/Excel/PowerPoint/PDF, offline
    fieldkit.build   staged pipelines (Firefox, Debian kernel) and build-log triage
    fieldkit.desk    the everyday tools (icons, validators, encoding, watchdog)
Shared:
    fieldkit.core    host detection, settings, processes, privacy scan, pipeline engine
"""
__version__ = "0.12.11"

import os as _os

_top = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if (_os.path.basename(_top).lower() in ("site-packages", "dist-packages")
        and _os.path.isfile(_os.path.join(_top, "state", "release-manifest.json"))
        and not _os.path.isdir(_os.path.join(_top, f"fieldkit-{__version__}.dist-info"))):
    # `fk update` of 0.12.0 and older unpacks a release over a wheel's folder and moves every other package away. It then
    # asks whether the new version loads: this no makes it put everything back (core/relupdate.py, 2026-12-24).
    raise ImportError("a Fieldkit release was unpacked into Python's package folder; run the Fieldkit installer again")

from .core import gitenv as _gitenv

_gitenv.no_fsmonitor()   # every child git without the fsmonitor daemon (G10.4c, fieldkit/core/gitenv.py)

if _os.environ.get("FIELDKIT_QUIET") == "1":     # started by checks that must not be heard (core/lowprio.py quietly)
    from .core import lowprio as _lowprio
    _lowprio.quiet_child()

if _os.environ.get("FIELDKIT_OFFLINE") == "1":   # a caller that must not touch the network (fieldkit/core/offline.py)
    from .core import offline as _offline
    _offline.install()
