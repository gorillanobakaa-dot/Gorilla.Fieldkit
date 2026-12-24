"""fieldkit agent-sessions: list, find, read and export the sessions of every coding agent with one interface.

    fieldkit agent-sessions agents                         which agents, and which stores exist on this computer
    fieldkit agent-sessions list [--agent A] [--project P] [--limit N]
    fieldkit agent-sessions find WORDS [--text]            by id, title or project; --text also searches the messages
    fieldkit agent-sessions read ID [--agent A] [--depth dialogue|full] [--max-chars N]
    fieldkit agent-sessions export ID --out FILE.md        a new private Markdown file
    fieldkit agent-sessions export-all --into DIR [--agent A]   one Markdown file per session and a manifest.json
    fieldkit agent-sessions current [--agent A] [--cwd DIR]     the id of the session running this command (`fk id`):
                                                           from the agent's own environment variable (current.yaml),
                                                           else the newest session in this folder, marked as a guess
    fieldkit agent-sessions table [--all] [--days N] [--agent A] [--wide]   `fk sessions`: one table, like Antigravity's
                                                           sidebar: id, last active, agent, title; a session another
                                                           started sits under it; open sessions only unless --all

Every verb takes --json. Read-only: a store is copied before it is read. A store that is absent here lists nothing."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from .adapters import ADAPTERS
from .core import Ctx, redact_text, render, safe
from fieldkit.core.settings import load_yaml

AGENTS = tuple(ADAPTERS)


def sessions_of(ctx, agents=None, project=""):
    """Every session of the chosen agents (all by default), newest first. One broken store never hides the others."""
    found, problems = [], []
    for name in agents or AGENTS:
        try:
            found.extend(ADAPTERS[name].discover(ctx))
        except Exception as exc:    # a store of an agent this program has never seen: report it, keep going
            problems.append(f"{name}: {type(exc).__name__}: {exc}")
    if project:
        found = [s for s in found if project.casefold() in s.project.casefold()]
    found.sort(key=lambda s: (s.updated, s.agent, s.sid), reverse=True)
    return found, problems


CURRENT_YAML = Path(__file__).with_name("current.yaml")


def _same_folder(a, b):
    """Two folder paths name the same place: separators, a trailing slash and (on Windows) case do not count."""
    def norm(p):
        text = str(p or "").replace("\\", "/").rstrip("/")
        return text.casefold() if os.name == "nt" or ":" in text[:3] else text
    return bool(a) and norm(a) == norm(b)


def current_ids(ctx, agents=None, cwd=""):
    """-> (rows, how). The running session's ids from the variables each agent sets (how = "environment"); when no
    agent set one, the newest session of each agent whose project is `cwd` (how = "guess"). Never raises on a store."""
    table = (load_yaml(CURRENT_YAML.read_text(encoding="utf-8")) or {}).get("agents") or {}
    rows = []
    for name in agents or AGENTS:
        for entry in table.get(name) or []:
            value = (ctx.env.get(entry["env"]) or "").strip()
            if value:
                rows.append({"agent": name, "id": value, "kind": entry.get("kind", "session"),
                             "from": entry["env"], "note": entry.get("note", "")})
    if rows:
        return rows, "environment"
    found, _ = sessions_of(ctx, agents)
    seen = set()
    for session in found:                       # newest first
        if session.agent not in seen and _same_folder(session.project, cwd):
            seen.add(session.agent)
            rows.append({"agent": session.agent, "id": session.sid, "kind": "session",
                         "from": f"newest session in {cwd} ({session.updated[:19]})",
                         "note": " ".join(redact_text(session.title or "").split())[:60]})
    return rows, "guess"


def table_rows(found, show_all=False, days=2, now=None):
    """-> [(depth, session)] in the order a person reads them: newest first, a child right under its parent.
    Open = not archived, where the agent's app records that; else active in the last `days` days."""
    from datetime import datetime, timedelta, timezone
    now = now or datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=days)).isoformat()

    def shown(s):
        if show_all:
            return True
        return (not s.archived) if s.archived is not None else s.updated >= cutoff

    keep = [s for s in found if shown(s)]
    by_key = {}
    for s in keep:
        by_key[s.app_id or s.sid] = s
        by_key[s.sid] = s
    children = {}
    roots = []
    for s in keep:                                   # `found` is newest first, so each list stays newest first
        parent = by_key.get(s.parent) if s.parent else None
        if parent is not None and parent is not s:
            children.setdefault(id(parent), []).append(s)
        else:
            roots.append(s)
    out, seen = [], set()

    def walk(s, depth):
        if id(s) in seen:
            return
        seen.add(id(s))
        out.append((depth, s))
        for child in children.get(id(s), []):
            walk(child, depth + 1)

    for s in roots:
        walk(s, 0)
    return out


def provider_of(session, _rules=[]):
    """The session's AI provider: as the agent recorded it, else from its model name (current.yaml `providers`)."""
    import re
    if session.provider:
        return {"openai": "OpenAI", "anthropic": "Anthropic", "google": "Google"}.get(session.provider.lower(),
                                                                                       session.provider)
    if not _rules:
        _rules.extend((load_yaml(CURRENT_YAML.read_text(encoding="utf-8")) or {}).get("providers") or [])
    for rule in _rules:
        if session.model and re.search(rule["match"], session.model, re.I):
            return rule["provider"]
    return "unknown provider"


def local_time(value):
    from datetime import datetime
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return "-"


def messages_of(ctx, session):
    return list(ADAPTERS[session.agent].messages(ctx, session))


def matches(ctx, session, query, text):
    query = query.casefold()
    if query in f"{session.sid} {session.title} {session.project}".casefold():
        return True
    if text and session.readable:
        try:
            return any(query in m.text.casefold() for m in ADAPTERS[session.agent].messages(ctx, session))
        except (ValueError, OSError):
            return False
    return False


def pick(ctx, sid, agents):
    found, _ = sessions_of(ctx, agents)
    exact = [s for s in found if s.sid == sid]
    if not exact:
        exact = [s for s in found if s.sid.startswith(sid)] if len(sid) >= 6 else []
    if len(exact) != 1:
        raise ValueError(f"{len(exact)} sessions match {sid!r}; give --agent or a longer id (find lists them)")
    return exact[0]


def build_parser():
    parser = argparse.ArgumentParser(prog="fieldkit agent-sessions", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    subs = parser.add_subparsers(dest="action", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--agent", action="append", choices=AGENTS, help="only this agent (repeat for several)")
    common.add_argument("--home", type=Path, help="look in this home folder instead of this user's")
    common.add_argument("--chatgpt", type=Path, help="downloaded ChatGPT export ZIP or conversations JSON")
    common.add_argument("--database", type=Path, help="custom Gorilla OpenCode database")
    common.add_argument("--dir", action="append", type=Path, default=[], help="folder with exported bob-tasks-*.json")
    common.add_argument("--json", action="store_true", dest="json_sub", help="machine-readable output")
    subs.add_parser("agents", parents=[common], help="the agents and where their stores are on this computer")
    lst = subs.add_parser("list", parents=[common], help="every session, newest first")
    lst.add_argument("--project", default="", help="workspace contains this text")
    lst.add_argument("--limit", type=int, default=0)
    find = subs.add_parser("find", parents=[common], help="sessions by id, title or project")
    find.add_argument("query")
    find.add_argument("--text", action="store_true", help="also search message bodies")
    find.add_argument("--limit", type=int, default=0)
    read = subs.add_parser("read", parents=[common], help="print one session")
    read.add_argument("id")
    read.add_argument("--depth", choices=("dialogue", "full"), default="dialogue")
    read.add_argument("--max-chars", type=int, default=0, help="stop after this many characters (0: all)")
    export = subs.add_parser("export", parents=[common], help="write one session to a new Markdown file")
    export.add_argument("id")
    export.add_argument("--out", required=True, type=Path)
    export.add_argument("--depth", choices=("dialogue", "full"), default="dialogue")
    every = subs.add_parser("export-all", parents=[common], help="one Markdown file per session and a manifest")
    every.add_argument("--into", required=True, type=Path)
    every.add_argument("--depth", choices=("dialogue", "full"), default="dialogue")
    every.add_argument("--project", default="")
    tab = subs.add_parser("table", parents=[common], help="open sessions as one table: id, last active, agent, title")
    tab.add_argument("--all", action="store_true", help="also archived and old sessions")
    tab.add_argument("--days", type=int, default=2, help="for agents with no archive state: active in the last N days")
    tab.add_argument("--project", default="", help="workspace contains this text")
    tab.add_argument("--limit", type=int, default=0, help="at most N top-level sessions (0: all)")
    tab.add_argument("--wide", action="store_true", help="full titles (default: cut to fit one line)")
    cur = subs.add_parser("current", parents=[common], help="the id of the session running this command")
    cur.add_argument("--cwd", default="", help="the folder the session works in (default: this one)")
    # The top help lists every subcommand's options, so one --help shows the whole command (the card check reads it).
    parser.epilog = "".join(sub.format_usage() for sub in subs.choices.values())
    return parser


def publish(path, content):
    path = Path(path)
    if path.suffix.lower() != ".md":
        raise ValueError("output must be a new .md file")
    with open(path, "xb") as stream:     # refuses to overwrite
        stream.write(content.encode("utf-8"))


def say(args, data, lines):
    if args.json or getattr(args, "json_sub", False):
        print(json.dumps(data, ensure_ascii=False))
    else:
        for line in lines:
            print(line)


def run(args):
    ctx = Ctx(chatgpt=args.chatgpt, database=args.database, dirs=list(args.dir))
    if args.home:
        ctx.home = Path(args.home)
        ctx.env = {k: v for k, v in os.environ.items() if k not in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "APPDATA",
                                                                    "XDG_CONFIG_HOME", "XDG_DATA_HOME")}
    agents = args.agent
    try:
        if args.action == "agents":
            rows = []
            for name in agents or AGENTS:
                adapter = ADAPTERS[name]
                stores = [{"label": label, "path": str(path), "present": Path(path).exists()}
                          for label, path in adapter.stores(ctx)]
                rows.append({"agent": name, "what": adapter.label, "stores": stores})
            say(args, rows, [f"{r['agent']:17} {r['what']}\n" + "".join(
                f"    {'yes' if s['present'] else 'no ':3} {s['label']}: {s['path']}\n" for s in r["stores"]).rstrip()
                             for r in rows])
            return 0
        if args.action == "table":
            found, problems = sessions_of(ctx, agents, args.project)
            rows = table_rows(found, args.all, args.days)
            if args.limit:
                tops = [i for i, (depth, _) in enumerate(rows) if depth == 0]
                rows = rows[:tops[args.limit]] if len(tops) > args.limit else rows
            ids = [s.app_id or s.sid for _, s in rows]
            width = max([len(i) for i in ids] + [2])
            # One section per agent, in the fixed alphabetical order of ADAPTERS (equal footing, not a preference);
            # a child always sits in its parent's section, right under it.
            by_agent, current = {}, None
            for (depth, s), sid in zip(rows, ids):
                if depth == 0:
                    current = (s.agent, provider_of(s))
                by_agent.setdefault(current[0], {}).setdefault(current[1], []).append((depth, s, sid))
            mwidth = max([len(s.model or "-") for _, s in rows] + [5])
            lines = []
            for name in AGENTS:
                providers = by_agent.get(name)
                if not providers:
                    continue
                every = [row for group in providers.values() for row in group]
                tops = sum(1 for d, _, _ in every if d == 0)
                label = ADAPTERS[name].label.split(" (")[0]
                head = f"== {label} ({name}): {tops} session(s), {len(every) - tops} started by another "
                lines += ["", head + "=" * max(3, 100 - len(head))]
                for provider in sorted(providers, key=lambda p: (p == "unknown provider", p.casefold())):
                    group = providers[provider]
                    lines += [f"  -- {provider}: {sum(1 for d, _, _ in group if d == 0)} session(s)",
                              f"  {'ID':{width}}  {'LAST ACTIVE':16}  {'MODEL':{mwidth}}  TITLE"]
                    for depth, s, sid in group:
                        title = " ".join(redact_text(s.title or "").split()).lstrip("# ") or "(no title)"
                        title = ("  " * (depth - 1) + "└ " if depth else "") + title
                        if not args.wide and len(title) > 70:
                            title = title[:69] + "…"
                        mark = "  (archived)" if s.archived else ""
                        lines.append(f"  {sid:{width}}  {local_time(s.updated):16}  {s.model or '-':{mwidth}}  {title}{mark}")
            quiet = [n for n in (agents or AGENTS) if n not in by_agent]
            if not rows:
                lines = ["No open session found." + ("" if args.all else " NEXT: fk sessions --all")]
            else:
                lines.append("")
                if quiet:
                    lines.append(f"No open sessions: {', '.join(quiet)}.")
                lines.append(f"{sum(1 for d, _ in rows if d == 0)} session(s) in {len(by_agent)} agent(s). Open = not "
                             f"archived in the agent's app, else active in the last {args.days} day(s); --all shows "
                             f"every session.")
            say(args, {"sessions": [dict(s.row(), depth=d, provider=provider_of(s)) for d, s in rows],
                       "problems": problems}, lines)
            for problem in problems:
                print(f"agent-sessions: {problem}", file=sys.stderr)
            return 0
        if args.action == "current":
            rows, how = current_ids(ctx, agents, args.cwd or os.getcwd())
            lines = [f"{r['agent']:17} {r['kind']:8} {r['id']}   ({r['from']}{'; ' + r['note'] if r['note'] else ''})"
                     for r in rows]
            if how == "guess" and rows:
                lines.append("GUESS: no agent set its session variable here; these are the newest sessions in this "
                             "folder. NEXT: run it from inside the session, or add the agent's variable to current.yaml")
            if not rows:
                lines = ["No session found: no agent variable is set and no session's project is this folder.",
                         "NEXT: fieldkit agent-sessions list --project WORDS"]
            say(args, {"how": how, "ids": rows}, lines)
            return 0 if rows else 3
        if args.action in ("list", "find"):
            found, problems = sessions_of(ctx, agents, getattr(args, "project", ""))
            if args.action == "find":
                found = [s for s in found if matches(ctx, s, args.query, args.text)]
            if args.limit:
                found = found[:args.limit]
            say(args, {"sessions": [s.row() for s in found], "problems": problems},
                [f"{s.agent}\t{s.sid}\t{s.updated[:19]}\t{'readable' if s.readable else 'native only'}\t"
                 f"{' '.join(redact_text(s.title).split())}" for s in found])
            for problem in problems:
                print(f"agent-sessions: {problem}", file=sys.stderr)
            return 0
        if args.action in ("read", "export"):
            session = pick(ctx, args.id, agents)
            text = render(session, messages_of(ctx, session), args.depth)
            if args.action == "export":
                publish(args.out, text)
                say(args, {"exported": str(args.out), "agent": session.agent, "id": session.sid},
                    [f"Exported {args.out}"])
            else:
                if args.max_chars:
                    text = text[:args.max_chars]
                say(args, {"agent": session.agent, "id": session.sid, "text": text}, [text])
            return 0
        if args.action == "export-all":
            found, problems = sessions_of(ctx, agents, args.project)
            args.into.mkdir(parents=True, exist_ok=True)
            manifest = []
            for session in found:
                row = session.row()
                try:
                    text = render(session, messages_of(ctx, session), args.depth)
                    name = f"{session.agent}__{safe(session.sid, 48)}__{safe(session.title, 40)}.md"
                    publish(args.into / name, text)
                    row.update(file=name, sha256=hashlib.sha256(text.encode("utf-8")).hexdigest())
                except FileExistsError:
                    row["error"] = "file exists, not overwritten"
                except (ValueError, OSError) as exc:
                    row["error"] = str(exc)
                manifest.append(row)
            (args.into / "manifest.json").write_text(
                json.dumps({"sessions": manifest, "problems": problems}, indent=2, ensure_ascii=False), encoding="utf-8")
            ok = sum(1 for r in manifest if "file" in r)
            say(args, {"exported": ok, "total": len(manifest), "into": str(args.into)},
                [f"Exported {ok} of {len(manifest)} sessions to {args.into}"])
            return 0
    except (ValueError, OSError, FileExistsError) as exc:
        print(f"agent-sessions: {exc}", file=sys.stderr)
        return 1
    finally:
        ctx.snap.close()
    return 2


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["control"] or argv[:2] == ["table", "control"]:     # G15.39: fk session.control
        from fieldkit.sessioncontrol import cli as control_cli
        return control_cli.main(argv[argv.index("control") + 1:])
    if os.name == "nt" and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    return run(build_parser().parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
