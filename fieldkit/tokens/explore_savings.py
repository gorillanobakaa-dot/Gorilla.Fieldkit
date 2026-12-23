"""Did an Explore sub-agent save money? Answered offline from the transcripts already on this computer (P57 E4).

Per retained Explore run of Claude Code:
  paid     = the child's own calls (priced from prices.json) + the parent writing the prompt + the parent taking
             the handback in.
  direct   = the same tool results read by the parent itself. Never observed, so it is a RANGE: at least those tokens
             written to the parent's cache once; at most also re-read by every later parent call.
Verdict: SAVES (paid below the least direct cost), COSTS MORE (paid above the most), UNKNOWN (between, or a price,
the parent or the usage is missing). Tokens of text are estimated as characters / 4. Whether the child's answer was
as good as the parent's own is NOT measured: SAVES is a cost estimate, not proof of equal quality.
No model call, no network, nothing leaves the computer; only figures are printed.
"""
import functools
import json
import time
from pathlib import Path

from . import session_cost as sc

CHARS_PER_TOKEN = 4

#: what Fieldkit can read about another product's helpers, as sessionmode.py enforces it
COVERAGE = (
    ("claude-code", "running helpers and their cost are read; Economy: 1 at once and a money limit per job"),
    ("antigravity", "helpers NOT readable: Economy counts starts; their cost is not known"),
    ("other products", "helpers NOT readable: nothing about them is measured here"),
)


def _lines(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                try:
                    d = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(d, dict):
                    yield d
    except OSError:
        return


def _blocks(d, kind):
    content = (d.get("message") or {}).get("content")
    return [b for b in content if isinstance(b, dict) and b.get("type") == kind] if isinstance(content, list) else []


def _chars(value):
    if isinstance(value, str):
        return len(value)
    if isinstance(value, list):
        return sum(_chars(b.get("text")) for b in value if isinstance(b, dict))
    return 0


def _child(path):
    """-> (tool-result tokens, handback tokens, model turns)."""
    results, handback, ids = 0, 0, set()
    for d in _lines(path):
        if d.get("type") == "user":
            results += sum(_chars(b.get("content")) for b in _blocks(d, "tool_result"))
        elif d.get("type") == "assistant":
            ids.add((d.get("message") or {}).get("id"))
            text = sum(len(b.get("text") or "") for b in _blocks(d, "text"))
            handback = text or handback
    return results // CHARS_PER_TOKEN, handback // CHARS_PER_TOKEN, len(ids)


@functools.lru_cache(maxsize=8)
def _index(path, mtime_ns, size):
    """One read of a parent transcript -> ({tool-use id: (model, prompt tokens, new message count at its start)}, total
    new messages). report() asks for every Explore run of a parent: the file is read once, not once per run."""
    found, total, seen = {}, 0, set()
    for d in _lines(path):
        if d.get("type") != "assistant" or d.get("isSidechain"):
            continue
        msg = d.get("message") or {}
        if msg.get("id") not in seen:
            seen.add(msg.get("id"))
            total += 1
        for b in _blocks(d, "tool_use"):
            found.setdefault(b.get("id"), (msg.get("model"), len(str((b.get("input") or {}).get("prompt") or ""))
                                           // CHARS_PER_TOKEN, total))
    return found, total


def _parent(path, use_id):
    """-> (parent model, prompt tokens, parent calls after the start) or None when the start is not in the file."""
    try:
        st = Path(path).stat()
    except OSError:
        return None
    found, total = _index(str(path), st.st_mtime_ns, st.st_size)
    hit = found.get(use_id)
    return None if hit is None or hit[0] is None else (hit[0], hit[1], total - hit[2])


def _calls(parent, jsonl):
    class One(sc.ClaudeCode):
        def files(self, path):
            return [jsonl]
    return One().read(parent, {})


def one(meta, prices):
    """One Explore run -> a row with paid, direct_low, direct_high and the verdict."""
    jsonl = meta.with_name(meta.name[:-len(".meta.json")] + ".jsonl")
    parent = meta.parent.parent.with_suffix(".jsonl")
    row = {"run": jsonl.stem, "turns": 0, "verdict": "UNKNOWN", "why": "", "paid": None,
           "direct_low": None, "direct_high": None}
    try:
        use_id = json.loads(meta.read_text(encoding="utf-8")).get("toolUseId")
    except (OSError, ValueError):
        use_id = None
    results, handback, row["turns"] = _child(jsonl)
    found = _parent(parent, use_id) if use_id else None
    if found is None:
        row["why"] = "the parent's start of this run was not found"
        return row
    model, prompt, later = found
    calls = _calls(parent, jsonl)
    for c in calls:
        sc.price_call(c, prices)
    if not calls or not all(c["priced"] for c in calls):
        row["why"] = "the run has no usage or a call without a price"
        return row
    day = (calls[0].get("ts") or "")[:10] or None
    r, why = sc.rate(prices, "anthropic", sc.canonical_model(model, prices), day, 0)
    if r is None:
        row["why"] = why
        return row
    write, read = r["cache_write_5m"] / 1e6, r["cache_read"] / 1e6
    row["paid"] = sum(c["usd"] for c in calls) + prompt * r["output"] / 1e6 + handback * write
    row["direct_low"] = results * write
    row["direct_high"] = results * write + results * read * later
    row["verdict"] = ("SAVES" if row["paid"] < row["direct_low"]
                      else "COSTS MORE" if row["paid"] > row["direct_high"] else "UNKNOWN")
    if row["verdict"] == "UNKNOWN":
        row["why"] = "paid is inside the range of the direct estimate"
    return row


def report(home, days=30.0, prices=None, now=None):
    """-> {runs: [row], counts, paid, direct_low, direct_high, median_turns, max_turns, coverage}."""
    prices = prices or sc.prices()
    floor = (time.time() if now is None else now) - days * 86400
    runs = []
    for meta in sorted((Path(home) / "projects").glob("*/*/subagents/agent-*.meta.json")):
        try:
            if meta.stat().st_mtime < floor:
                continue
            if str(json.loads(meta.read_text(encoding="utf-8")).get("agentType") or "").lower() != "explore":
                continue
        except (OSError, ValueError):
            continue
        runs.append(one(meta, prices))
    priced = [x for x in runs if x["paid"] is not None]
    turns = sorted(x["turns"] for x in runs)
    return {"days": days, "runs": runs,
            "counts": {v: sum(x["verdict"] == v for x in runs) for v in ("SAVES", "COSTS MORE", "UNKNOWN")},
            "paid": sum(x["paid"] for x in priced), "direct_low": sum(x["direct_low"] for x in priced),
            "direct_high": sum(x["direct_high"] for x in priced),
            "median_turns": turns[len(turns) // 2] if turns else 0, "max_turns": turns[-1] if turns else 0,
            "coverage": [{"product": p, "state": s} for p, s in COVERAGE]}


def lines(r):
    n = len(r["runs"])
    out = [f"EXPLORE SAVINGS, last {r['days']:g} days: {n} run(s) on this computer (estimate, quality not measured)"]
    if n:
        out.append("  " + ", ".join(f"{v}: {k}" for v, k in r["counts"].items()))
        out.append(f"  paid ${r['paid']:.3f}; the parent reading the same itself: ${r['direct_low']:.3f} to "
                   f"${r['direct_high']:.3f}")
        out.append(f"  model turns per run: median {r['median_turns']}, most {r['max_turns']}")
    else:
        out.append("  UNKNOWN: no retained Explore run to measure")
    return out + [f"  {c['product']}: {c['state']}" for c in r["coverage"]]
