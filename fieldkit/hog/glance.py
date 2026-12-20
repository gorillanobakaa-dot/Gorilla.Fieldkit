# Version: 1.0.0 · updated 26-12-17
"""`fieldkit hog check` in one fast pass, plain words: the top processes by CPU and RAM with their fieldkit command,
the listeners per station (more than one for a station is flagged) and whether the installed copy is behind main.
Pure on the rows it is given; `live_rows()` reads the process table once. Works with no model and no network."""
import re
import sys

TOP = 3
_AS = re.compile(r"--as[ =]+(\S+)")


def _fk(cmd):
    m = re.search(r"-m fieldkit (.*)|fieldkit(?:\.exe)? (.*)", cmd or "")
    return ((m.group(1) or m.group(2)) if m else "")[:60]


def _label(r):
    return f"{r['name']} {r['pid']} {_fk(r.get('cmd'))}".strip()


def top_lines(rows, n=TOP):
    """rows: dicts pid, name, cmd, cpu (% of one core), rss (bytes). -> two lines."""
    if not rows:
        return ["top CPU: no process data", "top RAM: no process data"]
    cpu = sorted((r for r in rows if r.get("pid")), key=lambda r: -(r.get("cpu") or 0))[:n]
    ram = sorted(rows, key=lambda r: -(r.get("rss") or 0))[:n]
    return ["top CPU: " + "; ".join(f"{_label(r)} {r.get('cpu') or 0:.0f}%" for r in cpu),
            "top RAM: " + "; ".join(f"{_label(r)} {(r.get('rss') or 0) // 2**20} MB" for r in ram)]


def listeners(rows):
    """-> {station: count} for every `relay listen` process."""
    out = {}
    for r in rows:
        c = r.get("cmd") or ""
        if "listen" in c and "relay" in c:
            m = _AS.search(c)
            k = m.group(1) if m else "(default)"
            out[k] = out.get(k, 0) + 1
    return out


def listener_line(rows):
    ls = listeners(rows)
    if not ls:
        return "listeners: none running"
    dup = {k: v for k, v in ls.items() if v > 1}
    head = f"listeners: {sum(ls.values())} for {len(ls)} station(s)"
    if not dup:
        return head + ", one each: OK"
    return head + "; DUPLICATES " + ", ".join(f"{k} x{v}" for k, v in sorted(dup.items())) \
        + " (one per station is enough: fieldkit peers link relay doctor --restart)"


def installed_line(row):
    if not row:
        return "installed copy: not checked"
    v = row.get("verdict")
    if v == "BEHIND":
        return f"installed copy: BEHIND main by {row.get('behind', '?')} commit(s): fieldkit installed sync"
    if v == "OK":
        return "installed copy: level with main: OK"
    return f"installed copy: {v}: {row.get('why', '')}"[:160]


def live_rows():
    try:
        import psutil
    except Exception:  # noqa: BLE001
        return []
    ps = list(psutil.process_iter(["pid", "name", "cmdline", "memory_info"]))
    for p in ps:
        try:
            p.cpu_percent(None)
        except Exception:  # noqa: BLE001
            pass
    import time
    time.sleep(0.5)
    rows = []
    for p in ps:
        try:
            i = p.info
            rows.append({"pid": i["pid"], "name": i["name"] or "?", "cmd": " ".join(i["cmdline"] or []),
                         "cpu": p.cpu_percent(None), "rss": i["memory_info"].rss if i["memory_info"] else 0})
        except Exception:  # noqa: BLE001
            continue
    return rows


def installed_row():
    try:
        from ..core import installed
        return installed.inspect_cached(installed.locate_cached())
    except Exception:  # noqa: BLE001
        return None


def lines(rows=None, inst=None):
    rows = live_rows() if rows is None else rows
    return top_lines(rows) + [listener_line(rows), installed_line(installed_row() if inst is None else inst)]
