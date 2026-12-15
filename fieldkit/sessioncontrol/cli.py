"""fk session.control: list, stop, pause, resume, restart and clear the context of coding-agent sessions.

    fk session.control                                  the full-screen picker (a plain table when there is no keyboard screen)
    fk session.control list [--on PEER|all] [--all]     the table; --json for a model
    fk session.control stop|pause|resume|restart|clear ID... [--on PEER|all] [--force-zero] [--json]

What each action really does, per agent, is data: fieldkit/sessioncontrol/adapters.yaml. An action an agent cannot do
says why and is never faked. Only a person's selection or an explicit id acts; nothing acts on age or silence.
Exit: 0 done, 1 error, 2 bad usage, 3 some session was not changed (unsupported, refused, not found, unreachable)."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

from . import engine, pick, remote

PASSTHROUGH = ("find", "read", "export", "export-all", "agents", "current", "table", "hidden")   # merged older tools
COLUMNS = ("state", "agent", "machine", "name", "project", "conversation", "session", "provider", "visible", "age")


def build_parser():
    p = argparse.ArgumentParser(prog="fk session.control", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("verb", nargs="?", choices=("list",) + engine.ACTIONS)
    p.add_argument("ids", nargs="*")
    p.add_argument("--on", help="a linked computer by name, or 'all'")
    p.add_argument("--all", action="store_true", help="also sessions that ended or are older than --days")
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--json", action="store_true")
    p.add_argument("--force-zero", action="store_true", help="the owner only: act on Zero's own seat")
    return p


def targets(on):
    if not on:
        return []
    return remote.peers() if on == "all" else [on]


def gather(args, ask_fn=None):
    rows, problems = engine.read_local(days=args.days, include_ended=args.all)
    far, more = remote.remote_rows(targets(args.on), args.days, ask_fn)
    return rows + far, problems + more


def table_text(rows):
    head = " ".join(c.upper().ljust(pick.WIDTH[c]) for c in COLUMNS)
    return "\n".join([head] + [" ".join(pick.cell(r, c) for c in COLUMNS) for r in rows])


def perform(verb, picked, ask_fn=None, force_zero=False):
    """Run one picker choice. -> a plain line for the bottom of the screen."""
    if verb == "copy":
        text = "\n".join(r["conversation"] for r in picked)
        for argv in (["clip"], ["pbcopy"], ["xclip", "-selection", "clipboard"]):
            try:
                subprocess.run(argv, input=text.encode(), check=True, timeout=10)
                return f"copied {len(picked)} id(s)"
            except (OSError, subprocess.SubprocessError):
                continue
        return "no clipboard here; ids: " + " ".join(r["conversation"] for r in picked)
    if verb == "read":
        r = picked[0]
        try:
            out = subprocess.run(["fieldkit", "agent-sessions", "read", r["conversation"]], capture_output=True,
                                 text=True, timeout=60).stdout.strip().splitlines()[-5:]
            return " | ".join(x.strip()[:60] for x in out) or "nothing to read"
        except (OSError, subprocess.SubprocessError):
            return "reading needs Fieldkit (fk agent-sessions read ID)"
    done = run_action(verb, picked, ask_fn, force_zero)
    return "; ".join(f"{d['id'][:8]} {'ok' if d['ok'] else 'NOT'}: {d['detail']}" for d in done)[:200]


def run_action(verb, rows, ask_fn=None, force_zero=False):
    """-> a result per row, local rows here and the rest on their computer."""
    out = []
    here = [r for r in rows if not r.get("remote")]
    ptable = None
    for r in here:
        out.append(engine.act(verb, r, force_zero=force_zero, ptable=ptable))
    for peer in sorted({r["remote"] for r in rows if r.get("remote")}):
        out.extend(remote.act_remote(peer, verb, [r["conversation"] for r in rows if r.get("remote") == peer], ask_fn))
    return out


def main(argv=None, ask_fn=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] and argv[0] in PASSTHROUGH:        # the merged older tools: one command, same code
        if argv[0] == "hidden":
            from fieldkit.lifecycle import hidden
            return hidden.main(argv[1:])
        from fieldkit.agentsessions import cli as old
        return old.main(argv)
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    try:
        rows, problems = gather(args, ask_fn)
    except Exception as exc:  # noqa: BLE001
        print(f"sessions control: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    if args.verb in engine.ACTIONS:
        if not args.ids:
            print("sessions control: give at least one id (fk session.control list shows them)", file=sys.stderr)
            return 2
        picked, unknown = engine.match(rows, args.ids)
        results = run_action(args.verb, picked, ask_fn, args.force_zero)
        results += [{"id": i, "ok": False, "how": "none", "detail": "no such session (or an id that is not unique)"}
                    for i in unknown]
        if args.json:
            print(json.dumps({"results": results, "problems": problems}, indent=1, ensure_ascii=False))
        else:
            for d in results:
                print(f"{'ok ' if d['ok'] else 'NOT'} {d['id'][:36]}  {args.verb}: {d['detail']}"
                      + (f"  WARNING: {d['warning']}" if d.get("warning") else ""))
        return 0 if results and all(d["ok"] for d in results) else 3
    if args.verb == "list" or args.json or not pick.interactive():
        if args.json:
            print(json.dumps({"rows": [{k: v for k, v in r.items() if k != "pids"} for r in rows],
                              "problems": problems}, indent=1, ensure_ascii=False))
        else:
            print(table_text(rows) if rows else "no sessions found")
            for x in problems:
                print("note:", x)
            print("NEXT: fk session.control stop ID  (or fk session.control, on a keyboard screen, to pick)")
        return 0
    pick.run(rows, load=lambda: gather(args, ask_fn)[0],
             perform=lambda v, p: perform(v, p, ask_fn, args.force_zero))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
