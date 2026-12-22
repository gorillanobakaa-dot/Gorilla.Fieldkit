"""No archive without a report the owner saw (owner, 2026-11-25: a session ran the DONE protocol and archived itself
without ever showing a report).

archive_session (self or an id) is refused unless the target session has a sitrep that passes `fieldkit sitrep check`,
written after its last code change and inside its current turn, AND its last chat message shows it. `fieldkit sitrep
check` records its result under state/lifecycle/sitrep/<session id>.json; a last message that is itself a passing
report counts too (a session past the ROTATE line cannot run commands outside the handover). Fails CLOSED.

For ANOTHER session (G11.34) a fresh clean ENDEX record also counts (lifecycle/brevity.py record_verdict: the
permanence check of its worktrees passed in the last minutes and it had no turn since), so Zero need not wake it just
to have a report shown. Self-archive keeps the report rule.

The OWNER'S OWN ORDER counts too (owner, 2026-12-13: "archive all" was refused three times because the targets had
never printed a report, and the owner archived by hand): when the person's last typed message in the archiving
session's current turn orders an archive (arhiv*/archiv*, not a question, not negated), the archive passes and the
order is logged in owner-orders.jsonl. The finish gate (unpushed work, a stale job state) still applies first.

G8.7 (owner 2026-12-16): the archiving session's own checked report lets it archive ANOTHER session only when that
session is finished: the finish gate runs on the target first (before, the report skipped it). Unpushed work is
refused by the separate permanence hook (lifecycle/permanence.py archive_refusal).
"""
import hashlib
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from .. import sitrep
from ..core.settings import state_root
from . import nested, permanence

HOW = ("Do this, in order: `python -m fieldkit sitrep template --lang ro > SITREP.md`, fill it in, `python -m "
       "fieldkit sitrep check SITREP.md` until it passes, then print the report in chat as your last message and "
       "archive again in the same turn. If commands are blocked, print the filled report itself as your last "
       "message. The owner can still archive with the app's button.")
#: an edit under these is bookkeeping (the report, the Board row, scratch, memory), not a code change
BOOKKEEPING = re.compile(r"(^|/)(state|temp|tmp|scratchpad|memory)/", re.I)


def _dir():
    return state_root(Path(__file__).resolve().parents[2]) / "state" / "lifecycle" / "sitrep"


def _file(sid):
    return _dir() / (re.sub(r"[^0-9A-Za-z_-]", "_", str(sid)) + ".json")


def session_id(given=None):
    """The session a `sitrep check` belongs to: --session (an id or a transcript path), else this Claude session."""
    if given:
        return Path(str(given)).stem
    return os.environ.get("CLAUDE_CODE_SESSION_ID") or None


def headline(text):
    items = sitrep.parse(text).get("sections", {}).get("One line") or []
    return items[0] if items else ""


def record(sid, text, ok, lang="en", file="", now=None):
    """Keep the latest check of this session (a later failing check replaces an earlier pass). -> the record path."""
    f = _file(sid)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"session": sid, "at": time.time() if now is None else now, "ok": bool(ok),
                             "headline": headline(text), "text": text, "lang": lang, "file": str(file),
                             "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()},
                            ensure_ascii=False, indent=1), encoding="utf-8")
    return f


def _stamp(d):
    try:
        return datetime.fromisoformat(str(d["timestamp"]).replace("Z", "+00:00")).timestamp()
    except (KeyError, ValueError):
        return None


def _changes_code(block):
    ti = block.get("input") or {}
    if block.get("name") in permanence.EDIT_TOOLS:
        fp = str(ti.get("file_path") or ti.get("notebook_path") or "").replace("\\", "/")
        return not (BOOKKEEPING.search(fp) or fp.endswith("SITREP.md"))
    return block.get("name") in ("Bash", "PowerShell") and bool(permanence.GIT_WORDS.search(str(ti.get("command") or "")))


def _injected(content):
    """True for a user-role line the app or a hook wrote, not a person: the summary that starts a compacted session and
    system reminders. They are no new turn, so a report shown before them still counts (the drain session 56ee4b59
    could never archive after a compaction, 2026-12-12)."""
    if isinstance(content, list):
        content = " ".join(b.get("text", "") for b in content if b.get("type") == "text")
    head = str(content or "").lstrip()[:200]
    return head.startswith(("<system-reminder>", "This session is being continued", "<command-name>",
                            "<local-command", "Caveat: The messages below"))


_MEMO = {}   # the last transcript read: (path, mtime, size) -> its facts


def read_transcript(path):
    """-> {changed, turn, said}: when the last code change and the current turn started (epoch seconds, 0 if none)
    and all the assistant's chat text of this turn since then (a report printed earlier in the turn counts, item 7)."""
    try:
        st = os.stat(path)
        key = (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        key = None
    if key and _MEMO.get("key") == key:                       # one archive call asks three times: parse the file once
        return dict(_MEMO["out"])
    out = {"changed": 0.0, "turn": 0.0, "said": "", "typed": ""}
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("isSidechain"):
                continue
            c = (d.get("message") or {}).get("content")
            blocks = c if isinstance(c, list) else []
            if d.get("type") == "user":
                typed = isinstance(c, str) or (blocks and not any(b.get("type") == "tool_result" for b in blocks))
                if typed and not (d.get("isMeta") or d.get("isCompactSummary") or _injected(c)):
                    out["turn"] = _stamp(d) or out["turn"]
                    out["typed"] = c if isinstance(c, str) else " ".join(
                        b.get("text", "") for b in blocks if b.get("type") == "text")
                    out["said"] = ""                          # what was shown in an earlier turn does not count
            elif d.get("type") == "assistant":
                text = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
                if text:
                    out["said"] = (out["said"] + "\n\n" + text).strip()
                if any(b.get("type") == "tool_use" and _changes_code(b) for b in blocks):
                    out["changed"] = _stamp(d) or time.time()
                    out["said"] = ""                          # a report shown before the change is stale
    if key:
        _MEMO.update(key=key, out=dict(out))
    return out


ORDER = re.compile(r"\b(arhiv|archiv)", re.I)
NEGATED = re.compile(r"\b(nu|don'?t|do\s+not|never|niciodat\w*|not)\b\W+(?:\w+\W+){0,3}?(arhiv|archiv)", re.I)


def owner_order(transcript):
    """-> the person's archive order typed in this turn of the archiving session, or ''. A question or a negation
    ("nu arhiva", "don't archive") is no order."""
    try:
        text = read_transcript(transcript).get("typed") or ""
    except OSError:
        return ""
    text = text.strip()
    if not text or "?" in text or not ORDER.search(text) or NEGATED.search(text):
        return ""
    return text


def _log_order(target, text, now=None):
    f = _dir() / "owner-orders.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a", encoding="utf-8") as h:
        h.write(json.dumps({"at": time.time() if now is None else now, "target": target, "order": text[:300]},
                           ensure_ascii=False) + "\n")


def _plain(text):
    return " ".join(re.sub(r"[*_#>`]|^\s*(?:[-+]|\d+[.)])\s+", " ", text, flags=re.M).split()).lower()


def verdict(sid, transcript):
    """-> None when the session may archive, else why not."""
    t = read_transcript(transcript)
    if t["said"] and sitrep.check(t["said"]).get("ok"):
        return None                                           # what this turn said is itself a passing report
    try:
        r = json.loads(_file(sid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "this session has no checked sitrep"
    if not r.get("ok"):
        return "the last `sitrep check` of this session FAILED"
    if r["at"] < t["changed"]:
        return "the sitrep is stale: code changed after it was checked"
    if r["at"] < t["turn"]:
        return "the sitrep is stale: it was checked in an earlier turn"
    said, head = _plain(t["said"]), _plain(r.get("headline") or "")
    if not ((head and head in said) or (_plain(r["text"]) and _plain(r["text"]) in said)):
        return "the sitrep was not shown: nothing you said in this turn has its one-line headline or its body"
    return None


def archive_refusal(call, records=None):
    """PreToolUse on archive_session: -> the refusal text, or None. Any error refuses."""
    if not str(call.get("tool_name") or "").endswith(nested.ARCHIVE):
        return None
    other_id = ""
    try:
        target = str((call.get("tool_input") or {}).get("session_id") or "self")
        sid, tp = call.get("session_id"), call.get("transcript_path")
        own_tp = tp
        if target != "self":
            recs = nested.load_records() if records is None else records
            other = (recs.get(target) or {}).get("cliSessionId") or target
            if other != sid:
                coordinator_ok = bool(sid and tp and not verdict(sid, tp))   # the archiver showed its own checked sitrep
                sid, tp, other_id = other, permanence.transcript_for(other), target
                if coordinator_ok:            # G8.7 (owner 2026-12-16): only for a FINISHED target, finish gate first
                    from . import finishgate
                    return finishgate.refusal(sid, "archive")
        from . import costguard
        if sid and costguard.safe_to_archive(sid):            # G11.40: retired, handover on disk, nothing unpushed
            return None
        from . import finishgate                      # job state and the other finish reasons, one gate
        why = finishgate.refusal(sid, "archive")
        if why:
            return why
        order = owner_order(own_tp) if own_tp else ""
        if order:                                             # the owner ordered it in this turn: logged, no report
            _log_order(target, order)
            return None
        if not (sid and tp):
            why = "its transcript cannot be found, so no report can be proven"
        else:
            why = verdict(sid, tp)
            if why and other_id:                              # another session: proof of no lost work counts too
                from . import brevity
                proof = brevity.record_verdict(sid, tp)
                if proof is not None and other_id != sid:      # the record may be filed under the local id
                    alt = brevity.record_verdict(other_id, tp)
                    proof = None if alt is None else proof
                why = None if proof is None else (f"{why}; {proof}. Run `fk endex {other_id}` (0 tokens, nobody "
                                                  "woken), then archive it")
    except Exception as e:  # noqa: BLE001 - fail closed: an unproven report is no report
        why = f"the sitrep gate could not read the evidence ({type(e).__name__})"
    from .archive_override import tail
    return tail(f"ARCHIVE REFUSED (SITREP): {why}. {HOW}") if why else None


STOP = "stop_session"


def stop_refusal(call, records=None):
    """PreToolUse on stop_session: refused on any finish reason of the target session (fieldkit/lifecycle/
    finishgate.py: a stale job state file, ...). -> the refusal text, or None. Any error refuses."""
    if not str(call.get("tool_name") or "").endswith(STOP):
        return None
    try:
        target = str((call.get("tool_input") or {}).get("session_id") or "self")
        sid = call.get("session_id")
        if target != "self":
            recs = nested.load_records() if records is None else records
            sid = (recs.get(target) or {}).get("cliSessionId") or target
        from . import finishgate
        return finishgate.refusal(sid, "stop")
    except Exception as e:  # noqa: BLE001 - fail closed
        return f"STOP REFUSED (the finish gate could not read the evidence: {type(e).__name__})"
