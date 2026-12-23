"""P18 stage 7: serve the distilled workflow recipes one step at a time, and offer the matching one for a request.

    fieldkit capture workflow list                      the recipes and procedures, one line each
    fieldkit capture workflow show ID                   the recipe: each step as one sentence, one command, one check
    fieldkit capture workflow offer REQUEST...          the recipe for a request (same words as the stage 4 intents)
    fieldkit capture workflow check                     G14.15: every offered step has a sentence, a check, a safe command (3 = findings)

The prompt hook (autopilot/room.py) prints the `offer` line when a request matches a recipe.
"""
import json
import os
from pathlib import Path

from . import distill as D
from ..core import heldfile
WORKFLOWS = Path(__file__).resolve().parent.parent / "method" / "workflows"


def load(folder=None):
    import yaml
    out = {}
    for p in sorted(Path(folder or WORKFLOWS).glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        if d.get("id"):
            out[d["id"]] = d
    return out


def _cached(folder):
    """load() for the prompt hook (F3.4): parsing every YAML file cost about 200 ms per prompt. The parsed recipes are
    kept as JSON in the state folder, keyed on every file's name, time and size; a changed file parses again."""
    from ..core import settings
    folder = Path(folder or WORKFLOWS)
    stamp = [str(folder)] + sorted([e.name, e.stat().st_mtime_ns, e.stat().st_size]
                                   for e in os.scandir(folder) if e.name.endswith(".yaml"))
    f = Path(os.environ.get("FIELDKIT_ROOM_DIR") or settings.state_root() / "state" / "autopilot") / "workflows.json"
    try:
        c = json.loads(f.read_text(encoding="utf-8"))
        if c["stamp"] == stamp:
            return c["recipes"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    recipes = load(folder)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"stamp": stamp, "recipes": recipes}), encoding="utf-8")
        heldfile.replace_quiet(tmp, f)
    except (OSError, TypeError, ValueError):
        pass                                          # no cache: the next prompt parses again
    return recipes

def offer(request, folder=None):
    """-> the accepted recipe whose intent the request has, or None (no match, or the group is only a procedure)."""
    kind = D.intent_of(request)
    for d in _cached(folder).values():
        if d.get("accepted") and d.get("steps") and d.get("intent") == kind and not check(d):
            return d                                  # G14.15: a recipe with an unsafe step is never offered
    return None



REPORT_TRIGGERS = Path(__file__).resolve().parent / "report_triggers.yaml"


def _norm(text):
    """lower case, no accents, words only: 'Raportează!' -> ['raporteaza']."""
    import re
    import unicodedata
    low = unicodedata.normalize("NFKD", str(text or "").lower().replace("\u2019", "'"))
    low = "".join(c for c in low if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9']+(?:-[a-z0-9']+)*", low)


def _same(a, b):
    import difflib
    if a == b:
        return True
    ratio = difflib.SequenceMatcher(None, a, b).ratio()
    if len(a) >= 6 and len(b) >= 6:
        return ratio >= 0.86
    # a short word with one letter dropped or doubled ("fato" for "fatto"): same first letter, one letter apart
    return len(a) >= 4 and len(b) >= 4 and abs(len(a) - len(b)) <= 1 and a[0] == b[0] and ratio >= 0.88


def report_type(request, path=None):
    """-> (type, command) when the request asks for a report in plain words (7 languages, typos, no accents), else None."""
    import yaml
    data = yaml.safe_load(Path(path or REPORT_TRIGGERS).read_text(encoding="utf-8")) or {}
    words = _norm(request)
    if not words:
        return None
    best = None
    for rtype, spec in data.items():
        for phrases in (spec.get("phrases") or {}).values():
            for ph in phrases:
                pw = _norm(ph)
                n = len(pw)
                if not n or (n == 1 and len(words) > 3):   # one bare word counts only in a short request
                    continue
                for i in range(len(words) - n + 1):
                    if all(_same(words[i + j], pw[j]) for j in range(n)):
                        if best is None or n > best[0]:   # the longest phrase wins: "debrief me" beats "brief"
                            best = (n, rtype, spec["command"])
                        break
    return (best[1], best[2]) if best else None


def report_line(request, path=None):
    """The one line that names the exact command for a report request, or ''."""
    hit = report_type(request, path)
    return (f"REPORT: this request asks for a '{hit[0]}' report: run {hit[1]}; it fills the facts and checks them, "
            f"write only the [WRITE] lines, never free text") if hit else ""


def offer_line(request, folder=None):
    rl = report_line(request)
    if rl:
        return rl
    d = offer(request, folder)
    if not d:
        return ""
    if d.get("superseded_by"):
        return f"WORKFLOW: this request looks like '{d['intent']}': follow {d['superseded_by']} (recipe {d['id']} is historical)"
    return (f"WORKFLOW: this request looks like '{d['intent']}': recipe {d['id']} has {len(d['steps'])} steps, each one "
            f"sentence, one command, one check: fieldkit capture workflow show {d['id']}")


def show_lines(d):
    out = [f"{d['id']}: {d.get('title', '')}", f"Goal: {d.get('goal', '')}"]
    if d.get("superseded_by"):
        out.append(f"HISTORICAL: follow {d['superseded_by']} instead")
    for i, s in enumerate(d.get("steps", []), 1):
        out += [f"{i}. {s['sentence']}", f"   Command: {s.get('command', '')}", f"   Check: {s['check']}"]
    return out


def list_lines(folder=None):
    out = []
    for d in load(folder).values():
        kind = f"recipe, {len(d['steps'])} steps" if d.get("accepted") and d.get("steps") else "procedure (did not replay)"
        old = f"  historical, see {d['superseded_by']}" if d.get("superseded_by") else ""
        out.append(f"{d['id']}  [{d.get('intent', '')}]  {kind}{old}")
    return out


RULES = Path(__file__).resolve().parent / "workflow_rules.yaml"


def rules(path=None):
    import yaml
    return (yaml.safe_load(Path(path or RULES).read_text(encoding="utf-8")) or {}).get("rules", [])


def check(d, rule_list=None):
    """G14.15: -> the findings of one recipe, [] when a weak model can follow every step safely. A finding is a step
    without its sentence or check, or a command a rule in workflow_rules.yaml forbids. Superseded recipes and
    procedures are historical and never offered, so they are not checked."""
    import re
    if not (d.get("accepted") and d.get("steps")) or d.get("superseded_by"):
        return []
    out = []
    for s in d["steps"]:
        for key in ("sentence", "check"):
            if not str(s.get(key) or "").strip():
                out.append({"recipe": d.get("id"), "step": s.get("id"), "rule": f"no-{key}",
                            "why": f"every step needs one {key}", "instead": f"write the {key}"})
        cmd = str(s.get("command") or "").strip()
        for r in (rule_list if rule_list is not None else rules()):
            if cmd and re.search(r["pattern"], cmd):
                out.append({"recipe": d.get("id"), "step": s.get("id"), "rule": r["id"], "command": cmd,
                            "why": r["why"], "instead": r["instead"]})
    return out


def check_all(folder=None):
    rl = rules()
    return [f for d in load(folder).values() for f in check(d, rl)]


def check_lines(findings):
    if not findings:
        return ["every offered recipe passes: each step has a sentence, a check and a safe command"]
    return [f"{f['recipe']} step {f['step']}: {f['rule']}: {f.get('command', '')}  ({f['why']}; instead: {f['instead']})"
            for f in findings]
