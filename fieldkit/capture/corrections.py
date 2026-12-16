"""G15.4: owner corrections against their gates (no model). Reads the captured requests, keeps the ones that
correct an agent, and says which gate covers each; the rest are UNGATED and still need a gate."""
import collections
import os
import re

import yaml

_DATA = os.path.join(os.path.dirname(__file__), "corrections.yaml")


def load(path=_DATA):
    with open(path, encoding="utf-8") as f:
        d = yaml.safe_load(f)
    skip = [re.compile(x, re.I) for x in d.get("not_corrections", [])]
    return re.compile(d["marker"], re.I), skip, [(k["name"], re.compile(k["pattern"], re.I), k["gate"]) for k in d["kinds"]]


def classify(text, table=None):
    """(is_correction, kind or None, gate or None) for one request line."""
    marker, skip, kinds = table or load()
    if not text or not marker.search(text) or any(x.search(text) for x in skip):
        return False, None, None
    for name, pat, gate in kinds:
        if pat.search(text):
            return True, name, gate
    return True, None, None


def report(requests, table=None, top=10):
    table = table or load()
    seen, by_kind, ungated, gates = set(), collections.Counter(), collections.Counter(), {}
    for req in requests:
        if not req or req in seen:
            continue
        seen.add(req)
        corr, kind, gate = classify(req, table)
        if not corr:
            continue
        if kind:
            by_kind[kind] += 1
            gates[kind] = gate
        else:
            ungated[req[:160]] += 1
    n_g, n_u = sum(by_kind.values()), sum(ungated.values())
    return {"corrections": n_g + n_u, "gated": n_g, "ungated": n_u,
            "by_kind": [{"kind": k, "count": v, "gate": gates[k]} for k, v in by_kind.most_common()],
            "ungated_top": [r for r, _ in ungated.most_common(top)],
            "next": ("add a kind and its gate to fieldkit/capture/corrections.yaml for the ungated ones"
                     if n_u else "nothing to do")}


def from_state(state, top=10):
    from .episodes import clean_request
    reqs = []
    for d in state["items"].values():
        req, src = clean_request(d.get("problem"))
        if src == "user":
            reqs.append(req)
    return report(reqs, top=top)
