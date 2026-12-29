# Version: 1.0.0 · updated 26-12-10-02-10
"""No note is sent and then forgotten: every unread note has an owner and an age, and past a deadline it escalates.

Owner order, 2026-12-10 (via Zero): "no message between computers or sessions may be sent and then forgotten". The
evidence: `fieldkit peers link send` stored note seq 1248 on the VAIO with "heard": false, and the L15 hook said only
"EAR NOT RUNNING", a hint nobody had to act on. Being shown a note, or a relay cursor passing its number, did not mean
anyone read it.

    ledger     one row per (note, owner) under <link home>/unread/notes.json. Channels: `net` (`fieldkit zero send`,
               which is also how sessions in the room talk) and `cable` (`fieldkit peers link send` notes in the link
               inbox). The owner of a net note is each station it expects an ack from; of a cable note, the session it
               names, else Zero (Zero dispatches notes addressed to "any" or to an agent kind).
    read       ONLY when acked or answered: a net `ack` from the owner, a net message from the owner whose ref is the
               note, or `fieldkit peers unread ack|answer ID`. A relay cursor, a hook showing it, or a listener
               storing it does NOT count.
    deadline   unread past ZERO_AFTER_MIN (15, FIELDKIT_UNREAD_ZERO_MIN): one net note to Zero naming every such
               note; past OWNER_AFTER_MIN (60, FIELDKIT_UNREAD_OWNER_MIN): one row in the owner's inbox. Each note
               escalates once per stage.
    retire     an open note whose owner station is PROVEN gone (lease lapsed twice and its process gone or its session
               archived; never another computer's station, never Zero's role or the station that holds the seat) is
               closed as `retired`.
    the seat   a note to Zero unread past ZERO_AFTER_MIN is one line for the owner (`escalate_seat`), run by the ear
               and by the comms check. 2026-12-25: Zero's session was gone, so each note to it was closed as `retired`
               within minutes and no deadline ever saw it; the ear was down as well.
    expire     owner 2026-12-23: a note still unread STALE_S (a week) after it was written is closed as `expired`,
               whoever owns it. Zero and the owner were told in its first hour; its text stays in the net or cable log.
    gates      the room hook shows a station its unread notes; `fieldkit sitrep check` fails and archive_session /
               stop_session are refused while the station has any.

    fieldkit peers unread [list] [--station S] [--all]   open notes (all owners by default), with owner and age
    fieldkit peers unread check [--station S]            exit 3 while any note is unread (past deadline or not)
    fieldkit peers unread ack ID [ID ...] [--as S]       read; `answer` = answered (ID = M-xxxx or #1234)
    fieldkit peers unread sync | escalate                take in new notes now | send the escalations now
    fieldkit peers unread clean                          close the old notes now and say how many (every sync does it too)

Plain code, no model, no network of its own: the escalation to Zero goes through the net (its own channels), the one
to the owner through `fieldkit inbox add`. Windows and Linux alike.
"""
import argparse
import json
import os
import re
import time

from ..core import heldfile, oslock
from . import link
from fieldkit.core.settings import load_yaml

ZERO_AFTER_MIN = 15
OWNER_AFTER_MIN = 60
WINDOW_S = 24 * 3600            # a note older than this when first seen is history (no flood on the first run)
KEEP_CLOSED_S = 2 * 24 * 3600   # closed rows are kept this long (past WINDOW_S, so nothing returns), then dropped; 7 days made a 32 MB ledger
SYNC_EVERY_S = 30               # the hook syncs at most this often (the ear syncs every round)
STALE_S = 7 * 24 * 3600         # owner 2026-12-23: old notes do not stay. Zero hears of a note after 15 min and the owner
                                # after 60; one still unread a week later is closed (`expired`). Counted that day: 46 open
                                # notes under 2 days old, 1 between 2 and 7 days, 4,226 older. The text stays in the net log.
SHOW = 5
TEXT_CHARS = 200
OPEN = "unread"
STATES = ("acked", "answered")
ZERO = "zero"
SUPERVISOR = "ear-supervisor"


def _minutes(env, default):
    try:
        return max(1, int(os.environ.get(env) or default))
    except ValueError:
        return default


def zero_after_s():
    return 60 * _minutes("FIELDKIT_UNREAD_ZERO_MIN", ZERO_AFTER_MIN)


def owner_after_s():
    return 60 * _minutes("FIELDKIT_UNREAD_OWNER_MIN", OWNER_AFTER_MIN)


def store_path():
    return link.home() / "unread" / "notes.json"


class _Lock:
    """One writer at a time across processes (the hook, the ear, a CLI call), held by the system for the writer: a slow
    writer keeps it, one that ended has lost it (G18.32.5, G18.122)."""

    def __init__(self, path):
        self.held = oslock.held(str(path) + ".oslock", 10)

    def __enter__(self):
        self.held.__enter__()
        return self

    def __exit__(self, *a):
        return self.held.__exit__(*a)


def load(shared=False):
    """shared=True: the cached ledger itself, only to be read."""
    try:
        from ..core import filecache                  # parsed again only when the file changed (heat emergency)
        d = filecache.load(store_path(), json.loads, shared)
        if isinstance(d, dict) and isinstance(d.get("notes"), dict):
            d.setdefault("meta", {})
            return d
    except (OSError, ValueError):
        pass
    return {"notes": {}, "meta": {}}


def save(d):
    p = store_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    heldfile.replace_quiet(tmp, p)


def _key(channel, note_id, owner):
    return f"{channel}|{note_id}|{owner}"


def owner_of(to):
    """`fieldkit zero send --to zero` addresses `zero@HOST`: that is whoever is Zero when the note is read."""
    to = str(to or "").strip()
    return ZERO if to.rsplit("@", 1)[0].lower() == ZERO else to


def _put(d, channel, note_id, owner, sender, text, ts, now, broadcast=False):
    owner = owner_of(owner)
    k = _key(channel, note_id, owner)
    if k in d["notes"] or not owner or owner == sender:
        return None
    d["notes"][k] = {"channel": channel, "id": str(note_id), "owner": owner, "from": sender or "?",
                     "text": str(text or "")[:TEXT_CHARS], "ts": float(ts if ts is not None else now),
                     "state": OPEN, "escalated": []}
    if broadcast:
        d["notes"][k]["broadcast"] = True
    return k


def register(channel, note_id, to, sender, text, ts=None, now=None):
    """Record a note for owner `to` (idempotent). -> the row key, or None (no owner, or a note to oneself)."""
    now = time.time() if now is None else now
    with _Lock(store_path()):
        d = load()
        k = _put(d, channel, note_id, to, sender, text, ts, now)
        if k:
            save(d)
    return k


def id_forms(note_id):
    """A note id as people type it: `1117`, `#1117` and `M-xxxx` all name the same row. -> the forms to match."""
    s = str(note_id).strip()
    bare = s.lstrip("#")
    return {s, bare, f"#{bare}"} if bare.isdigit() else {s}


def known(note_id, d=None):
    """-> True when some row (open or closed) carries this id in any typed form."""
    forms = id_forms(note_id)
    return any(r["id"] in forms for r in (d or load())["notes"].values())


ASKS = re.compile(r"\b(?:please|need(?:s|ed)?|needs-you|roadblock|fetch|run|fix|check|send|add)\b|\?", re.I)


def asks(text):
    """G19.555 step 5: True when a note asks for something (a request word or a question mark)."""
    return bool(ASKS.search(str(text or "")))


def _close(r, state, by, now, did):
    r.update(state=state, closed_at=now, closed_by=by or "cli")
    if state == "acked" and not did and asks(r.get("text")):
        r["asks_open"] = True                      # read is not done: a request stays tracked until an action names it
    elif did or state == "answered":
        r.pop("asks_open", None)
        if did:
            r["did"] = did


def _takes(r, state, did):
    return (r["state"] == OPEN or (state == "answered" and r["state"] == "acked")
            or bool(did and r.get("asks_open")))


def _mark(d, note_id, state, by, now, did=""):
    n = 0
    forms = id_forms(note_id)
    for r in d["notes"].values():
        if r["id"] not in forms or (by and r["owner"] != by and not _same(r["owner"], by)):
            continue
        if _takes(r, state, did):
            _close(r, state, by, now, did)
            n += 1
    return n


def mark(note_id, state="acked", by=None, now=None, did=""):
    """The note (or each note of a list, in one write) is read: `acked` or `answered`, for owner `by` (every owner when
    None). -> rows changed."""
    if state not in STATES:
        raise ValueError(f"state must be one of {STATES}")
    now = time.time() if now is None else now
    with _Lock(store_path()):
        d = load()
        n = sum(_mark(d, i, state, by, now, did) for i in ([note_id] if isinstance(note_id, str) else note_id))
        if n:
            save(d)
    return n


def asks_open(d=None, now=None):
    """-> the acked notes that ask for something and have no action named yet, oldest first, each with age_minutes."""
    now = time.time() if now is None else now
    rows = [dict(r, age_minutes=int((now - r["ts"]) // 60)) for r in (d or load())["notes"].values()
            if r.get("asks_open") and r.get("state") == "acked"]
    return sorted(rows, key=lambda r: r["ts"])


def _same(owner, station):
    """A station `claude:abcd1234@HOST` owns a note to `claude:abcd1234@HOST` or to `claude:abcd1234`."""
    a, b = str(owner), str(station)
    return a == b or a == b.rsplit("@", 1)[0] or b == a.rsplit("@", 1)[0]


# ---------------------------------------------------------------- taking notes in (incremental: offsets and numbers)

def _sync_net(d, now):
    from ..zero import net
    meta = d["meta"]
    size = net.log_size()
    off = int(meta.get("net_off", 0))
    if off > size:                                   # the log was rotated: read it again from the start
        off = 0
    for after, e in net.entries(off):
        off = after
        kind, eid, frm = e.get("kind"), e.get("id"), e.get("from")
        ts = float(e.get("ts") or now)
        if kind == "msg" and e.get("want_ack") and now - ts < WINDOW_S:
            for s in (e.get("data") or {}).get("expect") or ([e.get("to")] if e.get("to") != "*" else []):
                _put(d, "net", eid, s, frm, e.get("text", ""), ts, now, broadcast=e.get("to") == "*")
        if kind == "ack" and e.get("ref"):
            _mark(d, e["ref"], "acked", frm, now)
        if kind == "msg" and e.get("ref"):
            _mark(d, e["ref"], "answered", frm, now)
    meta["net_off"] = off


def cable_owner(item):
    from . import link_inbox
    kind, name = link_inbox.address(item)
    return str(item.get("to")).strip() if kind == "session" else ZERO


def _sync_cable(d, now):
    from . import link_inbox, link_relay
    meta = d["meta"]
    last = int(meta.get("cable_n", 0))
    paths = link_inbox.numbers()
    for n in sorted(x for x in paths if x > last):
        try:
            item = json.loads(paths[n].read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        last = n
        if item.get("kind") != "message" or link_relay.quiet(item):
            continue
        ts = link_inbox.at_epoch(item) or now
        if now - ts >= WINDOW_S:
            continue
        _put(d, "cable", f"#{n}", cable_owner(item), item.get("from_host") or "cable", item.get("text", ""), ts, now)
    meta["cable_n"] = last


RETIRED = "retired"
EXPIRED = "expired"


def gone_proof(owner, stations, now):
    """-> True only when `owner` is a station PROVEN gone: its lease lapsed twice AND its process is gone or its app
    reports it archived (zero/alive.py). Age alone never proves it; another computer's station, a role, a session
    name or an unknown station is unknown, so its notes stay (long horizon: slow is not dead)."""
    try:
        from ..zero import net
        recs = stations.get("stations", {})
        sid = next((s for s in recs if _same(owner, s)), None)
        if sid is None or ":" not in str(owner):
            return False
        rec = recs[sid]
        if rec.get("off") or net.misses(rec, now) < 2:
            return False
        return net.alive.proof(sid, rec, net.machine())[0] is True
    except Exception:  # noqa: BLE001 - an unreadable registry proves nothing
        return False


def _retire_gone(d, now, proof=None):
    """Close open rows whose owner station is proven gone (state `retired`, kept KEEP_CLOSED_S like any closed row).
    Nobody can read them, so they would otherwise sit open for ever, flood every escalation and fill the ledger
    (2026-12-13: 26,528 rows). -> rows retired."""
    from ..zero import net
    stations = net.load_stations()
    proof, zero = proof or gone_proof, current_zero()
    verdict, n = {}, 0
    with net.alive.snapshot():
        for r in d["notes"].values():
            o = r["owner"]
            if r["state"] != OPEN or o == ZERO:
                continue
            if to_the_seat(r, zero):                 # a gone Zero is the reason to tell the owner, not to close the note
                continue
            if o not in verdict:
                verdict[o] = proof(o, stations, now)
            if verdict[o]:
                r.update(state=RETIRED, closed_at=now, closed_by="station-gone")
                n += 1
    return n


def _expire_old(d, now):
    """Close every open row older than STALE_S (state `expired`). -> rows closed.

    Owner, 2026-12-23: "They're old. They shouldn't be there. We should have workflows in place to clean that up."
    4,091 open notes were addressed to stations of a computer switched off seven weeks before: no proof can ever come
    for them, so no rule closed them, and every hook call read them. The ledger is the list of what still waits for a
    reader; the note itself stays where it was written (the net log, the cable log)."""
    n = 0
    for r in d["notes"].values():
        if r["state"] == OPEN and now - float(r.get("ts") or now) >= STALE_S:
            r.update(state=EXPIRED, closed_at=now, closed_by="unread for a week")
            n += 1
    return n


def _kept(r, now):
    """An open row stays. A closed row is kept KEEP_CLOSED_S. A RETIRED row (its owner is gone: nobody will ever ack
    it) is kept only while a sync could take the same note in again, WINDOW_S from the note's own time: 16,292 retired
    rows kept two more days would hold the ledger at 10 MB, read on every hook call."""
    if r["state"] == OPEN:
        return True
    if r["state"] in (RETIRED, EXPIRED):                 # nobody will ack it: gone station, or unread for a week
        return now - float(r.get("ts") or now) < WINDOW_S
    return now - float(r.get("closed_at") or now) < KEEP_CLOSED_S


def _prune(d, now):
    d["notes"] = {k: r for k, r in d["notes"].items() if _kept(r, now)}


def sync(now=None, net_on=True, cable_on=True):
    """Take in every new net and cable note, close what was acked or answered. -> open rows after. Never raises for a
    missing net or link (a computer with no household has no cable notes)."""
    now = time.time() if now is None else now
    with _Lock(store_path()):
        d = load()
        for on, fn in ((net_on, _sync_net), (cable_on, _sync_cable)):
            if on:
                try:
                    fn(d, now)
                except Exception as e:  # noqa: BLE001 - one channel broken never hides the other
                    d["meta"][f"error_{fn.__name__}"] = f"{type(e).__name__}: {e}"[:200]
        try:
            d["meta"]["retired_last"] = _retire_gone(d, now)
        except Exception as e:  # noqa: BLE001 - retiring is housekeeping, never a failed sync
            d["meta"]["error_retire"] = f"{type(e).__name__}: {e}"[:200]
        d["meta"]["expired_last"] = _expire_old(d, now)
        _prune(d, now)
        d["meta"]["synced_at"] = now
        save(d)
    return [r for r in d["notes"].values() if r["state"] == OPEN]


def sync_if_due(now=None):
    now = time.time() if now is None else now
    if now - float(load(True)["meta"].get("synced_at") or 0) >= SYNC_EVERY_S:
        try:
            sync(now)
        except Exception:  # noqa: BLE001 - the hook never fails on the ledger
            pass


# ---------------------------------------------------------------- whose notes

def current_zero():
    try:
        from ..zero import net
        return net.zero_of(net.load_net()) or ""
    except Exception:  # noqa: BLE001
        return ""


def owns(row, station, ids=(), zero=None):
    """True when `station` (with its other names `ids`: session id, title) must read this row."""
    o = row["owner"]
    if o == ZERO:
        z = current_zero() if zero is None else zero
        return bool(z) and _same(z, station)
    if _same(o, station):
        return True
    if row["channel"] == "cable" and ids:
        from . import link_inbox
        return link_inbox.matches({"to": o}, list(ids) + [station])
    return False


def to_the_seat(r, zero):
    """Is this row a note written to Zero (the role, or the station that holds the seat), not a broadcast or a frame?"""
    if r.get("broadcast") or is_chatter(r):
        return False
    return r["owner"] == ZERO or bool(zero) and _same(r["owner"], zero)


def last_read(station, d=None):
    """-> when `station` last acked or answered a note (closed rows are kept KEEP_CLOSED_S), or 0."""
    rows = (d or load(True))["notes"].values()
    return max((float(r.get("closed_at") or 0) for r in rows
                if r["state"] in STATES and _same(r.get("closed_by"), station)), default=0)


def open_rows(station=None, ids=(), d=None, zero=None):
    d = load(True) if d is None else d                 # read only: a copy of the whole ledger cost as much as parsing it
    rows = [r for r in d["notes"].values() if r["state"] == OPEN]
    if station:
        z = current_zero() if zero is None else zero
        rows = [r for r in rows if owns(r, station, ids, z)]
    return sorted(rows, key=lambda r: r["ts"])


CHATTER = ("NET1 {", "NET1{", "LEDGER1 ")


def is_chatter(r):
    """Machine traffic (net frames, ledger rows over the cable) is no note for a person: never in a count (P54)."""
    return any(c in str(r.get("text") or "")[:40] for c in CHATTER)


def mine(sid, d=None):
    """-> this session's open notes, NEWEST first, machine chatter acked away and left out (P54)."""
    me = station_of_session(sid)
    rows = open_rows(me, (sid, sid[:8]), d=d)
    chatter = [r for r in rows if is_chatter(r)]
    for owner in {r["owner"] for r in chatter}:
        mark([r["id"] for r in chatter if r["owner"] == owner], "acked", by=owner)
    return sorted((r for r in rows if not is_chatter(r)), key=lambda r: -r["ts"])


def ack_line(rows, limit=12):
    """The paste-ready ack command for these rows (ids newest first, each id once)."""
    ids = list(dict.fromkeys(r["id"] for r in rows))[:limit]
    return "fieldkit peers unread ack " + " ".join(ids)


def blocking(rows, last_turn=None):
    """Which open rows block an ARCHIVE (idea I-72): never a broadcast, and, for another session (`last_turn` = when
    it last had a turn), never a note older than that turn. A note sent to it directly after its last turn still
    blocks, so somebody reads it. -> (blocking, stale): `stale` are the rows ENDEX acks for it."""
    block, stale = [], []
    for r in rows:
        old = last_turn is not None and r["ts"] <= last_turn
        backlog = r["owner"] == ZERO                    # Zero's own role backlog never holds an archive (I-88)
        (stale if r.get("broadcast") or old or backlog else block).append(r)
    return block, stale


def collapse(rows):
    """One line per note, not one per owner: a broadcast is a row for every station (I-88: 23,796 rows for 303 notes).
    -> [(first row, [owners])], oldest first, order kept."""
    seen = {}
    for r in rows:
        seen.setdefault((r["channel"], r["id"], r["state"]), (r, []))[1].append(r["owner"])
    return list(seen.values())


def age_min(r, now=None):
    return int(((time.time() if now is None else now) - r["ts"]) // 60)


def row_line(r, now=None):
    return f"{r['id']:<12} {age_min(r, now):>4} min  to {r['owner']}  from {r['from']}: " \
           f"{' '.join(r['text'].split())[:120]}"


ACK_HOW = "fieldkit peers unread ack ID [ID ...] (read) | fieldkit peers unread answer ID (answered)"


def station_lines(station, ids=(), now=None, limit=SHOW):
    rows = open_rows(station, ids)
    if not rows:
        return []
    lines = [f"UNREAD: {len(rows)} note(s) for you, oldest {age_min(rows[0], now)} min. A note counts as read only "
             f"when acked or answered; past {zero_after_s() // 60} min Zero is told, past {owner_after_s() // 60} min "
             f"the owner. {ACK_HOW}"]
    lines += [f"  {row_line(r, now)}" for r in rows[:limit]]
    if len(rows) > limit:
        lines.append(f"  +{len(rows) - limit} more: fieldkit peers unread list --station {station}")
    return lines


# ---------------------------------------------------------------- deadlines

def _send_zero(text):
    from ..zero import net
    z = current_zero()
    if not z:
        return False
    net.send(f"{SUPERVISOR}@{net.machine()}", text, to=z, want_ack=False)
    return True


def _owner_inbox(title, why, command):
    from ..autopilot import inbox
    inbox.add(title, why, command)
    return True


SEAT_TITLE = "Notes to Zero are not being read"       # no count in it: an open item of this title is updated, not doubled


def _owner_line(title, why, command):
    """A line the owner really sees. Since 2026-11-01 only a hardline item reaches the owner; any other kind goes to
    the agents' ledger, which Zero reads, and here it is Zero who does not read."""
    from ..autopilot import inbox
    row = inbox.add(title, why, command, kind="hardline", explain={
        "project": "Fieldkit", "plain": "The session that leads the others does not read its messages.",
        "approve_effect": "You have seen it. Nothing is moved or stopped.",
        "leave_effect": "The messages keep waiting and nothing is lost."})
    return row.get("routed") != "refused"


def _stamp(sent):
    """Mark the rows of each stage as told. Only after the line was written: a failed one is tried again."""
    with _Lock(store_path()):
        d = load()
        for stage, rs in sent.items():
            for k in {_key(r["channel"], r["id"], r["owner"]) for r in rs} & set(d["notes"]):
                if stage not in d["notes"][k]["escalated"]:
                    d["notes"][k]["escalated"].append(stage)
        save(d)


REWAKE_S = 3600


def _rewake_stage(now):
    return f"wake-{int(now // REWAKE_S)}"


def _rewake_rows(now):
    zero, stage = current_zero(), _rewake_stage(now)
    return [r for r in open_rows() if "owner" in r["escalated"] and stage not in r["escalated"] and to_the_seat(r, zero)]


def _stamp_rewake(rows, stage):
    with _Lock(store_path()):
        d = load()
        for r in rows:
            n = d["notes"].get(_key(r["channel"], r["id"], r["owner"]))
            if n:
                n["escalated"] = [e for e in n["escalated"] if not e.startswith("wake-")] + [stage]
        save(d)


def rewake_seat(now=None, notify_zero=None):
    """G19.266 W13: a note to Zero already raised to the owner keeps waking Zero, once per hour, until it is acked or
    answered. The one owner item is never written again. -> the rows woken."""
    now = time.time() if now is None else now
    rows = _rewake_rows(now)
    if not rows:
        return []
    text = (f"STILL UNREAD {len(rows)} note(s) to Zero, raised to the owner already (oldest {age_min(rows[0], now)} min, "
            f"first: {rows[0]['id']}). Read and ack them: fieldkit peers unread list")
    try:
        sent = (notify_zero or _send_zero)(text)
    except Exception:  # noqa: BLE001 - tried again next round
        return []
    if not sent:
        return []
    _stamp_rewake(rows, _rewake_stage(now))
    return rows


def escalate_seat(now=None, inbox_add=None):
    """The notes to Zero unread past ZERO_AFTER_MIN -> ONE line for the owner that covers them all, each note once.
    -> the rows told. Nothing is moved: silence alone never takes the seat."""
    now = time.time() if now is None else now
    zero = current_zero()
    rows = [r for r in open_rows() if now - r["ts"] >= zero_after_s() and "owner" not in r["escalated"]
            and to_the_seat(r, zero)]
    if not rows:
        return []
    why = (f"{len(rows)} note(s) to Zero have waited more than {zero_after_s() // 60} min with no ack and no answer "
           f"(oldest {age_min(rows[0], now)} min, first: {rows[0]['id']} from {rows[0]['from']}). The senders may think "
           "Zero knows. Read them: fieldkit peers unread list. Who holds the seat: fieldkit zero.")
    try:
        if (inbox_add or _owner_line)(SEAT_TITLE, why, "") is False:
            _seat_failed(rows, now, "inbox refused the line")
            return []
    except Exception as e:  # noqa: BLE001 - not marked, so tried again next round
        _seat_failed(rows, now, f"{type(e).__name__}: {e}")
        return []
    _stamp({"owner": rows})
    return rows


def _seat_failed(rows, now, error):
    """G19.266 W79: a failed owner write is one event line with the age of the oldest unwritten note and a count,
    so a lost wake is seen, and the next round tries again."""
    import json
    path = store_path().parent / "seat-events.jsonl"
    line = {"ts": int(now), "event": "seat-owner-write-failed", "notes": len(rows),
            "oldest_min": age_min(rows[0], now), "error": error}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
    except OSError:
        pass


def escalate(now=None, notify_zero=None, inbox_add=None):
    """Unread past a deadline -> one note to Zero, then one owner inbox row. -> {"zero": [...], "owner": [...]}.
    Notes to Zero itself go to the owner through escalate_seat.
    A stage that cannot be delivered is retried next round (the row is not marked)."""
    now = time.time() if now is None else now
    seat, zero = escalate_seat(now, inbox_add), current_zero()
    notify_zero = notify_zero or _send_zero
    rewake_seat(now, notify_zero)
    inbox_add = inbox_add or _owner_inbox
    za, oa = zero_after_s(), owner_after_s()
    with _Lock(store_path()):
        d = load()
        rows = [r for r in d["notes"].values() if r["state"] == OPEN]
        to_zero = [r for r in rows if now - r["ts"] >= za and "zero" not in r["escalated"]]
        to_owner = [r for r in rows if now - r["ts"] >= oa and "owner" not in r["escalated"]]
        to_owner = [r for r in to_owner if not to_the_seat(r, zero)]
    sent = {"zero": [], "owner": []}
    if to_zero:
        text = (f"UNREAD {len(to_zero)} note(s) past {za // 60} min, nobody acked or answered: " +
                "; ".join(f"{r['id']} to {r['owner']} ({age_min(r, now)} min)" for r in to_zero[:10]) +
                (f"; +{len(to_zero) - 10} more" if len(to_zero) > 10 else "") +
                ". Wake the owners or take the notes: fieldkit peers unread list")
        try:
            if notify_zero(text):
                sent["zero"] = to_zero
        except Exception:  # noqa: BLE001 - retried next round
            pass
    if to_owner:
        why = (f"{len(to_owner)} note(s) between the computers or sessions have waited more than {oa // 60} min with "
               f"no ack and no answer (oldest {age_min(to_owner[0], now)} min, first: {to_owner[0]['id']} to "
               f"{to_owner[0]['owner']}). Zero was told at {za // 60} min.")
        try:
            if inbox_add("Unread notes past their deadline", why, "fieldkit peers unread list"):
                sent["owner"] = to_owner
        except Exception:  # noqa: BLE001
            pass
    if sent["zero"] or sent["owner"]:
        _stamp(sent)
    return {**sent, "owner": seat + sent["owner"]}


# ---------------------------------------------------------------- gates (hook, sitrep check, archive / stop)

def station_of_session(sid, kind=None):
    from ..zero import net
    return net.hook_station(sid, kind=kind)


def hook_lines(call):
    """The room hook's lines: this station's unread notes. Never raises."""
    try:
        sid = call.get("session_id")
        if not sid:
            return []
        sync_if_due()
        from . import link_inbox
        return station_lines(station_of_session(sid, call.get("_agent_kind")), link_inbox.titles_of(call))
    except Exception:  # noqa: BLE001
        return []


def sitrep_problems(sid):
    """`fieldkit sitrep check`: one FAIL line while the session's station has unread notes (DONE protocol)."""
    if not sid:
        return []
    sync_if_due()
    me = station_of_session(sid)
    rows = mine(sid)
    if not rows:
        return []
    return [f"FAIL unread: {len(rows)} note(s) for {me} are not acked or answered (newest first, "
            f"{age_min(rows[0])} min old: {', '.join(dict.fromkeys(r['id'] for r in rows[:12]))}). "
            f"NEXT: {ack_line(rows)}"]


def finish_reason(sid):
    """The shared finish gate's shape (fieldkit/lifecycle/finishgate.py): None, or one sentence why this session may
    not finish (archive, stop, sitrep check) while its station has unread notes."""
    bad = sitrep_problems(sid)
    return bad[0][len("FAIL "):] if bad else None


GATED = ("archive_session", "stop_session")


def archive_refusal(call, records=None):
    """PreToolUse on archive_session / stop_session: -> the refusal while the target session has unread notes, else
    None. Fails CLOSED: an unreadable ledger is not proof that nothing waits."""
    name = str(call.get("tool_name") or "")
    if not name.endswith(GATED):
        return None
    try:
        target = str((call.get("tool_input") or {}).get("session_id") or "self")
        sid = call.get("session_id")
        if target != "self":
            from ..lifecycle import nested
            recs = nested.load_records() if records is None else records
            sid = (recs.get(target) or {}).get("cliSessionId") or target
        if not sid:
            return None
        me = station_of_session(sid)
        rows = open_rows(me, (sid, sid[:8]))
        if name.endswith("archive_session"):
            seen = None
            if target != "self":
                from ..lifecycle import brevity, permanence
                tp = permanence.transcript_for(sid)
                seen = brevity.last_turn(tp) if tp else None
            rows = blocking(rows, seen)[0]
    except Exception as e:  # noqa: BLE001
        return (f"REFUSED (UNREAD): the unread-note ledger could not be read ({type(e).__name__}); "
                "run `fieldkit peers unread check` first. The owner can still use the app's button.")
    if not rows:
        return None
    what = "ARCHIVE" if name.endswith("archive_session") else "STOP"
    msg = (f"{what} REFUSED (UNREAD): {len(rows)} note(s) for {me} are not acked or answered: " +
           "; ".join(f"{r['id']} from {r['from']}" for r in rows[:5]) + f". Read and answer them first: {ACK_HOW}")
    if what == "ARCHIVE":
        from ..lifecycle.archive_override import tail
        msg = tail(msg)
    return msg


# ---------------------------------------------------------------- CLI

def _w(key, **kw):
    """One line of the screen in the person's language (unread_words.yaml, G17.50); English where one is missing."""
    from pathlib import Path
    from ..core import uilang
    try:
        d = load_yaml(Path(__file__).with_name("unread_words.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        d = {}
    text = (d.get(uilang.pick()) or {}).get(key) or (d.get("en") or {}).get(key) or key
    return text.format(**kw)


def _sync_said(n_open, always, as_json):
    """-> what a sync answers. `always`: the clean verb says what it closed, even nothing."""
    m = load(True)["meta"]
    gone, old = int(m.get("retired_last") or 0), int(m.get("expired_last") or 0)
    if as_json:
        return json.dumps({"open": n_open, "closed_gone": gone, "closed_old": old})
    line = _w("unread_n", n=n_open)
    if always or gone or old:
        line += "; " + _w("closed", old=old, days=STALE_S // 86400, gone=gone)
    return line


def _ladder(ids, did, out):
    """G19.245: a read mark is no action. A note of a keeper alarm stays an open alarm unless `did` names a row or commit."""
    try:
        from ..github import alarmladder
        for i in ids:
            if alarmladder.answered(i, did, time.time()) == "bare":
                out(f"ALARM STAYS OPEN: a bare ack is no action. NEXT: fieldkit peers unread ack {i} --did G12.3")
    except Exception:  # noqa: BLE001 - an ack is never lost to the ladder
        pass


def _marked_said(a, n, unknown, out):
    out(json.dumps({"changed": n, "unknown": unknown}) if a.json else
        _w("marked_acked" if a.action == "ack" else "marked_answered", n=n)
        + (_w("no_note", ids=", ".join(unknown)) if unknown else ""))
    if not a.json:
        out("NEXT: fieldkit peers unread check")
        if a.action == "ack":
            _ladder(a.ids, a.did, out)


def _mark_cmd(ap, a, out):
    """ack, answer: mark the notes read; -> the exit code."""
    if not a.ids:
        ap.error(f"{a.action} needs at least one note id")
    n = sum(mark(i, "acked" if a.action == "ack" else "answered", by=a.as_name, did=a.did) for i in a.ids)
    d = load()
    unknown = [i for i in a.ids if not known(i, d)]          # never silent: every id that named nothing is said
    _marked_said(a, n, unknown, out)
    return 3 if unknown else (0 if n else 1)


def _asks_lines(d, out):
    pend = asks_open(d)
    if pend:
        out(_w("asks_open", n=len(pend), age=pend[0]["age_minutes"], ids=", ".join(r["id"] for r in pend[:4]))
            + f"\nNEXT: fieldkit peers unread ack {pend[0]['id']} --did ROW-OR-COMMIT")


def main(argv=None, out=print):
    ap = argparse.ArgumentParser(prog="fieldkit peers unread", description=__doc__.split("\n")[0])
    ap.add_argument("action", nargs="?", default="list", choices=["list", "check", "ack", "answer", "sync", "clean", "escalate"])
    ap.add_argument("ids", nargs="*", help="ack, answer: note ids (M-xxxx, #1234)")
    ap.add_argument("--station", help="list, check: only the notes this station owns")
    ap.add_argument("--as", dest="as_name", help="ack, answer: the owner whose copy is read (default: every owner)")
    ap.add_argument("--did", default="", help="ack: the plan row or commit you acted with; a bare ack leaves a keeper alarm open")
    ap.add_argument("--all", action="store_true", help="list: closed rows too")
    ap.add_argument("--mine", action="store_true", help="list, check: only THIS session's notes, newest first, "
                    "machine chatter left out; the ack command comes with the ids")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.action in ("ack", "answer"):
        return _mark_cmd(ap, a, out)
    if a.action == "escalate":
        sync()
        s = escalate()
        res = {k: [r["id"] for r in v] for k, v in s.items()}
        out(json.dumps(res) if a.json else _w("told", zero=len(res["zero"]), owner=len(res["owner"])))
        return 3 if res["zero"] or res["owner"] else 0
    rows_open = sync()
    if a.action in ("sync", "clean"):
        out(_sync_said(len(rows_open), a.action == "clean", a.json))
        return 0
    d = load()
    if a.mine:
        sid = os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
        rows = mine(sid) if sid else []
        if a.json:
            out(json.dumps(rows, ensure_ascii=False))
        else:
            for r in rows:
                out(row_line(r))
            out(_w("mine_n", n=len(rows)))
            if rows:
                out(f"NEXT: {ack_line(rows)}")
        return 3 if rows and a.action == "check" else 0
    rows = open_rows(a.station, d=d) if not a.all else sorted(d["notes"].values(), key=lambda r: r["ts"])
    if a.json:
        out(json.dumps(rows, ensure_ascii=False))
    else:
        for r, owners in collapse(rows):
            out(("" if r["state"] == OPEN else f"[{r['state']}] ") + row_line(r)
                + (f"  (+{len(owners) - 1} more owners)" if len(owners) > 1 else ""))
        late = [r for r in rows if r["state"] == OPEN and time.time() - r["ts"] >= zero_after_s()]
        out(_w("open_late", n=len([r for r in rows if r["state"] == OPEN]), late=len(late))
            if rows else _w("all_read"))
        if rows:
            out(f"NEXT: {ACK_HOW}")
        _asks_lines(d, out)
    if a.action == "check":
        return 3 if any(r["state"] == OPEN for r in rows) else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
