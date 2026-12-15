"""Session control on linked computers. No second transport: the peer cable first (the signed listener verbs
session-list and session-act, fieldkit/peers/link.py), SSH second (the same command run there). Without Fieldkit
nothing here reaches a peer: the Toolbox copy then works on this computer only and says so."""
from __future__ import annotations

import json

from . import engine


def answer(req):
    """The listener's side: run the request here. The ids are named by the asker; force_zero is never honoured here."""
    op = req.get("verb")
    try:
        rows, problems = engine.read_local(days=int(req.get("days") or 7))
        if op == "session-list":
            return {"ok": True, "rows": [{k: v for k, v in r.items() if k != "pids"} for r in rows],
                    "problems": problems}
        action = str(req.get("action") or "")
        if action not in engine.ACTIONS:
            return {"ok": False, "error": f"unknown action {action!r}"}
        picked, unknown = engine.match(rows, [str(i) for i in req.get("ids") or []])
        return {"ok": True, "results": [engine.act(action, r) for r in picked], "unknown": unknown}
    except Exception as exc:  # noqa: BLE001 - the listener must answer, not crash
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def peers():
    """-> the names of the linked computers (this one excluded); [] when nothing is paired or Fieldkit is absent."""
    try:
        from fieldkit.peers import link
        h = link.household()
        return [d["name"] for d in link.others(h)] if h else []
    except Exception:  # noqa: BLE001
        return []


def cable_call(peer, payload):
    from fieldkit.peers import link
    return link.call(payload, timeout=60, device=peer)


def ssh_call(peer, payload):
    """The SSH route: run the same command on the peer. -> the same dict a cable answer would be."""
    from fieldkit.peers import link_ssh
    kind, target = link_ssh.route(peer)
    if kind != "ssh":
        return {"ok": False, "error": "not an SSH device"}
    row, mac = target
    cmd = "fieldkit agent-sessions control " + ("list" if payload["verb"] == "session-list" else
                                                payload["action"] + " " + " ".join(payload.get("ids") or [])) + " --json"
    code, out = link_ssh._run(mac, link_ssh._address(mac), cmd)
    try:
        data = json.loads(out)
    except ValueError:
        return {"ok": False, "error": f"the SSH answer was not JSON (exit {code}): {out[:120]}"}
    return {"ok": True, **data}


def ask(peer, payload, cable=None, ssh=None):
    """Cable first, SSH second. -> {"ok", ...}; a machine that cannot be reached is an answer, not an exception."""
    cable, ssh = cable or cable_call, ssh or ssh_call
    try:
        r = cable(peer, payload)
    except Exception as exc:  # noqa: BLE001
        r = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    if r.get("ok"):
        return r
    try:
        s = ssh(peer, payload)
    except Exception as exc:  # noqa: BLE001
        s = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    return s if s.get("ok") else {"ok": False, "error": f"cable: {r.get('error')}; ssh: {s.get('error')}"}


def remote_rows(targets, days=7, ask_fn=None):
    """-> (rows, problems): every reachable target's rows with its machine name; an unreachable one is one row."""
    rows, problems = [], []
    for peer in targets:
        r = (ask_fn or ask)(peer, {"verb": "session-list", "days": days})
        if r.get("ok"):
            rows.extend(dict(x, remote=peer, pids=[]) for x in r.get("rows") or [])
            problems.extend(r.get("problems") or [])
        else:
            rows.append({"agent": "-", "machine": peer, "name": f"cannot be reached: {r.get('error')}", "project": "",
                         "path": "", "conversation": "", "session": "", "provider": "", "state": "unreachable",
                         "visible": False, "age": "", "pids": [], "remote": peer})
    return rows, problems


def act_remote(peer, action, ids, ask_fn=None):
    r = (ask_fn or ask)(peer, {"verb": "session-act", "action": action, "ids": list(ids)})
    if not r.get("ok"):
        return [{"id": i, "machine": peer, "action": action, "ok": False, "how": "remote", "detail": r.get("error")}
                for i in ids]
    return [dict(x, machine=x.get("machine") or peer) for x in r.get("results") or []] + \
           [{"id": i, "machine": peer, "action": action, "ok": False, "how": "none", "detail": "no such session there"}
            for i in r.get("unknown") or []]
