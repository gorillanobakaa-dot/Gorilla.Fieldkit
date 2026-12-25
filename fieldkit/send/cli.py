# Version: 1.0.0 · updated 26-12-16
"""fieldkit send [TARGET] [TEXT] [--file F] [--image PNG ...] [--attach FILE ...] [--list] [--json]

One command to message any open session of any agent. No arguments: it lists who is open and asks, step by step.
TARGET: a session id or title, an agent (claude, antigravity, codex, opencode, gorilla-opencode) or a device (vaio, macbook, l15).
"""
from fieldkit import asking
import argparse
import json
import sys

from . import core


def _print_list(rows, as_json):
    if as_json:
        print(json.dumps({"ok": True, "sessions": rows, "count": len(rows)}, ensure_ascii=False))
        return
    print(f"{'id':<38} {'agent':<17} {'model':<18} {'device':<8} {'last active':<19} title")
    for r in rows:
        print(f"{r['id'][:36]:<38} {r['agent']:<17} {r['model'][:17]:<18} {r['device']:<8} {r['updated']:<19} {r['title']}")
    print(f"total: {len(rows)}\nNEXT: fk send TARGET \"text\"")


def main(argv=None, deliverers=None, rows=None, input_fn=asking.read, stdin=None):
    ap = argparse.ArgumentParser(prog="fieldkit send", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", nargs="?")
    ap.add_argument("text", nargs="?")
    ap.add_argument("--file")
    ap.add_argument("--image", action="append", default=[])
    ap.add_argument("--attach", action="append", default=[])
    ap.add_argument("--list", action="store_true", help="every open session of every agent, here and on linked computers")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = rows if rows is not None else core.list_all()
    if a.list:
        _print_list(rows, a.json)
        return 0
    target, text = a.target, core.read_text(a.text, a.file, stdin)
    if target is None:                                   # guided: a person with no model
        try:
            target = asking.pick("Who gets the message? (id, title, agent or computer): ",
                                 asking.printed(_print_list, rows, False), ask=input_fn)
            text = text or input_fn("Message: ").strip()
        except EOFError:
            print("NEXT: fk send TARGET \"text\"")
            return 2
    if not target or not text:
        print("ERROR: give a TARGET and a text: fk send TARGET \"text\"  (fk send --list shows who is open)", file=sys.stderr)
        return 2
    route = core.resolve(target, rows)
    if route["kind"] in ("none", "many"):
        print(f"ERROR: {route['why']}", file=sys.stderr)
        return 2
    try:
        text, notes = core.attach_text(text, a.attach, a.image)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    res = core.deliver(route, text, deliverers or core.real_deliverers())
    res["notes"] = notes
    if a.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print(f"{'SENT' if res['ok'] else 'NOT SENT'} via {res['route']}")
        for n in notes:
            print(f"NOTE: {n}")
        if res.get("detail"):
            print(res["detail"])
        print("NEXT: replies arrive in your notes: fieldkit peers unread")
    return 0 if res["ok"] else 3


if __name__ == "__main__":
    sys.exit(main())
