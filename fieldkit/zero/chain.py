# Version: 1.0.0 · updated 26-12-13
"""The chain of command: worker -> coordinator -> site Zero -> global Zero -> owner (master plan G11.20).

    fieldkit zero chain                        who is above this session, level by level
    fieldkit zero chain --global STATION|-     name the Zero above several sites (- to clear); Zero only
    fieldkit zero escalate "one line"          send it to the next level above
    fieldkit zero escalate "why" --hardline COMMAND
                                               only at the top: put a hard line in the owner's inbox

The owner is never messaged: at the top of the chain a question is decided by Zero under the standing mandate, and
only a hard line is filed in the inbox, which the owner reads once a day. The levels are data:
rules/chain_of_command.yaml. A level is passed over only on proof that it is gone, never because it is silent.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from .. import proc
from ..lifecycle import nested, workers
from . import net as N

from ..core.rulesroot import rules_root
from fieldkit.core.settings import load_yaml

RULES = rules_root() / "rules" / "chain_of_command.yaml"


def levels():
    return load_yaml(RULES.read_text(encoding="utf-8"))["levels"]


def global_file():
    return N.coord() / "GLOBAL_ZERO.txt"


def global_zero():
    try:
        return global_file().read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def above(session_id, me, zero, top="", recs=None, gone=(), env=None):
    """-> [(level, station)] above this session, nearest first; the owner is always last (station "inbox").

    me/zero/top are station ids; gone holds the stations proven to have ended."""
    out = []
    is_zero = bool(me) and me == zero
    is_top = bool(me) and me == (top or zero)
    if not is_zero and not is_top:
        boss = workers.coordinator(session_id, recs=recs, env=env)
        if boss and boss != zero and boss not in gone:
            rec = (recs or {}).get(boss) or {}
            if not rec.get("isArchived"):
                out.append(("coordinator", boss))
        if zero and zero not in gone:
            out.append(("site_zero", zero))
    if not is_top and top and top != zero and top not in gone:
        out.append(("global_zero", top))
    out.append(("owner", "inbox"))
    return out


def _who(as_name=None):
    """-> (session id, my station, the net)."""
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    try:
        me = N.station_id(as_name)
    except N.Refused:
        me = ""
    return sid, me, N.load_net()


def _chain(as_name=None):
    sid, me, net = _who(as_name)
    zero = N.zero_of(net) if N.is_open(net) else ""
    stations = N.load_stations()["stations"]
    gone = {s for s, rec in stations.items() if rec.get("off")}
    recs = nested.load_records()
    return me, zero, above(sid, me, zero, global_zero(), recs=recs, gone=gone)


def _inbox(text, command):
    r = proc.run([sys.executable, "-m", "fieldkit", "inbox", "add", text, "A hard line at the top of the chain "
                        "of command; only the owner may do it.", command, "--kind", "hardline"])
    return r.returncode


def escalate(text, hardline="", as_name=None):
    """-> (exit code, what happened). One level up; never the owner unless it is a hard line at the top."""
    me, _zero, chain = _chain(as_name)
    level, station = chain[0]
    if level != "owner":
        N.send(me, text, to=station)
        return 0, f"sent to your {level.replace('_', ' ')} ({station}); go on with the rest and do not wait"
    if not hardline:
        return 0, ("you are at the top of the chain: decide it yourself under the standing mandate. A hard line "
                   "goes to the inbox with: fieldkit zero escalate \"why\" --hardline \"the command\"")
    code = _inbox(text, hardline)
    return code, "filed in the owner's inbox (read once a day); go on with the rest" if code == 0 else "inbox refused it"


def main(argv, prog="fieldkit zero"):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true")
    common.add_argument("--as", dest="as_name", help="who you are, when the session cannot be told")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("chain", parents=[common], help="who is above this session, level by level")
    c.add_argument("--global", dest="top", help="name the Zero above several sites (- to clear); Zero only")
    e = sub.add_parser("escalate", parents=[common], help="send a question one level up the chain")
    e.add_argument("text")
    e.add_argument("--hardline", default="", metavar="COMMAND", help="at the top only: file it in the owner's inbox")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "escalate":
            code, said = escalate(a.text, a.hardline, a.as_name)
            print(json.dumps({"ok": code == 0, "result": said}) if a.json else said)
            return code
        if a.top is not None:
            _sid, me, net = _who(a.as_name)
            N.require_zero(net, me)
            global_file().parent.mkdir(parents=True, exist_ok=True)
            global_file().write_text("" if a.top == "-" else a.top + "\n", encoding="utf-8")
        me, zero, chain = _chain(a.as_name)
    except N.Refused as ex:
        print(f"refused: {ex}", file=sys.stderr)
        return 1
    if a.json:
        print(json.dumps({"me": me, "zero": zero, "above": [{"level": lv, "station": s} for lv, s in chain]}))
        return 0
    says = {row["id"]: row["says"] for row in levels()}
    print(f"you: {me or 'unknown'}")
    for level, station in chain:
        print(f"  up  {level.replace('_', ' '):12} {station}  ({says.get(level, '')})")
    print("NEXT: fieldkit zero escalate \"your question, one line\"")
    return 0
