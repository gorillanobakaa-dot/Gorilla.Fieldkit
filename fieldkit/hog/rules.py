"""The hog rules: pure functions from measured facts to findings. No I/O here, so every rule is tested with fake
process tables and fake `lms ps` output, and `fieldkit mutate` proves each threshold comparison is caught.

A finding: {"check", "severity": "warn"|"act", "line": one line for a person, "numbers": {...}, "action": None or
{"kind": "unload_lms"|"unload_ollama"|"kill", ...}}. Only checks that are over a threshold produce findings.
"""
import re
import time

GB = 1024 ** 3
MB = 1024 ** 2
SEVERITY = {"ok": 0, "warn": 1, "act": 2}
#: lms ps states that mean the model is in use now (never unloaded, whatever the log says)
BUSY = {"generating", "processing", "loading", "busy"}


def _f(check, severity, line, numbers=None, action=None, w=None):
    """`w` = (words key, blanks): what the screen needs to say the line in a person's language (said)."""
    f = {"check": check, "severity": severity, "line": line, "numbers": numbers or {}, "action": action}
    if w:
        f["w"] = [w[0], w[1]]
    return f


def said(f):
    """The finding's line for a person at a screen, in the chosen language (findings_words.yaml, G17.50). English (a
    pipe, a job, a journal, a person who reads English) returns the line and never opens the table."""
    from ..core import uilang
    lang = uilang.screen()
    return f["line"] if lang == "en" or not f.get("w") else _words(f, lang)


def _words(f, lang):
    from pathlib import Path

    from ..core import uilang
    table = Path(__file__).with_name("findings_words.yaml")
    n = f["numbers"]
    key, blanks = f["w"][0], dict(f["w"][1])
    blanks["sess"] = (n.get("session") or "?")[:8]
    if key == "pileup":
        key += "_many" if blanks.pop("many") else "_stale"
        fixkey, labelkey, ppid = blanks.pop("keys")
        if labelkey:
            blanks["label"] = uilang.say(table, labelkey, lang)
        noun = uilang.say(table, "noun_" + n["cls"], lang)       # the key itself comes back for a class with no noun
        blanks["noun"] = blanks["noun"] if noun == "noun_" + n["cls"] else noun
        if fixkey:
            blanks["fix"] = uilang.say(table, fixkey, lang, pid=ppid, name=blanks["pname"])
        blanks["parent"] = f"{n['parent_name']} {n['parent_pid']}" if n.get("parent_name") else uilang.say(table, "gone", lang)
    return uilang.say(table, key, lang, **blanks)


def worst(findings):
    return max((SEVERITY[f["severity"]] for f in findings), default=0)


def _top(procs, n):
    return [f"{p['name']} {p['pid']} {p['rss'] / GB:.1f} GB" for p in sorted(procs, key=lambda p: -p["rss"])[:n]]


def ram(facts, cfg):
    r = facts.get("ram")
    if not r:
        return []
    pct = r["used"] * 100.0 / r["total"]
    sev = "act" if pct >= cfg["ram_act_pct"] else "warn" if pct >= cfg["ram_warn_pct"] else None
    if not sev:
        return []
    top = _top(facts.get("procs", []), cfg["top_n"])
    return [_f("ram", sev, f"RAM {r['used'] / GB:.1f}/{r['total'] / GB:.1f} GB ({pct:.0f}%); top: " + ", ".join(top[:3]),
               {"used": r["used"], "total": r["total"], "pct": round(pct, 1), "top": top},
               w=("ram", {"used": f"{r['used'] / GB:.1f}", "total": f"{r['total'] / GB:.1f}", "pct": f"{pct:.0f}",
                          "top": ", ".join(top[:3])}))]


def commit(facts, cfg):
    c = facts.get("commit")
    if not c or not c.get("limit"):
        return []
    pct = c["used"] * 100.0 / c["limit"]
    sev = "act" if pct >= cfg["commit_act_pct"] else "warn" if pct >= cfg["commit_warn_pct"] else None
    if not sev:
        return []
    return [_f("commit", sev, f"commit charge {c['used'] / GB:.1f}/{c['limit'] / GB:.1f} GB ({pct:.0f}%)",
               {"used": c["used"], "limit": c["limit"], "pct": round(pct, 1)},
               w=("commit", {"used": f"{c['used'] / GB:.1f}", "limit": f"{c['limit'] / GB:.1f}", "pct": f"{pct:.0f}"}))]


def _lim(facts):
    return facts.get("limits") or {}


def _sev(v, warn, act):
    return "act" if v >= act else "warn" if v >= warn else None


def desktop_heap(facts, cfg):
    """Visible top-level windows on the desktop: each one is kept in the desktop heap; when it is full no program can
    open a window (2026-11-23: 802 windows held by one Windows Terminal; a screenshot took 10 minutes)."""
    n = _lim(facts).get("windows")
    sev = None if n is None else _sev(n, cfg["windows_warn"], cfg["windows_act"])
    if not sev:
        return []
    return [_f("desktop_heap", sev, f"{n} windows open (desktop heap fills near {cfg['windows_act']}+): "
               "fieldkit hog consoles --reap", {"windows": n},
               w=("windows", {"n": n, "act": cfg["windows_act"]}))]


def gui_objects(facts, cfg):
    """USER or GDI objects of one process near the Windows quota of 10,000: past it that program draws nothing."""
    out = []
    for pid, name, gdi, user in _lim(facts).get("gui", []):
        for kind, v in (("GDI", gdi), ("USER", user)):
            sev = _sev(v, cfg["gui_warn"], cfg["gui_act"])
            if sev:
                out.append(_f("gui_objects", sev, f"{name} {pid} holds {v} {kind} objects (quota 10000): restart it",
                              {"pid": pid, "name": name, "kind": kind, "count": v},
                              w=("gui", {"name": name, "pid": pid, "v": v, "kind": kind})))
    return out


def handles(facts, cfg):
    """A process whose open handles keep climbing is leaking kernel objects (non-paged pool, then everything)."""
    out = []
    for pid, name, n in _lim(facts).get("handles", []):
        sev = _sev(n, cfg["handles_warn"], cfg["handles_act"])
        if sev:
            out.append(_f("handles", sev, f"{name} {pid} holds {n} handles: restart it",
                          {"pid": pid, "name": name, "handles": n}, w=("handles", {"name": name, "pid": pid, "n": n})))
    return out


def process_count(facts, cfg):
    """Too many processes in all, or a storm of one program (2026-11-22: 60,000 console hosts from one hook)."""
    lim = _lim(facts)
    out = []
    n = lim.get("procs")
    sev = None if n is None else _sev(n, cfg["procs_warn"], cfg["procs_act"])
    if sev:
        out.append(_f("processes", sev, f"{n} processes running", {"procs": n}, w=("procs", {"n": n})))
    for name, c in sorted((lim.get("by_name") or {}).items(), key=lambda x: -x[1]):
        if name in cfg["same_name_exempt"]:
            continue
        sev = _sev(c, cfg["same_name_warn"], cfg["same_name_act"])
        if sev:
            out.append(_f("process_storm", sev, f"{c} copies of {name}: fieldkit hog churn scan",
                          {"name": name, "count": c}, w=("storm", {"c": c, "name": name})))
    return out


def thrash(facts, cfg):
    """Pages read back from the pagefile per second: sustained, the disk does the RAM's job and everything crawls."""
    lim = _lim(facts)
    v = lim.get("paging")
    sev = None if v is None else _sev(v, cfg["thrash_warn"], cfg["thrash_act"])
    if not sev:
        return []
    r = facts.get("ram")
    ram_pct = r["used"] * 100.0 / r["total"] if r else None
    # a high rate alone is not thrashing (2026-11-23: 29486 pages/s at pagefile 1%, RAM fine): memory must be short too
    if (lim.get("pagefile_pct") or 0) < cfg["thrash_pagefile_pct"] and (ram_pct is None or ram_pct < cfg["ram_warn_pct"]):
        return []
    return [_f("thrash", sev, f"pagefile thrashing: {v:.0f} pages/s read back (pagefile {lim.get('pagefile_pct', 0):.0f}% "
               "used); top RAM: " + ", ".join(_top(facts.get("procs", []), 3)), {"pages_s": v,
               "pagefile_pct": lim.get("pagefile_pct")},
               w=("thrash", {"v": f"{v:.0f}", "pf": f"{lim.get('pagefile_pct', 0):.0f}",
                             "top": ", ".join(_top(facts.get("procs", []), 3))}))]


def limits(facts, cfg):
    return desktop_heap(facts, cfg) + gui_objects(facts, cfg) + handles(facts, cfg) + process_count(facts, cfg) \
        + thrash(facts, cfg)


def critical(facts, cfg):
    """RAM or commit at the act line: idle models then go after model_idle_min_critical instead of model_idle_min."""
    return any(f["severity"] == "act" for f in ram(facts, cfg) + commit(facts, cfg))


def idle_limit(cfg, crit):
    """Minutes a model may sit idle: model_idle_min, or model_idle_min_critical while RAM/commit is at the act line."""
    return cfg["model_idle_min_critical"] if crit else cfg["model_idle_min"]


def over(idle, limit):
    return idle > limit           # idle means MORE than the limit


def lms_models(facts, cfg, now, crit=False):
    """LM Studio: a model whose state is not busy and whose last request in the server log is older than the limit
    is unloaded. No log evidence at all = no unload (fail closed: never act on a missing measurement)."""
    lms = facts.get("lms") or {}
    act = lms.get("activity") or {}
    limit = idle_limit(cfg, crit)
    out = []
    for m in lms.get("models") or []:
        if (m.get("status") or "").lower() in BUSY:
            continue
        by = act.get("by_model") or {}
        logged = [t for t in (by.get(m.get("id")), by.get(m.get("key"))) if t] or [act.get("last_any") or 0]
        last = max(logged + [m.get("last_used") or 0]) or None     # the newest of the log and lms's lastUsedTime
        size = m.get("size") or 0
        if last is None:
            out.append(_f("model", "warn", f"LM Studio model {m['id']} ({size / GB:.1f} GB) loaded, no request in the "
                          "server log to date it: not unloaded", {"id": m["id"], "size": size},
                          w=("lms_nolog", {"id": m["id"], "gb": f"{size / GB:.1f}"})))
            continue
        idle = (now - last) / 60.0
        if over(idle, limit):
            out.append(_f("model", "act", f"LM Studio model {m['id']} ({size / GB:.1f} GB) idle {idle:.0f} min "
                          f"(limit {limit}): unload", {"id": m["id"], "size": size, "idle_min": round(idle, 1),
                                                       "limit_min": limit},
                          {"kind": "unload_lms", "id": m["id"]},
                          w=("lms_idle", {"id": m["id"], "gb": f"{size / GB:.1f}", "idle": f"{idle:.0f}", "limit": limit})))
    return out


def ollama_models(facts, history, cfg, now, crit=False):
    """Ollama has no request log; its expires_at moves forward on every request. An expires_at that has not moved
    across samples spanning more than the limit = no request for that long."""
    limit = idle_limit(cfg, crit)
    out = []
    for m in (facts.get("ollama") or {}).get("models") or []:
        since = now
        for h in reversed(history):
            if (h.get("ollama") or {}).get(m["name"]) != m.get("expires_at"):
                break
            since = h["t"]
        idle = (now - since) / 60.0
        if over(idle, limit):
            out.append(_f("model", "act", f"Ollama model {m['name']} ({(m.get('size') or 0) / GB:.1f} GB) idle "
                          f"{idle:.0f} min (limit {limit}): unload",
                          {"name": m["name"], "size": m.get("size"), "idle_min": round(idle, 1), "limit_min": limit},
                          {"kind": "unload_ollama", "name": m["name"]},
                          w=("ollama_idle", {"name": m["name"], "gb": f"{(m.get('size') or 0) / GB:.1f}",
                                             "idle": f"{idle:.0f}", "limit": limit})))
    return out


def _series(history, facts):
    """-> {(pid, ctime): [(t, rss, cpu_s, name)]} over the history plus the current sample, oldest first."""
    s = {}
    for h in list(history) + [{"t": facts["t"], "procs": [[p["pid"], p["ctime"], p["name"], p["rss"], p.get("cpu_s")]
                                                          for p in facts.get("procs", [])]}]:
        for pid, ctime, name, rss, cpu in h.get("procs", []):
            s.setdefault((pid, ctime), []).append((h["t"], rss, cpu, name))
    return s


def leaks(facts, history, cfg):
    """A process whose working set never dropped across >= leak_min_samples samples spanning >= 80% of the window
    and grew by >= leak_growth_mb is reported with its curve. Report only: a leak is not ours to kill."""
    now, win = facts["t"], cfg["leak_window_min"] * 60
    out = []
    for (pid, _c), pts in _series(history, facts).items():
        pts = [p for p in pts if p[0] >= now - win]
        if len(pts) < cfg["leak_min_samples"] or pts[-1][0] - pts[0][0] < 0.8 * win:
            continue
        rss = [p[1] for p in pts]
        if any(b < a for a, b in zip(rss, rss[1:])):
            continue
        growth = rss[-1] - rss[0]
        if growth >= cfg["leak_growth_mb"] * MB:
            curve = [round(x / GB, 2) for x in rss]
            out.append(_f("leak", "warn", f"leak? {pts[-1][3]} {pid} grew {growth / GB:.1f} GB in "
                          f"{(pts[-1][0] - pts[0][0]) / 60:.0f} min, never dropping: {curve} GB",
                          {"pid": pid, "name": pts[-1][3], "growth": growth, "curve_gb": curve},
                          w=("leak", {"name": pts[-1][3], "pid": pid, "gb": f"{growth / GB:.1f}",
                                      "min": f"{(pts[-1][0] - pts[0][0]) / 60:.0f}", "curve": curve})))
    return out


def cpu_pinned(facts, history, cfg):
    """A process at >= cpu_pinned_pct of one core in every interval of the last cpu_pinned_min minutes (and the
    samples cover them) is reported (TextInputHost's known loop). Report only."""
    now, win = facts["t"], cfg["cpu_pinned_min"] * 60
    out = []
    for (pid, _c), pts in _series(history, facts).items():
        pts = [p for p in pts if p[2] is not None]
        recent = [p for p in pts if p[0] >= now - win]
        older = [p for p in pts if p[0] < now - win]
        if older:
            recent = [older[-1]] + recent          # the interval that crosses the window edge counts too
        if len(recent) < 2 or recent[-1][0] - recent[0][0] < win:
            continue
        rates = [(b[2] - a[2]) * 100.0 / (b[0] - a[0]) for a, b in zip(recent, recent[1:]) if b[0] > a[0]]
        if rates and min(rates) >= cfg["cpu_pinned_pct"]:
            out.append(_f("cpu", "warn", f"{recent[-1][3]} {pid} has held {min(rates):.0f}%+ of a core for "
                          f"{(recent[-1][0] - recent[0][0]) / 60:.0f} min", {"pid": pid, "name": recent[-1][3],
                                                                             "min_pct": round(min(rates), 1)},
                          w=("cpu", {"name": recent[-1][3], "pid": pid, "pct": f"{min(rates):.0f}",
                                     "min": f"{(recent[-1][0] - recent[0][0]) / 60:.0f}"})))
    return out


def _loop_runs(facts, cfg):
    """-> [(loop name, its last loop_runs records)], only loops with three records or more: fewer judge nothing."""
    by = {}
    for r in (facts.get("loops") or [])[-60:]:
        by.setdefault(r.get("name", "?"), []).append(r)
    return [(name, rs[-cfg["loop_runs"]:]) for name, rs in sorted(by.items()) if len(rs[-cfg["loop_runs"]:]) >= 3]


WHO_STARTS = "fieldkit who storm"   # the next step of a loop finding: who started the programs, which question was asked again


def loop_cost(facts, cfg):
    """Fieldkit's own loops (hog watch, keeper tick) count like any other process: the mean of a loop's last runs over
    loop_cpu_s CPU-seconds or loop_mb MB is reported (2026-12-17: 175 s and 602 MB per run, half a core all day, and
    the pinned-CPU rule never saw it because each run is a new short process). cpu_s holds the loop's children too.
    Report only."""
    out = []
    for name, rs in _loop_runs(facts, cfg):
        cpu = sum(r["cpu_s"] for r in rs) / len(rs)
        mb = sum(r["mb"] for r in rs) / len(rs)
        if cpu > cfg["loop_cpu_s"] or mb > cfg["loop_mb"]:
            out.append(_f("loop_cost", "warn", f"{name}: {cpu:.0f} CPU-s and {mb:.0f} MB per run (budget "
                          f"{cfg['loop_cpu_s']} s, {cfg['loop_mb']} MB): {WHO_STARTS}", {"name": name, "cpu_s": round(cpu, 1), "mb": round(mb)},
                          w=("loop_cost", {"name": name, "cpu": f"{cpu:.0f}", "mb": f"{mb:.0f}", "bcpu": cfg["loop_cpu_s"],
                                           "bmb": cfg["loop_mb"]})))
    return out


def loop_starts(facts, cfg):
    """A loop that starts more than loop_starts programs per run, on the mean of its last runs, is reported: one start
    is 100-300 ms on a 2-core laptop, so 25 are the whole CPU budget of a run (2026-12-25: 1,194 git calls in the
    first keeper round after a logon, about 300 at every later one). Report only."""
    out = []
    for name, rs in _loop_runs(facts, cfg):
        starts = sum(r.get("starts", 0) for r in rs) / len(rs)
        if starts > cfg["loop_starts"]:
            out.append(_f("loop_starts", "warn", f"{name}: starts {starts:.0f} programs per run (budget "
                          f"{cfg['loop_starts']}): {WHO_STARTS}", {"name": name, "starts": round(starts)},
                          w=("loop_starts", {"name": name, "n": f"{starts:.0f}", "b": cfg["loop_starts"]})))
    return out


WHO_STARTUP = "fieldkit who startup"   # the next step when programs pile up right after a logon: what starts with the computer


def logon_pile(facts, cfg):
    """Programs piling up within 30 minutes of the computer's start name `fieldkit who startup` by themselves (G19.136):
    a loop that starts more than loop_starts programs per run, and the boot time is known and recent. Report only."""
    boot = facts.get("boot_t")
    if not boot or not 0 <= facts["t"] - boot <= 1800 or not loop_starts(facts, cfg):
        return []
    return [_f("logon_pile", "warn", f"programs pile up within 30 minutes of the start of this computer: {WHO_STARTUP}", {},
               w=("logon_pile", {}))]


def temp(facts, cfg):
    t = (facts.get("temp") or {}).get("c")
    if t is None:
        return []
    sev = "act" if t >= cfg["temp_act_c"] else "warn" if t >= cfg["temp_warn_c"] else None
    if not sev:
        return []
    return [_f("temp", sev, f"CPU {t:.0f} C ({facts['temp'].get('sensor')}); fieldkit thermal monitor caps it",
               {"c": t, "sensor": facts["temp"].get("sensor")},
               w=("temp", {"t": f"{t:.0f}", "sensor": facts["temp"].get("sensor")}))]


def disk(facts, cfg):
    out = []
    for d in facts.get("disks") or []:
        pct = d["free"] * 100.0 / d["total"] if d["total"] else 100.0
        sev = "act" if pct < cfg["disk_act_free_pct"] else "warn" if pct < cfg["disk_warn_free_pct"] else None
        if sev:
            out.append(_f("disk", sev, f"disk {d['path']} {d['free'] / GB:.1f} GB free ({pct:.0f}%); "
                          f"fieldkit size {d['path']} --top shows where it went",
                          {"path": d["path"], "free": d["free"], "total": d["total"], "pct_free": round(pct, 1)},
                          w=("disk", {"path": d["path"], "gb": f"{d['free'] / GB:.1f}", "pct": f"{pct:.0f}"})))
    return out


def orphan_class(name, cmd, classes):
    """-> the class name a process belongs to, or None. Matched on 'name' and on 'cmdline', lower case."""
    for cls, rx in classes.items():
        if re.search(rx, name.lower()) or re.search(rx, cmd.lower()):
            return cls
    return None


def orphans(facts, registry, cfg, now):
    """A registered process (same pid AND creation time, so a reused number is never touched) whose session process
    is gone is killed. Age alone stops nothing, with a cap or without one: a cap it was registered with only makes a
    report (until 2026-12-22 four hours stopped it, which would have stopped the merge train and the ear mid-work).
    Nothing outside the registry is ever a candidate. A service
    class (thresholds.json service_classes: the link listener, the relay) outlives its session by design: never."""
    alive = {(p[0], p[1]) for p in facts.get("alive") or []}
    svc = cfg.get("service_classes") or {}
    out = []
    for e in registry:
        if (e["pid"], e["ctime"]) not in alive or e.get("cls") in svc:
            continue
        owner = (e.get("owner_pid"), e.get("owner_ctime"))
        gone = owner[0] is not None and owner not in alive
        cap = e.get("cap_s")
        age = now - e["ctime"]
        if not gone and cap is not None and age > cap:      # reported, never stopped: no proof it is dead (B006-01)
            out.append(_f("orphan", "warn", f"{e.get('name')} {e['pid']} ({e.get('cls')}) is past its cap "
                          f"({age / 3600:.1f} h > {cap / 3600:.1f} h): left running",
                          {"pid": e["pid"], "name": e.get("name"), "cls": e.get("cls"), "age_h": round(age / 3600, 2)},
                          w=("orphan_cap", {"name": e.get("name"), "pid": e["pid"], "cls": e.get("cls"),
                                            "age": f"{age / 3600:.1f}", "cap": f"{cap / 3600:.1f}"})))
        if gone:
            why = "its session ended"
            out.append(_f("orphan", "act", f"orphan {e.get('name')} {e['pid']} ({e.get('cls')}, started by "
                          f"{(e.get('session') or '?')[:8]}): {why}: stop",
                          {"pid": e["pid"], "name": e.get("name"), "cls": e.get("cls"), "age_h": round(age / 3600, 2),
                           "session": e.get("session"), "why": why},
                          {"kind": "kill", "pid": e["pid"], "ctime": e["ctime"], "name": e.get("name")},
                          w=("orphan", {"name": e.get("name"), "pid": e["pid"], "cls": e.get("cls")})))
    return out


def services(facts, registry, cfg):
    """A registered service (thresholds.json service_classes) that is no longer alive, with no live registered one of
    its class left, is reported with its restart line. Report only: the hog never starts or stops a service."""
    alive = {(p[0], p[1]) for p in facts.get("alive") or []}
    svc = cfg.get("service_classes") or {}
    live = {e.get("cls") for e in registry if (e["pid"], e["ctime"]) in alive}
    out = []
    for e in registry:
        cls = e.get("cls")
        if cls not in svc or cls in live or (e["pid"], e["ctime"]) in alive:
            continue
        out.append(_f("service", "warn", f"{cls} {e.get('name')} {e['pid']} (started by {(e.get('session') or '?')[:8]})"
                      f" is gone: restart: {svc[cls]}",
                      {"pid": e["pid"], "name": e.get("name"), "cls": cls, "session": e.get("session"),
                       "restart": svc[cls]},
                      w=("service", {"cls": cls, "name": e.get("name"), "pid": e["pid"],
                                     "restart": svc[cls]})))
    return out


#: what a person calls a class's children in the pile-up line
NOUN = {"conhost": "consoles", "bash": "bash shells", "python": "python processes", "node": "node processes",
        "powershell": "PowerShell shells", "cmd": "cmd shells"}


def _fix(parent, cfg):
    """-> (label, fix, keys) for a parent: the first pileup_fixes entry whose regex matches its name, else a plain one.
    keys = (fix key, label key) in findings_words.yaml: the optional 4th and 5th items of the entry."""
    for rx, label, fix, *keys in cfg.get("pileup_fixes") or []:
        if re.search(rx, parent[3].lower()):
            return label, fix.format(pid=parent[0], name=parent[3]), (keys + ["", ""])[:2]
    return parent[3], f"close or restart {parent[3]} when nothing it runs is working", ["fix_plain", ""]


def pileup(facts, cfg):
    """A live parent holding more than pileup_max_children children of one class, or >= pileup_stale_min of them
    started more than pileup_stale_h hours before its newest one (left behind, never closed), is reported with its
    own parent, the count, their working set and the fix. Report only: the hog never stops what it did not start.
    facts["table"] rows: [pid, ppid, ctime, name, rss]. A parent that is gone, or whose number now belongs to a
    process younger than the child (PID reused), holds nothing."""
    table = facts.get("table") or []
    byid = {r[0]: r for r in table}
    classes = cfg["pileup_classes"]
    groups = {}
    for pid, ppid, ctime, name, rss in table:
        cls = next((c for c, rx in classes.items() if re.search(rx, name.lower())), None)
        par = byid.get(ppid)
        if cls is None or par is None or par[2] > ctime:
            continue
        groups.setdefault((ppid, cls), []).append((ctime, rss))
    out = []
    for (ppid, cls), kids in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0][0])):
        newest = max(k[0] for k in kids)
        stale = [k for k in kids if newest - k[0] > cfg["pileup_stale_h"] * 3600]
        many = len(kids) > cfg["pileup_max_children"]
        if not many and len(stale) < cfg["pileup_stale_min"]:
            continue
        par = byid[ppid]
        gp = byid.get(par[1])
        label, fix, keys = _fix(par, cfg)
        noun = NOUN.get(cls, f"{cls} processes")
        held = f"{len(kids)} {noun}" if many else \
            f"{len(stale)} {noun} started over {cfg['pileup_stale_h']} h before its newest (of {len(kids)})"
        rss = sum(k[1] for k in kids)
        since = stamp(min(k[0] for k in kids))
        out.append(_f("pileup", "warn", f"{label} ({par[3]} {ppid}, started {stamp(par[2])}, parent "
                      f"{f'{gp[3]} {gp[0]}' if gp else 'gone'}) holds {held} since {since}, "
                      f"{rss / MB:.0f} MB: {fix}",
                      {"pid": ppid, "name": par[3], "cls": cls, "count": len(kids), "stale": len(stale),
                       "rss": rss, "parent_pid": par[1], "parent_name": gp[3] if gp else None},
                      w=("pileup",
                         {"label": label, "pname": par[3], "ppid": ppid, "started": stamp(par[2]),
                          "many": many, "n": len(kids), "noun": noun,
                          "stale": len(stale), "h": cfg["pileup_stale_h"], "since": since,
                          "mb": f"{rss / MB:.0f}", "fix": fix,
                          "keys": [keys[0], keys[1], par[0]]})))
    return out


def scattered_consoles(facts, cfg):
    """A live process whose children each opened a console of their own (2026-12-07: about 410 terminal windows from one
    loop). pileup() sees only the direct children of one class; here the consoles below the children are added up."""
    byid = {r[0]: r for r in facts.get("table") or []}
    held = {}
    for _, ppid, ctime, name, _ in byid.values():
        owner = byid.get(ppid)
        par = byid.get(owner[1]) if owner else None
        if name.lower() in ("conhost.exe", "openconsole.exe") and par and par[2] <= owner[2] <= ctime \
                and par[3].lower() != "services.exe":
            held.setdefault(par[0], set()).add(ppid)
    return [_f("consoles", "warn", f"{byid[pid][3]} {pid} started {n} programs that each opened a console of their own: "
               "start them with fieldkit many (one console for all)", {"pid": pid, "name": byid[pid][3], "count": n},
               w=("consoles", {"name": byid[pid][3], "pid": pid, "n": n}))
            for pid, n in sorted(((p, len(o)) for p, o in held.items()), key=lambda kv: -kv[1])
            if n > cfg["pileup_max_children"]]


def evaluate(facts, history, registry, cfg, now=None):
    now = facts.get("t") if now is None else now
    crit = critical(facts, cfg)
    return (ram(facts, cfg) + commit(facts, cfg) + limits(facts, cfg) + lms_models(facts, cfg, now, crit)
            + ollama_models(facts, history, cfg, now, crit) + leaks(facts, history, cfg)
            + cpu_pinned(facts, history, cfg) + loop_cost(facts, cfg) + loop_starts(facts, cfg) + logon_pile(facts, cfg) + temp(facts, cfg) + disk(facts, cfg)
            + orphans(facts, registry, cfg, now) + services(facts, registry, cfg) + pileup(facts, cfg)
            + scattered_consoles(facts, cfg))


def summary(findings, now=None, shown=False):
    """`shown`: the line is for a person at a screen (their language); False: a journal or JSON (English)."""
    if not findings:
        from ..core import uilang
        return uilang.say(__import__("pathlib").Path(__file__).with_name("hog_words.yaml"), "ok")
    sev = {0: "OK", 1: "WARN", 2: "ACT"}[worst(findings)]
    return f"hog: {sev} - " + "; ".join((said(f) if shown else f["line"]) for f in sorted(findings, key=lambda f: -SEVERITY[f["severity"]]))


def stamp(t=None):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))
