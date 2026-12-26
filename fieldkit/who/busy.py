"""`fieldkit who busy`: what is using the processor and the disk right now, and whose it is (owner 2026-12-14: the
processor sat at 90% and nobody could say who used it without hand-writing a script). Two readings, S seconds apart,
of every process; grouped by program name; each owned by an agent session, a scheduled task, a person's window or the
system. The arithmetic and the ownership are pure functions, tested without a live machine. Read-only.
"""
from __future__ import annotations

import fnmatch
import os
import sys
import time

from .answers import loaded_models, process_source, pslist_threads
from .started import chain, config, live_table, server_of, session_of, _env

ACTIVE_CPU, ACTIVE_MB = 0.5, 0.1      # below both, a process is only open, not working
BUSY_SERVER = 3.0                     # percent of all cores: a model server above this is answering, not only open


def snapshot() -> dict:
    """{(pid, start time): {cpu seconds, bytes read, bytes written}} for every process but the idle one and this one."""
    import psutil
    out = {}
    for p in psutil.process_iter():
        if p.pid == 0 or p.pid == os.getpid():
            continue
        try:
            with p.oneshot():
                t, born = p.cpu_times(), p.create_time()
                try:
                    io = p.io_counters()
                    read, written = io.read_bytes, io.write_bytes
                except (psutil.Error, AttributeError, OSError):    # another user's on Linux; macOS has no counter
                    read = written = None
        except (psutil.Error, OSError):
            continue
        out[(p.pid, born)] = {"cpu": t.user + t.system, "read": read, "written": written}
    return out


def rates(before, after, seconds, cores, started_at) -> dict:
    """{pid: {cpu (percent of ALL cores), read, write (MB/s)}} between two snapshots. A process born between the two
    did all its work inside them, so its whole total counts."""
    out = {}
    for key, now in after.items():
        old = before.get(key)
        if old is None:
            if key[1] < started_at - 1:
                continue
            old = {"cpu": 0, "read": 0, "written": 0}
        io = {}
        for name, field in (("read", "read"), ("write", "written")):
            known = now[field] is not None and old[field] is not None
            io[name] = max(0, now[field] - old[field]) / seconds / 1e6 if known else 0.0
        out[key[0]] = {"cpu": max(0.0, now["cpu"] - old["cpu"]) / seconds / cores * 100, **io}
    return out


def scheduler_pids() -> set:
    """The pid of the Windows Task Scheduler service (its command line is hidden without admin)."""
    if sys.platform != "win32":
        return set()
    import psutil
    try:
        pid = psutil.win_service_get("Schedule").pid()
    except Exception:  # noqa: BLE001 - no such service or no access: tasks then show as the system's
        return set()
    return {pid} if pid else set()


def owner_of(row, table, cfg, env_of=_env, schedulers=()) -> dict:
    """{kind: session|task|window|system, key, label}: who a process works for, from its parent chain."""
    links = chain(row, table)
    for link in links:
        s = session_of(link, cfg, env_of)
        if s:
            return {"kind": "session", "key": f"{s['agent']}:{s['id']}",
                    "label": f"session \"{s['title'] or s['id'][:14]}\" ({s['agent']})"}
    for link in reversed(links):            # outermost first: an app's many helpers are one owner
        for a in cfg.get("agents") or []:
            if (link["name"] or "").lower() in a.get("names", []):
                return {"kind": "session", "key": f"{a['agent']}:{link['pid']}",
                        "label": f"{a['agent']} (pid {link['pid']})"}
    own = cfg.get("owners") or {}
    names = [(x["name"] or "").lower() for x in links]
    timers = [n.lower() for n in own.get("scheduled") or []]
    if any(int(x["pid"]) in schedulers for x in links[1:]) or any(n in timers for n in names[1:]):
        return {"kind": "task", "key": "task", "label": "a scheduled task"}
    if any(n in [w.lower() for w in own.get("window") or []] for n in names):
        return {"kind": "window", "key": "window", "label": "a program a person opened"}
    return {"kind": "system", "key": "system", "label": "the system or a background service"}


def _base(name):
    return name[:-4] if name.lower().endswith(".exe") else name


def _wanted(name, pattern):
    n, p = name.lower(), pattern.lower()
    return fnmatch.fnmatch(n, p) or fnmatch.fnmatch(_base(n), p)


def groups(use, table, cfg, top=8, pattern="", env_of=_env, schedulers=()) -> list[dict]:
    """The TOP program names by CPU and by disk, each with its busiest command line and every owner of its work."""
    by_name = {}
    for r in table:
        u = use.get(r["pid"])
        if u is None or (pattern and not _wanted(r["name"], pattern)):
            continue
        g = by_name.setdefault(r["name"], {"name": r["name"], "cpu": 0.0, "read": 0.0, "write": 0.0, "count": 0,
                                           "rows": []})
        g["count"] += 1
        for k in ("cpu", "read", "write"):
            g[k] += u[k]
        g["rows"].append((u["cpu"] + (u["read"] + u["write"]) / 10, r, u))
    found = list(by_name.values())
    picked = sorted(found, key=lambda g: -g["cpu"])[:top]
    for g in sorted(found, key=lambda g: -(g["read"] + g["write"]))[:2]:     # a disk hog with little CPU still shows
        if g["read"] + g["write"] >= 1 and g not in picked:
            picked.append(g)
    out = []
    for g in picked:
        rows = sorted(g.pop("rows"), key=lambda x: -x[0])
        active = [x for x in rows if x[2]["cpu"] >= ACTIVE_CPU or x[2]["read"] + x[2]["write"] >= ACTIVE_MB] or rows[:1]
        owners = {}
        for _, r, u in active:
            o = owner_of(r, table, cfg, env_of, schedulers)
            e = owners.setdefault(o["key"], {**o, "cpu": 0.0, "count": 0})
            e["cpu"] += u["cpu"]
            e["count"] += 1
        busiest = rows[0][1]
        out.append({**g, "active": len(active), "pid": busiest["pid"], "cmd": (busiest.get("cmd") or "")[:220],
                    "owners": sorted(owners.values(), key=lambda o: -o["cpu"])})
    return out


def servers(use, table, cfg, models=()) -> list[dict]:
    """Every local model server that is running: its CPU with everything it started, busy or only open."""
    found = {}
    for r in table:
        for link in reversed(chain(r, table)):       # outermost first: LM Studio's llama-server is LM Studio's
            s = server_of(link, cfg)
            if s:
                e = found.setdefault(s["name"], {"server": s["name"], "cpu": 0.0})
                e["cpu"] += use.get(r["pid"], {}).get("cpu", 0.0)
                break
    for e in found.values():
        e["busy"] = e["cpu"] >= BUSY_SERVER
        e["models"] = [m["model"] for m in models if m["server"] == e["server"]]
    return list(found.values())


def _whose(g, of="of"):
    o = g["owners"]
    sessions = [x for x in o if x["kind"] == "session"]
    if len(sessions) > 1:
        return f"{of} {len(sessions)} agent sessions" + (" and others" if len(o) > len(sessions) else "")
    return ("from " if of == "of" else "for ") + o[0]["label"] + (" and others" if len(o) > 1 else "")


def _what(g):
    n = g["active"]
    return f"{n} {_base(g['name'])} jobs" if n > 1 else _base(g["name"])


def one_line(total, top, models) -> str:
    """The whole answer in one line: total CPU, the biggest CPU user, the biggest disk user, the model servers."""
    parts = []
    by_cpu = sorted(top, key=lambda g: -g["cpu"])
    first = by_cpu[0] if by_cpu and by_cpu[0]["cpu"] >= 1 else None
    if first:
        parts.append(f"{_what(first)} {_whose(first)} {first['cpu']:.0f}%")
    by_io = sorted(top, key=lambda g: -(g["read"] + g["write"]))
    if by_io and by_io[0]["read"] + by_io[0]["write"] >= 1:
        g = by_io[0]
        verb, mb = ("reading", g["read"]) if g["read"] >= g["write"] else ("writing", g["write"])
        parts.append(f"{_base(g['name'])} {verb} {mb:.0f} MB/s" + ("" if g is first else f" {_whose(g, 'for')}"))
    elif len(by_cpu) > 1 and by_cpu[1]["cpu"] >= 1:
        parts.append(f"{_what(by_cpu[1])} {_whose(by_cpu[1])} {by_cpu[1]['cpu']:.0f}%")
    line = f"CPU {total:.0f}%: " + (", ".join(parts) if parts else "no program is using much")
    for m in models:
        line += f"; {m['server']} " + (f"busy ({m['cpu']:.0f}%)" if m["busy"] else "only open, not busy")
    return line


def busy(top=8, seconds=3.0, pattern="", cfg=None) -> dict:
    import psutil
    cfg = cfg or config()
    seconds = max(0.5, float(seconds))
    psutil.cpu_percent()                      # the first call only sets the mark
    started_at, t0 = time.time(), time.monotonic()
    before = snapshot()
    time.sleep(seconds)
    after = snapshot()
    elapsed = time.monotonic() - t0
    total = psutil.cpu_percent()
    table = live_table()
    use = rates(before, after, elapsed, psutil.cpu_count() or 1, started_at)
    shown = groups(use, table, cfg, top=top, pattern=pattern, schedulers=scheduler_pids())
    models = servers(use, table, cfg, loaded_models(cfg))
    src = process_source("busy", cfg)
    res = {"source": src["source"], "line": one_line(total, shown, models), "cpu": total, "seconds": round(elapsed, 1), "top": shown,
           "models": models, "missing": []}
    if src["path"]:                           # PsList is present and accepted: it adds each program's threads
        threads = pslist_threads(src["path"])
        for g in shown:
            g["threads"] = threads.get(_base(g["name"]).lower())
    res["missing"] = unseen_notes(total, use, after)
    if pattern and not shown:
        res["line"] = f"CPU {total:.0f}%: no running program matches {pattern}"
    return res


def unseen_notes(total, use, after) -> list:
    """What the two readings could not see, in words."""
    notes, unseen = [], total - sum(u["cpu"] for u in use.values())
    if unseen >= 10:
        notes.append(f"{unseen:.0f}% of the CPU is in no listed program: programs that started and ended "
                     "inside the sample, or ones this user may not read")
    if any(s["read"] is None for s in after.values()):
        notes.append("disk numbers of some programs cannot be read by this user")
    return notes
