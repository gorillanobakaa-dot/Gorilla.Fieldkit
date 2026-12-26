"""jobmodel: the ONE place that decides which model a job starts on (plan P78, owner 2026-12-18).

Why: a 30-day `models allow` grant once turned every worker into Opus, because six places each decided. Now they all call
`decide(job)`. Each input has ONE meaning:

    flags (--agent/--model/--thinking)  an explicit pick; refused above the job's level AND above the live ceiling
    difficulty (normal|hard|extreme)    the only thing that SELECTS a stronger model (with the ladder step)
    mode (profiles.yaml, owner's pick)  which table row `normal` uses (economy, crunch, budget, extreme-fable)
    grants (`models allow`)             only RAISE the ceiling: permission, never a choice
    the coordinator's own model         never an input

Nothing said -> the cheapest row (normal). Anything unclear (bad data, unknown model or agent, unreadable file) -> the
cheaper choice, never up. Every decision writes one line to state/lifecycle/jobmodel.jsonl (model, tier, reason, grant).
Data: profiles.yaml `difficulty:`. Property tests: tests/test_jobmodel.py (also fails if another module picks a model).
"""
import json
import re
import sys
import time

LEVELS = ("normal", "hard", "extreme")
INF = float("inf")


def _cost(model, d):
    """-> input+output dollars per 1M for a profile model; INF when unknown (unknown is never the cheaper choice)."""
    try:
        from . import profiles
        p = profiles.model_price(model, d)
        return INF if not p else float(p["in"]) + float(p["out"])
    except Exception:  # noqa: BLE001 - unknown price: treated as the most expensive
        return INF


def _tier(cost, d):
    try:
        from . import profiles
        return profiles.tier_of(cost, d) if cost != INF else "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def level_of(difficulty):
    """-> 'normal' | 'hard' | 'extreme'; anything else (None, typo) is 'normal': never up on bad input."""
    low = str(difficulty or "").strip().lower()
    return low if low in LEVELS else "normal"


def escalate(difficulty):
    """P9 ladder: the retry of a failed job runs one level up (normal -> hard -> extreme; extreme stays)."""
    i = LEVELS.index(level_of(difficulty))
    return LEVELS[min(i + 1, len(LEVELS) - 1)]


def _grant(model):
    try:
        from . import modelexception
        e = modelexception.active(model)
        return (e.get("until") or "live") if isinstance(e, dict) else (str(e) if e else "")
    except Exception:  # noqa: BLE001 - unreadable: no grant
        return ""


def _journal(dec):
    try:
        from .friction import state_dir
        p = state_dir() / "lifecycle" / "jobmodel.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(dec, at=time.strftime("%Y-%m-%d %H:%M:%S")), sort_keys=True) + "\n")
    except Exception:  # noqa: BLE001 - a journal that cannot be written never stops a job
        pass


def decide(job=None, data=None, log=False):
    """-> {model, helper, thinking, tier, level, agent, reason, allowed_by, refused, ...}.
    job: {agent, model, thinking, difficulty, step (ladder rises), mode}. `refused` True means the asked pick is not
    allowed; `model` is then the cheaper choice named in `reason` (a caller that must stop on refusal does)."""
    job = dict(job or {})
    d = data
    try:
        if d is None:
            from . import profiles
            d = profiles.load()
        cfg = d["difficulty"]
        agent = str(job.get("agent") or "claude").strip().lower()
        if agent not in d["agents"]:
            agent = "claude"
        level = level_of(job.get("difficulty"))
        try:
            steps = max(0, int(job.get("step") or 0))
        except (TypeError, ValueError):
            steps = 0
        for _ in range(steps):
            level = escalate(level)
        row = cfg["levels"][level][agent]
        normal = cfg["levels"]["normal"][agent]
        model, helper = row["executor"], row["helper"]
        why = f"{level}: the {agent} {level} row"
        if level == "normal":                                   # the owner's mode picks the normal row, never the grant
            mode = job.get("mode")
            roles = None
            try:
                from . import profiles
                if mode:
                    roles = d["modes"][mode][agent]
                else:
                    a = profiles.read_active()
                    if a and isinstance(a.get("roles"), dict) and agent in a["roles"]:
                        roles = a["roles"][agent]
            except Exception:  # noqa: BLE001 - unreadable mode: the table row
                roles = None
            if roles and roles.get("executor") and roles.get("helper"):
                model, helper = roles["executor"], roles["helper"]
                why = f"normal: the active mode's {agent} row"
        refused = False
        asked = str(job.get("model") or "").strip()
        model, why, note = _level_pick(model, why, normal["executor"], level, asked)
        if asked:
            from . import modelnames
            e = modelnames.resolve(asked)
            cand = (e or {}).get("id") or asked
            cand = _family_pick(asked, cand)                      # a short name: the allowed model of the family
            known = cand in d["models"]
            if not known:
                why = f"{asked!r} is not a known model: the cheaper {level} choice {model} is used"
            elif _within_ceiling(cand, agent, d):
                model, why = cand, f"asked {cand} ({'not above' if _cost(cand, d) <= _cost(model, d) else 'above'} the {level} choice, within the ceiling)"
            else:
                refused = True
                model = _cheaper_in_ceiling(model, agent, d)
                why = f"REFUSED {cand}: above the ceiling without the owner's `models allow`; use {model}"
        elif _above_ceiling_unallowed(model, agent, d):         # difficulty named a model beyond the ceiling and no grant
            cheaper = _cheaper_in_ceiling(model, agent, d)
            refused = True
            why = f"REFUSED {level}: {model} needs the owner's `models allow`; the cheaper choice is {cheaper}"
            model = cheaper
        c = _cost(model, d)
        dec = {"model": model, "helper": helper, "agent": agent, "level": level, "refused": refused,
               "thinking": str(job.get("thinking") or cfg["thinking"].get(level) or "medium").strip().lower(),
               "tier": _tier(c, d), "reason": why, "note": note, "allowed_by": _grant(model) or (
                   "table" if _within_ceiling(model, agent, d) else "none")}
    except Exception as e:  # noqa: BLE001 - broken data: the cheapest known choice, never up
        dec = {"model": "claude-sonnet-5-5", "helper": "claude-haiku-5-5", "agent": "claude", "level": "normal",
               "refused": False, "thinking": "medium", "tier": "cheap", "allowed_by": "table",
               "reason": f"normal: data unreadable ({type(e).__name__}), cheapest choice"}
    if log:
        _journal(dec)
    return dec


def _level_pick(model, why, fallback, level, asked):
    """G19.168: the table's hard pick may not be the allowed one; -> (model, why, one plain line or '')."""
    from . import profiles
    if asked or level == "normal" or profiles.above_ceiling(model):   # above the ceiling: the refusal path says it
        return model, why, ""
    alt, note = _allowed_pick(model, fallback)
    return (alt, f"{level}: {note}", note) if alt != model else (model, why, "")


def say(dec):
    """Print the one line a level start owes: the model it uses, and why when it is not the table's (never silent)."""
    if dec.get("level") != "normal":
        print(f"{dec['level']} job starts on {dec['model']}" + (f" ({dec['note']})" if dec.get("note") else ""),
              file=sys.stderr)


def level_in(difficulty, text):
    """The level asked on the command line, else the `difficulty:` line in the first 40 lines of the brief, else None."""
    mm = re.search(r"^difficulty:\s*(normal|hard|extreme)\s*$", "\n".join(text.splitlines()[:40]), re.M | re.I)
    return difficulty or (mm.group(1).lower() if mm else None)


def typed_model(name):
    """A typed model: a bare family name (`opus`) becomes the allowed model of that family; an exact id stays as typed."""
    from . import modelnames
    if not (name and modelnames.is_family(name)):
        return name
    first = modelnames.resolve(name)["id"]
    alt = _family_pick(name, first)
    return alt if alt != first else name                    # nothing else allowed: the name stays as typed


def sibling_hint(model):
    """-> ' use --model ID' when another model of the same family is allowed to a worker, else ''."""
    alt, _ = _allowed_pick(model, model)
    return f"; use --model {alt}" if alt != model else ""


def _family_pick(asked, cand):
    from . import modelnames
    return _allowed_pick(cand, cand)[0] if modelnames.is_family(asked) else cand


def _spend_ok(model):
    from . import models
    return models.check_model(model, "worker", log=False, hint=False)["ok"]


def _allowed_pick(model, fallback):
    """-> (model, one plain line). `model` when the spend guard allows it, else the allowed model of the same family
    (G19.168: the table says opus-5-6, the owner's exception allows opus-5-5), else `fallback` with the reason said."""
    try:
        from . import modelnames
        if _spend_ok(model):
            return model, ""
        e = modelnames.resolve(model)
        for s in modelnames.entries():
            if e and s["family"] == e["family"] and s["agent"] == e["agent"] and _spend_ok(s["id"]):
                return s["id"], f"{model} is not allowed; the allowed {s['family']} {s['id']} is used"
        return fallback, f"no stronger model is allowed ({model} is not); {fallback} is used"
    except Exception:  # noqa: BLE001 - unreadable: the cheaper choice
        return fallback, f"the allowed models could not be read; {fallback} is used"


def _within_ceiling(model, agent, d):
    """True when `model` is at or under the agent's ceiling, or the owner's live grant raises the ceiling to it."""
    try:
        from . import profiles
        return not profiles.above_ceiling(model, d) or bool(_grant(model))
    except Exception:  # noqa: BLE001
        return False


def _above_ceiling_unallowed(model, agent, d):
    return not _within_ceiling(model, agent, d)


def _cheaper_in_ceiling(model, agent, d):
    """-> the agent's ceiling model (what the work degrades to), never above `model`."""
    try:
        from . import profiles
        c = profiles.ceiling(agent, d)
        c = c if _cost(c, d) <= _cost(model, d) else model
        return _allowed_pick(c, d["difficulty"]["levels"]["normal"][agent]["executor"])[0]
    except Exception:  # noqa: BLE001
        return "claude-sonnet-5-5"


def line(dec):
    """One plain line for the job journal and the sitrep."""
    g = dec.get("allowed_by") or "table"
    return f"{dec['level']}: {dec['model']} [{dec['tier']}] allowed by {g}; {dec['reason']}"


def levels_text(data=None):
    """The three levels, one plain line each (fk profile, fieldkit models menu)."""
    from . import profiles
    d = data or profiles.load()
    out = ["JOB LEVELS (default normal; fk hard BRIEF raises ONE job; a `models allow` grant is permission only)"]
    for lv in LEVELS:
        r = d["difficulty"]["levels"][lv]["claude"]
        c = _cost(r["executor"], d)
        out.append(f"  {lv:<8} [{_tier(c, d)}] {d['difficulty']['about'][lv]}")
    return "\n".join(out)


def note_escalation(frm, to):
    """P9 ladder climbed: the retry is one level up (normal -> hard). One journal line says so."""
    _journal({"model": str(to), "level": escalate("normal"), "reason": f"ladder climbed from {frm} to {to}: one level up",
              "tier": "ladder", "allowed_by": "ladder"})


def main(argv=None):
    """fieldkit models jobmodel [--difficulty L] [--agent A] [--model M] [--json]: what a job would start on, and why."""
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit models jobmodel")
    ap.add_argument("--difficulty")
    ap.add_argument("--agent")
    ap.add_argument("--model")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    dec = decide({"agent": a.agent, "model": a.model, "difficulty": a.difficulty})
    if a.json:
        print(json.dumps(dec, indent=1, sort_keys=True))
    else:
        print(line(dec))
        print(levels_text())
        print("NEXT: fk hard BRIEF.md starts ONE job on the hard level; nothing said stays normal (cheap).")
    return 3 if dec["refused"] else 0
