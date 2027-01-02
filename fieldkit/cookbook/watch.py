"""G15.4 item 4: the keeper checks, every tick, that each enforcement it owns really ran (`enforcement` rule of
fieldkit/lifecycle/keeper.yaml). Two plain facts, both cheap (a few small files, no network, no model):

1. the cookbook audit still passes (a hook file renamed, a gate emptied, a keeper rule switched off, a step with none);
2. no keeper rule's LAST journal line is a failure ("rule failed: ..."): a loop that ends in an error enforces nothing.

Each finding goes back as a wake finding; the keeper's wake rule says it once in plain words and, within its daily limit,
starts one repair job. Nothing is changed here."""
import json
import re

CRASH = "rule failed: "   # how the keeper writes a rule that stopped with an error (keeper._tick); any other ok:false line is a rule at work
TAIL = 400          # journal lines read: the last few ticks are enough to see each rule's latest result


def _broke(line):
    """True for a journal line that says the rule crashed: not that a job waits for a limit, and not that it refused
    something (2026-12-31: "row NOT flipped, the pull request never names it" started a paid repair of a rule that worked)."""
    return line.get("ok") is False and str(line.get("what")).startswith(CRASH) and not (line.get("capped") or line.get("waits"))


def failing_rules(lines, enabled=None):
    """-> {rule: its last failure text} for every rule whose most recent journal line failed (ok false).
    A line that says the job waits (the daily limit, no free place) is no failure: the rule ran (G11.44, 2026-12-31:
    a paid job was woken for the daily limit doing its work)."""
    last = {}
    for ln in lines:
        try:
            a = json.loads(ln)
        except ValueError:
            continue
        if isinstance(a, dict) and a.get("rule") and a["rule"] not in ("timer", "gh", "wake"):
            last[a["rule"]] = a
    return {r: a.get("what", "")[:140] for r, a in last.items()
            if _broke(a) and (enabled is None or r in enabled)}


def tail(path, n=TAIL):
    """The last n lines, read from the end: the diary only grows (7.3 MB on 2026-12-30, held whole at every round)."""
    from ..core import filecache
    try:
        return filecache.tail_lines(path, n)
    except OSError:
        return []


def findings(journal_lines, audit_result, enabled=None, failing=None):
    """-> wake findings (key, state, line, next) for a failed audit and for every rule whose last run failed.
    `failing`: the keeper's own count of rules whose last run failed (st["rule_fails"]). A run that passes with nothing
    to do writes no journal line, so the old failure stays the last line: a rule not counted there has passed since
    (2026-12-31: one dropped connection in main_red started a paid job two days later). None = no count kept."""
    out = []
    for p in (audit_result.get("problems") or [])[:5]:
        out.append({"key": "enforcement:audit:" + re.sub(r"[^A-Za-z0-9]+", "-", p)[:60], "state": "UNHANDLED",
                    "line": f"a procedure step is not enforced: {p}", "next": "fieldkit cookbook audit   (then build the hook, loop or gate it names)"})
    for r, why in failing_rules(journal_lines, enabled).items():
        if failing is not None and r not in failing:
            continue
        out.append({"key": f"enforcement:loop:{r}", "state": "UNHANDLED",
                    "line": f"the keeper rule {r} ran and failed, so what it enforces did not happen: {why}",
                    "next": f"fieldkit keeper tick --dry   (find why rule {r} fails, fix it in the source with a test)"})
    return out
