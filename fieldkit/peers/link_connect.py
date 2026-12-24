# Version: 1.0.0 · updated 26-12-09-20-00
"""The connect workflow: two computers joined, nothing left for a person to check (plan G9.16).

    fieldkit peers link connect [--device NAME] [--json]

Steps, each skipped when already true, each one row; the last line is the evidence:
  1 paired      the household file and the key exist
  2 listener    the peer answers a hello (so its `peers link serve` runs) and this computer listens too
  3 keepalive   both ends report their keep-alive; a missing one is installed here (Linux; Windows: the mandate
                prerequisite link-keepalive-windows says what to run) and named for the other end
  4 note out    a test note to "any" over the cable, stored there
  5 note back   the peer is asked (verb `echo`) to send its own test note here; it must arrive within 20 s
  SSH-only devices (household.yaml path: ssh) get step 4 over SSH and no listener steps.

    CONNECTED l15<->vaio: paired ok; listener both ends; keepalive both ends; note #N out heard; note #M back (3.2 s)

Exit 0 when every step passed, 3 when one failed (the row says which and the next command). No model is asked.
"""
import json
import time

from . import link, link_inbox


def _row(rows, name, ok, detail):
    rows.append({"step": name, "ok": bool(ok), "detail": str(detail)})
    return ok


def wait_for(token, since, timeout=20, sleep=time.sleep, now=time.time):
    """-> the note number of the first note after `since` that carries `token`, or 0."""
    end = now() + timeout
    while True:
        for n, p in sorted(link_inbox.numbers().items()):
            if n > since and token in str(link_inbox._read_json(p, {}).get("text", "")):
                return n
        if now() >= end:
            return 0
        sleep(1)


def run(device=None, call=None, wait=wait_for, keepalive=None):
    call = call or link.call
    rows, t0 = [], time.time()
    token = f"connect-test-{link.secrets.token_hex(3)}"
    h, k = link.household(), link.key()
    if not _row(rows, "paired", bool(h and k), "household and key present" if h and k else
                "not paired: fieldkit peers link setup --first (or --join)"):
        return finish(rows, t0, device or "?")
    try:
        peer = link.device_named(h, device)["name"]
    except (ValueError, KeyError, TypeError):
        peer = device or "peer"
    hello = call({"verb": "hello"}, timeout=10, device=device)
    _row(rows, "listener", hello.get("ok"),
         f"{peer} answered ({hello.get('host')})" if hello.get("ok") else
         f"{peer} did not answer: {hello.get('error')}; NEXT: fieldkit peers link heal")
    if hello.get("ok"):
        ka = hello.get("keepalive") or {}
        mine = keepalive() if keepalive else _my_keepalive()
        there = {True: "ok", None: "unknown (its link code is older: update it)"}.get(
            ka.get("ok"), "MISSING " + ", ".join(ka.get("missing", [])))
        _row(rows, "keepalive", mine.get("ok") and ka.get("ok") is True,
             f"here {'ok' if mine.get('ok') else 'MISSING ' + ', '.join(mine.get('missing', []))}; "
             f"there {there}"
             + ("" if mine.get("ok") else "; NEXT: fieldkit peers link keepalive install"))
        before = max(link_inbox.numbers() or [0])
        out = call({"verb": "message", "text": f"connect test from here {token}", "to": "any"}, device=device)
        _row(rows, "note out", out.get("ok"), f"stored there as #{out.get('stored')}"
             + (f"; {out.get('heard_why')}" if out.get("heard_why") else "") if out.get("ok") else out.get("error"))
        if out.get("ok"):
            ask = call({"verb": "echo", "token": token}, timeout=15, device=device)
            got = wait(token + "-back", before, 20) if ask.get("ok") else 0
            _row(rows, "note back", got, f"arrived here as #{got}" if got else
                 (ask.get("error") or "no note came back in 20 s (the peer's code may be older: update it)"))
    return finish(rows, t0, peer)


def _my_keepalive():
    try:
        from . import link_keepalive
        return link_keepalive.summary(link_keepalive.status())
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "missing": [f"{type(e).__name__}"]}


def finish(rows, t0, peer):
    ok = all(r["ok"] for r in rows)
    ev = (f"CONNECTED {peer}: " + "; ".join(f"{r['step']} ok" for r in rows) + f" ({time.time() - t0:.1f} s)") if ok \
        else "NOT CONNECTED " + peer + ": " + "; ".join(f"{r['step']}: {r['detail']}" for r in rows if not r["ok"])
    return {"ok": ok, "rows": rows, "evidence": ev}


def cli(a, out=print):
    r = run(a.device)
    if a.json:
        out(json.dumps(r, ensure_ascii=False))
    else:
        out("\n".join(f"  {'ok  ' if x['ok'] else 'FAIL'} {x['step']:<10} {x['detail']}" for x in r["rows"]))
        out(r["evidence"])
    return 0 if r["ok"] else 3


def echo_back(req, send=None):
    """The peer side of `connect`: send a note here carrying the token, from a thread so the answer is quick."""
    token = str(req.get("token") or "")[:64]
    if not token.startswith("connect-test-"):
        return {"ok": False, "error": "echo answers connect tests only"}
    import threading
    send = send or link.call
    threading.Thread(target=lambda: send({"verb": "message", "to": "any", "text": f"connect test back {token}-back"},
                                         timeout=15), daemon=True).start()
    return {"ok": True, "queued": True}
