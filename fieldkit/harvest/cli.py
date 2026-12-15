"""`fieldkit harvest VERB` (fk harvest): the stages of the harvest pipeline.

    fieldkit harvest discover [--root DIR] [--json]   stage A: find every agent store on this computer

`fieldkit harvest --find WORDS` and `--root DIR` (no verb) stay the older script index.
Exit: 0 fine, 2 bad usage, 3 nothing found.
"""
import argparse
import json
import sys

from . import discover, read

VERBS = ("discover", "read")


def cmd_discover(a):
    result = discover.run(roots=a.root or None)
    table = discover.summary(result)
    if a.json:
        print(json.dumps({"agents": table, "new": result["new"], "denied": result["denied"],
                          "seconds": result["seconds"], "file": str(discover.state_dir() / "discovery.json")}))
    else:
        for agent in sorted(table, key=lambda x: (x == "unclaimed", x)):
            cells = ", ".join(f"{fmt} {n} ({size / 1e6:.1f} MB)" for fmt, (n, size) in sorted(table[agent].items()))
            print(f"{agent:18} {cells}")
        print(f"{len(result['stores'])} stores ({result['new']} new or changed), {len(result['unclaimed'])} unclaimed, "
              f"{result['denied']} secret files left unopened, {result['seconds']} s")
        print(f"NEXT: read {discover.state_dir() / 'discovery.json'}; an unclaimed store that is an agent's gets one "
              "line in fieldkit/harvest/agents/<agent>.yaml")
    return 0 if result["stores"] else 3


def cmd_read(a):
    n = 0
    for e in read.read(a.path, a.format):
        print(json.dumps(e, ensure_ascii=False))
        n += 1
    return 0 if n else 3


def main(argv):
    p = argparse.ArgumentParser(prog="fieldkit harvest", description="find, copy and read what coding agents did")
    sub = p.add_subparsers(dest="verb", required=True)
    d = sub.add_parser("discover", help="stage A: find every agent store on this computer")
    d.add_argument("--root", action="append", help="walk only this folder (repeat); default: home, temp, scratch")
    d.add_argument("--json", action="store_true")
    d.set_defaults(fn=cmd_discover)
    r = sub.add_parser("read", help="stage B: print one store file as events (JSON lines)")
    r.add_argument("path")
    r.add_argument("--format", required=True, choices=sorted(read.READERS))
    r.set_defaults(fn=cmd_read)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
