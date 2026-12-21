"""The routing table of `fieldkit session` (G17.29 stage A). DATA: a new verb is one row here.

Each verb calls the tool that does it today, in-process. Nothing here reads a session itself.
"""
import importlib
from datetime import date, timedelta

# verb -> (module, function, leading arguments, one line, example, old name)
ROUTES = {
    "list": ("fieldkit.agentsessions.cli", "main", ["table"], "every open session of every agent, newest first",
             "fk session list", "fk agent-sessions table"),
    "find": ("fieldkit.agentsessions.cli", "main", ["find"], "find a past session by id, title or project",
             "fk session find zero control", "fk agent-sessions find"),
    "read": ("fieldkit.agentsessions.cli", "main", ["read"], "print one session as readable text",
             "fk session read 3f2a9c1e", "fk agent-sessions read"),
    "export": ("fieldkit.agentsessions.cli", "main", ["export"], "write one session to a file (--md default, --json, --csv)",
               "fk session export 3f2a9c1e --md", "fk agent-sessions export; fk audit relapse export"),
    "cost": ("fieldkit.tokens.cost_daily", "main", [], "what sessions cost in dollars (--week, --day, or one SESSION)",
             "fk session cost --week", "fk cost; fk session-cost; fk cost report"),
    "audit": ("fieldkit.auditall", "main", ["relapse"], "which failures came back after a promise to repair them",
              "fk session audit FILE", "fk audit relapse; fk relapse"),
    "verify": ("fieldkit.auditall", "main", ["relapse", "verify"], "the second, independent check of the audit",
               "fk session verify", "fk audit relapse verify"),
    "send": ("fieldkit.send.cli", "main", [], "send a note to a session of any agent or a linked computer",
             "fk session send 3f2a9c1e \"hello\"", "fk send"),
    "control": ("fieldkit.sessioncontrol.cli", "main", [], "pick, stop, pause, resume or restart sessions",
                "fk session control", "fk agent-sessions control; fk session.control"),
}


def route(verb, rest, today=None):
    """-> (module, function, argv) for a verb; cost picks its tool from the flags."""
    rest = list(rest)
    mod, fn, lead, *_ = ROUTES[verb]
    if verb == "export":
        flags = [a for a in rest if a in ("--json", "--csv")]
        if flags:                                         # the audit tables
            return "fieldkit.auditall", "main", ["relapse", "export"] + rest
        return mod, fn, lead + [a for a in rest if a != "--md"]
    if verb == "cost":
        today = today or date.today()
        if "--week" in rest:
            rest.remove("--week")
            return mod, fn, ["report", "--since", (today - timedelta(days=7)).isoformat()] + rest
        if "--day" in rest:
            rest.remove("--day")
            return mod, fn, ["daily", "--date", today.isoformat()] + rest
        pos = [a for a in rest if not a.startswith("-")]
        if pos:
            return "fieldkit.tokens.cost_daily", "main", ["session"] + rest
        return mod, fn, ["daily"] + rest
    return mod, fn, lead + rest


def run_target(module, fn, argv):
    """Call the tool in-process (a test replaces this)."""
    return getattr(importlib.import_module(module), fn)(argv)


def sessions():
    from fieldkit.send import core as send_core
    return send_core.list_all()
