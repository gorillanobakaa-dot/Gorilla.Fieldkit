"""`fk gh findings`: the hidden roadblocks that slowed merges (findings.yaml), and `--check [PATH]`: the workflows of a
checkout against the rules that would have caught them. Read only; exit 3 when a workflow hits a rule (P59)."""
import json
import re
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).parent
FULL_MARKERS = ("base=full",)       # a shell line that selects the whole suite for a push


def load():
    return yaml.safe_load((HERE / "findings.yaml").read_text(encoding="utf-8"))["findings"]


def _on(doc):
    on = doc.get("on", doc.get(True))      # YAML 1.1 reads a bare `on:` key as True
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return {k: None for k in on}
    return on or {}


def check_text(name, text):
    """-> [(finding id, plain sentence)] for one workflow file's text."""
    try:
        doc = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return []
    out = []
    on, jobs = _on(doc), doc.get("jobs") or {}
    push = on.get("push", "absent") if "push" in on else "absent"
    pr = "pull_request" in on
    if push != "absent" and pr and not (isinstance(push, dict) and (push.get("branches") or push.get("tags")
                                                                      or push.get("branches-ignore") or push.get("paths"))):
        out.append(("push-and-pull-request-twice", f"{name}: runs on every push and on pull_request: each PR commit runs twice"))
    if (push != "absent" or pr) and not doc.get("concurrency") and not any(isinstance(j, dict) and j.get("concurrency")
                                                                         for j in jobs.values()):
        out.append(("no-concurrency", f"{name}: no concurrency group: a newer commit never replaces an older run"))
    for jid, j in jobs.items():
        if not isinstance(j, dict) or "uses" in j:
            continue
        if "timeout-minutes" not in j:
            out.append(("job-without-timeout", f"{name}: job {jid} has no timeout-minutes (GitHub default 360)"))
        if (j.get("strategy") or {}).get("matrix"):
            for s in j.get("steps") or []:
                if str(s.get("uses", "")).startswith("actions/checkout") and str((s.get("with") or {}).get("fetch-depth")) == "0":
                    out.append(("full-depth-in-matrix", f"{name}: job {jid} fetches the whole history in every shard"))
                    break
        for s in j.get("steps") or []:
            if re.search(r"\bcargo install\b", str(s.get("run", ""))):
                out.append(("tool-built-every-run", f"{name}: job {jid} builds a tool from source every run: {s.get('name') or 'cargo install'}"))
                break
    if push != "absent" and any(m in text for m in FULL_MARKERS):
        out.append(("full-suite-on-main-push", f"{name}: a push run selects the whole suite ({FULL_MARKERS[0]}): one full run per merge"))
    return out





def check_dir(path):
    base = Path(path)
    wf = base / ".github" / "workflows" if (base / ".github").is_dir() else base
    out = []
    for f in sorted(list(wf.glob("*.yml")) + list(wf.glob("*.yaml"))):
        out += [{"id": i, "text": t} for i, t in check_text(f.name, f.read_text(encoding="utf-8", errors="replace"))]
    return out


def usage():
    return ("fk gh findings                 the hidden roadblocks found, what each cost per day, and the fix\n"
            "fk gh findings --check [PATH]  the workflows of a checkout against those rules (exit 3 = a rule is hit)\n"
            "  --json   as data\n"
            "Read only. Data: fieldkit/github/findings.yaml. NEXT: fk gh findings --check .")


def main(argv=None):
    argv = list(argv if argv is not None else sys.argv[1:])
    if "-h" in argv or "--help" in argv:
        print(usage())
        return 0
    js = "--json" in argv
    rest = [a for a in argv if a != "--json"]
    if rest and rest[0] == "--check":
        hits = check_dir(rest[1] if len(rest) > 1 else ".")
        print(json.dumps(hits, indent=1) if js else
              "\n".join(f"  {h['id']}: {h['text']}" for h in hits) or "  no workflow hits a known roadblock rule")
        print("NEXT: " + ("fk gh findings   (what each one costs and the fix)" if hits else "nothing to fix"))
        return 3 if hits else 0
    if rest:
        print(usage())
        return 2
    rows = load()
    if js:
        print(json.dumps(rows, indent=1))
        return 0
    for r in rows:
        print(f"- {r['id']}: {r['what']}\n    cost: {r['cost']}\n    fix:  {r['fix']}")
    print("NEXT: fk gh findings --check .")
    return 0


if __name__ == "__main__":
    sys.exit(main())
