"""fieldkit integration check|self-test: is a capability built in? (docs/INTEGRATION.md)

    fieldkit integration check --repo PATH [--changed BASE] [--kind opencode|fieldkit] [--json]
    fieldkit integration fix [--repo PATH] [--changed BASE] [--why ID=TEXT ...]   (fk integrate)
    fieldkit integration new --template | FILE [--repo PATH] [--json]              (fk integrate new, scaffold.py)
    fieldkit integration self-test --kind opencode|fieldkit [--json]

A capability (a helper, a tool, a command) counts as built in only when six surfaces hold: 1 carried, 2 known to the
AI, 3 visible, 4 on the release page, 5 on every system, 6 tested. The rules per surface are data in
fieldkit/integration/surfaces.yaml. `check` prints one line per missing surface with the file to fix; --changed BASE
looks only at what `git diff BASE` adds or changes. `self-test` builds a fixture repository, seeds one omission per
surface and exits 0 only when every one is caught and the clean fixture passes.
Exit: 0 built in, 2 bad usage, 3 gaps.
"""
import argparse
import json
import sys
from pathlib import Path

from . import core, selftest
from fieldkit.core.settings import load_yaml


def _out(data, as_json, lines):
    if as_json:
        print(json.dumps(data, indent=1, ensure_ascii=False))
    else:
        for l in lines:
            print(l)
        print(f"NEXT: {data['next']}")


def cmd_check(a):
    root = Path(a.repo)
    if not root.is_dir():
        print(f"REFUSED: {a.repo} is not a folder", file=sys.stderr)
        return 2
    r = core.run_check(root, a.changed, a.kind)
    if r.get("error"):
        print(f"REFUSED: {r['error']}: {a.repo}", file=sys.stderr)
        return 2
    if getattr(a, "doors", False):               # fk doors: only condition 7 (two doors, every agent)
        r["gaps"] = [g for g in r["gaps"] if str(g["surface"]).startswith("7-")]
    gaps = r["gaps"]
    lines = [f"GAP {g['kind']}:{g['capability']} [{g['surface']}] {g['what']} -> fix {g['fix']}" for g in gaps]
    scope = f"changed since {a.changed}" if a.changed else "all"
    lines.append(f"integration {r['kind']} ({scope}): {len(r['checked'])} capabilities checked, {len(gaps)} gaps"
                 if gaps else f"integration {r['kind']} ({scope}): {len(r['checked'])} capabilities checked, all built in")
    lines += core.not_asked(r)
    r["next"] = ("fix the files named above, then run `fieldkit integration check --repo %s` again" % a.repo
                 if gaps else "nothing to do")
    _out(r, a.json, lines)
    return 3 if gaps else 0


def cmd_fix(a):
    from . import fix
    whys = dict(w.split("=", 1) for w in a.why if "=" in w)
    r = fix.fix(Path(a.repo), a.changed, whys)
    lines = [f"wrote {surface}: {', '.join(names)}" for surface, names in r["wrote"].items() if names] + r["left"]
    if r.get("error"):
        lines.append(f"ERROR: {r['error']}")
    lines.append(f"integration fix: {len(r['left'])} gap(s) left")
    r["next"] = ("commit what was written" if r["ok"] else
                 "write the rest by hand; a platforms reason: --why ID=\"why only these systems\"")
    _out(r, a.json, lines)
    return 0 if r["ok"] else 3


def cmd_new(a):
    import yaml

    from . import scaffold
    if a.template or not a.file:
        print(scaffold.blank(), end="")
        return 0
    try:
        tpl = load_yaml(Path(a.file).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        print(f"REFUSED: cannot read the template {a.file}: {e}", file=sys.stderr)
        return 2
    r = scaffold.run(Path(a.repo), tpl)
    lines = [f"REFUSED: {x}" for x in r["refused"]] + [f"wrote {w}" for w in r["wrote"]] + r["left"]
    if r.get("error"):
        lines.append(f"ERROR: {r['error']}")
    lines.append("integration new: nothing written, fix the lines above" if r["refused"] else
                 f"integration new: {len(r['left'])} gap(s) left")
    r["next"] = ("fix the REFUSED lines in the template and run it again" if r["refused"] else
                 "commit what was written" if r["ok"] else "write the rest by hand (the GAP lines name the file)")
    _out(r, a.json, lines)
    return 2 if r["refused"] else (0 if r["ok"] else 3)

def cmd_selftest(a):
    ok, lines = selftest.run(a.kind)
    lines.append(f"self-test {a.kind}: " + ("every seeded omission was caught" if ok else "NOT every omission was caught"))
    data = {"ok": ok, "kind": a.kind, "lines": lines,
            "next": "nothing to do" if ok else "fix the rule or the reader named MISSED above (surfaces.yaml, core.py)"}
    _out(data, a.json, lines)
    return 0 if ok else 3


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit integration", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="action", required=True)
    c = sub.add_parser("check", help="hold every capability of a repository to every surface")
    c.add_argument("--repo", required=True, help="the Gorilla.Opencode or Fieldkit checkout")
    c.add_argument("--changed", metavar="BASE", help="only capabilities `git diff BASE` adds or changes")
    c.add_argument("--kind", choices=["opencode", "fieldkit"], help="default: found from the repository")
    c.add_argument("--doors", action="store_true", help="only condition 7: a command line door, a text-screen door, every agent (fk doors)")
    c.add_argument("--json", action="store_true")
    f = sub.add_parser("fix", help="write the missing skill line, help entry, platforms reason and alias")
    f.add_argument("--repo", default=".")
    f.add_argument("--changed", metavar="BASE", help="only capabilities `git diff BASE` adds or changes")
    f.add_argument("--why", action="append", default=[], metavar="ID=TEXT", help="why a tool runs on one system only")
    f.add_argument("--json", action="store_true")
    n = sub.add_parser("new", help="one filled template writes every piece a new command needs")
    n.add_argument("file", nargs="?", help="the filled template (see --template)")
    n.add_argument("--template", action="store_true", help="print the blank template")
    n.add_argument("--repo", default=".")
    n.add_argument("--json", action="store_true")
    s = sub.add_parser("self-test", help="seed one omission per surface in a fixture; every one must be caught")
    s.add_argument("--kind", required=True, choices=["opencode", "fieldkit"])
    s.add_argument("--json", action="store_true")
    k = sub.add_parser("cache", help="fail unless ~/.claude/settings.json carries the 1h prompt-cache settings")
    k.add_argument("--settings")
    k.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.action == "cache":
        from ..escalate import cli as escalate_cli
        return escalate_cli.cmd_cache(a)
    return {"check": cmd_check, "fix": cmd_fix, "new": cmd_new, "self-test": cmd_selftest}[a.action](a)


if __name__ == "__main__":
    sys.exit(main())
