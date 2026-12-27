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


def record(event, cause, now, d=None, **fields):
    """One line on the diary, chained to the line before. -> the entry."""
    p = log_path(d)
    p.parent.mkdir(parents=True, exist_ok=True)
    last = _tail(p)
    e = {"at": now, "event": event, "cause": cause, **fields,
         "prev": hashlib.sha256(last).hexdigest() if last else ZERO}
    with open(p, "ab") as f:
        f.write(json.dumps(e, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n")
    return e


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
    return {"ok": True, "lines": n, "bad_line": 0}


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


def told(cause, text, note_id, now, d=None):
    """The keeper sent the alarm note. Opens the alarm when it is new."""
    st = _state(d)
    c = st.setdefault(cause, {"told": 0})
    if c.get("open") is None:
        c.update(open=now, acted=None, escalated=None)
        record("alarm", cause, now, d, text=text)
    c["told"] = c.get("told", 0) + 1
    c.setdefault("notes", []).append(note_id)
    c["notes"] = c["notes"][-20:]
    record("told", cause, now, d, note=note_id)
    _save(st, d)


def answered(ref, did, now, d=None):
    """An ack of a note the keeper sent. -> "action" (the clock starts again; the alarm closes when its cause is gone),
    "bare" (nothing changes) or "" (not an alarm note)."""
    st = _state(d)
    for cause, c in st.items():
        if ref in c.get("notes", []):
            ok = c.get("open") is not None and is_action(did)
            record("action" if ok else "answer", cause, now, d, note=ref, did=str(did or "")[:200])
            if ok:
                c["acted"] = now
            _save(st, d)
            return "action" if ok else "bare"
    return ""


def cleared(cause, now, d=None):
    st = _state(d)
    c = st.get(cause)
    if c and c.get("open") is not None:
        c["open"] = None
        record("cleared", cause, now, d)
        _save(st, d)


def sentence(cause_text, minutes, n_told, acted=False):
    tail = " and named an action, the cause still stands" if acted else ""
    return f"{cause_text} for {minutes} minutes, the AI was told {n_told} times{tail}"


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
    """Say it, file it once per episode, write the diary line. A mute machine or a refused item never stops the rest."""
    try:
        say(words)
    except Exception as e:  # noqa: BLE001
        words += f" (not spoken: {e})"[:80]
    if not c.get("escalated"):
        try:
            did = "named an action, and the slow-down still stands after" if c.get("acted") else "and did nothing for"
            inbox_add("An alarm was left alone by the AI", words,
                      f"An AI was told {c.get('told', 0)} times that work is slowing down, {did} {age} minutes.")
        except Exception:  # noqa: BLE001 - the diary still says it was tried
            pass
        c["escalated"] = now
    c["spoke"] = now
    record("owner-told", cause, now, d, text=words)


def tick(alarms, now, say, inbox_add, d=None, cfg=None):
    """One keeper pass. `alarms` = {cause: text with the numbers} of the alarms standing now. Alarms no longer standing are
    cleared; an open one past escalate_min with no action is said and filed. -> the causes the owner was told of."""
    cfg = cfg or config()
    for cause, c in _state(d).items():
        if c.get("open") is not None and cause not in alarms:
            cleared(cause, now, d)
    st, out = _state(d), []
    for cause, text in alarms.items():
        age = _due(st.get(cause), now, cfg)
        if age is not None:
            c = st[cause]
            _tell_owner(cause, c, sentence(text, age, c.get("told", 0), bool(c.get("acted"))), age, now, say, inbox_add, d)
            out.append(cause)
    _save(st, d)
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
