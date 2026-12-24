"""Steps every product shares: the GitHub and session harnesses say once HOW a job is done, a product cookbook calls it.

    expand(doc)      a step `{id: C4, uses: github/merge, next: null}` becomes the full step of shared.yaml, marked
                     `shared: github/merge`; the values and programs it needs join the cookbook's own
    problems(...)    why a step that still says `uses` could not be expanded
    copies(doc)      [(where, name)] of steps that carry their own copy of a shared run
    users(books)     {name: [(project, procedure)]} who calls each shared step
"""
import re
from pathlib import Path

FILE = Path(__file__).with_name("shared.yaml")
CALL_KEYS = ("id", "uses", "with", "next", "systems", "does", "say", "check", "enforced_by", "offline")
PARAM = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def book():
    from . import schema
    return schema.read(FILE)


def _filled(cmd, given):
    return PARAM.sub(lambda m: str(given.get(m.group(1), m.group(0))), cmd)


def _whole(call, step, given):
    own = {k: v for k, v in call.items() if k not in ("uses", "with")}
    full = {**step, **own, "shared": call["uses"]}
    return {**full, "run": _filled(full["run"], given), "check": _filled(full["check"], given)}


def _callable(call, steps):
    return call["uses"] in steps and not set(call) - set(CALL_KEYS)


def _calls(doc):
    """-> [(the list a call stands in, its place, the call)]"""
    lists = [p["steps"] for p in doc.get("procedures") or [] if isinstance(p, dict) and isinstance(p.get("steps"), list)]
    return [(steps, i, s) for steps in lists for i, s in enumerate(steps) if isinstance(s, dict) and "uses" in s]


def expand(doc):
    """The cookbook with every sound call replaced by its full step (in place). An unsound call stays for problems()."""
    calls = _calls(doc)
    if not calls:
        return doc
    common, needs = book(), set()
    for steps, i, call in calls:
        if _callable(call, common["steps"]):
            s = steps[i] = _whole(call, common["steps"][call["uses"]], call.get("with") or {})
            needs.update(PARAM.findall(s["run"] + s["check"]), (c.split()[0] for c in (s["run"], s["check"])))
    for kind in ("params", "programs"):
        have = doc.get(kind) or {}
        doc[kind] = {**{k: v for k, v in common[kind].items() if k in needs}, **have}
    return doc


def problems(where, call):
    """-> why this call names nothing that can be run."""
    if call["uses"] not in book()["steps"]:
        return [f"{where}: uses {call['uses']!r}, which fieldkit/cookbook/shared.yaml does not have "
                f"(it has: {', '.join(book()['steps'])})"]
    extra = sorted(set(call) - set(CALL_KEYS))
    return [f"{where}: a step that uses {call['uses']} has no {', '.join(extra)} of its own (it may say only "
            f"{', '.join(CALL_KEYS)})"]


def copies(doc):
    """A step that types the shared run itself misses every later repair of it."""
    shapes = {n: _shape(s["run"]) for n, s in book()["steps"].items()}
    return [(f"{p.get('id')}/{s.get('id')}", n) for p in doc.get("procedures") or [] for s in p.get("steps") or []
            if isinstance(s.get("run"), str) and not s.get("shared") for n, shape in shapes.items() if shape.fullmatch(s["run"])]


def _shape(run):
    """The run as a pattern: each {value} may be any one word."""
    return re.compile(r"\S+".join(re.escape(part) for part in PARAM.split(run)[::2]))


def users(books):
    out = {n: [] for n in book()["steps"]}
    for project, doc in books.items():
        for p in doc["procedures"]:
            for n in {s.get("shared") for s in p["steps"]} - {None}:
                out[n].append((project, p["id"]))
    return out
