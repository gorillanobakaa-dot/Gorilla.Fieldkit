# Version: 1.0.0 · updated 26-12-16
"""The core of `fieldkit send`: list every open session, resolve a TARGET, pick the route, deliver.

TARGET is a session id (or its first characters), a session title, an agent name or a device name. The route is
chosen from the target, never typed: same computer (antigravity bridge, Gorilla OpenCode register, Zero net), cable or
ssh (peers link). Delivery functions are passed in, so a test never touches a real session (G15.48).
"""
import json
import shutil
import sys
from pathlib import Path

AGENTS = ("claude", "antigravity", "codex", "opencode", "gorilla-opencode")
DEVICES = {"vaio": "vaio", "macbook": "macbook", "mac": "macbook", "l15": "l15"}
ALIAS_AGENT = {"agy": "antigravity", "gemini": "antigravity", "claude-code": "claude", "gorilla": "gorilla-opencode"}
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")


def _rust_rows(show_all):
    """The open sessions from `agent-sessions table --json`, or None (one log line) when the program cannot answer."""
    from ..sessioncontrol import engine
    try:
        r = engine.rust_run(["table", "--json"] + (["--all"] if show_all else []))
        if r.returncode == 0:
            return [{"id": s["id"], "agent": s["agent"], "model": s.get("model") or "", "device": "here",
                     "updated": (s["updated"] or "")[:19], "title": " ".join((s["title"] or "").split())[:70]}
                    for s in json.loads(r.stdout)["sessions"]]
    except Exception as exc:  # noqa: BLE001 - absent, old or unreadable program: one log line, then the old reader
        engine.log_fallback(f"send list_local: {type(exc).__name__}: {exc}")
    return None


def list_local(ctx=None, show_all=False):
    """Open sessions of every agent on this computer -> [{id, agent, model, device, updated, title}], newest first."""
    rows = _rust_rows(show_all) if ctx is None else None     # the Rust reader first (G17.29); the old one when it cannot
    if rows is not None:
        return rows
    from ..agentsessions import cli as asc
    from ..agentsessions.core import Ctx
    ctx = ctx or Ctx()
    found, _problems = asc.sessions_of(ctx)
    rows = []
    for _depth, s in asc.table_rows(found, show_all=show_all):
        rows.append({"id": s.sid, "agent": s.agent, "model": getattr(s, "model", "") or "",
                     "device": "here", "updated": (s.updated or "")[:19], "title": " ".join((s.title or "").split())[:70]})
    return rows


def list_devices():
    """Linked computers (cable or ssh) from the household list; [] when none is set up. Never raises."""
    try:
        from ..peers import link
        h = link.household() or {}
        return [{"id": d["name"], "agent": "*", "model": "", "device": d["name"], "updated": "",
                 "title": "linked computer (" + str(d.get("link") or "cable") + ")"}
                for d in h.get("devices") or [] if d.get("name") and d["name"] != h.get("me")]
    except Exception:  # noqa: BLE001 - a missing household list is "no linked computers", not an error
        return []


def list_all(ctx=None, show_all=False):
    return list_local(ctx, show_all) + list_devices()


def resolve(target, rows):
    """-> {"kind": device|agent|session, ...} or {"kind": "none"|"many", "why": ...}. Exact beats prefix beats title."""
    t = (target or "").strip()
    low = t.casefold()
    device_rows = {r["id"].casefold(): r["id"] for r in rows if r["agent"] == "*"}
    if low in device_rows:
        return {"kind": "device", "device": device_rows[low]}
    if low in DEVICES and DEVICES[low] in device_rows:
        return {"kind": "device", "device": device_rows[DEVICES[low]]}
    if low in DEVICES:
        return {"kind": "device", "device": DEVICES[low]}
    agent = ALIAS_AGENT.get(low, low)
    sessions = [r for r in rows if r["agent"] != "*"]
    for r in sessions:
        if r["id"] == t:
            return {"kind": "session", "session": r}
    if agent in AGENTS:
        mine = [r for r in sessions if r["agent"] == agent]
        return {"kind": "agent", "agent": agent, "latest": mine[0] if mine else None}
    pre = [r for r in sessions if r["id"].startswith(t)] if len(t) >= 4 else []
    named = [r for r in sessions if low and low in r["title"].casefold()]
    hits = pre or named
    if len(hits) == 1:
        return {"kind": "session", "session": hits[0]}
    if hits:
        return {"kind": "many", "why": f"{len(hits)} sessions match {t!r}: use the id: " + ", ".join(r["id"][:12] for r in hits[:5])}
    return {"kind": "none", "why": f"no session, agent or computer called {t!r}: fk send --list"}


def attach_text(text, attachments, images, route_native=False, dest_dir=None):
    """Put the files' paths in the text (the route has no native files). -> (text, notes). Copies to dest_dir if given."""
    notes = []
    lines = []
    for kind, files in (("image", images or []), ("file", attachments or [])):
        for f in files:
            p = Path(f)
            if not p.is_file():
                raise ValueError(f"{kind} not found: {f}")
            if dest_dir:
                Path(dest_dir).mkdir(parents=True, exist_ok=True)
                q = Path(dest_dir) / p.name
                shutil.copy2(p, q)
                p = q
            lines.append(f"[{kind}: {p.resolve()}]")
            notes.append(f"{kind} {p.name} sent as a path in the text (this route has no native {kind} upload)")
    return (text + ("\n" + "\n".join(lines) if lines else "")), notes


def deliver(route, text, deliverers, as_name=None):
    """Call the one deliverer for the route. -> {"ok", "route", "detail"}. deliverers: dict of functions (tests fake them)."""
    kind = route["kind"]
    if kind == "device":
        return deliverers["device"](route["device"], text)
    if kind == "agent":
        return deliverers[route["agent"] if route["agent"] in deliverers else "station"](route, text)
    s = route["session"]
    fn = deliverers.get(s["agent"]) or deliverers["station"]
    return fn(route, text)


def real_deliverers():
    """The existing senders, behind one shape: fn(route, text) -> {"ok": bool, "route": str, "detail": str}."""
    def antigravity(route, text):
        from ..antigravity import bridge
        s = route.get("session") or route.get("latest")
        if s:
            r = bridge.send(text, conversation=s["id"])
            how = f"antigravity bridge, conversation {s['id']}"
        else:
            r = bridge.send(text, continue_latest=True)
            how = "antigravity bridge, latest conversation"
        return {"ok": r["rc"] == 0, "route": how, "detail": r["reply"]}

    def station(route, text):
        from ..peers import peers
        s = route.get("session") or route.get("latest")
        to = s["id"] if s else route["agent"]
        r = peers.send_any(to, text)
        return {"ok": bool(r.get("ok")), "route": "same computer (peers/zero net)", "detail": r.get("error") or r.get("status") or "sent"}

    def device(dev, text):
        from .. import cli
        code = cli.main(["peers", "link", "send", "--device", dev, text])
        return {"ok": code == 0, "route": f"linked computer {dev} (cable or ssh)", "detail": f"exit {code}"}

    return {"antigravity": antigravity, "station": station, "device": device}


def read_text(text, file, stdin=None):
    """Text from the argument, else --file, else piped stdin; None when there is none."""
    if text:
        return text
    if file:
        return Path(file).read_text(encoding="utf-8")
    stdin = stdin if stdin is not None else sys.stdin
    if stdin is not None and not stdin.isatty():
        data = stdin.read()
        return data or None
    return None
