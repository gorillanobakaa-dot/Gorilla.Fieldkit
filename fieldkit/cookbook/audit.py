"""G15.4 (owner 2026-12-20): "a procedure step that nothing enforces may not exist".

`fieldkit cookbook audit` reads every projects/*/cookbook.yaml and, for each step, checks that what `enforced_by` names is
real: hook:NAME / gate:NAME is in fieldkit/cookbook/enforcement.yaml AND its file exists AND still holds its needle;
loop:NAME is an enabled rule of fieldkit/lifecycle/keeper.yaml; ci:TEST is a file under tests/. gap:ROW is allowed (a
plan row builds it) but listed, so the gap count is always visible. Exit 3 on any step that names nothing or names
something that does not exist; a test runs this in CI, so a new procedure without enforcement cannot merge."""
import hashlib
import json
import re
from pathlib import Path

import yaml

from . import schema, shared
from fieldkit.core.settings import load_yaml


MAIN_ONLY = re.compile(r"\bship\s+ci-wait\s+--main\b")
PR_ONLY = re.compile(r"\bship\s+ci-wait\s+\{?\w+\}?\s*$")
ABOUT_MAIN = re.compile(r"\bmain\b", re.I)


def _norm(cmd):
    return " ".join(str(cmd).split())


def hollow(doc):
    """-> [{procedure, step, kind, why}] for one cookbook dict."""
    out = []
    for proc in doc.get("procedures") or []:
        seen = {}
        for s in proc.get("steps") or []:
            if isinstance(s, dict) and s.get("check"):
                seen.setdefault(_norm(s["check"]), []).append(s.get("id"))
        for s in proc.get("steps") or []:
            if not isinstance(s, dict):
                continue
            chk = _norm(s.get("check", ""))

            def row(kind, why, s=s, proc=proc):
                out.append({"procedure": proc.get("id"), "step": s.get("id"), "kind": kind, "why": why})
            if chk and len(seen.get(chk, [])) > 1:
                row("same-check", "its check is also the check of " + ", ".join(x for x in seen[chk] if x != s.get("id")))
            if MAIN_ONLY.search(chk) and not ABOUT_MAIN.search(s.get("does", "")):
                row("main-only", "its check reads only main's CI, not what this step produces")
            if PR_ONLY.search(chk):
                row("pr-only", "ship ci-wait PR is ok for a merged PR; read the workflow that proves the step "
                               "(fieldkit cookbook proof workflow NAME --pr N)")
    return out


def audit_all(docs):
    """docs: {project: cookbook dict} -> every hollow row with its project."""
    return [dict(r, project=p) for p, d in docs.items() for r in hollow(d)]


ROOT = Path(__file__).resolve().parents[2]


def _yaml(path):
    try:
        return load_yaml(Path(path).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}


def registry():
    return _yaml(Path(__file__).with_name("enforcement.yaml"))


def keeper_rules(root=ROOT):
    return {k: v for k, v in (_yaml(Path(root) / "fieldkit" / "lifecycle" / "keeper.yaml").get("rules") or {}).items()}


def registry_problems(reg=None, root=ROOT):
    """-> hooks and gates whose file is gone or no longer holds its needle (they would enforce nothing)."""
    reg, root, out = reg or registry(), Path(root), []
    for kind in ("hooks", "gates"):
        for name, e in (reg.get(kind) or {}).items():
            f = root / str(e.get("file", ""))
            if not f.is_file():
                out.append(f"{kind[:-1]}:{name}: file {e.get('file')} does not exist")
            elif str(e.get("needle", "")) not in f.read_text(encoding="utf-8", errors="replace"):
                out.append(f"{kind[:-1]}:{name}: {e.get('file')} no longer holds {e.get('needle')!r}")
    return out


def step_findings(entry, reg, rules, root):
    """-> (problem or None) for one enforced_by entry; the registry file itself is judged once, by registry_problems."""
    if isinstance(entry, dict):
        return None
    kind, _, name = entry.partition(":")
    if kind in ("hook", "gate"):
        return None if name in (reg.get(kind + "s") or {}) else f"{entry} is not in cookbook/enforcement.yaml"
    if kind == "loop":
        if name not in rules:
            return f"{entry} is not a rule of lifecycle/keeper.yaml"
        r = rules[name]
        return None if not isinstance(r, dict) or r.get("enabled", True) else f"{entry} is switched off in keeper.yaml"
    if kind == "ci":
        return None if (Path(root) / "tests" / name).is_file() else f"{entry}: tests/{name} does not exist"
    return None if kind == "gap" else f"{entry}: unknown kind"


def _copied(books):
    return [f"{proj}/{at}: it copies the shared step {n}; write `uses: {n}` in place of its run"
            for proj, doc in books.items() for at, n in shared.copies(doc)]


def _twice(root, books=None):
    """Keys written twice in the cookbook files; books handed over as objects have no text to look at."""
    if books is not None:
        return []
    out = []
    for p in sorted(root.glob("projects/*/cookbook.yaml")):
        try:
            found = schema.duplicate_keys(p.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as why:
            found = [f"not readable ({type(why).__name__})"]
        out += [f"{p.parent.name}/cookbook.yaml {x}: written twice, the first one is lost" for x in found]
    return out


def audit(root=ROOT, books=None, reg=None, rules=None):
    """-> {"problems": [...], "gaps": [...], "steps": N}. books: {project: cookbook dict} (default every projects/*/)."""
    root = Path(root)
    reg = registry() if reg is None else reg
    rules = keeper_rules(root) if rules is None else rules
    twice = _twice(root, books)
    if books is None:
        books = {p.parent.name: schema.load(p) for p in sorted((root / "projects").glob("*/cookbook.yaml"))}
    problems, gaps, n = registry_problems(reg, root) + _copied(books) + twice, [], 0
    for proj, doc in books.items():
        for p in doc.get("procedures") or []:
            for s in p.get("steps") or []:
                n += 1
                where = f"{proj}/{p.get('id')}/{s.get('id')}"
                eb = s.get("enforced_by")
                if not isinstance(eb, list) or not eb:
                    problems.append(f"{where}: nothing enforces this step")
                    continue
                for e in eb:
                    if isinstance(e, str) and e.startswith("gap:"):
                        gaps.append(f"{where}: not enforced yet, plan row {e[4:]}")
                    why = step_findings(e, reg, rules, root)
                    if why:
                        problems.append(f"{where}: {why}")
    return {"problems": problems, "gaps": gaps, "steps": n}


def _read_by_audit(root):
    """-> every file `audit` reads or looks for, so its answer is kept until one of them changes."""
    here = Path(__file__).parent
    named = re.findall(r"file: *['\"]?([\w./-]+)", here.joinpath("enforcement.yaml").read_text(encoding="utf-8"))
    return [*sorted(here.glob("*.py")), *sorted(here.glob("*.yaml")), root / "fieldkit" / "lifecycle" / "keeper.yaml",
            root / "tests", root / "projects", *sorted((root / "projects").glob("*/cookbook.yaml")), *(root / n for n in named)]


def kept(rules, root=ROOT):
    """`audit` for the keeper, which asks every five minutes: worked out again when a file it reads changed, or a rule."""
    from ..lifecycle import filekept
    mark = hashlib.sha256(json.dumps(rules, sort_keys=True, default=str).encode()).hexdigest()[:16]
    return filekept.ask(f"cookbook-audit:{mark}", _read_by_audit(Path(root)), lambda: audit(root, rules=rules))


def gate(root=ROOT):
    """The push gate (preflight.yaml cookbook-audit): None, or the steps that nothing real enforces. 2026-12-25: a step
    named a test file by a wrong path; the push went through and a CI run of 25 minutes said so (G19.159)."""
    shape = [f"{p.parent.name}/cookbook.yaml: {x}" for p in sorted((Path(root) / "projects").glob("*/cookbook.yaml"))
             for x in schema.problems(schema.load(p))]       # a step of two sentences cost a CI run the same day
    problems = shape + audit(root)["problems"]
    return "; ".join(problems[:5]) + (f"; and {len(problems) - 5} more" if len(problems) > 5 else "") if problems else None


def main(as_json=False, root=ROOT):
    import json
    r = audit(root)
    if as_json:
        print(json.dumps(r, indent=1))
    else:
        print("\n".join(r["problems"]) or f"OK: all {r['steps']} steps name an enforcement that exists")
        if r["gaps"]:
            print(f"{len(r['gaps'])} step(s) still have no enforcement built (plan rows):")
            print("\n".join("  " + g for g in r["gaps"]))
        print("NEXT: " + ("fix the lines above, then fieldkit cookbook audit" if r["problems"] else
                          "build the missing enforcement for each gap above" if r["gaps"] else "nothing to do"))
    return 3 if r["problems"] else 0
