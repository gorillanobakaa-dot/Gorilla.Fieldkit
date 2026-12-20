"""G8.8 `fieldkit cookbook audit [ID]`: a step whose check never touches what the step produces is hollow.

A hollow check passes with nothing done (lesson 0.1.186: R5 read a merged PR, R8 read main's CI, R9 read a status that
needs no build). Flagged, per step:
  same-check    its check is the same command as another step's check (one proof cannot prove two steps)
  main-only     its check reads only main's CI (`ship ci-wait --main`) though the step is not about main
  pr-only       its check is `ship ci-wait N`: a merged PR passes it, and a check that is not required is never read
There is no way to excuse a step: write a check that reads what the step made."""
import re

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
