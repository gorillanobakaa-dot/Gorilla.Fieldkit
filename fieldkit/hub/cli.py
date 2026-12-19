# Version: 1.0.0 · updated 26-12-10-15-20
"""fieldkit hub VERB: the command line of fieldkit/hub/client.py (its docstring has the verbs and the wire)."""
import argparse
import json
import sys

from . import client

VERBS = ("start", "join", "say", "read", "who", "check", "answer", "hook", "status", "link")


def _parser():
    p = argparse.ArgumentParser(prog="fieldkit hub", description=client.__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("verb", choices=VERBS)
    p.add_argument("text", nargs="*", help="say: the line")
    p.add_argument("--as", dest="as_name", help="speak as this member or station (agents with no session id)")
    p.add_argument("--to", default="#main", help="say: #main (default) or @NAME for a private line")
    p.add_argument("--wait", type=int, default=0, help="read: hold up to S seconds (at most 25) for news")
    p.add_argument("--max", type=int, default=0, help="read: at most N lines (never above your limit)")
    p.add_argument("--all", action="store_true", help="read: from the start, not after your cursor")
    p.add_argument("--cable", help="start: also listen on this cable address (a second laptop)")
    p.add_argument("--no-window", action="store_true", help="start: no window (no screen, or over ssh)")
    p.add_argument("--key-file", help="link: the key file copied from the computer that runs the room")
    p.add_argument("--json", action="store_true")
    return p


def _out(args, obj, text):
    print(json.dumps(obj, indent=1, default=str) if args.json else text)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):           # a Windows console is cp1252; Hub lines carry arrows and dashes
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    args = _parser().parse_args(argv)
    try:
        if args.verb == "start":
            r = client.start(cable=args.cable, window=not args.no_window)
            _out(args, r, f"HUB {'started' if r['started'] else 'already up'} at {r['address']}"
                          + (f" (pid {r['pid']})" if r.get("pid") else "") + "\nNEXT: fk hub join")
        elif args.verb == "link":                 # the second computer on the cable joins the first one's room
            r = client.link(" ".join(args.text), key_file=args.key_file)
            _out(args, r, f"LINKED to the room at {r['address']}\nNEXT: fk hub join")
        elif args.verb == "status":
            name = client.member(args.as_name)
            r = {"up": client.up(), "address": client.address(), "dir": str(client.hub_dir()),
                 "key": (client.hub_dir() / "members.key").exists(), "member": name, "cursor": client.cursor(name)}
            _out(args, r, f"HUB {'UP' if r['up'] else 'DOWN'} {r['address']}; you are {name}; cursor main={r['cursor'][0]} "
                          f"priv={r['cursor'][1]}; key {'present' if r['key'] else 'missing'} in {r['dir']}"
                          + ("" if r["up"] else "\nNEXT: fk hub start"))
            return 0 if r["up"] else 3
        elif args.verb == "join":
            name = client.member(args.as_name)
            client.say("on the net", as_name=args.as_name)
            got = client.read(as_name=args.as_name, max_lines=args.max or 5)
            _out(args, got, f"JOINED as {name}; main={got['main']} priv={got['priv']} on={got['on']}\n"
                            + "\n".join(got["lines"]) + "\nNEXT: fk hub read --wait 25")
        elif args.verb == "say":
            text = " ".join(args.text)
            r = client.say(text, to=args.to, as_name=args.as_name)
            _out(args, {"said": r, "to": args.to}, f"SAID to {args.to}: {r}")
        elif args.verb == "read":
            got = client.read(as_name=args.as_name, wait=args.wait, max_lines=args.max, from_start=args.all)
            head = f"@ main={got['main']} priv={got['priv']} on={got['on']} check={got['check']}" \
                   + (" (you owe an answer: fk hub answer)" if got["owes"] else "") \
                   + (f" more={got['more']}" if got["more"] else "")
            _out(args, got, "\n".join([head] + got["lines"]))
        elif args.verb == "who":
            r = client.who(as_name=args.as_name)
            rows = [f"{'*' if p['op'] else ' '} {p['name']:<24} {'on ' if p['on'] else 'off'}"
                    + (f"  read you {p['answered']}" if p["answered"] else "") for p in r["people"]]
            _out(args, r, "\n".join(rows) + (f"\ncomms check {r['check']['id']} open" if r.get("check") else ""))
        elif args.verb == "check":
            client.check(as_name=args.as_name)
            _out(args, {"check": "called"}, "COMMS CHECK called\nNEXT: fk hub who")
        elif args.verb == "answer":
            client.answer(as_name=args.as_name)
            _out(args, {"answer": "sent"}, "READ YOU sent")
        elif args.verb == "hook":
            line = client.hook_line(as_name=args.as_name)
            if line:
                print(line)
        return 0
    except client.HubError as e:
        print(f"error: {e}", file=sys.stderr)
        from fieldkit.readable import err as _err
        _err("NEXT: fk hub status")
        return 1


if __name__ == "__main__":
    sys.exit(main())
