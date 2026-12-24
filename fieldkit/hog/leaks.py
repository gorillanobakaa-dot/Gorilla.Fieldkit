"""Process leaks, counted per class with an early threshold (P28, owner 2026-11-16: "worse than a memory leak, the
equivalent of a zip bomb" - 546 console hosts filled the desktop heap and no window opened, while 21 copies of the
cable listener ran). Windows and Linux. Pure classification (`classify`) over a process table, so every rule is tested
with fake tables; `snapshot` reads the real one; `sweep` stops only what is PROVABLY spare:

  console-hosts   (Windows) conhost/OpenConsole: count; EMPTY = no living process uses it
                  (consoles.empty_hosts, the one rule), older than leak_dead_host_min_age_s (60 s; 2026-11-22: at 600 s and a sweep every 5 min a
                  churn of ~1,200 hosts an hour kept hundreds alive). Empty ones are stopped.
  duplicates      a singleton (leak_singletons: the cable listener, its rescue door, the thermal watch) running more
                  than once. One is kept: the one holding a listening socket, else the oldest; the others, older than
                  leak_dup_min_age_s, are stopped. A launcher and its own child (venv pythonw) count as one.
  orphans         shells, python, git and text tools whose creator is gone, older than leak_min_age_s: counted and
                  named, never stopped (a detached job looks the same).
  zombies         (POSIX) defunct children nobody reaped: counted with their parent (only the parent can reap them).

Every class has a WARN threshold far below the point where the machine breaks (leak_*_warn in thresholds.json).
"""
import json
import re
import sys
import time

from . import consoles

CONSOLE_HOSTS = ("conhost.exe", "openconsole.exe")
ORPHAN_NAMES = re.compile(r"^(python[0-9.]*w?|git|grep|tail|head|sed|awk|bash|sh|cmd|powershell|pwsh|node)(\.exe)?$", re.I)

DEFAULTS = {
    "leak_console_hosts_warn": 40,
    "leak_duplicates_warn": 0,
    "leak_orphans_warn": 20,
    "leak_zombies_warn": 5,
    "leak_min_age_s": 600,
    "leak_dup_min_age_s": 60,
    "leak_dead_host_min_age_s": 60,
    "leak_singletons": {
        "link-listener": r"\bfieldkit\b.*\bpeers\s+link\s+serve\b",
        "link-rescue": r"\bfieldkit\b.*\b(link_rescue|link\s+rescue)\b.*\bserve\b",
        "thermal-watch": r"\bfieldkit\b.*\bthermal\s+watch\b.*--forever",
        "thermal-journal": r"\bfieldkit\b.*\bthermal\s+journal\b",
    },
}


def _cfg(cfg):
    out = dict(DEFAULTS)
    out.update({k: v for k, v in (cfg or {}).items() if k.startswith("leak_")})
    return out


def _creator_gone(r, by_pid):
    p = by_pid.get(r["ppid"])
    return p is None or p["created"] > r["created"] + 1        # a newer process took the dead creator's PID


def classify(rows, now, cfg=None, listening=()):
    """rows: dicts {pid, ppid, name, cmd, created, status}. listening: pids holding a listening socket.
    -> {"console_hosts": {"count", "empty": [pid]}, "duplicates": {cls: {"keep": pid, "spare": [pid], "count"}},
        "orphans": [pid], "zombies": [(pid, ppid)]} (pure)."""
    c = _cfg(cfg)
    by_pid = {r["pid"]: r for r in rows}
    hosts = [r for r in rows if (r["name"] or "").lower() in CONSOLE_HOSTS]
    empty = consoles.empty_hosts(rows, now, c["leak_dead_host_min_age_s"])
    dups = {}
    listening = set(listening)
    for cls, pat in c["leak_singletons"].items():
        rx = re.compile(pat, re.I)
        group = [r for r in rows if r["status"] != "zombie" and rx.search(r["cmd"] or "")]
        ids = {r["pid"] for r in group}
        roots = [r for r in group if r["ppid"] not in ids or _creator_gone(r, by_pid)]   # launcher + child = one
        if len(roots) < 2:
            continue

        def holds(r):
            return r["pid"] in listening or any(x["ppid"] == r["pid"] and x["pid"] in listening for x in group)
        keep = sorted(roots, key=lambda r: (not holds(r), r["created"]))[0]
        spare = [r["pid"] for r in roots if r is not keep and now - r["created"] >= c["leak_dup_min_age_s"]]
        dups[cls] = {"keep": keep["pid"], "spare": spare, "count": len(roots)}
    singles = {p for d in dups.values() for p in [d["keep"], *d["spare"]]}
    orphans = [r["pid"] for r in rows if ORPHAN_NAMES.match(r["name"] or "") and r["status"] != "zombie"
               and r["pid"] not in singles and now - r["created"] >= c["leak_min_age_s"] and r["ppid"] not in (0, 1)
               and _creator_gone(r, by_pid)]
    zombies = [(r["pid"], r["ppid"]) for r in rows if r["status"] == "zombie"]
    return {"console_hosts": {"count": len(hosts), "empty": empty}, "duplicates": dups, "orphans": orphans,
            "zombies": zombies}


def findings(k, cfg=None, by_pid=None):
    """-> hog findings (rules.py shape) for every class over its threshold (pure)."""
    c = _cfg(cfg)
    by_pid = by_pid or {}
    out = []

    def f(check, line, numbers, w):
        out.append({"check": check, "severity": "warn", "line": line, "numbers": numbers, "action": None, "w": w})
    h = k["console_hosts"]
    if h["count"] > c["leak_console_hosts_warn"]:
        f("leak-consoles", f"{h['count']} console hosts (warn over {c['leak_console_hosts_warn']}), {len(h['empty'])} "
          f"empty: fieldkit hog leaks --act", {"count": h["count"], "empty": len(h["empty"])},
          ["leak_consoles", {"n": h["count"], "warn": c["leak_console_hosts_warn"], "empty": len(h["empty"])}])
    for cls, d in sorted(k["duplicates"].items()):
        if d["count"] - 1 > c["leak_duplicates_warn"]:
            f("leak-duplicates", f"{d['count']} copies of the {cls} (one allowed; keeping PID {d['keep']}): "
              f"fieldkit hog leaks --act", {"class": cls, "count": d["count"]},
              ["leak_duplicates", {"n": d["count"], "cls": cls, "keep": d["keep"]}])
    if len(k["orphans"]) > c["leak_orphans_warn"]:
        names = {}
        for p in k["orphans"]:
            n = (by_pid.get(p) or {}).get("name") or "?"
            names[n] = names.get(n, 0) + 1
        top = ", ".join(f"{n} x{v}" for n, v in sorted(names.items(), key=lambda x: -x[1])[:4])
        f("leak-orphans", f"{len(k['orphans'])} processes whose creator is gone (warn over "
          f"{c['leak_orphans_warn']}): {top}", {"count": len(k["orphans"])},
          ["leak_orphans", {"n": len(k["orphans"]), "warn": c["leak_orphans_warn"], "top": top}])
    if len(k["zombies"]) > c["leak_zombies_warn"]:
        par = {}
        for _p, pp in k["zombies"]:
            par[pp] = par.get(pp, 0) + 1
        top = ", ".join(f"{(by_pid.get(pp) or {}).get('name') or '?'} {pp} x{v}"
                        for pp, v in sorted(par.items(), key=lambda x: -x[1])[:3])
        f("leak-zombies", f"{len(k['zombies'])} zombie processes nobody reaped (warn over {c['leak_zombies_warn']}); "
          f"their parents: {top}", {"count": len(k["zombies"])},
          ["leak_zombies", {"n": len(k["zombies"]), "warn": c["leak_zombies_warn"], "top": top}])
    return out


LISTEN_KEEP_S = 20
_listen = {"at": None, "pids": set()}


def _listening(psutil, clock=None):
    """Pids holding a listening socket. One socket-table read serves every sweep within LISTEN_KEEP_S (check, preflight
    and watch each swept and each listed every socket). A failed read is not kept: the next sweep asks again."""
    import time
    now = (clock or time.monotonic)()
    if _listen["at"] is not None and now - _listen["at"] < LISTEN_KEEP_S:
        return set(_listen["pids"])
    try:
        pids = {x.pid for x in psutil.net_connections(kind="inet") if x.status == "LISTEN" and x.pid}
    except Exception:  # noqa: BLE001 - no right to list sockets: oldest is kept
        return set()
    _listen.update(at=now, pids=pids)
    return set(pids)


def snapshot():
    """-> (rows, listening pids) from the live process table. Never raises."""
    rows, listening = [], set()
    try:
        import psutil
        from .probe import table_iter                  # one shared scan for the whole watch pass (ppid map included)
        for p in table_iter(["pid", "name", "cmdline", "create_time", "ppid", "status"]):
            i = p.info
            try:
                cmd = " ".join(i["cmdline"] or [])
            except Exception:  # noqa: BLE001
                cmd = ""
            rows.append({"pid": i["pid"], "ppid": i["ppid"] or 0, "name": i["name"] or "", "cmd": cmd,
                         "created": i["create_time"] or 0, "status": i.get("status") or ""})
        consoles.mark_hosts(rows)
        listening = _listening(psutil)
    except Exception:  # noqa: BLE001
        pass
    return rows, listening


def _stop(pid, expect_created):
    import psutil
    p = psutil.Process(pid)
    if abs(p.create_time() - expect_created) > 1:
        return False                                   # the PID was reused since the snapshot
    p.kill()
    return True


def sweep(act=False, cfg=None, now=None, snap=None, stop=None, log=None):
    """-> {"k": classification, "findings": [...], "stopped": [{pid, class, name}]}. Stops only with act=True."""
    rows, listening = snap() if snap else snapshot()
    now = now or time.time()
    k = classify(rows, now, cfg, listening)
    by_pid = {r["pid"]: r for r in rows}
    out = {"k": k, "findings": findings(k, cfg, by_pid), "stopped": []}
    if not act:
        return out
    targets = [(p, "console-host") for p in k["console_hosts"]["empty"]]
    targets += [(p, cls) for cls, d in k["duplicates"].items() for p in d["spare"]]
    for pid, cls in targets:
        r = by_pid.get(pid) or {}
        try:
            if (stop or _stop)(pid, r.get("created", 0)):
                out["stopped"].append({"pid": pid, "class": cls, "name": r.get("name")})
        except Exception:  # noqa: BLE001 - gone already
            pass
    if out["stopped"]:
        (log or _log)({"t": now, "stopped": out["stopped"], "counts": counts(k)})
    return out


def counts(k):
    return {"console_hosts": k["console_hosts"]["count"], "empty_hosts": len(k["console_hosts"]["empty"]),
            "duplicates": {c: d["count"] for c, d in k["duplicates"].items()}, "orphans": len(k["orphans"]),
            "zombies": len(k["zombies"])}


def _log(rec):
    try:
        from . import state_dir
        with open(state_dir() / "leaks.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
    except Exception:  # noqa: BLE001
        pass


def _t(key, lang, **blanks):
    from pathlib import Path

    from ..core import uilang
    return uilang.say(Path(__file__).with_name("findings_words.yaml"), key, lang, **blanks)


def line(res, lang="en"):
    """One summary line. English for journals, models and --json; a screen asks for the person's language (G17.50)."""
    c = counts(res["k"])
    if lang != "en":
        return _line_words(res, c, lang)
    dup = ", ".join(f"{k} x{v}" for k, v in sorted(c["duplicates"].items())) or "none"
    head = "leaks: WARN" if res["findings"] else "leaks: OK"
    s = (f"{head} - console hosts {c['console_hosts']} ({c['empty_hosts']} empty), duplicate singletons {dup}, "
         f"orphans {c['orphans']}" + (f", zombies {c['zombies']}" if sys.platform != "win32" else ""))
    if res["stopped"]:
        by = {}
        for x in res["stopped"]:
            by[x["class"]] = by.get(x["class"], 0) + 1
        s += "; stopped " + ", ".join(f"{v} {k}" for k, v in sorted(by.items()))
    return s


def _line_words(res, c, lang):
    dup = ", ".join(f"{k} x{v}" for k, v in sorted(c["duplicates"].items())) or _t("none", lang)
    s = _t("leaks_warn" if res["findings"] else "leaks_ok", lang, hosts=c["console_hosts"], empty=c["empty_hosts"], dup=dup,
           orphans=c["orphans"])
    if sys.platform != "win32":
        s += _t("leaks_zombies", lang, n=c["zombies"])
    if res["stopped"]:
        by = {}
        for x in res["stopped"]:
            by[x["class"]] = by.get(x["class"], 0) + 1
        s += _t("leaks_stopped", lang, what=", ".join(f"{v} {k}" for k, v in sorted(by.items())))
    return s


def _tell(key, english, lang, **blanks):
    from pathlib import Path

    from ..core import uilang
    return uilang.tell(Path(__file__).with_name("findings_words.yaml"), key, english, lang, **blanks)


def screen_lines(res, acted=False, lang="en"):
    """The screen of `hog leaks`: the summary, each finding and what to do next, in the person's language."""
    from . import rules
    k = res["k"]
    if (k["console_hosts"]["empty"] or any(d["spare"] for d in k["duplicates"].values())) and not acted:
        nxt = _tell("next_act", "NEXT: fieldkit hog leaks --act stops the empty console hosts and the spare singletons", lang)
    elif res["findings"]:
        nxt = _tell("next_starter", "NEXT: orphans and zombies are named, never stopped: find their starter", lang)
    else:
        nxt = _tell("next_none", "NEXT: nothing to do", lang)
    return [line(res, lang), *("  " + rules.said(f) for f in res["findings"]), nxt]


def check_line(bad, lang="en"):
    if bad:
        return _tell("check_fail", "leaks check: FAIL - {why}", lang, why="; ".join(bad))
    return _tell("check_pass", "leaks check: PASS", lang)


def check_failed(res, cfg=None, lang="en"):
    """`hog leaks --check`: the enforcing check (2026-11-22). -> reasons (empty = pass): any empty console host, the
    host count over leak_console_hosts_warn, any spare singleton (pure)."""
    c = _cfg(cfg)
    k, out = res["k"], []
    h = k["console_hosts"]
    if h["empty"]:
        out.append(f"{len(h['empty'])} empty console host(s) alive: {h['empty'][:10]}" if lang == "en" else
                   _t("fail_empty", lang, n=len(h["empty"]), pids=h["empty"][:10]))
    if h["count"] > c["leak_console_hosts_warn"]:
        out.append(f"{h['count']} console hosts > leak_console_hosts_warn {c['leak_console_hosts_warn']}" if lang == "en" else
                   _t("fail_hosts", lang, n=h["count"], warn=c["leak_console_hosts_warn"]))
    for cls, d in k["duplicates"].items():
        if d["spare"]:
            out.append(f"{cls} runs {d['count']} times, spare {d['spare']}" if lang == "en" else
                       _t("fail_dup", lang, cls=cls, n=d["count"], spare=d["spare"]))
    return out
