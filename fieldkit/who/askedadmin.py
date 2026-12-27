"""who asked-admin: which program raised an administrator prompt (G19.202).

Found 2026-12-26: a check started the cleaner for real and each start asked Windows for administrator rights; the owner
saw the prompt for 9 minutes and nothing named who asked. Reads the same program-start records as `who storm` and keeps
the starts whose command line asks for rights (-Verb RunAs, runas, --elevated, an elevation context).
"""
from __future__ import annotations

import re
import time

from . import storm

ASKS = re.compile(r"(?i)-Verb\s+RunAs|\brunas\b|--elevated\b|--_elevation-context")
MINUTES = 60
TOP = 12


def asked(minutes=MINUTES, now=None, lines=None, platform=None, sysmon=None) -> dict:
    """-> {asks: [{t, name, parent, cmd}], total, source, start, end}; each ask has the program, its parent and the command line."""
    end = now or time.time()
    start = end - minutes * 60
    name, src = ("given", lines) if lines is not None else storm.choose_source(start, end, platform or storm.sys.platform, sysmon)
    rows = [ev for ev in map(storm.parse, src) if ev and ASKS.search(ev["cmd"])]
    return {"source": name, "start": start, "end": end, "minutes": minutes, "total": len(rows), "asks": rows[-TOP:]}


def say(r, out=print):
    out(f"{r['total']} start(s) asked for administrator rights in the last {r['minutes']} min (source: {r['source']})")
    for x in r["asks"]:
        out(f"  {time.strftime('%H:%M:%S', time.localtime(x['t']))}  {x['name']}  <- {x['parent']}  {x['cmd'][:160]}")
    out("NEXT: fieldkit who started PID" if r["total"] else "NEXT: none")
