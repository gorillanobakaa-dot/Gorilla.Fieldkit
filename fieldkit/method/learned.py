"""What the harness learned in the last days, from git alone: new rules, cookbook steps, tests, gates and signatures.

One `git log -p` call per file class, never one per commit. No model, no network: the same history gives the same answer.
"""
import re
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parents[2]
SHOW = 5
# kind -> (git paths, regex of an added line that names one new item)
KINDS = {
    "rules": (["fieldkit/method/dont.yaml"], re.compile(r"^\+  - id: (\S+)")),
    "steps": (["projects/*/cookbook.yaml"], re.compile(r"^\+\s+- \{id: ([\w.-]+)")),
    "tests": (["tests"], re.compile(r"^\+\s*(?:async )?def (test_\w+)")),
    "gates": (["fieldkit/method/preflight.yaml"], re.compile(r"^\+- id: (\S+)")),
    "signatures": (["fieldkit/build/signatures"], re.compile(r"^\+- id: (\S+)")),
}
LABEL = {"rules": "rules", "steps": "cookbook steps", "tests": "tests", "gates": "gates", "signatures": "signatures"}


def _domains(root):
    try:
        data = load_yaml((Path(root) / "fieldkit/desk/domains.yaml").read_text(encoding="utf-8"))
        return {k: v.get("ids", []) for k, v in data["domains"].items()}
    except Exception:  # noqa: BLE001 - no domain map: every harness reads as other
        return {}


def harness_of(kind, path, name, domains):
    """The harness of one new item: a rule's area, a step's project, else the domain its file or id names."""
    if kind == "rules":
        return name.split(".", 1)[0]
    parts = path.split("/")
    if kind == "steps" and len(parts) > 1:
        return parts[1]
    word = Path(path).stem.removeprefix("test_").replace("_", "-") + "-" + name.removeprefix("test_")
    for dom, ids in domains.items():
        if any(word.startswith(i) or name.startswith(i) for i in ids):
            return dom
    return "other"


def _git_log(root, days, paths):
    cmd = ["git", "-C", str(root), "log", f"--since={int(days)}.days.ago", "--format=\x01%cs", "-p", "-U0",
           "--no-color", "--no-ext-diff", "--diff-filter=AM", "--"] + paths
    r = fkproc.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise RuntimeError(f"git log failed: {r.stderr.strip()[:200]}")
    return r.stdout


def parse(text, pattern):
    """(date, path, name) of every added item, newest commit first; a name added twice counts once, a name that was only moved (also removed) not at all."""
    out, seen, day, path = [], set(), "", ""
    gone = {m.group(1) for m in (pattern.match("+" + ln[1:]) for ln in text.splitlines()
                                 if ln.startswith("-") and not ln.startswith("---")) if m}
    for line in text.splitlines():
        if line.startswith("\x01"):
            day = line[1:]
        elif line.startswith("+++ b/"):
            path = line[6:]
        else:
            m = pattern.match(line)
            if m and m.group(1) not in gone and (path, m.group(1)) not in seen:
                seen.add((path, m.group(1)))
                out.append((day, path, m.group(1)))
    return out


def learned(days=7, root=ROOT):
    domains = _domains(root)
    result = {}
    for kind, (paths, pat) in KINDS.items():
        items = parse(_git_log(root, days, paths), pat)
        by = {}
        for _day, path, name in items:
            h = harness_of(kind, path, name, domains)
            by[h] = by.get(h, 0) + 1
        result[kind] = {"total": len(items), "by_harness": dict(sorted(by.items(), key=lambda kv: -kv[1])),
                        "newest": [{"date": d, "name": n, "harness": harness_of(kind, p, n, domains)}
                                   for d, p, n in items[:SHOW]]}
    return {"days": days, "kinds": result}


def lines(res):
    out = [f"LEARNED in the last {res['days']} days: "
           + ", ".join(f"{v['total']} {LABEL[k]}" for k, v in res["kinds"].items())]
    for kind, v in res["kinds"].items():
        by = ", ".join(f"{h} {n}" for h, n in list(v["by_harness"].items())[:6])
        out.append(f"{LABEL[kind]}: {v['total']}" + (f" ({by})" if by else ""))
        out += [f"  {x['date']}  {x['name']}  [{x['harness']}]" for x in v["newest"]]
    out.append("NEXT: fk learned --days 30 (a longer stretch), or fk dont WORDS to read a rule")
    return out
