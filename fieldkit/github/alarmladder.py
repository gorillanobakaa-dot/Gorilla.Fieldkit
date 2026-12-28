"""The keeper's alarm ladder (plan row G19.229): the owner hears every alarm an AI left alone. No model in it.

An alarm of `fk kpi` goes to Zero as a note. A bare "acknowledged" changes nothing. `fieldkit zero ack ID --did
ROW-OR-COMMIT` records an action and starts the clock again; the alarm closes only when its cause is gone. An alarm whose
cause still stands `escalate_min` minutes after it was told, or after the action named, is said aloud by the alert voice
and filed on the owner's inbox screen, in numbers only (a row number is cheap to type: the cause decides, not the
words). Once per cause, then at most once an hour.
Every event is a line of alarms.jsonl; each line holds the SHA-256 of the line before, so a removed or changed line
shows (`fk kpi chain`). Windows and Linux; the diary is read from the end or line by line.

    fk kpi alarms [--hours N]   alarms raised, acted on, ignored   |   fk kpi chain   walk the diary's chain
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from pathlib import Path
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).parent
ZERO = "0" * 64
EVENTS = ("alarm", "told", "answer", "action", "owner-told", "cleared")


def config():
    return load_yaml((HERE / "alarmladder.yaml").read_text(encoding="utf-8"))


def _dir(d=None):
    if d is not None:
        return Path(d)
    from . import kpi
    return kpi.home()


def log_path(d=None):
    return _dir(d) / "alarms.jsonl"


def _tail(p):
    """The last full line of the diary as bytes (read from the end, never the whole file)."""
    try:
        with open(p, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 8192))
            lines = f.read().splitlines()
    except OSError:
        return b""
    return lines[-1] if lines else b""


def _lock(d=None):
    """The one lock of the ladder's files: every read-change-write holds it, and none holds it while speaking."""
    from ..core import oslock
    return oslock.held(_dir(d) / "ladder.lock", 10)


def _tail_file(d=None):
    return _dir(d) / "alarms.tail.json"


def _kept(d=None):
    try:
        return json.loads(_tail_file(d).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def record(event, cause, now, d=None, **fields):
    """One line on the diary, chained to the line before. -> the entry. The caller holds `_lock`. The line count and the last hash are kept in a
    second file, so a removed or changed last line, or a deleted diary, breaks `chain` (rewriting both files is not caught)."""
    p = log_path(d)
    p.parent.mkdir(parents=True, exist_ok=True)
    last = _tail(p)
    e = {"at": now, "event": event, "cause": cause, **fields,
         "prev": hashlib.sha256(last).hexdigest() if last else ZERO}
    raw = json.dumps(e, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    n = _kept(d).get("lines")
    if n is None:
        n = chain(d)["lines"]
    with open(p, "ab") as f:
        f.write(raw + b"\n")
    _tail_file(d).write_text(json.dumps({"lines": n + 1, "last": hashlib.sha256(raw).hexdigest()}), encoding="utf-8")
    return e


def _end_cut(kept, n, last_hash):
    return bool(kept) and (kept.get("lines") != n or (n and kept.get("last") != last_hash))


def chain(d=None):
    """Walk the diary. -> {"ok", "lines", "bad_line"}: bad_line is the 1-based line whose `prev` does not match the line
    before it (so a removed, changed or inserted line names the line after it); 0 when the chain holds."""
    prev, n = ZERO, 0
    try:
        with open(log_path(d), "rb") as f:
            for raw in f:
                raw = raw.rstrip(b"\r\n")
                if not raw:
                    continue
                n += 1
                try:
                    got = json.loads(raw).get("prev")
                except ValueError:
                    got = None
                if got != prev:
                    return {"ok": False, "lines": n, "bad_line": n}
                prev = hashlib.sha256(raw).hexdigest()
    except OSError:
        pass
    cut = _end_cut(_kept(d), n, prev)                  # the end was cut or changed: name the last line
    return {"ok": not cut, "lines": n, "bad_line": max(n, 1) if cut else 0}


def _state(d=None):
    try:
        return json.loads((_dir(d) / "ladder.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(st, d=None):
    p = _dir(d) / "ladder.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name("ladder.json.tmp")
    tmp.write_text(json.dumps(st), encoding="utf-8", newline="\n")
    from ..core import heldfile
    heldfile.replace_quiet(tmp, p)


def is_action(did, cfg=None):
    """True when the words name a plan row or a commit (hex with at least one digit). 'acknowledged' is neither."""
    pat = (cfg or config())["action_pattern"]
    return any(m.group(1)[0] in "Gg" or re.search(r"\d", m.group(1)) for m in re.finditer(pat, str(did or ""), re.I))


def _open(st, cause, text, now, d):
    c = st.setdefault(cause, {"told": 0})
    if c.get("open") is None:
        c.update(open=now, acted=None, escalated=None, spoke=None, told=0)      # a new episode counts its own notes
        c["episodes"] = c.get("episodes", 0) + 1
        record("alarm", cause, now, d, text=text)
        if c["episodes"] == 3:                      # 4b: the third alarm with one cause is a repair row, no model
            _file_row(cause, text, d)
    return c


def _file_row(cause, text, d):
    """The keeper files the plan row itself (state/gaps/rows), once per cause; a failed write is said on stderr."""
    try:
        from ..lifecycle import keeper
        name = "G19.229-alarm-" + re.sub(r"[^A-Za-z0-9]+", "-", str(cause)).strip("-")
        keeper.write_gap_row(name, "OPEN (an alarm raised three times with one cause, NOT started)",
                             f"{text}\n\nThis alarm opened a third time. Find the cause and repair it so it stops. "
                             "Done when the cause is gone and a test holds it.")
    except Exception as e:
        print(f"alarmladder: could not file the row for {cause}: {e}", file=sys.stderr)


def opened(cause, text, now, d=None):
    """The alarm stands: the clock starts BEFORE any note is sent, so no Zero on the net still reaches the owner."""
    with _lock(d):
        st = _state(d)
        _open(st, cause, text, now, d)
        _save(st, d)


def untold(cause, d=None):
    """True while the alarm's episode is open and no note of it went to the AI."""
    c = _state(d).get(cause) or {}
    return c.get("open") is not None and not c.get("told")


def told(cause, text, note_id, now, d=None):
    """The keeper sent the alarm note. Opens the alarm when it is new."""
    with _lock(d):
        st = _state(d)
        c = _open(st, cause, text, now, d)
        c["told"] = c.get("told", 0) + 1
        c.setdefault("notes", []).append(note_id)
        c["notes"] = c["notes"][-20:]
        record("told", cause, now, d, note=note_id)
        _save(st, d)


def answered(ref, did, now, d=None):
    """An ack of a note the keeper sent. -> "action" (the clock starts again; the alarm closes when its cause is gone),
    "bare" (nothing changes), "ended" (the cause went away before the answer: nothing is asked of the caller) or ""
    (not an alarm note)."""
    with _lock(d):
        st = _state(d)
        for cause, c in st.items():
            if ref in c.get("notes", []):
                stands = c.get("open") is not None
                ok = stands and is_action(did)
                record("action" if ok else "answer", cause, now, d, note=ref, did=str(did or "")[:200])
                if ok:
                    c["acted"] = now
                _save(st, d)
                return ("action" if ok else "bare") if stands else "ended"
    return ""


def cleared(cause, now, d=None):
    with _lock(d):
        st = _state(d)
        c = st.get(cause)
        if c and c.get("open") is not None:
            c["open"] = None
            record("cleared", cause, now, d)
            _save(st, d)


def sentence(cause_text, minutes, n_told, acted=False):
    tail = " and named an action, the cause still stands" if acted else ""
    if not n_told:
        return f"{cause_text} for {minutes} minutes, the AI could not be told{tail}"
    return f"{cause_text} for {minutes} minutes, the AI was told {n_told} {'time' if n_told == 1 else 'times'}{tail}"


def _due(c, now, cfg):
    """The minutes an open alarm has stood, when the owner is due to hear of it; else None. An action named buys
    escalate_min once more: a cause that still stands that long after it reaches the owner too."""
    if not c or c.get("open") is None:
        return None
    age = int((now - (c.get("acted") or c["open"])) // 60)
    spoke = c.get("spoke")
    if age < cfg["escalate_min"] or (spoke and now - spoke < cfg["repeat_min"] * 60):
        return None
    return int((now - c["open"]) // 60)


def _tell_owner(cause, c, words, age, now, say, inbox_add, d):
    """Say it, file it once per episode (until it is filed), write what really happened on the diary line. -> the changes
    to the episode (`escalated`, `spoke`), applied by the caller under the lock; this function never holds it."""
    out = {"spoke": now}
    try:
        spoken = say(words) != "not-spoken"
    except Exception as e:  # noqa: BLE001
        spoken = False
        words += f" (not spoken: {e})"[:80]
    filed = bool(c.get("escalated"))
    if not filed:
        try:
            did = "named an action, and the slow-down still stands after" if c.get("acted") else "and did nothing for"
            told = f"An AI was told {c['told']} times" if c.get("told") else "No AI could be told"
            inbox_add(f"An alarm was left alone by the AI: {cause}, since {time.strftime('%H:%M', time.gmtime(c['open']))} UTC",
                      words, f"{told} that work is slowing down, {did} {age} minutes.")
            out["escalated"] = now
            filed = True
        except Exception as e:  # noqa: BLE001 - the diary says it was tried and failed; the next pass tries again
            words += f" (inbox refused: {e})"[:120]
    with _lock(d):
        record("owner-told" if spoken or filed else "owner-not-told", cause, now, d, text=words, spoken=spoken, filed=filed)
    return out


def _settle(alarms, now, d, green):
    """Close the episodes whose cause is proven gone; open one for a standing alarm that has none (and was not acted on)."""
    for cause, c in _state(d).items():
        if c.get("open") is not None and cause not in alarms and (green is None or cause in green):
            cleared(cause, now, d)
    for cause, text in alarms.items():
        c = _state(d).get(cause) or {}
        if c.get("open") is None and not c.get("acted"):
            opened(cause, text, now, d)


def _on_screen(show, cause, words, now, d):
    """G19.470: the same alarm on the screen, for a person who cannot hear it. What happened goes on the diary line."""
    if not show:
        return
    try:
        seen = str(show(cause, words))
    except Exception as e:  # noqa: BLE001 - the voice and the inbox already carry it
        seen = f"not-shown: {type(e).__name__}: {str(e)[:80]}"
    with _lock(d):
        record("owner-shown" if seen == "shown" else "owner-not-shown", cause, now, d, text=words, screen=seen)


def tick(alarms, now, say, inbox_add, d=None, cfg=None, green=None, show=None):
    """One keeper pass. `alarms` = {cause: text with the numbers} of the alarms standing now. `green` = the causes proven
    gone (None: every cause not in `alarms`); an unreadable measurement ends nothing. An open one past escalate_min with no
    action is said and filed; a standing alarm with no episode (installed late, a failed write) gets one.
    -> the causes the owner was told of."""
    cfg = cfg or config()
    _settle(alarms, now, d, green)
    out = []
    for cause, text in alarms.items():
        c = _state(d).get(cause)
        age = _due(c, now, cfg)
        if age is not None:
            words = sentence(text, age, c.get("told", 0), bool(c.get("acted")))
            done = _tell_owner(cause, c, words, age, now, say, inbox_add, d)
            _on_screen(show, cause, words, now, d)
            with _lock(d):                               # reread: an action named while we spoke must survive
                st = _state(d)
                st[cause].update(done)
                _save(st, d)
            out.append(cause)
    return out


OWNER_ONLY = "An AI left the keeper's alarm unanswered; only you can tell the AI to act."


def owner_item(title, why, plain="An AI was told that work is slowing down and did nothing."):
    """File the owner's inbox item (a hard line: only this kind reaches the owner's screen). -> the item; its number
    must be there, a refusal is raised so the diary says the owner was NOT reached."""
    from ..autopilot import inbox
    r = inbox.add(title, why, kind="hardline", plain=True, what=plain, owner_only_because=OWNER_ONLY, explain={
        "project": "fieldkit", "plain": plain, "approve_effect": "Nothing changes: this is a notice about a slow-down.",
        "leave_effect": "Nothing changes: the alarm stays open and is said again within the hour."})
    if not r.get("n"):
        raise RuntimeError("inbox refused: " + str(r.get("why"))[:120])
    return r


def counts(since, d=None):
    """-> {"raised", "acted", "ignored"} for alarms raised since `since` (epoch). Read line by line."""
    episode, raised, acted = {}, set(), set()
    try:
        with open(log_path(d), "rb") as f:
            for raw in f:
                try:
                    e = json.loads(raw)
                except ValueError:
                    continue
                if e.get("at", 0) < since:
                    continue
                if e["event"] == "alarm":
                    episode[e["cause"]] = (e["cause"], e["at"])
                    raised.add(episode[e["cause"]])
                elif e["event"] == "action" and e["cause"] in episode:
                    acted.add(episode[e["cause"]])
    except OSError:
        pass
    return {"raised": len(raised), "acted": len(acted), "ignored": len(raised - acted)}


def line(since, d=None):
    c = counts(since, d)
    return f"ALARMS: {c['raised']} raised, {c['acted']} acted on, {c['ignored']} ignored"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "chain":
        r = chain()
        print(f"CHAIN {'INTACT' if r['ok'] else 'BROKEN at line ' + str(r['bad_line'])}: {r['lines']} lines")
        if not r["ok"]:
            print("NEXT: fieldkit kpi alarms")
        return 0 if r["ok"] else 3
    hours = float(argv[argv.index("--hours") + 1]) if "--hours" in argv else 24.0
    print(line(time.time() - hours * 3600))
    return 0
