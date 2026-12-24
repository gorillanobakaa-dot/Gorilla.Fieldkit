"""Sort the local tools that are not public cards into publish, local or merge (G11.36, `fieldkit cards distill`).

Owner idea, 2026-12-10: Fieldkit should carry experience. The tools one person built over months are distilled
into general cards anyone can use; what is personal by nature stays local; duplicates and dead one-shots are merged
or listed for recycling. The rules are data (fieldkit/desk/distill.yaml, then local/distill.yaml first); this file
only applies them, and adds two checks no rule can skip:

  1. a local tool whose command or file is the same as a public card's is `merge` into that card;
  2. a `publish` is allowed only when the privacy scan finds nothing in the tool's file; otherwise it is `local`,
     with the number of findings named (sanitize it first, then sort again).

Nothing is moved, published or deleted here. `--write` saves the ledger to local/distill/ledger.json (git-ignored):
the list of every tool, its group, the rule that put it there and the evidence. It names private tools, so it is
never committed.

    python -m fieldkit cards distill [--json] [--write]
"""
import json
import re
from pathlib import Path
from fieldkit.core.settings import load_yaml


HERE = Path(__file__).resolve().parent
RULES = HERE / "distill.yaml"
GROUPS = ("publish", "local", "merge")


def _root():
    from fieldkit.core.settings import ROOT, state_root
    for r in dict.fromkeys((Path(ROOT), Path(state_root()))):
        if (r / "local" / "tools.yaml").is_file():
            return r
    return Path(ROOT)


def _at(value, root):
    """${FIELDKIT} is this checkout; toolbox/ and local/ live in the main one: a missing file is looked up there."""
    from fieldkit.core import settings
    if not isinstance(value, str):
        return value
    v = settings.expand(value, strict=False)
    here = str(Path(settings.ROOT))
    if v.startswith(here) and not Path(v).exists():
        for base in dict.fromkeys((str(root), str(Path(settings.state_root())))):   # an installed copy may link local/
            if base != here and Path(base + v[len(here):]).exists():                 # and still have no toolbox/
                return base + v[len(here):]
    return v


def load_rules(public=None, local=None):
    out = []
    locals_ = local if isinstance(local, (list, tuple)) else [local]
    for f in [*locals_, public]:
        if f and Path(f).is_file():
            data = load_yaml(Path(f).read_text(encoding="utf-8")) or {}
            out += data.get("rules") or []
    return out


def _norm(p):
    return str(p or "").replace("\\", "/")


def match(rule, tool):
    """-> the re.Match of path_re (or True) when every key of rule['match'] holds, else None."""
    m = rule.get("match") or {}
    path, hit = _norm(tool.get("path")), True
    if "id_prefix" in m and not str(tool.get("id", "")).startswith(m["id_prefix"]):
        return None
    if "harness" in m and tool.get("harness") != m["harness"]:
        return None
    if "id_re" in m and not re.search(m["id_re"], str(tool.get("id", "")), re.I):
        return None
    if "title_re" in m and not re.search(m["title_re"], str(tool.get("title", "")), re.I):
        return None
    if "path_re" in m:
        hit = re.search(m["path_re"], path, re.I)
        if not hit:
            return None
    return hit


def _key(tool):
    entry = " ".join(_norm(x) for x in tool.get("entry") or [])
    return entry, _norm(tool.get("path"))


def sort(local_tools, public_cards, rules, privacy=None):
    """-> list of {id, harness, group, into, why, rule, evidence}. privacy(path) -> number of findings."""
    pub_ids = {c.get("id") for c in public_cards}
    targets = pub_ids | {a for c in public_cards for a in (c.get("aliases") or [])}   # a merged card keeps its old names
    by_entry, by_path, superseded = {}, {}, {}
    for c in public_cards:
        for old in ([c["supersedes"]] if isinstance(c.get("supersedes"), str) else c.get("supersedes") or []):
            superseded.setdefault(old, c.get("id"))                     # a public card that replaces a local tool
        e, p = _key(c)
        if e:
            by_entry.setdefault(e, c.get("id"))
        if p:
            by_path.setdefault(p, c.get("id"))
    out = []
    for t in local_tools:
        if t.get("id") in pub_ids:
            continue
        row = {"id": t.get("id"), "harness": t.get("harness"), "path": _norm(t.get("path")), "group": "local",
               "into": None, "why": "no rule matched: kept local (when in doubt, local)", "rule": "default",
               "evidence": []}
        e, p = _key(t)
        dup = (by_entry.get(e) if e else None) or (by_path.get(p) if p and Path(p).is_file() else None)
        if not dup and superseded.get(t.get("id")):
            row.update(group="merge", into=superseded[t["id"]],
                       why=f"the public card {superseded[t['id']]} supersedes it", rule="supersedes")
        elif dup:
            row.update(group="merge", into=dup, why=f"the same command or file as the public card {dup}",
                       rule="duplicate")
        else:
            for i, r in enumerate(rules):
                hit = match(r, t)
                if hit is None:
                    continue
                into = r.get("into")
                if into and hasattr(hit, "expand"):
                    into = hit.expand(into)
                row.update(group=r.get("group", "local"), into=into, why=" ".join(str(r.get("why", "")).split()),
                           rule=f"rule {i + 1}")
                break
        if row["group"] == "publish" and row["into"] in pub_ids:       # its card exists now
            row.update(group="merge", why=f"published as the public card {row['into']}")
        if row["group"] == "merge" and row["into"] and row["into"] != "recycle" and row["into"] not in targets:
            row["evidence"].append(f"merge target {row['into']} is not a public card")
            row.update(group="local", why=f"merge target {row['into']} missing: kept local until it exists")
        _screen(row, t, privacy)
        out.append(row)
    return out


def _screen(row, tool, privacy):
    """A tool that may be published is scanned first; a finding, or no file to scan, keeps it local."""
    if row["group"] != "publish" or privacy is None:
        return
    n = privacy(tool.get("path"))
    row["evidence"].append("privacy scan: no file to read" if n is None else f"privacy scan: {n} finding(s)")
    if n is None:
        row.update(group="local", why="its file is not where the card says: nothing was scanned, so kept local",
                   rule=row["rule"] + " + no file")
    elif n:
        row.update(group="local", why=f"privacy scan found {n} item(s): sanitize it, then sort again",
                   rule=row["rule"] + " + privacy")


def privacy_count(path):
    from fieldkit.core import privacy
    p = Path(str(path or ""))
    if not p.exists():
        return None     # no file: never published, and never called a privacy finding
    try:
        return sum(len(v) for v in privacy.scan_path(p).values())
    except Exception:  # noqa: BLE001 - an unreadable file fails closed
        return 1


def summary(rows):
    s = {g: 0 for g in GROUPS}
    for r in rows:
        s[r["group"]] += 1
    return s


def main(argv=None, as_json=False, write=False):
    root = _root()
    local_file = root / "local" / "tools.yaml"
    if not local_file.is_file():
        print("cards distill: no local/tools.yaml here; nothing to sort")
        print("NEXT: fieldkit cards adopt")
        return 0
    data = load_yaml(local_file.read_text(encoding="utf-8")) or {}
    local_tools = data.get("tools") if isinstance(data, dict) else data
    expanded = []
    for t in local_tools or []:
        t = dict(t)
        t["path"] = _at(t.get("path"), root)
        t["entry"] = [_at(x, root) for x in t.get("entry") or []]
        expanded.append(t)
    from . import rationalecheck
    pub = []
    for c in rationalecheck.published():
        c = dict(c)
        c["path"] = _at(c.get("path"), root)
        c["entry"] = [_at(x, root) for x in c.get("entry") or []]
        pub.append(c)
    from fieldkit.core.settings import ROOT
    here = Path(ROOT) / "local" / "distill.yaml"
    rules = load_rules(RULES, [here] + ([root / "local" / "distill.yaml"] if Path(ROOT) != root else []))
    rows = sort(expanded, pub, rules, privacy=privacy_count)
    s = summary(rows)
    if write:
        out = root / "local" / "distill" / "ledger.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"summary": s, "tools": rows}, indent=1), encoding="utf-8")
    nxt = "fieldkit cards distill --write" if not write else "fieldkit cards rationale --scope private"
    if as_json:
        print(json.dumps({"summary": s, "total": len(rows), "tools": rows, "next": nxt}, indent=1))
        return 0
    print(f"DISTILL: {len(rows)} local tool(s): {s['publish']} publish, {s['local']} local, {s['merge']} merge")
    by = {}
    for r in rows:
        by.setdefault((r["group"], r["why"][:90]), 0)
        by[(r["group"], r["why"][:90])] += 1
    for (g, why), n in sorted(by.items(), key=lambda x: (x[0][0], -x[1])):
        print(f"  {g:<7} {n:>4}  {why}")
    if write:
        print(f"  ledger: local/distill/ledger.json")
    print(f"NEXT: {nxt}")
    return 0
