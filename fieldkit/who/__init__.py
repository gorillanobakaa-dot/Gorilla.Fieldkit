"""who: one command per question about this computer, the best admin tool behind each, a plain fallback when it is
absent. The answer comes first, in one line. Read-only (except `crashed --arm` and `record`, which only write
Fieldkit's own state/).

    fieldkit who NAME|PID                  who started this program, when and why (same as: who started NAME)
    fieldkit who started NAME|PID ...      parent chain up to the agent session, the model server's API call,
                                           autostart entries, then history (Fieldkit's journal, Sysmon, 4688);
                                           several names at once show the running ones only;
                                           NAME --at HH:MM --minutes N: its starts in that stretch of time
    fieldkit who busy [--top N] [--seconds S] [--name GLOB]
                                           what is using the processor and the disk now, and whose it is
    fieldkit who storm [--minutes 10] [--at HH:MM]
    fieldkit who asked-admin [--minutes 60]  which program asked for administrator rights, its parent and command line
                                           who started the most programs in a stretch of time, which Fieldkit loop
                                           paid for them, and which question was asked again and again
    fieldkit who crashed [NAME] [--days 7] crash records and local dumps;  --arm NAME  waits for the next crash (ProcDump)
    fieldkit who locks PATH                which programs hold PATH open (Restart Manager, then Sysinternals Handle)
    fieldkit who memory                    where the memory went: RAM, the biggest programs, local models loaded
    fieldkit who talks [PID]               which programs talk on the network, and who listens on which port
    fieldkit who record [--seconds N]      the start recorder (event-driven, months, a few MB); --cost its CPU use
    fieldkit who startup [--all] [--seen]  everything that starts with the computer; what is new since the list you
                                           accepted; Fieldkit's own entries against its own rule
    fieldkit who tools [install]           which admin programs are here, and whether their license is accepted;
                                           install puts the missing Sysinternals ones here, only under the mandate line
    fieldkit who license [accept|undo]     the Sysinternals license: accepted by your one yes on the mandate, never
                                           by a program alone; accept runs only under a mandate that carries the line
    fieldkit who setup [--write|--run] [--undo]  keep more start history: grow the Security log to 1 GB (one UAC)

Data: fieldkit/who/who.yaml (agents, model servers, watch list, crash sources, admin tools). Owner 2026-12-11 (I-63):
Zero needed about ten hand-written probes to find who loaded a 35.9 GB model; this is those probes as one command.
Exit 0 answered, 1 error, 2 bad usage, 3 nothing found or a step needs the owner.
"""
from __future__ import annotations

import argparse
import json
import sys

VERBS = ("started", "busy", "storm", "startup", "crashed", "locks", "memory", "talks", "record", "tools", "license", "setup", "asked-admin")


def _print(res, as_json, human):
    if as_json:
        print(json.dumps(res, indent=1, ensure_ascii=False, default=str))
    else:
        human(res)


def _gb(b):
    return f"{(b or 0) / 1e9:.1f} GB"


def _lent_lines(r):
    for x in r.get("lent_by") or []:
        print(f"  lent name: {x['line']}")


def _started_lines(r):
    if not r["live"]:
        print(f"{r['target']}: not running now")
    for x in r["live"]:
        print(x["line"])
        if x.get("cmd"):
            print(f"  command: {x['cmd']}")
        if x.get("api_call", None) and x["api_call"].get("log"):
            print(f"  server log: {x['api_call']['log']}")
    if r["running"] > len(r["live"]):
        print(f"  (+{r['running'] - len(r['live'])} more running)")
    for a in r.get("autostart") or []:
        print(f"  starts with the computer: {a}")
    for x in r.get("lent_by") or []:
        print(f"  lent name: {x['line']}")
    h = r.get("history")
    if h:
        for j in h["journal"][-5:]:
            s = j.get("session") or {}
            print(f"  journal {j.get('t')}: {j.get('name')}({j.get('pid')}) <- {j.get('parent')}"
                  + (f" in session \"{s.get('title') or s.get('id')}\"" if s else ""))
        for e in h["sysmon"][:5]:
            print(f"  sysmon {e.get('t')}: {e.get('image')} <- {e.get('parent')} ({(e.get('parent_cmd') or '')[:80]})")
        for e in h["audit4688"][:5]:
            print(f"  4688 {e.get('t')}: pid {e.get('pid')} <- {e.get('creator')}")
        for ln in h["journald"][-5:]:
            print(f"  journald: {ln[:160]}")
        for m in h["missing"]:
            print(f"  NOTE: {m}")
    nxt = "fieldkit who memory" if r["live"] else "fieldkit who record (so the next start is on record)"
    print(f"NEXT: {nxt}")


def _busy_lines(r):
    print(r["line"])
    print(f"  source: {r.get('source', '?')}")
    for g in r["top"]:
        owners = "; ".join(f"{o['label']} x{o['count']}" for o in g["owners"][:3])
        more = f" (+{len(g['owners']) - 3} more)" if len(g["owners"]) > 3 else ""
        print(f"  {g['cpu']:>3.0f}% CPU  read {g['read']:.1f} / write {g['write']:.1f} MB/s  {g['name']} x{g['count']}")
        print(f"      for: {owners}{more}")
        if g["cmd"]:
            print(f"      pid {g['pid']}: {g['cmd']}")
    for n in r["missing"]:
        print(f"  NOTE: {n}")
    print(f"NEXT: fieldkit who started {r['top'][0]['pid']}" if r["top"] else "NEXT: none")


def _storm(a) -> int:
    """who storm: exit 0 answered, 2 a time that is not one, 3 no source had a record."""
    from . import storm
    try:
        r = storm.storm(minutes=max(1, a.minutes), at=storm.when(a.at) if a.at else None, top=a.top)
    except ValueError as e:
        print(f"ERROR: {e}\nNEXT: fieldkit who storm --at 12:04 --minutes 10")
        return 2
    _print(r, a.json, storm.say)
    return 0 if r["total"] or r["loops"] else 3


def _running_lines(x):
    for one in x["live"]:
        print(one["line"])
        if one.get("cmd"):
            print(f"  command: {one['cmd']}")
    if x["running"] > len(x["live"]):
        print(f"  (+{x['running'] - len(x['live'])} more {x['target']} running)")


def _many_lines(r):
    found = [x for x in r["targets"] if x["live"]]
    gone = [x["target"] for x in r["targets"] if not x["live"]]
    print(f"{sum(x['running'] for x in found)} running of: {' '.join(x['target'] for x in r['targets'])}")
    for x in found:
        _running_lines(x)
    if gone:
        print(f"not running now: {' '.join(gone)}")
    print("NEXT: fieldkit who busy  (what is using the processor)" if found else
          f"NEXT: fieldkit who started {r['targets'][0]['target']}  (one name shows its history)")


def _started(a) -> int:
    """who started: one name with its history, several names as they run now, or one name in a stretch of time."""
    from . import started
    if a.at or a.minutes is not None:
        return _started_in(a)
    if len(a.target) > 1:
        r = started.answer_many(a.target)
        _print(r, a.json, _many_lines)
        return 0 if any(x["live"] for x in r["targets"]) else 3
    r = started.answer(a.target[0], with_history=not a.no_history)
    _print(r, a.json, _started_lines)
    return 0 if r["live"] or (r.get("history") or {}).get("journal") else 3


def _started_in(a) -> int:
    """who started NAME --at/--minutes: exit 0 answered, 2 not one name or not a time, 3 no record of it."""
    import time
    from . import started, storm
    try:
        if len(a.target) != 1 or a.target[0].isdigit():
            raise ValueError("a stretch of time is asked for one program name (the records of a stretch hold no pid)")
        length = max(1, storm.MINUTES if a.minutes is None else a.minutes) * 60
        start = storm.when(a.at) if a.at else time.time() - length
    except ValueError as e:
        print(f"ERROR: {e}\nNEXT: fieldkit who started git --at 12:04 --minutes 10")
        return 2
    r = started.stretch(a.target[0], start, start + length)

    def human(r):
        span = " to ".join(time.strftime("%H:%M", time.localtime(t)) for t in (r["start"], r["end"]))
        print(f"{r['target']}: started {r['total']} times from {span}")
        storm.table(print, "Who started it:", [f"{x['count']:>5}  {x['parent']}" for x in r["parents"]])
        storm.table(print, "With which command lines:", [f"{x['count']:>5}  {x['parent']} -> {x['shape']}" for x in r["shapes"]])
        print("NEXT: fieldkit who storm " + storm.stretch_words(r["start"], r["end"]))
    _print(r, a.json, human)
    return 0 if r["total"] else 3


def _asked_admin(a) -> int:
    """who asked-admin: exit 0 records were read (with or without a match), 3 nothing was read at all (not checked)."""
    from . import askedadmin
    r = askedadmin.asked(minutes=max(1, a.minutes))
    _print(r, a.json, askedadmin.say)
    return 3 if askedadmin.nothing_read(r) else 0


def _startup(a) -> int:
    """who startup: exit 0 nothing to look at, 3 a Fieldkit job starts when it should not, or the list moved."""
    from . import answers, startup
    r = startup.startup(autoruns=answers.usable("autoruns"), seen=a.seen)
    _print(r, a.json, lambda r: startup.say(r, everything=a.all))
    moved = not r["first"] and not a.seen and (r["new"] or r["changed"] or r["gone"])
    return 3 if r["findings"] or moved else 0


def _license(a) -> int:
    from . import license
    return license.main(a.action, a.json)


def _tools(a) -> int:
    """who tools: which admin programs are here; `install` puts the missing Sysinternals ones here, under the mandate."""
    from . import answers, fetch
    if a.action:
        return fetch.main(a.action, a.json)
    r = answers.tools()

    def human(r):
        for x in r["tools"]:
            print(f"  {x['tool']:<14} {x['state']:<22} answers: {x['answers']}  {x['path']}")
        for n in r["next"]:
            print(f"NEXT: {n}")
    _print(r, a.json, human)
    return 0


def _record(a) -> int:
    """who record: the recorder itself, or with --cost what it costs."""
    from . import record
    if not a.cost:
        return record.run(seconds=a.seconds)
    r = record.cost()
    _print(r, a.json, lambda r: print(f"recorder: {r['cpu_seconds_per_hour']} CPU seconds per hour over "
                                       f"{r['heartbeats']} heartbeat(s)" if r["heartbeats"] else
                                       "recorder: no heartbeat yet (it writes one per hour)"))
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] not in VERBS and not argv[0].startswith("-"):
        argv.insert(0, "started")                      # fieldkit who NAME  ==  fieldkit who started NAME
    ap = argparse.ArgumentParser(prog="fieldkit who", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="verb")
    s = sub.add_parser("started", help="who started this program, when and why")
    s.add_argument("target", nargs="+", help="program names (llama-server grep bash) or pids")
    s.add_argument("--no-history", action="store_true", help="only the live answer")
    s.add_argument("--at", default="", help="one name: its starts in a stretch that begins at 12:04 (today) or \"2026-12-25 12:04\"")
    s.add_argument("--minutes", type=int, help="one name: how long that stretch is (default 10; without --at it ends now)")
    b = sub.add_parser("busy", help="what is using the processor and the disk now, and whose it is")
    b.add_argument("--top", type=int, default=8)
    b.add_argument("--seconds", type=float, default=3.0, help="how long to measure (default 3)")
    b.add_argument("--name", default="", help="only programs matching this pattern (python*, grep)")
    sm = sub.add_parser("storm", help="who started the most programs in a stretch of time, and which question was asked again")
    sm.add_argument("--minutes", type=int, default=10, help="how long a stretch (default 10, ending now)")
    sm.add_argument("--at", default="", help="where the stretch starts: 12:04 (today) or \"2026-12-25 12:04\"")
    sm.add_argument("--top", type=int, default=12)
    aa = sub.add_parser("asked-admin", help="which program asked for administrator rights, and who started it")
    aa.add_argument("--minutes", type=int, default=60, help="how far back (default 60)")
    su = sub.add_parser("startup", help="everything that starts with the computer, and what is new since you last accepted the list")
    su.add_argument("--all", action="store_true", help="every entry, not only what is new or wrong")
    su.add_argument("--seen", action="store_true", help="remember the list as it is now")
    c = sub.add_parser("crashed", help="why a program crashed: crash records and local dumps")
    c.add_argument("name", nargs="?", default="")
    c.add_argument("--days", type=int, default=7)
    c.add_argument("--arm", action="store_true", help="wait for NAME's next crash with ProcDump (local dump)")
    lk = sub.add_parser("locks", help="who has this file or folder open")
    lk.add_argument("path")
    m = sub.add_parser("memory", help="where the memory went")
    m.add_argument("--top", type=int, default=10)
    t = sub.add_parser("talks", help="who talks on the network")
    t.add_argument("pid", nargs="?", type=int)
    rc = sub.add_parser("record", help="record program starts, event-driven (months, a few MB)")
    rc.add_argument("--seconds", type=float, help="stop after this many seconds (default: until stopped)")
    rc.add_argument("--cost", action="store_true", help="show the recorder's measured CPU cost and stop")
    tl = sub.add_parser("tools", help="which admin programs are here, and their license state")
    tl.add_argument("action", nargs="?", default="", help="install: the missing Sysinternals programs (only under the mandate line)")
    lc = sub.add_parser("license", help="the Sysinternals license: what is accepted, and by whom (your mandate or you)")
    lc.add_argument("action", nargs="?", default="", help="accept (only under the mandate line) | undo")
    st = sub.add_parser("setup", help="keep more start history: grow the Security log to 1 GB (preview by default)")
    st.add_argument("--write", action="store_true", help="write the one self-elevating script")
    st.add_argument("--run", action="store_true", help="write it, start it (one UAC prompt), read the result back")
    st.add_argument("--undo", action="store_true", help="back to the size recorded before the change")
    for p in (ap, s, b, sm, aa, su, c, lk, m, t, rc, tl, lc, st):
        p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not a.verb:
        ap.print_help()
        return 2
    from . import answers

    if a.verb == "setup":
        from . import setup
        r, code = setup.run_cmd(write=a.write, start=a.run, undo=a.undo)

        def human(r):
            print(f"{r['status'].upper()}: {r.get('why', '')}")
            if r.get("script"):
                print(f"  script: {r['script']}")
            if "now" in r:
                print(f"  Security log max size now: {r['now']} bytes; script result: {r.get('result')}")
            nxt = {"preview": "fieldkit who setup --run   (one UAC prompt; --undo goes back)",
                   "written": f"powershell -File \"{r.get('script')}\"   (one UAC prompt)",
                   "verified": "fieldkit who started NAME   (history now keeps days)"}.get(r["status"], "nothing to do")
            print(f"NEXT: {'nothing to do' if r.get('done') else nxt}")
        _print(r, a.json, human)
        return code

    if a.verb == "busy":
        from . import busy
        r = busy.busy(top=a.top, seconds=a.seconds, pattern=a.name)
        _print(r, a.json, _busy_lines)
        return 3 if a.name and not r["top"] else 0
    own = {"started": _started, "storm": _storm, "startup": _startup, "asked-admin": _asked_admin, "record": _record, "license": _license, "tools": _tools}  # print their own answer
    if a.verb in own:
        return own[a.verb](a)
    if a.verb == "crashed":
        if a.arm:
            if not a.name:
                print("ERROR: --arm needs a program name\nNEXT: fieldkit who crashed explorer.exe --arm")
                return 2
            r = answers.arm(a.name)
            _print(r, a.json, lambda r: print(("ARMED: " if r["armed"] else "NOT ARMED: ") + r["why"]))
            return 0 if r["armed"] else 3
        r = answers.crashed(a.name, a.days)

        def human(r):
            print(f"{len(r['records'])} crash record(s), {len(r['dumps'])} dump(s)" + (f" for {r['name']}" if r["name"] else ""))
            for e in r["records"][:15]:
                print(f"  {e.get('t', '')} {e.get('source')} {e.get('id', '')}: {(e.get('text') or '')[:200]}")
            for d in r["dumps"]:
                print(f"  dump: {d}")
            for n in r["missing"]:
                print(f"  NOTE: {n}")
            print("NEXT: " + ("open the dump in WinDbg, or fieldkit who started NAME" if r["dumps"] else
                              f"fieldkit who crashed {r['name'] or 'NAME'} --arm"))
        _print(r, a.json, human)
        return 0 if r["records"] or r["dumps"] else 3
    if a.verb == "locks":
        r = answers.locks(a.path)

        def human(r):
            if not r["holders"] and not r["handle"]:
                print(f"nothing holds {r['path']} open")
            for h in r["holders"]:
                print(f"  {h.get('name')}({h.get('pid')}) {' '.join(h.get('how') or [])}")
            for ln in r["handle"]:
                print(f"  handle: {ln.strip()}")
            for n in r["missing"]:
                print(f"  NOTE: {n}")
            print("NEXT: " + ("close that program, or fieldkit who started PID" if r["holders"] or r["handle"]
                              else "fieldkit size recycle PATH"))
        _print(r, a.json, human)
        return 0
    if a.verb == "memory":
        r = answers.memory(a.top)

        def human(r):
            print(r["line"])
            print(f"  source: {r.get('source', '?')}")
            for g in r["top"]:
                print(f"  {_gb(g['bytes']):>8}  {g['name']} x{g['count']} (biggest pid {g['biggest_pid']})")
            for mo in r["models"]:
                print(f"  model {mo['server']}: {mo['model']} {_gb(mo['bytes'])}")
            print(r["fieldkit"]["line"])                      # G19.521: megabytes and programs, not a share of this computer
            for g in r["fieldkit"]["rows"]:
                print(f"  {g['mb']:>7.0f} MB  {g['count']:>3} program(s)  {g['group']}")
            if r["fieldkit"]["budget_line"]:
                print(r["fieldkit"]["budget_line"])
            for g in r["fieldkit"]["largest"] if r["fieldkit"]["over_mb"] else []:
                print(f"  {g['mb']:>7.0f} MB  pid {g['pid']}  {g['name']}  {g['cmd']}")
            print(f"NEXT: fieldkit who started {r['top'][0]['biggest_pid']}" if r["top"] else "NEXT: none")
        _print(r, a.json, human)
        return 0
    if a.verb == "talks":
        r = answers.talks(a.pid)

        def human(r):
            if r.get("error"):
                print(f"ERROR: {r['error']}")
            for x in r["talkers"]:
                print(f"  {x['name']}({x['pid']}): {x['connections']} connection(s) to {', '.join(x['remotes'][:4])}")
            for x in r["listening"][:20]:
                print(f"  listens: {x['name']}({x['pid']}) on {x['ip']}:{x['port']}")
            print("NEXT: fieldkit who started PID  (who started a talker)")
        _print(r, a.json, human)
        return 1 if r.get("error") else 0
    return 2
