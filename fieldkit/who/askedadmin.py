"""who asked-admin: which program raised an administrator prompt (G19.202).

Found 2026-12-26: a check started the cleaner for real and each start asked Windows for administrator rights; the owner
saw the prompt for 9 minutes and nothing named who asked. Reads the same program-start records as `who storm` and keeps
the starts whose command line asks for rights (-Verb RunAs, runas, --elevated, an elevation context).
"""
from __future__ import annotations

import collections
import re
import time

from . import storm

ASKS = re.compile(r"(?i)-Verb\s+RunAs|\brunas\b|--elevated\b|--_elevation-context")
MINUTES = 60
TOP = 12


def recorded(minutes, now, path=None):
    """The prompts our own door allowed in the stretch (core/adminask.py writes one row each): the certain answer."""
    import json
    from fieldkit.core import adminask
    out = []
    try:
        with open(path or adminask.ledger(), encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict) and now - minutes * 60 <= row.get("t", 0) <= now:
                    out.append(row)
    except OSError:
        pass
    return out[-TOP:]


def asked(minutes=MINUTES, now=None, lines=None, platform=None, sysmon=None, ledger=None) -> dict:
    """-> {recorded, asks, likely, consent, seen, total, source}. recorded = our own door's rows (certain); asks = starts whose
    command line asks (certain); likely = the start just before each consent.exe, the Windows prompt program (a guess)."""
    end = now or time.time()
    start = end - minutes * 60
    name, src = ("given", lines) if lines is not None else storm.choose_source(start, end, platform or storm.sys.platform, sysmon)
    asks, likely, last = collections.deque(maxlen=TOP), collections.deque(maxlen=TOP), None
    seen = total = consent = 0
    for ev in map(storm.parse, src):
        if not ev:
            continue
        seen += 1
        if ev["name"].lower() == "consent.exe":
            consent += 1
            if last:
                likely.append(last)
        else:
            last = ev
        if ASKS.search(ev["cmd"]):
            total += 1
            asks.append(ev)
    rec = recorded(minutes, end, ledger)
    return {"source": name, "start": start, "end": end, "minutes": minutes, "seen": seen, "total": total, "asks": list(asks),
            "consent": consent, "likely": list(likely), "recorded": rec}


def nothing_read(r):
    """True when no record of any kind was read: then 'none asked' proves nothing."""
    return not r["seen"] and not r["recorded"]


def say(r, out=print):
    clock = lambda t: time.strftime("%H:%M:%S", time.localtime(t))
    if nothing_read(r):
        out(f"NOT CHECKED: no program-start record was read for the last {r['minutes']} min (source: {r['source']}) and our door wrote none")
        out("NEXT: fieldkit who setup")
        return
    out(f"{len(r['recorded'])} prompt(s) our own door allowed, {r['total']} start(s) asking in their command line, {r['consent']} consent.exe "
        f"start(s) (the Windows prompt); {r['seen']} record(s) read from {r['source']} in the last {r['minutes']} min")
    for x in r["recorded"]:
        out(f"  CERTAIN {clock(x['t'])}  {x.get('program')}  <- {x.get('parent')}  {str(x.get('cmd'))[:140]}")
    for x in r["asks"]:
        out(f"  CERTAIN {clock(x['t'])}  {x['name']}  <- {x['parent']}  {x['cmd'][:140]}")
    for x in r["likely"]:
        out(f"  LIKELY  {clock(x['t'])}  {x['name']}  <- {x['parent']}  {x['cmd'][:140]}  (the start just before a prompt)")
    out("NEXT: fieldkit who started PID" if (r["recorded"] or r["asks"] or r["likely"]) else "NEXT: none")
