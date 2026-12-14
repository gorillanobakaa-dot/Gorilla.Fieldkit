"""G14.105 stage 1 (I-109, owner 2026-12-13): one map of every place on this disk where an AI provider or coding agent
keeps its sessions, for every agent (Claude Code, Codex, Antigravity, Gemini, Kiro, Copilot, Qwen, Bob, OpenCode,
Gorilla OpenCode).

The data is fieldkit/capture/profiles.yaml (the same roots and `history` rules the profile clean-up uses); this module
only reads metadata (sizes, counts, newest time), never opens, copies or deletes a session file. An agent with no
store on this computer is a row too ("none found"), so a gap is visible instead of silent.

Later stages (named in the plan row): copy each store onto one deduplicated, secret-filtered shelf (as
`fieldkit capture scripts` does for scripts), and the proof run, the Codex 50-reader wave.
"""
import os
import time
from types import SimpleNamespace

from . import profiles


def _walk(path):
    """-> (files, bytes, newest ns) by stat only: no file is opened or hashed (a peta-scale store stays cheap)."""
    files = size = newest = 0
    try:
        st = os.lstat(path)
    except OSError:
        return 0, 0, 0
    if not os.path.isdir(path) or os.path.islink(path):
        return 1, st.st_size, st.st_mtime_ns
    for top, dirs, names in os.walk(path, onerror=lambda e: None):
        for n in names:
            try:
                st = os.lstat(os.path.join(top, n))
            except OSError:
                continue
            files, size, newest = files + 1, size + st.st_size, max(newest, st.st_mtime_ns)
    return files, size, newest


def light_inventory(roots, rules, groups, cutoff=None):
    """profiles.inventory's shape (items, retained, errors) by metadata only; outermost match wins."""
    found, errors = {}, []
    for root in roots:
        if not os.path.lexists(root.path):
            continue
        for rule in rules:
            if rule.root != root.label or rule.group not in groups:
                continue
            try:
                for path in profiles.matching(root.path, rule):
                    found.setdefault(path, rule)
            except OSError as e:
                errors.append(str(e))
    items, taken = [], set()
    for path, rule in sorted(found.items(), key=lambda pr: len(pr[0].parts)):
        if any(p in taken for p in path.parents):
            continue
        taken.add(path)
        files, size, newest = _walk(path)
        items.append(SimpleNamespace(path=path, detail=rule.description, files=files, size=size, newest=newest))
    return items, [], errors


def scan(names=None, discover=None, inventory=None):
    """-> [{agent, title, stores: [{path, detail, files, bytes, newest}], files, bytes, errors}] for every profile."""
    discover = discover or profiles.discover
    inventory = inventory or light_inventory
    spec = profiles.load_spec()["profiles"]
    rows = []
    for name in names or sorted(spec):
        row = {"agent": name, "title": spec.get(name, {}).get("title", name), "stores": [], "files": 0, "bytes": 0,
               "errors": []}
        try:
            roots, rules, *_ = discover(name)
            items, retained, errors = inventory(roots, rules, {"history"}, None)
        except Exception as e:                       # noqa: BLE001 - one agent's failure never hides the others
            row["errors"].append(f"{type(e).__name__}: {e}")
            rows.append(row)
            continue
        row["errors"] += list(errors) + list(retained)
        for it in items:
            row["stores"].append({"path": str(it.path), "detail": it.detail, "files": it.files, "bytes": it.size,
                                  "newest": it.newest})
            row["files"] += it.files
            row["bytes"] += it.size
        rows.append(row)
    return rows


def lines(rows):
    """The plain report: one line per agent, then each store with its path."""
    out = []
    for r in rows:
        if not r["stores"]:
            out.append(f"{r['title']}: none found on this computer" + (f" ({r['errors'][0][:80]})" if r["errors"] else ""))
            continue
        out.append(f"{r['title']}: {len(r['stores'])} store(s), {r['files']} file(s), {profiles.human_size(r['bytes'])}")
        for s in r["stores"]:
            when = time.strftime("%Y-%m-%d", time.localtime(s["newest"] / 1e9)) \
                if s["newest"] else "-"
            out.append(f"  {s['path']}  ({s['detail']}; {s['files']} file(s), newest {when})")
    found = sum(1 for r in rows if r["stores"])
    out.append(f"{found} of {len(rows)} agents keep sessions on this computer (read-only map; nothing was opened)")
    return out
