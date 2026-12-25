"""Deterministic session selection, preview and per-session export."""
from fieldkit import asking
import argparse
import calendar
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from zipfile import BadZipFile

from . import session_review as review

ALIASES = {"antigravity ide": "antigravity", "antigravity": "antigravity", "agy": "agy",
           "codex": "codex", "chatgpt": "chatgpt", "chat gpt": "chatgpt",
           "gorilla.opencode": "gorilla-opencode", "gorilla opencode": "gorilla-opencode",
           "gorilla-opencode": "gorilla-opencode"}
WORDS = dict(zip("one two three four five six seven eight nine ten".split(), range(1, 11)))
PERIOD = r"(?:(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s*)?(minutes?|hours?|days?|weeks?|months?|years?)"
ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, sqlite3.Error, BadZipFile)


def instant(value):
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def cutoff(period, now):
    match = re.fullmatch(PERIOD, period.strip().lower())
    if not match:
        raise ValueError("use a duration such as '1 minute', '23 hours', '6 days' or '10 years'")
    amount, unit = match.groups()
    number = int(WORDS.get(amount, amount or 1))
    if number < 1:
        raise ValueError("duration must be positive")
    unit = unit.rstrip("s")
    if unit in ("month", "year"):
        index = now.year * 12 + now.month - 1 - number * (12 if unit == "year" else 1)
        year, month = divmod(index, 12)
        return now.replace(year=year, month=month + 1, day=min(now.day, calendar.monthrange(year, month + 1)[1]))
    return now - timedelta(**{unit + "s": number})


def providers(value):
    tokens = re.split(r"\s*(?:,|/|\band\b)\s*", value.lower().strip())
    if tokens == ["all"]:
        return list(review.SOURCES)
    if any(token not in ALIASES for token in tokens):
        raise ValueError("choose all or named providers: " + ", ".join(review.SOURCES))
    return list(dict.fromkeys(ALIASES[token] for token in tokens))


def interpret(request):
    """Consume the whole request. An unknown clause must never broaden an export."""
    text = re.sub(r"\s+", " ", request.lower().strip().rstrip(".?!"))
    text = re.sub(r"^(?:please |i want you to )?(?:export|extract|find|list|show) ", "", text)
    latest = bool(re.search(r"\b(?:last|latest|most recent) session\b", text))
    text = re.sub(r"^(?:(?:all (?:the )?|the )?(?:(?:most recent|latest|last) )?sessions?\b\s*)", "", text)
    when = re.search(r"(?:^|\s)(?:(?:from|in|over|during|for) )?(?:the )?(?:last|past) (" + PERIOD + r")$", text)
    period = when[1] if when else None
    scope = (text[:when.start()] if when else text).strip(" ,")
    scope = re.sub(r"^(?:from|across|for|of|on|in) (?:the )?", "", scope)
    if scope in ("all providers", "all the providers", "all ai providers", "every provider"):
        scope = "all"
    else:
        scope = re.sub(r"^all (?:the )?(?:ai )?providers (?:like|including) ", "", scope)
    return providers(scope) if scope else None, period, latest


def register(subs):
    for action, help_text in (("select", "preview filters; --into NEW_DIR exports the selection"),
                              ("guide", "guided provider, filters, period, depth and destination")):
        p = subs.add_parser(action, help=help_text)
        p.add_argument("--source", help="all or comma-separated providers")
        p.add_argument("--request", help="e.g. export all sessions from Codex from the last 23 hours")
        time = p.add_mutually_exclusive_group()
        time.add_argument("--last", help="rolling duration, e.g. '6 days' or '1 year'")
        time.add_argument("--since", help="inclusive ISO date or timestamp; defaults to UTC")
        p.add_argument("--until", help="exclusive ISO upper bound")
        p.add_argument("--as-of", help="freeze the UTC clock for relative selections and latest")
        p.add_argument("--latest", action="store_true", help="most recently active matching session across the selected providers")
        p.add_argument("--id", help="exact native session ID")
        p.add_argument("--project", help="exact recorded project path, ID, or folder basename")
        p.add_argument("--name", help="case-insensitive substring of the conversation title")
        p.add_argument("--depth", choices=("index", "dialogue", "activity"), default="activity")
        p.add_argument("--clip", action="store_true", help="include only timestamped messages in the window")
        p.add_argument("--chatgpt", type=Path, help="local ChatGPT ZIP or conversations JSON")
        p.add_argument("--database", type=Path, help="custom Gorilla OpenCode database")
        p.add_argument("--into", type=Path, help="create this new directory; omit to preview")
        p.add_argument("--limit", type=int, default=20, help="maximum preview rows; export includes all matches")
        p.add_argument("--json", action="store_true", help="machine-readable selection and coverage")


def guide(args):
    if not sys.stdin.isatty():
        raise ValueError("guide needs a terminal; use select --help for unattended commands")
    args.source = args.source or asking.read("Providers (all or comma-separated antigravity, agy, codex, chatgpt, gorilla-opencode): ")
    if "chatgpt" in providers(args.source) and not args.chatgpt:
        archive = asking.read("Local ChatGPT export ZIP/JSON (blank records missing coverage): ").strip()
        args.chatgpt = Path(archive) if archive else None
    args.project = args.project or asking.read("Project path or name (blank for any): ").strip()
    args.name = args.name or asking.read("Conversation title contains (blank for any): ").strip()
    args.id = args.id or asking.read("Exact session ID (blank for any): ").strip()
    if not (args.last or args.since or args.until):
        period = asking.read("How far back? e.g. 1 minute, 6 days, 10 years, latest, or all: ").strip().lower()
        if period == "latest":
            args.latest = True
        elif period != "all":
            args.last = period
    depth = asking.read("Depth: index, dialogue, or activity [activity]: ").strip()
    args.depth = depth or args.depth
    if args.depth not in ("index", "dialogue", "activity"):
        raise ValueError("unknown export depth")
    if args.last or args.since or args.until:
        answer = asking.read("Keep whole sessions or only messages in the window? [whole]/clip: ").strip()
        if answer not in ("", "whole", "clip"):
            raise ValueError("choose whole or clip")
        args.clip = answer == "clip"


def file_rows(session):
    path = session.path
    with path.open("rb") as stream:
        remaining = os.fstat(stream.fileno()).st_size
        session.snapshot_bytes = remaining
        while remaining:
            line = stream.readline(remaining)
            if not line:
                raise ValueError("session changed while reading")
            remaining -= len(line)
            if line.strip():
                yield json.loads(line)


def evidence(session):
    """Native project, title and event dates. Never substitute archive/file modification time."""
    dates = []
    def record(value):
        if value is not None and value != "":
            dates.append(instant(value))

    record(session.activity)
    if session.source == "gorilla-opencode":
        with review.connect(session.path) as con:
            for (value,) in con.execute("SELECT DISTINCT created_at FROM messages WHERE session_id=?", (session.sid,)):
                record(value)
    elif session.chat is not None:
        chat = session.chat
        session.project = chat.get("project_name") or chat.get("project_id") or ""
        record(chat.get("create_time"))
        for node in chat["mapping"].values():
            record((node.get("message") or {}).get("create_time"))
    elif session.available:
        from .tokens.session_cost import _AG_CWD_RE, _AG_WS_RE, _AG_USER_REQ
        for row in file_rows(session):
            record(row.get("timestamp") or row.get("created_at"))
            if session.source == "codex":
                if row.get("type") in ("session_meta", "turn_context"):
                    payload = row.get("payload") or {}
                    session.project = session.project or payload.get("cwd") or ""
            else:
                body = row.get("content")
                if isinstance(body, str):
                    if not session.project:
                        workspace = _AG_WS_RE.search(body) or _AG_CWD_RE.search(body)
                        session.project = workspace[1].strip(" \t\"'\x60") if workspace else ""
                    if not session.title and row.get("type") == "USER_INPUT":
                        prompt = _AG_USER_REQ.search(body)
                        session.title = (prompt[1] if prompt else body).strip().split("\n")[0][:120]
    return dates


def same_project(actual, requested):
    def normalize(value):
        return str(value).strip().replace("\\", "/").rstrip("/").casefold()
    path = normalize(actual)
    return normalize(requested) in (path, path.rsplit("/", 1)[-1])


def window(args):
    now = instant(args.as_of) or datetime.now(timezone.utc)
    if args.last and args.since:
        raise ValueError("choose --last or --since")
    if args.last and args.until:
        raise ValueError("use --as-of for the end of a relative period")
    start = cutoff(args.last, now) if args.last else instant(args.since)
    end = instant(args.until) or (now if args.last or args.as_of or args.since else None)
    if start and end and start >= end:
        raise ValueError("start must precede end")
    if args.clip and not (start or end):
        raise ValueError("--clip requires a time window")
    return start, end


def inside(date, start, end):
    return date is not None and (not start or date >= start) and (not end or date < end)


def iso(date):
    return date.isoformat() if date else None


def _other(args, s):
    """True when the store's list alone shows that this is not the session asked for: its whole text is not read."""
    return bool(args.id and args.id != s.sid or args.name and s.title and args.name.casefold() not in s.title.casefold())


def _destination(report, into, count):
    """The guide's last question: the number found stands above it, the whole report behind the word `list`."""
    found = json.dumps(report, ensure_ascii=False, indent=2)
    if into or not count:
        print(found)
        return into
    said = asking.pick("New export directory (press Enter to finish with preview only): ",
                       [f"Matched sessions: {count}.", "Type list to read them."] + found.split("\n"))
    return Path(said) if said else None


def run(args):
    if args.action == "guide":
        guide(args)
    sources = providers(args.source) if args.source else None
    if args.request:
        # Quoting preserves spaces and prevents a project name from becoming a provider or time clause.
        def selector(match):
            field = {"project": "project", "named": "name", "session id": "id"}[match[1].lower()]
            value = match[2]
            if getattr(args, field) and getattr(args, field) != value:
                raise ValueError(f"conflicting {field} selections")
            setattr(args, field, value)
            return " "
        request = re.sub(r'\s+(?:for\s+)?(project|named|session id)\s+"([^"]+)"', selector,
                         args.request, flags=re.IGNORECASE)
        named, period, recent = interpret(request)
        if named and sources and set(named) != set(sources):
            raise ValueError("conflicting provider selections")
        if period and (args.last or args.since or args.until):
            raise ValueError("specify the time window once")
        sources, args.last, args.latest = named or sources, period or args.last, recent or args.latest
    if not sources:
        raise ValueError("specify --source all or a provider; use guide for interactive selection")
    if args.limit < 1:
        raise ValueError("--limit must be positive")
    start, end = window(args)
    if args.depth == "index" and args.clip:
        raise ValueError("--clip requires dialogue or activity")
    matches, coverage = [], {}
    for source in sources:
        info = coverage[source] = {"found": 0, "unknown_time": 0, "unknown_project": 0, "errors": []}
        if source == "chatgpt" and not args.chatgpt:
            info["errors"].append("missing local archive; supply --chatgpt FILE")
            continue
        try:
            for s in review.discover(argparse.Namespace(**{**vars(args), "source": source})):
                info["found"] += 1
                if _other(args, s):
                    continue
                try:
                    dates = evidence(s)
                except ERRORS as exc:
                    info["errors"].append(f"{s.sid}: {type(exc).__name__} reading metadata")
                    continue
                if args.project and not s.project:
                    info["unknown_project"] += 1
                if args.project and not same_project(s.project, args.project):
                    continue
                if args.name and args.name.casefold() not in s.title.casefold():
                    continue
                if not dates and (start or end or args.latest):
                    info["unknown_time"] += 1
                    continue
                if (start or end) and not any(inside(d, start, end) for d in dates):
                    continue
                latest = max((d for d in dates if inside(d, start, end)), default=None)
                meta = dict(provider=source, id=s.sid, title=review.redact_text(s.title),
                            project=review.redact_text(s.project), last_matching_activity=iso(latest), readable=s.available)
                matches.append((s, meta))
        except ERRORS as exc:
            info["errors"].append(f"{type(exc).__name__} reading provider store")
    matches.sort(key=lambda pair: (pair[1]["provider"], pair[1]["id"]))
    matches.sort(key=lambda pair: pair[1]["last_matching_activity"] or "", reverse=True)
    if args.latest:
        matches = matches[:1]
    report = dict(providers=sources, since=iso(start), until=iso(end), id=args.id, project=args.project,
                  name=args.name, latest=args.latest, depth=args.depth, clip=args.clip, matched=len(matches),
                  coverage=coverage, sessions=[m for _, m in matches[:args.limit]])
    if args.action == "guide":
        args.into = _destination(report, args.into, len(matches))
        if not matches:
            return 3 if any(i["errors"] or i["unknown_time"] or i["unknown_project"] for i in coverage.values()) else 0
    partial = any(i["errors"] or i["unknown_time"] or i["unknown_project"] for i in coverage.values())
    if args.into and matches:
        args.into.mkdir(mode=0o700, exist_ok=False)
        report["sessions"] = []
        for s, meta in matches:
            report["sessions"].append(meta)
            if args.depth == "index":
                continue
            # Provider and opaque digest keep untrusted IDs out of filenames.
            digest = hashlib.sha256(s.sid.encode("utf-8")).hexdigest()
            name = f"{s.source}-{digest}.md"
            try:
                rows = review.messages(s, dialogue=args.depth == "dialogue")
                if args.clip:
                    rows = (r for r in rows if inside(instant(r[1]), start, end))
                content = review.render(s, rows)
                review.publish(args.into / name, content)
                meta.update(file=name, sha256=hashlib.sha256(content.encode("utf-8")).hexdigest())
            except ERRORS as exc:
                partial = True
                meta["error"] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        with (args.into / "manifest.json").open("x", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        report = {**report, "manifest": str(args.into / "manifest.json"), "sessions": report["sessions"][:args.limit]}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"{len(matches)} matching sessions; window UTC [{iso(start) or 'open'}, {iso(end) or 'open'})")
        for row in report["sessions"]:
            print(row["provider"], row["id"], row["last_matching_activity"] or "undated",
                  " ".join(row["title"].split()), row.get("error", ""), sep="\t")
        print("Coverage:", json.dumps(coverage, ensure_ascii=False))
        if "manifest" in report:
            print("Manifest:", report["manifest"])
    return 3 if partial else 0
