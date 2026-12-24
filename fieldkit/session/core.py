"""The routing table of `fieldkit session` (G17.29 stage A). DATA: a new verb is one row here.

Each verb calls the tool that does it today, in-process. Nothing here reads a session itself.
"""
import importlib
from datetime import date

# verb -> (module, function, leading arguments, one line, example, old name)
ROUTES = {
    "list": ("fieldkit.agentsessions.cli", "main", ["table"], "every open session of every agent, newest first",
             "fk session list", "fk agent-sessions table"),
    "find": ("fieldkit.agentsessions.cli", "main", ["find"], "find a past session by id, title or project",
             "fk session find zero control", "fk agent-sessions find"),
    "read": ("fieldkit.agentsessions.cli", "main", ["read"], "print one session as readable text",
             "fk session read 3f2a9c1e", "fk agent-sessions read"),
    "export": ("fieldkit.agentsessions.cli", "main", ["export"], "write one session to a Markdown file (--out FILE); with --json or --csv: the audit tables",
               "fk session export 3f2a9c1e --out session.md", "fk agent-sessions export; fk audit relapse export"),
    "cost": ("fieldkit.desk.relapse", "main", ["cost"], "what sessions cost in dollars, one reader for every agent (--week default, --day, --from/--to, or one SESSION)",
             "fk session cost --week", "fk cost; fk session-cost; fk relapse cost"),
    "audit": ("fieldkit.auditall", "main", ["relapse"], "which failures came back after a promise to repair them",
              "fk session audit FILE", "fk audit relapse; fk relapse"),
    "verify": ("fieldkit.auditall", "main", ["relapse", "verify"], "the second, independent check of the audit",
               "fk session verify", "fk audit relapse verify"),
    "send": ("fieldkit.send.cli", "main", [], "send a note to a session of any agent or a linked computer",
             "fk session send 3f2a9c1e \"hello\"", "fk send"),
    "control": ("fieldkit.sessioncontrol.cli", "main", [], "pick, stop, pause, resume or restart sessions",
                "fk session control", "fk agent-sessions control; fk session.control"),
    "models": ("fieldkit.desk.relapse", "main", ["models"], "which model did the work, and what it cost (scorecard)",
               "fk session models", "fk relapse models"),
    "keep": ("fieldkit.desk.relapse", "main", ["archive"], "copy every agent's session logs into one folder (never deletes)",
             "fk session keep", "fk relapse archive; fk cost.keep"),
    "where": ("fieldkit.agentsessions.cli", "main", ["agents"], "where each coding agent keeps its sessions on this computer",
              "fk session where", "fk sessions-where; fk agent-sessions agents"),
    "id": ("fieldkit.agentsessions.cli", "main", ["current"], "the id of this session, for any coding agent",
           "fk session id", "fk id; fk agent-sessions current"),
    "review": ("fieldkit.cli", "main", ["session-review"], "find and export saved agent conversations to Markdown",
               "fk session review find WORDS", "fk session-review; fk sessions session-review"),
    "selection": ("fieldkit.cli", "main", ["session-review", "select"], "choose which sessions to keep, with the evidence",
                  "fk session selection", "fk session-review select"),
    "hidden": ("fieldkit.cli", "main", ["sessions", "hidden"], "desktop sessions the owner cannot see or stop (--stop, --sitrep ID)",
               "fk session hidden", "fk sessions hidden"),
    "sessions": ("fieldkit.cli", "main", ["sessions"], "finished or idle sessions with RAM and CPU: sweep, protocol, rule, doctor",
                 "fk session sessions sweep", "fk sessions"),
    "rotate": ("fieldkit.cli", "main", ["rotate"], "is a session too long: OK / WARN / ROTATE, hand-over, successor",
               "fk session rotate check", "fk rotate"),
    "handoff": ("fieldkit.cli", "main", ["handoff"], "find a saved session and prepare a cross-provider handoff",
                "fk session handoff", "fk handoff"),
    "harvest": ("fieldkit.cli", "main", ["harvest"], "index every script and search the index",
                "fk session harvest", "fk harvest"),
    "capture": ("fieldkit.cli", "main", ["capture"], "capture session records for one lesson: on, off, scan, find, ledger, verify",
                "fk session capture state", "fk capture"),
    "roundup": ("fieldkit.cli", "main", ["roundup"], "read every open session from disk: sitreps, hand-overs",
                "fk session roundup sitreps", "fk roundup"),
    "teach": ("fieldkit.cli", "main", ["teach"], "turn a session into teaching material",
              "fk session teach --out DIR", "fk teach"),
    "metrics": ("fieldkit.cli", "main", ["metrics"], "numbers about how sessions went",
                "fk session metrics", "fk metrics"),
    "refusals": ("fieldkit.cli", "main", ["refusals"], "every refusal reason and how often it happened",
                 "fk session refusals list", "fk refusals"),
    "kpi": ("fieldkit.cli", "main", ["kpi"], "the KPIs of the 2000-merges goal",
            "fk session kpi --line", "fk kpi"),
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
        if "--day" in rest:
            rest.remove("--day")
            d = today.isoformat()
            return mod, fn, lead + ["--from", d, "--to", d] + rest
        pos = [a for a in rest if not a.startswith("-")]
        if pos and not {"--from", "--to"} & set(rest):         # one session: the per-session reader
            return "fieldkit.cli", "main", ["session-cost"] + rest
        if "--week" not in rest and not {"--from", "--to"} & set(rest):
            rest.append("--week")
        return mod, fn, lead + rest
    return mod, fn, lead + rest


def run_target(module, fn, argv):
    """Call the tool in-process (a test replaces this)."""
    return getattr(importlib.import_module(module), fn)(argv)


def sessions():
    from fieldkit.send import core as send_core
    return send_core.list_all()
