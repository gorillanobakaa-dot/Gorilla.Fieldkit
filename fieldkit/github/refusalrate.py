"""How many tool calls the guards refuse, per 1,000 calls, day by day, and did a repair change it (G17.23).

    fk kpi refusals                    the last 14 days, then the last 7 whole days against the 7 before them
    fk kpi refusals --at 2026-12-22    before and after that day, up to 7 whole days on each side

One day alone says nothing (owner, 2026-12-24), so the answer always holds the days before it. Read from the session
logs of Claude Code on this computer; other agents keep no log of a refused call here and are not counted. A day that is
over is counted once and kept in state/kpi/refusals-daily.json, so a later run reads only the logs that changed since,
and the history stays when the program deletes its old logs. No network, no model.
"""
from __future__ import annotations

import collections
import datetime
import json
import re
from pathlib import Path

STORE = "refusals-daily.json"
SIDE = 7                                                   # whole days on each side of a comparison
ROUTE = re.compile(r"\(([a-z]+(?:-[a-z]+)+)\)")
HARD = re.compile(r"(HARD LINE \d+: [^(;:]{0,40})")


def kind(text):
    """-> the short name of a refusal: the router's route, the hard line with its first words, else the first words."""
    m = (ROUTE.search(text) if "TOOL ROUTER" in text else None) or HARD.search(text)
    return (m.group(1) if m else text.split("hook error:", 1)[-1])[:48].strip()


def _day(stamp):
    return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone().date().isoformat()


def _text(block):
    c = block.get("content")
    return c if isinstance(c, str) else " ".join(x.get("text") or "" for x in c or [] if isinstance(x, dict))


def blocks(path):
    """-> (day, block) of each tool call and each failed answer in one log; a half-written line is passed over."""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"tool_use"' not in line and "hook error:" not in line:
                continue
            try:
                row = json.loads(line)
                got, day = row["message"]["content"], _day(row["timestamp"])
            except (ValueError, KeyError, TypeError):
                continue
            yield from ((day, b) for b in got if isinstance(b, dict)) if isinstance(got, list) else ()


def _found(paths, since):
    """-> ({call id: day}, {call id: (day, kind)}): the calls and the refused ones of the days from SINCE on."""
    calls, refused = {}, {}
    for path in paths:
        try:
            for day, b in blocks(path):
                if day < since:
                    continue
                if b.get("type") == "tool_use":
                    calls[b.get("id")] = day
                elif b.get("is_error") and "hook error:" in _text(b)[:120]:
                    refused[b.get("tool_use_id")] = (day, kind(_text(b)))
        except OSError:
            continue
    return calls, refused


def count(paths, since):
    """-> {day: {calls, refused, kinds}} of the days from SINCE on. A call copied into a second log counts once."""
    calls, refused = _found(paths, since)
    out = {d: {"calls": n, "refused": 0, "kinds": {}} for d, n in collections.Counter(calls.values()).items()}
    for day, k in refused.values():
        row = out.setdefault(day, {"calls": 0, "refused": 0, "kinds": {}})
        row["refused"] += 1
        row["kinds"][k] = row["kinds"].get(k, 0) + 1
    return out


def history(root, store, today):
    """-> {day: counts}: the kept days, and the days after the last kept one counted from the logs that changed since."""
    try:
        kept = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kept = {}
    since = max(kept, default="0000")
    if kept:
        since = (datetime.date.fromisoformat(since) + datetime.timedelta(days=1)).isoformat()
    start = datetime.datetime.fromisoformat(since).timestamp() if kept else 0
    new = count([p for p in Path(root).rglob("*.jsonl") if p.stat().st_mtime >= start], since)
    done = {**kept, **{d: r for d, r in new.items() if d < today}}
    if done != kept:
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text(json.dumps(dict(sorted(done.items()))), encoding="utf-8")
    return dict(sorted({**done, **new}.items()))


def rate(rows, name=None):
    """-> refusals (of one kind) per 1,000 calls over all ROWS together, or None when there was no call."""
    calls = sum(r["calls"] for r in rows)
    got = sum(r["refused"] if name is None else r["kinds"].get(name, 0) for r in rows)
    return round(1000 * got / calls, 1) if calls else None


def compare(days, at, today):
    """-> {before, after, kinds} around the day AT, whole days only; kinds = [(before, after, name)], largest first."""
    whole = [d for d in days if d < today]
    old, new = [days[d] for d in whole if d < at][-SIDE:], [days[d] for d in whole if d >= at][:SIDE]
    names = {k for r in old + new for k in r["kinds"]}
    kinds = sorted(((rate(old, k) or 0, rate(new, k) or 0, k) for k in names), key=lambda x: -max(x[:2]))
    return {"at": at, "before": rate(old), "after": rate(new), "days": [len(old), len(new)], "kinds": kinds}


def verdict(c):
    if c["before"] is None or c["after"] is None:
        return f"no comparison around {c['at']}: whole days with calls before it {c['days'][0]}, from it on {c['days'][1]}"
    change = round(100 * (c["after"] - c["before"]) / c["before"]) if c["before"] else 0
    word = "fewer" if change < 0 else "more"
    return (f"{abs(change)}% {word} refusals since {c['at']}: {c['before']} per 1,000 calls before ({c['days'][0]} days), "
            f"{c['after']} from that day on ({c['days'][1]} days)")


def screen(days, c, today, shown):
    lines = [verdict(c), "", "day          calls  refused  per 1,000"]
    lines += [f"{d}  {r['calls']:>6}  {r['refused']:>7}  {rate([r]) or 0:>9}" + ("  (not over)" if d == today else "")
              for d, r in list(days.items())[-shown:]]
    lines += ["", "before  after  kind (per 1,000 calls)"] + [f"{b:>6}  {a:>5}  {k}" for b, a, k in c["kinds"][:12]]
    return "\n".join(lines + ["", "source: Claude Code session logs on this computer; other agents are not counted"])


def main(argv):
    import argparse
    from ..tokens.session_cost import CLAUDE_PROJECTS
    from .kpi import home
    ap = argparse.ArgumentParser(prog="fieldkit kpi", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["refusals"])
    ap.add_argument("--at", type=datetime.date.fromisoformat, help="the day of the repair, YYYY-MM-DD (default: 7 days ago)")
    ap.add_argument("--days", type=int, default=14, help="how many days the table shows")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    now = datetime.date.today()
    today, at = now.isoformat(), (a.at or now - datetime.timedelta(days=SIDE)).isoformat()
    days = history(CLAUDE_PROJECTS, home() / STORE, today)
    c = compare(days, at, today)
    print(json.dumps({"days": days, "compare": c}) if a.json else screen(days, c, today, a.days))
    return 0
