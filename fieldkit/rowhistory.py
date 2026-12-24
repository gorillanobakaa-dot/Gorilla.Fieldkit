"""What already happened to one plan row, before anybody works on it (no model, no network).

    fieldkit plan row ID        the row, then its history: age, merged commits, and what the owner said about it

Why (2026-12-24): a session worked on row P41 (the Recycle Bin menu). The owner had written on 2026-12-11 "i just right
click on the recycle bin and it seems to be working", nobody closed the row, and jobs kept being paid for it. Merged
commits were already asked (slotfill W8); the owner's own words were not. A hit is a pointer to read, never a proof.

The sentences in which the owner says something works or is done are kept in state/rowhistory/said.json (git-ignored,
this computer only). A log is read once: the next call reads only what was added to it.
"""
import json
import os
import re
from collections import Counter
from pathlib import Path

from . import masterplan, planrows
from . import proc as fkproc
from .audit_requests import STOP, message_of
from .core import heldfile
from .core.settings import state_root

VERSION = 1                    # raise it when a pattern below changes: every log is then read again
SAYS_DONE = re.compile(r"\b(works|working|worked|done|finished|fixed|resolved|solved|completed|"
                       r"merge acum|functioneaza|funcționează|gata|terminat|rezolvat)\b", re.I)
SAYS_NOT = re.compile(r"\b(not|cannot|\w+n't|never|nu|until|if|should|when|once|supposed|keeps?|before)\b", re.I)   # just before it
MESSAGE = 400                  # words: a longer message is a pasted report or a brief
LONGEST = 45                   # words: longer than this is a pasted report, not a confirmation
PASTED = re.compile(r"`|\s--\w|https?://|\*\*|\bTask:|\bPR \d|[\\/]\w+[\\/]|(?:^|\s)(?:-|--|#+|\(\d\)) ")     # a brief or a screen
SHARED = 3                     # distinctive words a sentence and a row must have in common
SHARE = 0.25                   # and this part of the sentence: a long story touches three words of every long row
COMMON = 0.02                  # a word in more than this part of all the kept sentences says nothing about one row


def distinct(text):
    return {w for w in re.findall(r"[^\W\d_]{3,}", text.lower()) if w not in STOP and not SAYS_DONE.fullmatch(w)}


def log_folders(root=None, home=None):
    """The Claude Code logs of this project and of its work folders."""
    base = Path(home or os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(state_root(Path(root or planrows.ROOT))))
    return sorted(p for p in base.glob(slug + "*") if p.is_dir())


def _says_done(sentence):
    """One of the words is there and no "not", "if" or "should" stands in the four words before it."""
    return any(not SAYS_NOT.search(" ".join(sentence[:m.start()].split()[-4:])) for m in SAYS_DONE.finditer(sentence))


def confirmations(text):
    """-> the sentences in which a person says something works or is done, each with the sentence before it."""
    if len(text.split()) > MESSAGE or PASTED.search(text):
        return []
    parts = re.split(r"(?<=[.!?])\s+", text)
    pairs = [(s, " ".join(parts[max(0, i - 1):i + 1])) for i, s in enumerate(parts) if _says_done(s)]
    return [pair if len(pair.split()) <= LONGEST else s for s, pair in pairs if len(s.split()) <= LONGEST]


def _read_new(path, start):
    """-> ([[day, sentence]], the offset after the last whole line). One line in memory at a time."""
    out, at = [], start
    with open(path, "rb") as f:
        f.seek(start)
        for line in f:
            if not line.endswith(b"\n"):
                break                                             # still being written: next time
            at += len(line)
            if b'"type":"user"' not in line or b'"tool_result"' in line:
                continue
            try:
                hit = message_of(json.loads(line))
            except (ValueError, AttributeError):
                continue
            out += [[hit[0][:10], s] for s in confirmations(hit[1])] if hit else []
    return out, at


def _kept(store):
    try:
        kept = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        kept = {}
    return kept if kept.get("version") == VERSION else {"version": VERSION, "at": {}, "said": []}


def _add(kept, path):
    """Read what was added to one log. -> True when there was something new to read."""
    start = kept["at"].get(str(path), 0)
    try:
        if path.stat().st_size <= start:
            return False
        new, kept["at"][str(path)] = _read_new(path, start)
    except OSError:
        return False                                              # a log another program holds: next time
    kept["said"] += [n for n in new if n not in kept["said"]]
    return True


def said(root=None, folders=None, store=None):
    """-> [[day, sentence]] from every log, reading only what is new since the last call."""
    store = Path(store or state_root(Path(root or planrows.ROOT)) / "state/rowhistory/said.json")
    kept = _kept(store)
    logs = [p for folder in (log_folders(root) if folders is None else folders) for p in sorted(Path(folder).glob("*.jsonl"))]
    if sum([_add(kept, p) for p in logs]):
        store.parent.mkdir(parents=True, exist_ok=True)
        heldfile.write_text(store, json.dumps(kept, ensure_ascii=False), newline="\n")
    return kept["said"]


def about(text, sentences, limit=3):
    """-> the sentences that share the most distinctive words with the row's text, best first."""
    each = [(day, s, distinct(s)) for day, s in sentences]
    seen = Counter(w for _, _, ws in each for w in ws)
    mine = {w for w in distinct(text) if seen[w] <= max(5, COMMON * len(each))}
    scored = sorted(((len(mine & ws), day, s) for day, s, ws in each), reverse=True)
    return [(day, s) for n, day, s in scored if n >= max(SHARED, SHARE * len(distinct(s)))][:limit]


def _log(root, *args):
    r = fkproc.run(["git", "-C", str(root), "log", "origin/main", "--format=%cs %h %s", *args],
                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)   # waiter: proc.run counts only time without progress
    return r.stdout.splitlines() if r.returncode == 0 else []


def _next(words, hits):
    if words:
        return ("NEXT: write no code yet. If those words are about this row, close it with them as evidence; "
                "if you are not sure, ask the owner once.")
    if hits:
        return "NEXT: write no code yet. Compare the row with those commits (git show COMMIT)."
    return "NEXT: nothing says it is finished: it is open work"


def history(ident, root=None, sentences=None):
    """-> the lines printed under an open row; [] for a row that is done, dropped, parked or unknown."""
    from .lifecycle.slotfill import git_row_hits
    root = Path(root or planrows.ROOT)
    row = masterplan.entries(root).get(ident)
    if not row or planrows.kind(row["state"]) != "open":
        return []
    own = planrows.path_of(ident, root)
    last = (_log(root, "-1", "--", f"{planrows.FOLDER}/{ident}.md") if own.is_file()
            else _log(root, "-1", "-G", rf"^\| *{re.escape(ident)} ", "--", row["plan"]))
    out = [f"HISTORY of {ident}: the row was last changed {last[0][:10] if last else 'at a time git does not know'}"]
    hits = git_row_hits(root, ident)
    out += [f"  merged commit: {sha}" for sha in hits]
    words = about(row["text"], said(root) if sentences is None else sentences)
    out += [f'  the owner, {day}: "{s}"' for day, s in words]
    return out + [_next(words, hits)]
