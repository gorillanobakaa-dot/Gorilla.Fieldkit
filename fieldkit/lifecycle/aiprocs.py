"""Every AI session running on this machine, hidden or not, per provider, with who started it and what it cost.

Owner, 2026-12-13: "how many hidden or headless AI sessions run here, on which providers, who started them, what do
they cost" took three tools (peers link agents, agent-sessions, who) and hand work. One command, nobody woken, nothing
stopped (rule: stop only what you started, by PID):

    fieldkit sessions procs [--json] [--hours N]        (short: fk sessions procs)

One row per agent process: pid, agent, provider, KIND (headless = no terminal and no known launcher, background =
under a multiplexer or a service, visible = a terminal or the desktop app), who started it (the parent program), how
long it has run, RAM; and per provider the spend of the last N hours (default 24) from the transcripts on disk.
Plain code, no model. Windows and Linux; with no psutil the list is empty and says so.
"""
import argparse
import json
import sys
import time

AGENT_PROVIDER = {"claude": "Anthropic", "codex": "OpenAI", "gemini": "Google", "agy": "Google",
                  "antigravity": "Google", "opencode": "mixed", "gorilla-opencode": "mixed", "kiro": "Amazon"}
SOURCE_PROVIDER = {"claude-code": "Anthropic", "codex": "OpenAI", "antigravity": "Google",
                   "gorilla-opencode": "mixed", "ibm-bob": "IBM", "generic": "other"}
MULTIPLEXERS = ("tmux", "screen", "byobu", "nohup", "systemd", "init", "cron", "crond", "taskeng", "taskhostw",
                "svchost", "services", "wininit", "pm2", "supervisord", "launchd")
TERMINALS = ("explorer", "windowsterminal", "wt", "cmd", "powershell", "pwsh", "bash", "zsh", "fish", "sh",
             "conhost", "code", "claude", "electron", "antigravity")


def _agent_of(name):
    """The agent's key when this process is one: its program name is a stem of agentfind.AGENTS."""
    from ..peers import agentfind
    low = (name or "").lower().rsplit(".", 1)[0]
    for key, (stems, _v, _m) in agentfind.AGENTS.items():
        if low in {s.lower() for s in stems}:
            return key
    return ""


def kind_of(has_terminal, parent_name):
    """headless / background / visible, from the parent program and whether a terminal is attached."""
    p = (parent_name or "").lower().rsplit(".", 1)[0]
    if p in MULTIPLEXERS:
        return "background"
    if has_terminal or p in TERMINALS:
        return "visible"
    return "headless"


def scan(now=None, lister=None):
    """-> [{pid, agent, provider, kind, started_by, age_s, rss_mb, cmd}]. `lister` fakes the process list for tests:
    it returns dicts {pid, name, cmdline, terminal, parent, created, rss}."""
    now = time.time() if now is None else now
    rows = []
    for p in (lister or _live)():
        agent = _agent_of(p.get("name"))
        if not agent:
            continue
        rows.append({"pid": p["pid"], "agent": agent, "provider": AGENT_PROVIDER.get(agent, "unknown"),
                     "kind": kind_of(p.get("terminal"), p.get("parent")), "started_by": p.get("parent") or "?",
                     "age_s": max(0, int(now - (p.get("created") or now))),
                     "rss_mb": int((p.get("rss") or 0) / 1048576),
                     "cmd": " ".join(p.get("cmdline") or [])[:120]})
    return sorted(rows, key=lambda r: (r["provider"], r["agent"], r["pid"]))


def _live():
    try:
        import psutil
    except ImportError:
        return []
    out = []
    for p in psutil.process_iter(["pid", "name", "cmdline", "create_time", "memory_info"]):
        try:
            i = p.info
            if not _agent_of(i.get("name")):    # scan() drops it anyway: no parent/terminal call for the hundreds of others
                continue
            par = p.parent()
            term = bool(p.terminal()) if sys.platform != "win32" else False   # Windows: the parent program decides
            out.append({"pid": i["pid"], "name": i.get("name") or "", "cmdline": i.get("cmdline") or [],
                        "terminal": term, "parent": par.name() if par else "", "created": i.get("create_time"),
                        "rss": getattr(i.get("memory_info"), "rss", 0)})
        except Exception:  # noqa: BLE001 - a process that vanished or is not ours
            continue
    return out


def spend(hours=24, now=None, adapters=None):
    """-> ({provider: usd}, {provider: usd at most}) of calls in the last `hours`, from the session transcripts on disk;
    the second counts a model with no price at its upper bound. ({}, {}) when unreadable."""
    try:
        from datetime import datetime, timedelta, timezone
        from ..tokens import session_cost as sc
        base = datetime.fromtimestamp(now, timezone.utc) if now else datetime.now(timezone.utc)
        since = base - timedelta(hours=hours)
        out, most = {}, {}
        for ad, path in sc.touched_since(adapters or sc.adapters_for("all"), since):
            try:
                _calls, s = sc.measure(ad, path, since=since)
            except Exception:  # noqa: BLE001
                continue
            prov = SOURCE_PROVIDER.get(ad.name, ad.name)
            out[prov] = round(out.get(prov, 0.0) + s.get("usd", 0.0), 2)
            most[prov] = round(most.get(prov, 0.0) + s.get("usd_at_most", s.get("usd", 0.0)), 2)
        return out, most
    except Exception:  # noqa: BLE001
        return {}, {}


def render(rows, cost, hours, most=None):
    from ..tokens.session_cost import dollars
    if not rows:
        return ["No AI agent process runs here (or psutil is missing: pip install psutil)."]
    L = [f"{len(rows)} AI agent process(es) here; spend in the last {hours} h from transcripts on disk:"]
    by = {}
    for r in rows:
        by.setdefault(r["provider"], []).append(r)
    for prov, rs in by.items():
        kinds = {k: sum(1 for r in rs if r["kind"] == k) for k in ("headless", "background", "visible")}
        usd = cost.get(prov)
        L.append(f"  {prov}: {len(rs)} running ({kinds['headless']} headless, {kinds['background']} background, "
                 f"{kinds['visible']} visible), spend " + (dollars({"usd": usd, "usd_at_most": (most or {}).get(prov)}) if usd is not None else "not known"))
        for r in rs:
            L.append(f"    pid {r['pid']:<7} {r['agent']:<16} {r['kind']:<10} started by {r['started_by']:<14} "
                     f"{r['age_s'] // 3600}h{r['age_s'] % 3600 // 60:02d}m  {r['rss_mb']} MB")
    L.append("NEXT: stop only a session you started (`fieldkit task stop ID`); hidden desktop sessions: "
             "`fieldkit sessions hidden`.")
    return L


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit sessions procs", description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--hours", type=int, default=24, help="spend window (default 24)")
    a = ap.parse_args(argv)
    rows = scan()
    cost, most = spend(a.hours)
    if a.json:
        print(json.dumps({"processes": rows, "spend_usd": cost, "spend_usd_at_most": most, "hours": a.hours}, indent=1))
    else:
        print("\n".join(render(rows, cost, a.hours)))
    return 0
