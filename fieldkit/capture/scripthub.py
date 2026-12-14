"""`fieldkit capture scripts`: harvest the scripts agents wrote on the fly into one searchable shelf (G14.108).

Owner, 2026-12-13: the scraper should also collect scripts agents wrote while working (transcripts, scratch folders,
Antigravity brain folders), so the know-how can become deterministic tools. Two sources, read-only:

  transcripts   every Write call of a Claude Code transcript whose file is a script (.py .ps1 .sh .js ...);
  scratch       every script file in the folders of `capture slate` (the places agents leave scripts).

Each script is stored once, named by the hash of its text (the same script written ten times is one file), under
state/capture/scripts/<language>/<hash12>-<name>. A script in which the secret filter finds anything is withheld and
only counted. Then the shelf is indexed like the owner's own scripts (fieldkit/harvest/index.py), so
`fieldkit capture scripts --find "words"` ranks what an agent already solved, and a repeated one becomes a tool by
the normal route (capture distill, adopt). Nothing is run; a second run writes nothing new.

    fieldkit capture scripts [--limit N] [--json]     harvest, then index
    fieldkit capture scripts --find "words ..."       best matches on the shelf
"""
import hashlib
import json
import re
from pathlib import Path

from .. import harvest
from . import scan, slate
from . import store as st

MAX_BYTES = 256 * 1024


def shelf():
    return st.capture_dir() / "scripts"


def _safe_name(name):
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)[:60] or "script"


def _transcript_scripts(root, limit=None):
    """Yield (name, text, where) for every Write of a script file in the Claude Code transcripts under `root`."""
    n = 0
    for path in sorted(Path(root).glob("*/*.jsonl")):
        try:
            with path.open("rb") as f:
                for raw in f:
                    if b'"Write"' not in raw:
                        continue
                    try:
                        d = json.loads(raw)
                    except ValueError:
                        continue
                    blocks = (d.get("message") or {}).get("content")
                    for b in blocks if isinstance(blocks, list) else []:
                        if not (isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Write"):
                            continue
                        ti = b.get("input") or {}
                        p, text = str(ti.get("file_path") or ""), ti.get("content")
                        if Path(p).suffix.lower() in harvest.LANG and isinstance(text, str):
                            yield Path(p).name, text, f"transcript {path.stem}"
                            n += 1
                            if limit and n >= limit:
                                return
        except OSError:
            continue


def _scratch_scripts(folders):
    for folder in folders:
        for p in Path(folder).rglob("*"):
            try:
                if p.is_file() and p.suffix.lower() in harvest.LANG and p.stat().st_size <= MAX_BYTES:
                    yield p.name, p.read_text(encoding="utf-8", errors="replace"), f"scratch {folder}"
            except OSError:
                continue


def collect(transcripts_root=None, folders=None, out=None, limit=None):
    """-> counts {seen, new, duplicate, withheld, too_big}. Writes each new script once under the shelf."""
    out = Path(out) if out else shelf()
    root = transcripts_root if transcripts_root is not None else scan.claude_root()
    if folders is None:
        folders = [r["path"] for r in slate.roots()]
    counts = {"seen": 0, "new": 0, "duplicate": 0, "withheld": 0, "too_big": 0}
    for name, text, _where in [*_transcript_scripts(root, limit), *_scratch_scripts(folders)]:
        counts["seen"] += 1
        if len(text.encode("utf-8", "replace")) > MAX_BYTES:
            counts["too_big"] += 1
            continue
        if st.redact_text(text) != text:                  # a secret in it: never put it on a shelf
            counts["withheld"] += 1
            continue
        lang = harvest.LANG.get(Path(name).suffix.lower(), "other")
        dest = out / lang / f"{hashlib.sha256(text.encode('utf-8', 'replace')).hexdigest()[:12]}-{_safe_name(name)}"
        if dest.exists():
            counts["duplicate"] += 1
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        counts["new"] += 1
    return counts


def index(out=None):
    out = Path(out) if out else shelf()
    entries = harvest.build(out) if out.is_dir() else []
    if out.is_dir():
        (out / "index.json").write_text(json.dumps(entries, indent=1), encoding="utf-8")
    return entries


def cmd(a):
    if a.find:
        entries = index()
        hits = harvest.find(entries, " ".join(a.find), limit=10)
        lines = [f"{h['id']}  {h.get('title', '')}" for h in hits] or ["nothing on the shelf matches"]
        print(json.dumps(hits, indent=1) if a.json else "\n".join(lines))
        return 0
    counts = collect(limit=a.limit)
    entries = index()
    res = {**counts, "shelf": str(shelf()), "indexed": len(entries),
           "next": "fieldkit capture scripts --find WORDS ranks what agents already solved"}
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        print(f"harvested: {counts['new']} new, {counts['duplicate']} already on the shelf, {counts['withheld']} "
              f"withheld (secret filter), {counts['too_big']} too big; {len(entries)} indexed in {shelf()}\n"
              f"NEXT: {res['next']}")
    return 0
