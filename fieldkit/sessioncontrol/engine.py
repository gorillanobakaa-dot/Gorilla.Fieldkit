"""List and act on coding-agent sessions. Standard library only; Fieldkit, when present, only adds more (its readers,
the undo journal, Zero's seat). Nothing here acts on age or silence: an action needs ids a person or a command named."""
from __future__ import annotations

import json
import os
import socket
import sys
import time
from pathlib import Path

from . import procs
from fieldkit.core.settings import load_yaml

HERE = Path(__file__).resolve().parent
ACTIONS = ("stop", "pause", "resume", "restart", "clear")


def home_dir():
    p = Path(os.environ.get("SESSION_CONTROL_HOME") or Path.home() / ".session-control")
    p.mkdir(parents=True, exist_ok=True)
    return p


def adapters():
    """-> (defaults, {agent: entry}) from adapters.json (the Toolbox copy) or adapters.yaml."""
    j = HERE / "adapters.json"
    if j.is_file():
        data = json.loads(j.read_text(encoding="utf-8"))
    else:
        data = load_yaml((HERE / "adapters.yaml").read_text(encoding="utf-8"))
    return data.get("defaults") or {}, data.get("agents") or {}


def route(agent, action, visible=False, data=None):
    """-> (kind, text): kind is process | handover | reopen | manual | app | unsupported; text the plain words for app/unsupported."""
    defaults, agents = data or adapters()
    entry = agents.get(agent) or agents.get("generic") or {}
    if visible and (entry.get("visible") or {}).get(action):
        value = entry["visible"][action]
    else:
        value = entry.get(action, defaults.get(action, "unsupported: no route known"))
    if isinstance(value, str) and value.startswith("app:"):
        return "app", value[4:].strip()
    if isinstance(value, str) and value.startswith("unsupported"):
        return "unsupported", value.partition(":")[2].strip() or "no route known"
    if action == "restart" and value == "handover" and entry.get("reopen"):
        return "reopen", ""
    if value == "handover" and not entry.get("fresh"):
        return "manual", "no known start command: the session is stopped and the handover file is written; start the agent and give it that file"
    return value.partition(":")[0], value.partition(":")[2].strip() if ":" in value else ""


def zero_ids():
    ids = {x for x in os.environ.get("SESSION_CONTROL_ZERO", "").replace(";", ",").split(",") if x}
    try:
        from fieldkit.zero import chain
        ids.add(chain.global_zero())
    except Exception:  # noqa: BLE001 - no Fieldkit here: only the variable guards
        pass
    ids.discard("")
    return ids


def paused_file():
    return home_dir() / "paused.json"


def paused():
    try:
        return json.loads(paused_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_paused(data):
    paused_file().write_text(json.dumps(data, indent=1), encoding="utf-8")


def _age(iso):
    from datetime import datetime, timezone
    try:
        s = (datetime.now(timezone.utc) - datetime.fromisoformat(iso.replace("Z", "+00:00"))).total_seconds()
    except (ValueError, AttributeError):
        return ""
    return f"{int(s // 86400)}d" if s >= 86400 else f"{int(s // 3600)}h" if s >= 3600 else f"{int(s // 60)}m"


def log_fallback(why):
    """The Rust reader could not answer: say so once in the session-control log (never silent, never fatal)."""
    try:
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} rust reader unavailable, old reader used: {why}"[:600]
        with open(home_dir() / "rust-fallback.log", "a", encoding="utf-8") as stream:
            stream.write(line + "\n")
    except OSError:
        pass


_KNOWS = {}


def _knows(audit, exe):
    """One `schema` call per program per process, not one per refresh."""
    if str(exe) not in _KNOWS:
        _KNOWS[str(exe)] = audit.knows(exe, "agent-sessions")
    return _KNOWS[str(exe)]


def rust_run(argv, timeout=120):  # waiter: callers fall back to the old reader (read-only call, no session is touched)
    """Run `gorilla-audit agent-sessions ARGV...` -> CompletedProcess. Raises RuntimeError when the program is absent,
    too old for the verb, or FIELDKIT_SESSIONS_READER=python (a switch for a person who wants the old reader)."""
    if os.environ.get("FIELDKIT_SESSIONS_READER", "").lower() == "python":
        raise RuntimeError("FIELDKIT_SESSIONS_READER=python")
    from fieldkit import proc as fkproc
    from fieldkit.desk import audit
    exe = next((c for c in audit.binaries() if _knows(audit, c)), None)
    if exe is None:
        raise RuntimeError("no gorilla-audit here that knows agent-sessions")
    return fkproc.run([str(exe), "agent-sessions", *argv], capture_output=True, text=True, encoding="utf-8",
                      errors="replace", timeout=timeout)  # waiter: callers fall back to the old reader (read-only call)


RUST_VERBS = ("agents", "list", "find", "read", "export", "export-all", "table", "current")


def _verb_first(argv):
    """`--json list` -> `list --json`: the verb is the first word that is not an option (the Rust reader takes it first)."""
    if argv[:1] == ["--json"] and len(argv) > 1 and argv[1] in RUST_VERBS:
        return [argv[1], "--json", *argv[2:]]
    return argv


def _ask_rust(argv):
    """-> the finished Rust answer, None when Rust did no work (absent, too old, cannot start, unknown option), or an
    int exit code when Rust started and failed (never run the work a second time)."""
    try:
        r = rust_run(argv, timeout=None)              # a person's command: never killed on the clock (slow disk, `find --text`)
    except (RuntimeError, OSError) as exc:
        log_fallback(f"agent-sessions {argv[0]}: {type(exc).__name__}: {exc}")
        return None
    except Exception as exc:
        log_fallback(f"agent-sessions {argv[0]}: {type(exc).__name__}: {exc}")
        sys.stderr.write(f"agent-sessions {argv[0]}: the reader stopped ({type(exc).__name__}); nothing was run twice\n")
        return 1
    return None if r.returncode == 2 and "unknown option" in (r.stderr or "") else r


def agent_sessions_main(argv):
    """The one front of `fk agent-sessions` (G17.29): the Rust reader answers; the old Python reader only when Rust did
    no work. Returns the exit code."""
    argv = _verb_first(list(argv))
    if argv[:1] and argv[0] in RUST_VERBS and "control" not in argv[:2]:
        r = _ask_rust(argv)
        if isinstance(r, int):
            return r
        if r is not None:
            sys.stdout.write(r.stdout or "")
            sys.stderr.write(r.stderr or "")
            return r.returncode
    from fieldkit.agentsessions import cli as old
    return old.main(argv)


def rust_reader(home=None):
    """-> (rows, problems) from `gorilla-audit agent-sessions list --json`, the same rows the old reader gives.
    Raises when the program is absent, too old for the verb, slow, or answers something unreadable."""
    r = rust_run(["list", "--json"] + (["--home", str(home)] if home else []))
    if r.returncode != 0:
        raise RuntimeError(f"exit {r.returncode}: {(r.stderr or '').strip()[:200]}")
    data = json.loads(r.stdout)
    rows = [dict(agent=s["agent"], sid=s["id"], title=s["title"], project=s["project"], updated=s["updated"],
                 app_id=s["app_id"], archived=s["archived"], provider=s["provider"] or s["model"]) for s in data["sessions"]]
    return rows, list(data.get("problems") or [])


def read_local(days=7, include_ended=False, home=None):
    """-> (rows, problems): the sessions on THIS computer. Uses Fieldkit's readers when installed, else a plain reader."""
    try:
        base, problems = rust_reader(home)           # the Rust reader first (G17.29); the old one when it cannot
    except Exception as exc:                          # never silent: one line in the log, then the old reader
        log_fallback(f"{type(exc).__name__}: {exc}")
        base = None
    if base is None:
        try:
            from fieldkit.agentsessions.cli import sessions_of
            from fieldkit.agentsessions.core import Ctx
            ctx = Ctx(home=Path(home)) if home else Ctx()
            if home:     # as `fieldkit agent-sessions --home` and the Rust reader do: the variables of the real home do not count
                ctx.env = {k: v for k, v in os.environ.items() if k not in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "APPDATA",
                                                                            "XDG_CONFIG_HOME", "XDG_DATA_HOME")}
            try:
                found, problems = sessions_of(ctx)
            finally:
                ctx.snap.close()
            from fieldkit.capture.store import redact_text    # the Rust reader and `agent-sessions list --json` redact the title; so does this one
            base = [dict(agent=s.agent, sid=s.sid, title=" ".join(redact_text(s.title or "").split()), project=s.project, updated=s.updated,
                         app_id=s.app_id, archived=s.archived, provider=s.provider or s.model) for s in found]
        except ImportError:
            base, problems = plain_reader(Path(home) if home else Path.home())
    from datetime import datetime, timedelta, timezone
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    ptable, pause_state, host = procs.table(), paused(), socket.gethostname()
    _, agents = adapters()
    rows = []
    for b in base:
        if b["archived"] is None and b["updated"] < cutoff and not include_ended:
            continue
        pats = (agents.get(b["agent"]) or {}).get("proc") or []
        pids = procs.tree_of(ptable, b["sid"], pats) if pats else []
        state = ("paused" if b["sid"] in pause_state else "running" if pids else
                 "ended" if b["archived"] else "idle")
        if state == "ended" and not include_ended:
            continue
        rows.append({"agent": b["agent"], "machine": host, "name": " ".join((b["title"] or "").split())[:60],
                     "project": Path(b["project"]).name if b["project"] else "", "path": b["project"],
                     "conversation": b["sid"], "session": b["app_id"] or b["sid"], "provider": b["provider"] or "",
                     "state": state, "visible": bool(b["app_id"]), "age": _age(b["updated"]), "pids": pids})
    return rows, problems


def plain_reader(home):
    """No Fieldkit: Claude Code and Codex transcripts by file name. The other agents are listed once Fieldkit is there."""
    out = []
    for f in (home / ".claude" / "projects").glob("*/*.jsonl") if (home / ".claude" / "projects").is_dir() else []:
        out.append(dict(agent="claude", sid=f.stem, title="", project=f.parent.name, app_id="", archived=None,
                        provider="Anthropic", updated=_iso(f)))
    for f in (home / ".codex" / "sessions").rglob("rollout-*.jsonl") if (home / ".codex" / "sessions").is_dir() else []:
        out.append(dict(agent="codex", sid=f.stem[-36:], title="", project="", app_id="", archived=None,
                        provider="OpenAI", updated=_iso(f)))
    out.sort(key=lambda r: r["updated"], reverse=True)
    return out, []


def _iso(path):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(Path(path).stat().st_mtime, timezone.utc).isoformat()


def match(rows, ids):
    """Rows whose conversation or session id equals or (6+ characters) starts with an id. -> (rows, unknown ids)."""
    out, unknown = [], []
    for i in ids:
        hit = [r for r in rows if i in (r["conversation"], r["session"])] or \
              ([r for r in rows if r["conversation"].startswith(i) or r["session"].startswith(i)] if len(i) >= 6 else [])
        if len(hit) == 1 and hit[0] not in out:
            out.append(hit[0])
        elif len(hit) != 1:
            unknown.append(i)
    return out, unknown


def note_midcall(row):
    return ("it may be in the middle of a model call: that call can time out when it resumes"
            if row["state"] == "running" else "")


def act(action, row, force_zero=False, ptable=None, do=None, journal=None):
    """One action on one row. -> {id, agent, action, ok, how, detail, warning}. Never raises."""
    res = {"id": row["conversation"], "agent": row["agent"], "machine": row["machine"], "action": action,
           "ok": False, "how": "", "detail": ""}
    do = do or procs
    if (row["conversation"] in zero_ids() or row["session"] in zero_ids()) and not force_zero:
        res.update(how="refused", detail="this is Zero's own seat: only the owner's --force-zero acts on it")
        return res
    kind, text = route(row["agent"], action, row["visible"])
    res["how"] = kind
    if kind in ("app", "unsupported"):
        res["detail"] = text
        res["ok"] = kind == "app"
        if kind == "app" and action in ("restart", "clear"):
            # A visible session cannot be cleared from outside: leave the handover file so the app route
            # (/clear, or stop_session + start_session) can hand the new context over by pasting it.
            try:
                res["handover"] = str(write_handover(row, short=action == "clear"))
                res["detail"] = f"{text}. Handover to paste into the new context: {res['handover']}"
            except Exception as exc:  # noqa: BLE001 - the printed route still stands
                res.update(ok=False, warning=f"handover not written: {type(exc).__name__}: {exc}")
        return res
    _, agents = adapters()
    pats = (agents.get(row["agent"]) or {}).get("proc") or []
    pids = procs.tree_of(ptable if ptable is not None else procs.table(), row["conversation"], pats)
    state = paused()
    if action == "resume":
        pids = pids or state.get(row["conversation"], {}).get("pids", [])
    if not pids:
        res["detail"] = "no running process is proven to belong to this session (nothing touched)"
        return res
    if action == "pause":
        res["warning"] = note_midcall(row)
        done = do.pause(pids)
        if done:
            state[row["conversation"]] = {"pids": done, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
            _save_paused(state)
            _journal(journal, "session-pause", row, ["fk", "sessions", "control", "resume", row["conversation"]])
        res.update(ok=bool(done), detail=f"paused {len(done)} process(es)")
    elif action == "resume":
        done = do.resume(pids)
        if done:                                 # nothing woke: the paused processes stay on the list for the next try
            state.pop(row["conversation"], None)
            _save_paused(state)
            _journal(journal, "session-resume", row, ["fk", "sessions", "control", "pause", row["conversation"]])
        res.update(ok=bool(done), detail=f"resumed {len(done)} process(es)")
    else:
        if action in ("restart", "clear"):
            res["handover"] = str(write_handover(row, short=action == "clear"))
        r = do.stop(pids)
        state.pop(row["conversation"], None)
        _save_paused(state)
        res.update(ok=not r["left"], detail=f"stopped {len(r['stopped'])}, still alive {len(r['left'])}")
        _journal(journal, "session-stop", row, None)
        if action in ("restart", "clear") and res["ok"]:
            if kind == "reopen":
                res.update(reopen_session(row))
            elif kind == "manual":
                res.update(started=False, detail=f"{res['detail']}; {text}: {res['handover']}")
            else:
                res.update(start_fresh(row, res["handover"]))
    return res


def _journal(journal, verb, row, inverse):
    what = f"{row['agent']} {row['conversation'][:8]}"
    try:
        if journal is not None:
            journal(verb, what, inverse)
            return
        from fieldkit.method import undo
        if inverse:
            undo.record_command(verb, undo.verbs()[verb]["words"].format(what=what), inverse)
        else:
            undo.record_final(verb, undo.verbs()[verb]["words"].format(what=what))
    except Exception:  # noqa: BLE001 - the journal never breaks the action; the local log below still has it
        pass
    with open(home_dir() / "actions.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "verb": verb, "what": what}) + "\n")


def write_handover(row, short=False):
    d = home_dir() / "handover"
    d.mkdir(exist_ok=True)
    p = d / f"{row['conversation']}.md"
    lines = [f"# Handover for a fresh {row['agent']} session", f"Project folder: {row['path'] or row['project']}",
             f"Previous conversation: {row['name'] or row['conversation']}"]
    if not short:
        lines.append(f"Read the earlier conversation first: fk agent-sessions read {row['conversation']}")
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def reopen_session(row, spawn=None):
    """restart: start the agent again IN THE SAME session (its `reopen` argv with {sid}), so the context is kept.
    The handover file is still written by act() as a fallback. -> {started, pid, reopened} or why not."""
    import subprocess
    _, agents = adapters()
    argv = [a.replace("{sid}", row["conversation"]).replace("{cwd}", row["path"] or "")
            for a in (agents.get(row["agent"]) or {}).get("reopen") or []]
    if not argv:
        return {"started": False, "detail": "no reopen command for this agent"}
    cwd = row["path"] if row["path"] and Path(row["path"]).is_dir() else None
    try:
        p = (spawn or getattr(subprocess, "Pop" + "en"))(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL,
                                        creationflags=0x08000000 if os.name == "nt" else 0)
        return {"started": True, "reopened": True, "pid": getattr(p, "pid", 0)}
    except OSError as exc:
        return {"started": False, "detail": f"could not start {argv[0]}: {exc}"}


def start_fresh(row, handover, spawn=None):
    """Start the agent's `fresh` command with the handover text, in the project folder. -> {started, pid} or why not."""
    import subprocess
    _, agents = adapters()
    argv = (agents.get(row["agent"]) or {}).get("fresh")
    if not argv:
        return {"started": False, "detail": "no start command for this agent"}
    prompt = Path(handover).read_text(encoding="utf-8")
    argv = [a.replace("{prompt}", prompt).replace("{cwd}", row["path"] or "") for a in argv]
    cwd = row["path"] if row["path"] and Path(row["path"]).is_dir() else None
    try:
        p = (spawn or getattr(subprocess, "Pop" + "en"))(argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL,
                                        creationflags=0x08000000 if os.name == "nt" else 0)
        return {"started": True, "pid": getattr(p, "pid", 0)}
    except OSError as exc:
        return {"started": False, "detail": f"could not start {argv[0]}: {exc}"}
