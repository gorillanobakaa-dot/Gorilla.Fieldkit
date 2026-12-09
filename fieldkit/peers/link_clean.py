# Version: 1.0.0 · updated 26-12-09-21-00
"""Cleaning the inboxes, never losing an unread note and never deleting (plan G9.16, owner 2026-12-09).

    fieldkit peers link inbox clean [DAYS] [--apply] [--json]     preview by default; DAYS defaults to 14

The link inbox (notes from the other computer), in this order:
  1 old read notes     read notes older than DAYS move to inbox-archive/YYYY-MM/ (searchable text, `grep` works)
  2 exact duplicates   a read note with the same sender, addressee and text as an earlier one moves to
                       inbox-archive/duplicates/
  3 noise              the repeated LINK CHECK flags of the read notes left are taken off them and counted ONCE in
                       inbox-archive/noise-summary.json (flag, how many, first and last note)
Unread notes are never candidates (a number above the read cursor is skipped in `candidates`, and `apply` re-checks it
before every move). The report says before and after: total, unread, read.

The other inboxes the harness keeps, same rules (preview, `--apply`, archive, never delete):
  owner items      `fieldkit inbox` items whose state is done, older than DAYS -> state/autopilot/inbox-archive/;
                   an open owner item is never touched
  room             ROOM.log lines older than DAYS (7 at most) -> ROOM-archive/YYYY-MM-DD.log under the room's own
                   lock; each session's cursor moves back by the bytes removed, so nothing is shown twice or skipped
(The zero net log is not cleaned here: its readers keep byte offsets into it.)
The keeper runs `run_all(apply=True)` on a schedule (rule inbox_clean in keeper.yaml).
"""
import json
import shutil
import time
from pathlib import Path

from . import link, link_inbox

DAYS = 14


def norm_to(it):
    return link_inbox.address(it)[1]


def candidates(days=DAYS, now=None):
    """-> {"old": [...], "dupes": [...], "noise": [...]} of (n, path, item) among READ notes only."""
    now = time.time() if now is None else now
    from . import link_receipt
    seen = link_receipt.read_upto()
    first, out = {}, {"old": [], "dupes": [], "noise": []}
    for n, p in sorted(link_inbox.numbers().items()):
        if n > seen:                                                   # unread: never
            continue
        it = link_inbox._read_json(p, None)
        if not it:
            continue
        at = link_inbox.at_epoch(it) or now
        sig = (it.get("from_host"), norm_to(it), it.get("text"))
        if at < now - days * 86400:
            out["old"].append((n, p, it))
        elif sig in first:
            out["dupes"].append((n, p, it))
        else:
            first[sig] = n
            if it.get("flags"):
                out["noise"].append((n, p, it))
    return out


def counts():
    from . import link_receipt
    seen = link_receipt.read_upto()
    nums = list(link_inbox.numbers())
    return {"total": len(nums), "unread": len([n for n in nums if n > seen]),
            "read": len([n for n in nums if n <= seen])}


def _move(p, dest_dir):
    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.move(str(p), str(dest_dir / p.name))


def clean_link(days=DAYS, apply=False, now=None):
    from . import link_receipt
    now = time.time() if now is None else now
    before, c = counts(), candidates(days, now)
    arch = link.home() / "inbox-archive"
    seen = link_receipt.read_upto()
    if apply:
        for n, p, it in c["old"]:
            if n <= seen:
                _move(p, arch / time.strftime("%Y-%m", time.localtime(link_inbox.at_epoch(it) or now)))
        for n, p, it in c["dupes"]:
            if n <= seen:
                _move(p, arch / "duplicates")
        summary_p = arch / "noise-summary.json"
        summary = link_inbox._read_json(summary_p, {})
        for n, p, it in c["noise"]:
            if n > seen:
                continue
            for f in it.get("flags") or []:
                row = summary.setdefault(f, {"count": 0, "first": n, "last": n})
                row["count"] += 1
                row["first"], row["last"] = min(row["first"], n), max(row["last"], n)
            it["flags"] = []
            it["noise"] = "flags counted in inbox-archive/noise-summary.json"
            p.write_text(json.dumps(it, indent=1, ensure_ascii=False), encoding="utf-8")
        if c["noise"]:
            arch.mkdir(parents=True, exist_ok=True)
            summary_p.write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"inbox": "link", "applied": bool(apply), "days": days, "old": len(c["old"]), "duplicates": len(c["dupes"]),
            "noise_notes": len(c["noise"]), "before": before, "after": counts() if apply else before,
            "archive": str(arch)}


def owner_dir():
    from ..autopilot import inbox
    return Path(inbox.INBOX)


def clean_owner(days=DAYS, apply=False, now=None, inbox_dir=None):
    """Done owner items older than `days` -> inbox-archive beside the inbox. An open item is never a candidate."""
    now = time.time() if now is None else now
    d = Path(inbox_dir) if inbox_dir else owner_dir()
    old, kept = [], 0
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        it = link_inbox._read_json(p, {})
        try:
            at = time.mktime(time.strptime(str(it.get("done") or ""), link_inbox.STAMP))
        except ValueError:
            at = 0
        if it.get("state") == "done" and at and at < now - days * 86400:
            old.append(p)
        else:
            kept += 1
    if apply:
        for p in old:
            if link_inbox._read_json(p, {}).get("state") == "done":
                _move(p, d.parent / "inbox-archive")
        if old and not inbox_dir:
            try:
                from ..autopilot import inbox
                inbox._refresh()
            except Exception:  # noqa: BLE001
                pass
    return {"inbox": "owner items", "applied": bool(apply), "days": days, "old": len(old),
            "before": {"total": len(old) + kept}, "after": {"total": kept + (0 if apply else len(old))},
            "archive": str(d.parent / "inbox-archive")}


def clean_room(days=7, apply=False, now=None):
    from ..autopilot import room
    now = time.time() if now is None else now
    log = room._log()
    if not log.is_file():
        return {"inbox": "room", "applied": bool(apply), "days": days, "old": 0, "before": {"total": 0},
                "after": {"total": 0}, "archive": str(log.parent / "ROOM-archive")}
    cut = time.strftime(link_inbox.STAMP, time.localtime(now - days * 86400))
    lines = log.read_bytes().decode("utf-8", "replace").splitlines(keepends=True)
    i = 0
    while i < len(lines) and lines[i][:19] < cut:        # the log is written in time order
        i += 1
    old = "".join(lines[:i]).encode("utf-8")
    if apply and i:
        with room._Lock():
            cur = log.read_bytes()
            if cur.startswith(old):                      # nobody rewrote the log meanwhile; appends come after it
                arch = log.parent / "ROOM-archive"
                arch.mkdir(parents=True, exist_ok=True)
                with open(arch / f"{time.strftime('%Y-%m-%d', time.localtime(now))}.log", "ab") as f:
                    f.write(old)
                tmp = log.with_suffix(".tmp")
                tmp.write_bytes(cur[len(old):])
                tmp.replace(log)
                for c in (log.parent / "room-cursors").glob("*.json"):
                    row = link_inbox._read_json(c, {})
                    if isinstance(row.get("pos"), int):
                        row["pos"] = max(0, row["pos"] - len(old))
                        c.write_text(json.dumps(row), encoding="utf-8")
    return {"inbox": "room", "applied": bool(apply), "days": days, "old": i, "before": {"total": len(lines)},
            "after": {"total": len(lines) - (i if apply else 0)}, "archive": str(log.parent / "ROOM-archive")}


def run_all(days=DAYS, apply=False, now=None):
    rows = []
    for fn in (clean_link, clean_owner, clean_room):
        try:
            rows.append(fn(min(days, 7) if fn is clean_room else days, apply, now))
        except Exception as e:  # noqa: BLE001 - one inbox failing never stops the others
            rows.append({"inbox": fn.__name__, "error": f"{type(e).__name__}: {e}"})
    return rows


def lines(rows):
    out = []
    for r in rows:
        if r.get("error"):
            out.append(f"{r['inbox']}: NOT CLEANED - {r['error']}")
            continue
        extra = (f", {r['duplicates']} duplicate(s), {r['noise_notes']} note(s) with LINK CHECK noise counted once"
                 if r["inbox"] == "link" else "")
        out.append(f"{r['inbox']}: {r['old']} old{extra} {'moved to' if r['applied'] else 'would move to'} "
                   f"{r.get('archive', '-')}; before {r['before']} after {r['after']}")
    if rows and not rows[0].get("applied"):
        out.append("NEXT: add --apply (nothing was moved)")
    return out
