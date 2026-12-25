# Version: 1.0.0 · updated 26-12-21
"""fieldkit session [VERB] [ARGS]: one front door for every AI-session tool (G17.29 stage A).

Verbs: list, find, read, export, cost, audit, verify, send, control, models, keep, where, id, review, selection, hidden, sessions, rotate, handoff, harvest, capture, roundup, teach, metrics, refusals, kpi. No verb: the tree of all of them. menu: pick a session by number.
Every old command keeps working; `fieldkit session VERB --help` names it.
"""
from fieldkit import asking
import difflib
import json
import sys
from fieldkit.readable import err as _readable_err

from . import core

ACTIONS = [("read", "read it"), ("export", "export it to a file"), ("cost", "what it cost"), ("send", "send it a note"),
           ("control", "stop, pause or restart sessions")]


def usage():
    out = [__doc__.strip(), ""]
    for v, (_m, _f, _l, line, ex, old) in core.ROUTES.items():
        out.append(f"  {v:<8} {line}")
    return "\n".join(out)


def verb_help(verb):
    _m, _f, _l, line, ex, old = core.ROUTES[verb]
    return f"fieldkit session {verb}: {line}\n  example: {ex}\n  old name: {old} (still works)"


def menu(as_json=False, rows=None, input_fn=asking.read, interactive=None, out=print):
    from fieldkit.ui import theme
    rows = core.sessions() if rows is None else rows
    if as_json:
        out(json.dumps({"ok": True, "sessions": rows, "actions": [{"verb": v, "does": d} for v, d in ACTIONS]},
                       ensure_ascii=False))
        return 0
    sessions = ["Sessions:", *[f"  {i}. {r['agent']:<12} {r['updated']:<19} {r['title']}" for i, r in enumerate(rows, 1)]]
    actions = ["What to do:", *[f"  {i}. {d}  (fk session {v})" for i, (v, d) in enumerate(ACTIONS, 1)]]
    if interactive is None:
        interactive = theme.enabled() and sys.stdin is not None and sys.stdin.isatty()
    if not interactive:
        out("\n".join(sessions + actions))
        out("NEXT: fk session read ID")
        return 0
    try:
        s = int(asking.pick("Session number: ", actions + sessions, ask=input_fn, say=out)) - 1
        a = int(input_fn("Action number: ")) - 1
        row, verb = rows[s], ACTIONS[a][0]
    except (ValueError, IndexError, EOFError):
        print("fieldkit session: pick a number from the lists", file=sys.stderr)
        return 2
    extra = [input_fn("Text: ")] if verb == "send" else []
    return main([verb] + ([row["id"]] if verb != "control" else []) + extra)


def _opens_the_tree(argv):
    from fieldkit import harness
    return not argv or argv in [[p["id"]] for p in harness.load("session")["parts"]]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv in (["menu"], ["--json"]):
        return menu(as_json=argv == ["--json"])
    if _opens_the_tree(argv):
        from fieldkit import harness
        return harness.door("session", argv)
    verb, rest = argv[0], argv[1:]
    if verb in ("-h", "--help", "help"):
        print(usage())
        return 0
    if verb not in core.ROUTES:
        near = difflib.get_close_matches(verb, list(core.ROUTES), n=1, cutoff=0.5)
        hint = f" Closest verb: {near[0]}." if near else ""
        _readable_err(f"fieldkit session: no verb '{verb}'.{hint}\nNEXT: fk session --help")
        return 2
    if rest[:1] in (["-h"], ["--help"]):
        print(verb_help(verb))
        return 0
    module, fn, args = core.route(verb, rest)
    return core.run_target(module, fn, args) or 0
