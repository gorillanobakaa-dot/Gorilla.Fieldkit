"""The local GitHub corpus and the cause -> effect rules (G12.7).

    fk gh docs WORDS        search what GitHub's pages say (docs.yaml), with the address and the date it was read
    fk gh docs --effects    the cause -> effect rules the audit applies to the settings together (effects.yaml)
    fk gh docs --json       the same as data

interactions(states, batch) is the pure part: `states` = {setting id: "gap" | "ok"} from the audit; it returns the rules
whose every condition holds. Read only; nothing here touches GitHub. LONG HORIZON: two small files, no timer, no wait.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from fieldkit.core.settings import load_yaml


HERE = Path(__file__).parent


def _load(name):
    return load_yaml((HERE / name).read_text(encoding="utf-8"))


def corpus():
    return _load("docs.yaml")


def rules():
    return _load("effects.yaml")["rules"]


def search(words, data=None):
    """-> entries ranked by how many of the words hit the topic, keywords, id or facts; none hit = not listed."""
    data = data or corpus()
    ws = [w.lower() for w in words if w]
    out = []
    for e in data["entries"]:
        hay = " ".join([e["id"], e["topic"], *map(str, e.get("words", [])), *e["facts"]]).lower()
        n = sum(1 for w in ws if w in hay)
        if not ws or n:
            out.append((n, e))
    out.sort(key=lambda x: -x[0])
    return [e for _, e in out]


def interactions(states, batch=None, rule_list=None):
    """Pure. -> [rule] whose settings are all in the wanted state (gap/ok); `batch_is` also needs the queue group size."""
    hit = []
    for r in rule_list if rule_list is not None else rules():
        if any(states.get(k) != v for k, v in r["when"].items()):
            continue
        if "batch_is" in r and batch != r["batch_is"]:
            continue
        hit.append(r)
    return hit


def _show_entries(es, data):
    for e in es:
        print(f"{e['id']}: {e['topic']}  (read {e.get('read', data['read_default'])})\n  {e['url']}")
        for f in e["facts"]:
            print(f"  - {f}")


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in a
    a = [x for x in a if x != "--json"]
    if "--help" in a or "-h" in a:
        print("\n\n".join(__doc__.split("\n\n")[:2]) + "\nNEXT: fk gh docs concurrency")
        return 0
    data = corpus()
    if "--effects" in a:
        rs = rules()
        if as_json:
            print(json.dumps(rs, indent=1))
            return 0
        for r in rs:
            print(f"{r['id']}  (when {', '.join(f'{k} {v}' for k, v in r['when'].items())}; caps merges: {r['cap']})\n  {r['effect']}\n"
                  f"  why: {', '.join(r['docs'])}")
        print("NEXT: fk gh audit shows which of these hold for a repository")
        return 0
    found = search(a, data)
    if as_json:
        print(json.dumps(found, indent=1))
        return 0 if found else 3
    if not found:
        print(f"nothing in the local GitHub corpus for: {' '.join(a)}. Add it to fieldkit/github/docs.yaml after reading the page.")
        return 3
    _show_entries(found, data)
    print("NEXT: fk gh limits for the measured runner limit, fk gh speed for the measured merges")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def value(key, data=None):
    """-> the number a corpus entry records under `values` (for example release_body_max_chars). Fails closed: a
    missing value raises KeyError, so no caller falls back to a number from memory."""
    for e in (data or corpus())["entries"]:
        if key in (e.get("values") or {}):
            return e["values"][key]
    raise KeyError(f"{key}: no entry in fieldkit/github/docs.yaml records it")
