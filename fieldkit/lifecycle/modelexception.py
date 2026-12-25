"""An owner-approved exception to "workers run on Sonnet" (owner, 2026-12-10).

The rule stays: a worker session starts on Sonnet (or another cheap model), and its helpers that read and search run on
Haiku (fieldkit/lifecycle/sessionmode.py, unchanged). For a serious case the owner can allow
worker sessions on a premium model (Opus 5.5, or Fable). The duration is the owner's choice, never capped for the
owner (owner decision 2026-12-10, I-56): today by default, --hours N, --days N, or --until-revoked:

    fieldkit models allow opus-5-5 --why "G9 workers must not make mistakes" [--hours 8 | --days 30 | --until-revoked]
    fieldkit models allowed                     what is allowed now, and until when
    fieldkit models revoke opus-5-5             end it early

`allow` needs the owner typing yes at a real terminal: a model's shell has no terminal, so a model can never grant
itself an exception (and the tool router refuses a model's write to the file). The exception covers starting worker
sessions only; it never changes the session mode, so a premium session in Economy still spawns Haiku helpers only.
The file is local (~/.fieldkit/model-exceptions/exceptions.json), never published. Light on purpose: the pre-tool hook
reads it, so json plus the one small names file (modelnames.yaml).

G10.5 (owner, 2026-12-10): every spelling of a model is accepted (claude-opus-5-5, opus-5-5, opus; modelnames.yaml)
and the canonical id is printed back. `allow` also records the owner's STANDING choice (workers on the allowed model,
helpers on Haiku) for as long as the exception lasts: `route choose` and `task start` read it through standing(), so
no agent asks the owner again which model to start. The yes at a terminal stays; the duration has no cap.
"""
from fieldkit import asking
import json
import os
import socket
import sys
import time
from pathlib import Path

from . import modelnames
from ..core import heldfile



def allowed_keys():
    """The short ids `allow` covers (modelnames.yaml exception: true), read only when a model is named: the pre-tool
    hook imports this module and must not load the YAML parser on every call."""
    return modelnames.exception_keys()
UNTIL_REVOKED = "until revoked"
DIR_NAME = "model-exceptions"


def path():
    env = os.environ.get("FIELDKIT_MODEL_EXCEPTIONS")
    return Path(env) if env else Path.home() / ".fieldkit" / DIR_NAME / "exceptions.json"


def _load():
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data):
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    heldfile.replace_quiet(tmp, p)


def key_of(model):
    """'claude-opus-5-5' -> 'opus-5-5'; a model outside allowed_keys() -> None (Sonnet needs no exception; others none)."""
    e = modelnames.resolve(model)
    return e["short"] if e and e["short"] in allowed_keys() else None


def _spellings_text():
    return "; ".join(" | ".join(modelnames.spellings(e)) for e in modelnames.entries() if e["short"] in allowed_keys())


def active(model, now=None):
    """The unexpired owner exception covering this model, or None. Fails closed: unreadable or malformed is None.
    No exception on file -> None before the name is resolved, so a refused start in the pre-tool hook loads no YAML."""
    data = _load()
    if not data:
        return None
    k = key_of(model)
    if not k:
        return None
    e = data.get(k)
    if not isinstance(e, dict) or e.get("by") != "owner-at-terminal":
        return None
    if e.get("until") == UNTIL_REVOKED and e.get("until_epoch") is None:
        return e
    try:
        until = float(e.get("until_epoch"))
    except (TypeError, ValueError):
        return None
    now = time.time() if now is None else now
    return None if now >= until else e


def allow(model, why, hours=None, confirm=None, isatty=None, say=print, now=None, days=None, until_revoked=False):
    """The owner allows worker sessions on a premium model until the end of today, for N hours or days, or until
    revoked. No cap: the owner chooses the duration (owner decision 2026-12-10); a model never reaches this (no
    terminal, and the router refuses its write to the file)."""
    k = key_of(model)
    if not k:
        say(f"REFUSED: {model!r} is not a premium model the owner can allow (any of: {_spellings_text()}); "
            "Sonnet and Haiku need no exception")
        return 2
    if not str(why or "").strip():
        say("REFUSED: say why (--why TEXT): the reason is kept with the exception")
        return 2
    now = time.time() if now is None else now
    if sum(x is not None and x is not False for x in (hours, days, until_revoked or None)) > 1:
        say("REFUSED: give one of --hours, --days or --until-revoked")
        return 2
    if until_revoked:
        until = None
    elif hours is None and days is None:
        lt = time.localtime(now)
        until = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 23, 59, 59, 0, 0, -1))
    else:
        flag, n = ("--hours", hours) if hours is not None else ("--days", days)
        try:
            h = float(n) * (24 if flag == "--days" else 1)
        except (TypeError, ValueError):
            say(f"REFUSED: {flag} takes a number")
            return 2
        if not h > 0:
            say(f"REFUSED: {flag} must be more than 0")
            return 2
        until = now + h * 3600
    until_text = UNTIL_REVOKED if until is None else time.strftime("%Y-%m-%d %H:%M", time.localtime(until))
    if os.environ.get("FIELDKIT_AUTOPILOT") == "1":
        say("REFUSED: a model exception is the owner's; never granted from inside an autopilot run")
        return 3
    if confirm is None:
        if not (isatty if isatty is not None else (sys.stdin is not None and sys.stdin.isatty())):
            say("REFUSED: allowing a premium model needs the owner typing yes at a real terminal")
            return 3
        screen = [f"Worker sessions may start on {k} {'' if until is None else 'until '}{until_text}.", "",
                  "Helpers that read and search stay on Haiku; the session mode does not change.", ""]
        confirm = asking.yes("Allow it? Type yes: ", screen, say=say)
    if not confirm:
        say("not allowed")
        return 1
    data = _load()
    cid = modelnames.canonical(k)
    data[k] = {"by": "owner-at-terminal", "why": str(why).strip(), "at_epoch": now, "until_epoch": until,
               "model": cid, "standing": {"agent": "claude", "workers": cid, "helpers": modelnames.helper()},
               "at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
               "until": UNTIL_REVOKED if until is None else time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(until)),
               "host": socket.gethostname()}
    _save(data)
    say(f"ALLOWED: worker sessions on {modelnames.shown(k)} {'' if until is None else 'until '}{data[k]['until']} "
        f"({data[k]['why']}); end it: fieldkit models revoke {k}")
    say(f"STANDING CHOICE: workers on {cid}, helpers on {modelnames.helper()}; route choose and task start use it "
        "until then, so no agent asks again")
    return 0


def revoke(model, say=print):
    k = key_of(model)
    data = _load()
    if not k or k not in data:
        say(f"no exception for {model}")
        return 0
    data.pop(k)
    _save(data)
    say(f"REVOKED: {modelnames.shown(k)}; worker sessions are back to Sonnet")
    return 0


def listing(now=None):
    out = []
    for k in allowed_keys():
        e = active(k, now)
        if e:
            out.append({"model": k, "canonical": modelnames.canonical(k), "until": e.get("until"), "why": e.get("why"),
                        "at": e.get("at")})
    return out


def standing(now=None):
    """-> the owner's standing worker choice while an exception is live: {"agent", "model", "helper", "until", "why"},
    the newest grant first; None when no exception is live (workers then start on Sonnet: the rule, no question)."""
    if not _load():                                     # nothing on file: no YAML read (the pre-tool hook calls this)
        return None
    best = None
    for k in allowed_keys():
        e = active(k, now)
        if e and (best is None or float(e.get("at_epoch") or 0) > float(best[1].get("at_epoch") or 0)):
            best = (k, e)
    if not best:
        return None
    k, e = best
    st = e.get("standing") if isinstance(e.get("standing"), dict) else {}
    return {"agent": st.get("agent") or "claude", "model": modelnames.canonical(st.get("workers") or k),
            "helper": modelnames.canonical(st.get("helpers") or modelnames.helper()),
            "thinking": st.get("thinking") or "high", "until": e.get("until"),
            "why": e.get("why")}


def main(argv):
    """models allow MODEL --why TEXT [--hours N | --days N | --until-revoked] | models allowed [--json] |
models revoke MODEL | models policy sign|show|revoke|wishes"""
    verb = argv[0] if argv else ""
    if "--help" in argv or "-h" in argv:                 # 2026-12-10: `models allow --help` was read as a model name
        print(__doc__)
        return 0

    def opt(name):
        if name in argv:
            i = argv.index(name)
            return argv[i + 1] if i + 1 < len(argv) else ""
        return None

    if verb == "allow" and len(argv) >= 2:
        return allow(argv[1], opt("--why"), hours=opt("--hours"), days=opt("--days"),
                     until_revoked="--until-revoked" in argv)
    if verb == "revoke" and len(argv) >= 2:
        return revoke(argv[1])
    if verb == "allowed":
        rows = listing()
        if "--json" in argv:
            print(json.dumps(rows, indent=1))
        elif not rows:
            print("no exception: worker sessions start on Sonnet (the rule)")
        for r in rows if "--json" not in argv else []:
            print(f"{modelnames.shown(r['model'])}: allowed until {r['until']} ({r['why']}), granted {r['at']}")
        st = standing()
        if st and "--json" not in argv:
            print(f"STANDING CHOICE: workers on {st['model']}, helpers on {st['helper']} until {st['until']}")
        return 0
    print(main.__doc__)
    print(f"MODEL is any spelling of: {_spellings_text()}")
    print('NEXT: fieldkit models allow opus-5-5 --why "TEXT" --hours 24   (owner, at a terminal)')
    return 2
