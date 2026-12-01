"""fieldkit audit requests --days N: what the owner asked for, checked against git, origin and pull requests, with no
model (I-43; the shape of the row 69 audit report). Reads only.

    fieldkit audit requests [--days 7] [--repo PATH ...] [--transcripts DIR ...] [--out FILE.md] [--offline]

Owner messages come from Claude Code transcripts (and Antigravity exports under --transcripts). A status is a match of
words and references against merged commits and pull requests: a pointer to the evidence, not a proof.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

from fieldkit import proc as fkproc

MIN_SHARED = 3
STOP = set("""this that with from have your what when then them they will would should could also into only just make
made does done need want please like more same than there here each every about after before again still work file files
fieldkit gorilla session sessions claude code owner branch main commit tool tools pull request merge
care este sunt pentru dar sau daca dupa fara doar mai toate trebuie vreau acum cand cum cine unde face facut""".split())
REF = re.compile(r"(#\d{2,}|\bI-\d+\b|\b[PRW]\d{1,3}\b|\brow \d+\b)", re.I)


def words(text):
    return {w for w in re.findall(r"[^\W\d_]{4,}", text.lower()) if w not in STOP}


def refs(text):
    return {r.lower().replace(" ", "") for r in REF.findall(text)}


def message_of(record):
    """-> (time, text) when this transcript record is something the owner typed, else None."""
    if record.get("isSidechain") or record.get("isMeta"):
        return None
    if record.get("type") == "user":                                     # Claude Code
        content = (record.get("message") or {}).get("content")
        if isinstance(content, list):
            content = " ".join(x.get("text", "") for x in content if isinstance(x, dict) and x.get("type") == "text")
    elif "USER_INPUT" in (record.get("type"), record.get("source")) or record.get("source") == "USER_EXPLICIT":
        content = record.get("content") or record.get("text")
    else:
        return None
    if not isinstance(content, str):
        return None
    content = re.sub(r"<(system-reminder|task-notification|cross-session-message|side-sessions-event|ci-monitor-event)"
                     r"\b.*?</\1>", " ", content, flags=re.S)
    content = " ".join(content.split())
    if not content or content.startswith(("<", "[Request interrupted", "Stop hook feedback", "Caveat:",
                                          "This session is being continued")):
        return None
    if len(content.split()) < 4:                                          # "yes", "go on": no request of its own
        return None
    return record.get("timestamp") or record.get("created_at") or "", content


def owner_messages(folders, since):
    found, seen, read = [], set(), 0
    for folder in folders:
        for path in sorted(Path(folder).rglob("*.jsonl")) if Path(folder).is_dir() else []:
            if "subagents" in path.parts or path.stat().st_mtime < since.timestamp():
                continue
            read += 1
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    try:
                        record = json.loads(line)
                    except ValueError:
                        continue
                    hit = message_of(record) if isinstance(record, dict) else None
                    if hit and hit[0][:10] >= since.date().isoformat() and hit[1] not in seen:
                        seen.add(hit[1])
                        found.append(hit)
    return sorted(found), read


def _run(argv, cwd):
    try:
        r = fkproc.run(argv, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except (OSError, ValueError) as e:
        return None, str(e)
    except Exception as e:  # noqa: BLE001 - a timeout is a fact for the report, never a crash
        return None, type(e).__name__
    return (r.stdout, "") if r.returncode == 0 else (None, (r.stderr or "").strip().splitlines()[-1:] or ["failed"])


def evidence(repo, since, offline=False, run=_run):
    """-> ([{kind, name, text, merged}], [what could not be read])."""
    items, gaps = [], []
    name = Path(repo).resolve().name
    day = since.date().isoformat()
    if not offline:
        out, why = run(["git", "fetch", "-q", "origin"], repo)
        if out is None:
            gaps.append(f"{name}: git fetch failed, origin may be old")
    out, why = run(["git", "log", "origin/main", f"--since={day}", "--no-merges", "--format=%h%x09%s"], repo)
    if out is None:
        gaps.append(f"{name}: origin/main could not be read")
    for line in (out or "").splitlines():
        sha, _, subject = line.partition("\t")
        items.append({"kind": "commit", "name": f"{name} {sha}", "text": subject, "merged": True})
    out, why = run(["git", "log", "--branches", "--not", "origin/main", f"--since={day}", "--no-merges",
                    "--format=%h%x09%s"], repo)
    for line in (out or "").splitlines():
        sha, _, subject = line.partition("\t")
        items.append({"kind": "local commit", "name": f"{name} {sha}", "text": subject, "merged": False})
    out = None if offline else run(["gh", "pr", "list", "--state", "all", "--limit", "500", "--json",
                                    "number,title,state,headRefName"], repo)[0]
    if out is None:
        gaps.append(f"{name}: pull requests not read" + (" (--offline)" if offline else " (gh failed)"))
    for pr in json.loads(out or "[]"):
        if pr["state"] != "CLOSED":
            items.append({"kind": "PR", "name": f"{name} #{pr['number']}", "number": pr["number"],
                          "text": f"{pr['title']} {pr['headRefName']}", "merged": pr["state"] == "MERGED"})
    return items, gaps


def judge(text, items):
    """-> (DONE | PARTIAL | MISSING, the evidence)."""
    mine, named = words(text), refs(text)
    scored = []
    for item in items:
        shared = len(mine & words(item["text"]))
        explicit = bool(named & refs(item["text"])) or (item.get("number") and f"#{item['number']}" in named)
        if explicit or shared >= MIN_SHARED - 1:
            scored.append((bool(explicit), shared, item["merged"], item))
    if not scored:
        return "MISSING", "no commit or pull request matches"
    scored.sort(key=lambda s: (s[0], s[2] and s[1] >= MIN_SHARED, s[1]), reverse=True)
    explicit, shared, merged, _ = scored[0]
    status = "DONE" if merged and (explicit or shared >= MIN_SHARED) else "PARTIAL"
    why = "; ".join(f"{s[3]['name']} ({s[3]['kind']}, {'merged' if s[2] else 'not merged'})" for s in scored[:3])
    return status, why


def _cell(text, limit=110):
    text = text.replace("|", "/")
    return text if len(text) <= limit else text[:limit - 3] + "..."


def report(messages, items, gaps, since, today, repos, read):
    rows = [(i, when[:10], text, *judge(text, items)) for i, (when, text) in enumerate(messages, 1)]
    open_ = [r for r in rows if r[3] != "DONE"]
    out = [f"# Request audit, {since.date()} to {today.date()}", "",
           "## A. Scope and method",
           f"- Projects: {', '.join(Path(r).resolve().name for r in repos)}.",
           f"- Owner messages read from {read} transcript file(s); no model was used.",
           "- Checked against: origin/main, local branches and pull requests, by shared words and references.", "",
           "## B. Request inventory", f"Owner requests found: {len(rows)}.", "",
           "| # | Owner request | Date |", "|---|---|---|"]
    out += [f"| {i} | {_cell(text)} | {day} |" for i, day, text, _, _ in rows]
    out += ["", "## C. Status per request (DONE, PARTIAL, MISSING)", "", "| # | Status | Evidence |", "|---|---|---|"]
    out += [f"| {i} | {status} | {_cell(why, 200)} |" for i, _, _, status, why in rows]
    out += ["", "## D. MISSING or PARTIAL requests"]
    out += [f"{n}. {status}: {_cell(text)} (request {i})" for n, (i, _, text, status, _) in enumerate(open_, 1)] or ["None."]
    out += ["", "## F. Not verified",
            "- A match of words is a pointer, not proof that the request is met; nothing was run.",
            "- A brief written by another session can look like an owner message."]
    out += [f"- {g}" for g in gaps]
    return "\n".join(out) + "\n"


def main(argv=None, today=None):
    ap = argparse.ArgumentParser(prog="fieldkit audit requests", description=__doc__.split("\n\n")[0])
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--repo", action="append", help="a clone to check against (repeat); default: this folder")
    ap.add_argument("--transcripts", action="append", help="folders of .jsonl transcripts; default: Claude Code's")
    ap.add_argument("--out", help="write the report to this file")
    ap.add_argument("--offline", action="store_true", help="no git fetch, no pull requests")
    a = ap.parse_args(argv)
    today = today or dt.datetime.now(dt.timezone.utc)
    since = today - dt.timedelta(days=a.days)
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    repos = a.repo or ["."]
    messages, read = owner_messages(a.transcripts or [claude], since)
    items, gaps = [], []
    for repo in repos:
        got, missed = evidence(repo, since, a.offline)
        items, gaps = items + got, gaps + missed
    text = report(messages, items, gaps, since, today, repos, read)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8", newline="\n")
        print(f"{len(messages)} request(s) written to {a.out}")
    else:
        enc = sys.stdout.encoding or "utf-8"
        print(text.encode(enc, "replace").decode(enc))
    unmet = any(judge(t, items)[0] != "DONE" for _, t in messages)
    return 3 if unmet else 0


if __name__ == "__main__":
    sys.exit(main())
