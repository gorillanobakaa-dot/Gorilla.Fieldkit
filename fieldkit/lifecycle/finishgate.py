"""One gate for every way a session finishes: the DONE report (`fieldkit sitrep check`), archive_session, stop_session.

Each reason is a function of the session id that returns None (fine) or one plain sentence (why not). The callers
ask `reasons(sid)` and refuse on any. A new reason is one line in REASONS, never a second gate:

    jobstate   a job folder bound to the session has a missing or stale README.state.of.the.job.md
               (fieldkit/reports/jobstate.py, owner 2026-12-10)

Fails CLOSED: a reason that raises is itself a reason.
"""
import importlib

#: (name, module, function): each function takes the session id and returns None or a sentence
REASONS = [
    ("jobstate", "fieldkit.reports.jobstate", "refusal"),
]


def reasons(sid, verb=""):
    """-> [plain sentences]; [] when the session may finish. A reason that RETURNS a sentence always refuses. One that
    RAISES refuses too, except for `stop`: a runaway session must stay stoppable whatever state a check is in."""
    out = []
    if not sid:
        return out
    for name, mod, fn in REASONS:
        try:
            why = getattr(importlib.import_module(mod), fn)(sid)
        except Exception as e:  # noqa: BLE001 - fail closed
            if verb == "stop":
                continue
            why = f"the {name} check is broken ({type(e).__name__})"
        if why:
            out.append(why)
    return out


def refusal(sid, verb):
    """-> 'VERB REFUSED (...)' or None."""
    r = reasons(sid, verb)
    return f"{verb.upper()} REFUSED ({'; '.join(r)})" if r else None
