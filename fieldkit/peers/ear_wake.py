"""The ear supervisor (P28 A, owner 2026-11-16: "a day was lost waiting on idle sessions").

A note addressed to one station waits in the net log until that station's ear reads it. When the ear is not running
(the session is idle, its background command ended, or it never started one), nothing wakes the session: the note
waits for the owner to notice. This supervisor finds every such note older than WAKE_AGE_S and writes ONE net note to
Zero per note: `WAKE <host session or station> <note id>`. Zero is the only session with the desktop app's
send_message tool; Zero's own ear returns the WAKE line and Zero relays it (skill fieldkit-net, rule "WAKE").

No model, no daemon of its own: it runs inside the `relay listen --follow` loop (every WAKE_EVERY_S) and from the hog
5-minute watch, so it works while any ear or the schedule runs. Idempotent: a note is woken once (state in
<link home>/ears/woken.json).

    fieldkit peers link relay wake [--json]       find and send the wakes now; exit 3 when it sent any
"""
import json
import time

from . import link
from ..core import heldfile

WAKE_AGE_S = 20
WAKE_EVERY_S = 10
DEAF_WARN = 1          # deaf stations with a waiting note before `zero check` / `hog check` say WARN
KEEP_IDS = 2000
TAIL_BYTES = 4 << 20   # G11.38: read at most the last 4 MB of the net log (a 127 MB log made every ear 570 MB)
MAX_AGE_S = 86400   # older notes are history, not a wake (no flood on the first run)
WAKE_WINDOW_S = 600     # I-58 (2026-12-10 17:51: 100+ identical WAKE notes in one burst): one wake per session per window
EARLY_WAKES = 3         # G19.275 W98: a note new to the session wakes at once, at most this many times inside one window
MAX_WAKES_PER_RUN = 5   # and never more than this many sessions woken in one pass


def woken_path():
    return link.home() / "ears" / "woken.json"


def load_woken():
    try:
        d = json.loads(woken_path().read_text(encoding="utf-8"))
        return set(d) if isinstance(d, list) else set()
    except (OSError, ValueError):
        return set()


def save_woken(ids):
    p = woken_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(ids)[-KEEP_IDS:]), encoding="utf-8")
    heldfile.replace_quiet(tmp, p)


def _ripe(waited, age, max_age):
    """A note is ripe when it has waited `age` s and is not older than `max_age` (None: no limit)."""
    return waited >= age and (max_age is None or waited <= max_age)


def waiting(stations, ears, entries, zero, now, woken=frozenset(), age=WAKE_AGE_S, traffic=("msg",), max_age=MAX_AGE_S):
    """Pure. -> [{station, host_session, id, at}] for every note addressed to ONE station (not a broadcast) that the
    station's ear has not read, older than `age` s, not yet woken. `stations`: {sid: rec} (net-stations.json);
    `ears`: {sid: {"state": running|stopped|never, "heard": offset}}; `entries`: [(offset_after_line, entry)].
    Zero itself is never woken through Zero; an OFF or ended station is skipped."""
    targets = {sid: (ears.get(sid) or {}).get("heard") for sid, rec in stations.items()
               if sid != zero and not rec.get("off") and (ears.get(sid) or {}).get("state") != "running"}
    if not targets:
        return []
    # Read a non-rewindable log once. Keep only eligible IDs and their first timestamp.
    pending = {}
    seen = set(woken)
    for off, e in entries:
        sid = e.get("to")
        if not isinstance(sid, str) or sid not in targets or e.get("from") == sid or e.get("kind") not in traffic:
            continue
        heard = targets[sid]
        if heard is not None and off <= int(heard):
            continue
        waited = now - float(e.get("ts") or now)
        if not _ripe(waited, age, max_age) or e.get("id") in seen:
            continue
        pending.setdefault(sid, {}).setdefault(e.get("id"), e.get("at", ""))

    # The wake cap makes the old station order, file order and global ID priority observable.
    out = []
    for sid in sorted(pending):
        rec = stations[sid]
        host = rec.get("host_session") or rec.get("session") or ""
        for eid, at in pending[sid].items():
            if eid not in seen:
                seen.add(eid)
                out.append({"station": sid, "host_session": host, "id": eid, "at": at})
    return out


def wake_text(w):
    more = int(w.get("more") or 0)
    return f"WAKE {w['host_session'] or w['station']} {w['id']}" + (f" (+{more} more notes)" if more else "")


def is_wake(e):
    """A WAKE line of the ear supervisor: shown to the station it is addressed to (Zero) and to nobody else (I-58)."""
    return str(e.get("from") or "").startswith("ear-supervisor@") and str(e.get("text") or "").startswith("WAKE ")


def deaf_waiting(items):
    """-> sorted stations that have at least one waiting note (the WARN count of zero check / hog check)."""
    return sorted({w["station"] for w in items})


def scan(now=None):
    """Read the live net. -> (zero station, waiting items). Never raises (a supervisor must not die on a torn file)."""
    from ..zero import net
    from . import link_relay
    now = time.time() if now is None else now
    try:
        n = net.load_net()
        zero = net.zero_of(n)
        st = net.load_stations()["stations"]
        machine = net.machine()
        gone = net.gone_stations(st, now)                 # a session whose process is gone has no ear and cannot be woken
        st = {s: r for s, r in st.items() if s not in gone}
        ears = {sid: link_relay.ear_state(sid) for sid in st if net.machine_of(sid) in (None, "", machine)}
        st = {s: r for s, r in st.items() if s in ears}
        since = min([int(e["heard"]) for e in ears.values() if e.get("heard") is not None] or [0])
        # notes older than MAX_AGE_S never wake: skip them by byte offset instead of parsing the whole history
        # G19.313: only the first run (no woken file yet) skips history; later an unread old note still wakes once
        first = not woken_path().exists()
        if first:
            since = max(since, net.offset_since(now - MAX_AGE_S))
        rows = net.iter_entries(min(since, net.log_size()), max_bytes=TAIL_BYTES)
        return zero, waiting(st, ears, rows, zero, now, load_woken(), max_age=MAX_AGE_S if first else None)
    except Exception as e:  # noqa: BLE001
        _say_scan_failed(e)
        return None, []


def _say_scan_failed(exc):
    """G19.313 W165: a failed scan is written to the ear log, so `nothing waiting` is never a silent guess."""
    global last_scan_error
    last_scan_error = f"{type(exc).__name__}: {exc}"
    try:
        p = woken_path().parent / "scan.log"
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} ear scan FAILED: {last_scan_error}\n")
    except OSError:
        pass


last_scan_error = None


def rate_path():
    return woken_path().parent / "wake-rate.json"


def load_rate():
    try:
        d = json.loads(rate_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_rate(d):
    p = rate_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, sort_keys=True), encoding="utf-8")
    heldfile.replace_quiet(tmp, p)


def _early(r, ids):
    """G19.275 W98: inside the window, the ids of notes the session was not woken for, while the early wakes are not
    used up. -> the new ids to wake for (empty: hold it)."""
    new = [i for i in ids if i not in (r.get("ids") or [])]
    if len(ids) > EARLY_WAKES:      # a burst is a flood, not a new note: it stays folded into the window's wake
        return []
    return new if int(r.get("early") or 0) < EARLY_WAKES else []


def _count(r, key, by=1):
    r[key] = int(r.get(key) or 0) + by


def _book(r, now, ok, new, notes):
    """Write one decision into the session's rate record: a wake sent (in the window or early) or a wake held."""
    if not (ok or new):
        _count(r, "suppressed", int(notes))
        return
    _count(r, "sent")
    if ok:
        r.update(last=now)
        r.pop("early", None)
        if new and len(new) <= EARLY_WAKES:     # remember a small group's ids so a repeat of them stays held
            r["ids"] = new
        else:
            r.pop("ids", None)
        return
    _count(r, "early")
    r["ids"] = (list(r.get("ids") or []) + new)[-50:]


def allow(target, now=None, notes=1, rate=None, window=WAKE_WINDOW_S, ids=()):
    """The rate limit with its counter (I-58): -> True when `target` may be woken now; counts every wake sent, every
    note folded into an earlier wake ("suppressed") and every wake held ("held"). A note whose id the session was not
    woken for wakes at once (G19.275 W98), at most EARLY_WAKES times a window; a repeat of a woken note stays held.
    `rate` (the loaded file) is updated in place when given; else the file is read and written here."""
    now = time.time() if now is None else now
    own = rate is None
    rate = load_rate() if own else rate
    r = rate.setdefault(target, {"last": 0, "sent": 0, "suppressed": 0})
    ids = [i for i in ids if i]
    ok = now - float(r.get("last") or 0) >= window
    new = ids if ok else _early(r, ids)
    _book(r, now, ok, new, notes)
    if own:
        save_rate(rate)
    return ok or bool(new)


def group(items):
    """-> [(target, [items])] in first-seen order: every waiting note of one session is one wake."""
    out = {}
    for w in items:
        out.setdefault(w["host_session"] or w["station"], []).append(w)
    return list(out.items())


def _count_held(rate, target, notes, sent):
    """A wake held by the per-pass cap is counted here; one held by the window was counted in allow."""
    if sent >= MAX_WAKES_PER_RUN:
        r = rate.setdefault(target, {"last": 0, "sent": 0, "suppressed": 0})
        r["suppressed"] = int(r.get("suppressed") or 0) + notes


def run(now=None, send=None):
    """Find the waiting notes and write ONE WAKE note to Zero per session per WAKE_WINDOW_S, at most MAX_WAKES_PER_RUN
    per pass (I-58). A note is marked woken only once its wake is sent; one held by the cap, the rate limit or the cost guard waits for the next pass. -> the wakes sent (the first note of each
    session, with "more" = the other notes it covers)."""
    from ..zero import net
    now = time.time() if now is None else now
    zero, items = scan(now)
    if not zero or not items:
        return []
    send = send or (lambda text: net.append("msg", "ear-supervisor@" + net.machine(), to=zero, text=text))
    from ..lifecycle import costguard
    done, rate, sent = load_woken(), load_rate(), []
    for target, ws in group(items):
        # G19.313: a note is marked woken only when its wake was sent; held ones wait for the next pass
        if len(sent) >= MAX_WAKES_PER_RUN or not allow(target, now, len(ws), rate, ids=[x["id"] for x in ws]):
            _count_held(rate, target, len(ws), len(sent))
            continue
        w = ws[0] if len(ws) == 1 else dict(ws[0], more=len(ws) - 1)
        if not costguard.guard(target, f"Read net note {w['id']} to {target} and do what it asks.")["allow"]:
            continue                                  # G11.40: a cold or oversized session is not woken
        send(wake_text(w))
        sent.append(w)
        done.update(x["id"] for x in ws)
    save_woken(done)
    save_rate(rate)
    return sent


def main(as_json=False):
    items = run()
    if as_json:
        print(json.dumps({"woken": items}))
    elif items:
        for w in items:
            print(f"WAKE SENT to Zero: {wake_text(w)} (note from {w['at']})")
    else:
        print("EARS: no note waits on a deaf station")
    print("NEXT: Zero relays each WAKE with send_message to the host session named" if items else
          "NEXT: nothing to do")
    return 3 if items else 0


def hog_findings(items=None):
    """The hog's row (fieldkit hog check, live pass): deaf stations with a note waiting > WAKE_AGE_S -> WARN."""
    from ..hog import rules
    items = scan()[1] if items is None else items
    deaf = deaf_waiting(items)
    if len(deaf) < DEAF_WARN:
        return []
    return [rules._f("ears", "warn", f"{len(deaf)} deaf station(s) with a waiting note ({', '.join(deaf)}): "
                     "Zero relays the WAKE lines", {"stations": deaf, "notes": len(items)})]
