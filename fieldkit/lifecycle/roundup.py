"""A roundup of the open desktop sessions WITHOUT waking any of them (owner, 2026-12-06: one coordinator messaged nine
sessions for sitreps; each re-read its whole context and the 5-hour limit lost 20%, the idle sessions had cost nothing).
Plain code, no model, no message to any session: it reads the app's session records and the transcripts on disk.

    fieldkit roundup sitreps [--all] [--json]       one line per unarchived session (title, state, last activity, PRs,
                                                    its last report) and the combined report; archived ones only
                                                    with --all
    fieldkit roundup handover [--out DIR]           one brief file per open session (what it was doing, its last
                                                    report verbatim, the branch, PRs) plus FINISHER.md that points a
                                                    fresh session at them; nothing is sent anywhere
    fieldkit roundup retire [--json]                which sessions have a brief and are idle: those can be archived;
                                                    it archives nothing (the app's archive_session does, behind the
                                                    sitrep, permanence and nested gates)

Providers: every agent Fieldkit can read (fieldkit/tokens/session_cost.py ADAPTERS: Claude Code desktop and CLI,
Codex/ChatGPT, Antigravity/agy, Gorilla OpenCode, and any other agent that writes the generic usage contract: Kiro,
Qwen, IBM Bob through a wrapper) is listed with its provider. The last report is read from the transcript when it is
JSONL (any assistant message shape), else from a sidecar `<session>.report.md` next to the transcript or usage file,
which a wrapper for a provider with no readable log writes; with neither, the row says so and keeps the facts
(title, folder, branch, PRs, last activity). A provider whose store nobody has seen (IBM Bob) shows no sessions,
never invented ones. `--source NAME` limits to one provider, `--hours N` how far back the non-desktop ones look.

The tool router also uses fanout_refusal(): a message to more than FANOUT_MAX different sessions inside
FANOUT_MINUTES is refused with the command above. Both send tools count the same (the app's send_message and Claude
Code's SendMessage), and the window is PER SENDER (2026-12-10: one machine-wide window was nearly always full with ten
sessions, so honest reports were refused while the cost cap measured nothing per session).

    fieldkit roundup allow --up-chain --until today|session [--session ID]   OWNER ONLY (owner, 2026-12-10, item 417):
                                                    reports UP the chain (to the Zero seat holder's session or to
                                                    the session that started the sender) are not counted, until
                                                    midnight or for one named session; logged, shown on every hook
                                                    line while active, expires by itself
    fieldkit roundup allow --off                    ends it now (anyone may narrow it)
    fieldkit roundup allow                          what is active

No permanent exemption and no hidden override (the former FIELDKIT_FANOUT_OK=1 was invisible to the owner): 20-40
sessions talking freely across devices can run a user's API bill up fast, so only the owner opens the door, for a day.
"""
import argparse
import contextlib
from ..core import heldfile
import json
import os
import re
import sys
import time
from pathlib import Path
from .roles import kept

REPORT_CHARS = 1800
FANOUT_MAX = 5          # owner 2026-12-13: at most 5 open sessions, so Zero must reach all 5 (was 2: blocked relays)
FANOUT_MINUTES = 15


def _out_dir():
    from ..core.settings import state_root
    return state_root(Path(__file__).resolve().parents[2]) / "state" / "roundup"


def _text(msg):
    c = (msg or {}).get("content")
    if isinstance(c, str):
        return c
    out = []
    for b in c or []:
        if isinstance(b, dict) and b.get("type") == "text":
            out.append(b.get("text") or "")
    return "\n".join(out)


def _fold_line(facts, raw):
    """One transcript line into the facts (in place)."""
    facts["lines"] += 1
    try:
        d = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return
    if not isinstance(d, dict) or d.get("isSidechain"):
        return
    kind = d.get("type")
    if kind == "assistant":
        msg = d.get("message") or {}
        for b in msg.get("content") or []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                facts["calls"] += 1
        t = _text(msg).strip()
        if len(t) >= 40:
            facts["last_report"] = t
    elif kind == "user" and not d.get("isMeta"):
        t = _text(d.get("message")).strip()
        if t and not t.startswith("<") and "cross-session-message" not in t[:200]:
            facts["last_user"] = t


def _head(fh, n=512):
    """A hash of the first n bytes: a transcript only grows, so its start stays the same."""
    import hashlib
    fh.seek(0)
    return hashlib.sha1(fh.read(n)).hexdigest()


def read_transcript(path, cache=None):
    """-> {last_report, last_user, calls, lines}: the last assistant text of 40+ characters, the last real user
    message, and how many tool calls it made. A missing file gives empty facts.
    With `cache` (a file): what was read is kept per transcript (how far, and the facts up to there); the next call reads
    only the lines added since. A transcript that is shorter, or whose first 512 bytes changed, is read whole again.
    Read line by line, never whole into memory."""
    facts = {"last_report": "", "last_user": "", "calls": 0, "lines": 0}
    if not path:
        return facts
    try:
        fh = open(path, "rb")
    except OSError:
        return facts
    kept_all = _read_json(cache) if cache else {}
    key, off = str(path), 0
    with fh:
        size = os.fstat(fh.fileno()).st_size
        if cache:
            old = kept_all.get(key) or {}
            hlen = int(old.get("hlen") or 0)
            if 0 < int(old.get("off") or 0) <= size and hlen and old.get("head") == _head(fh, hlen) \
                    and isinstance(old.get("facts"), dict):
                facts.update(old["facts"])
                off = int(old["off"])
        fh.seek(off)
        saved = dict(facts)
        for raw in fh:
            if raw.endswith(b"\n"):
                _fold_line(facts, raw)
                off += len(raw)
                saved = dict(facts)
            else:                                              # a line the writer has not finished: shown now, kept only once whole
                _fold_line(facts, raw)
        hlen = min(512, off)
        newhead = _head(fh, hlen) if cache and off else ""
    if cache:
        kept_all = {k: v for k, v in kept_all.items() if os.path.exists(k)}
        kept_all[key] = {"head": newhead, "hlen": hlen, "off": off, "facts": saved}
        with contextlib.suppress(OSError):
            Path(cache).parent.mkdir(parents=True, exist_ok=True)
            tmp = Path(str(cache) + f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(kept_all), encoding="utf-8")
            heldfile.replace(tmp, cache, reopen=False)
    return facts


def _read_json(p):
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _msg_text(d):
    """The assistant text of one transcript line, whatever the provider's shape: Claude {type: assistant, message:
    {content: [{type: text}]}}, Codex {payload: {role: assistant, content: [{type: output_text}]}} or
    {payload: {type: agent_message, message}}, a plain {role: assistant, content}."""
    if not isinstance(d, dict):
        return ""
    box = d.get("payload") if isinstance(d.get("payload"), dict) else (
        d.get("message") if isinstance(d.get("message"), dict) else d)
    role = box.get("role") or d.get("role") or d.get("type")
    if box.get("type") == "agent_message" and isinstance(box.get("message"), str):
        return box["message"]
    if role not in ("assistant", "model", "agent"):
        return ""
    c = box.get("content", box.get("text", d.get("content")))
    if isinstance(c, str):
        return c
    return "\n".join((b.get("text") or b.get("output_text") or "") for b in c or [] if isinstance(b, dict))


def last_report_any(path):
    """-> the last assistant message of 40+ characters of any provider's JSONL transcript, or the sidecar
    `<stem>.report.md` a wrapper wrote; "" when the store is not readable text."""
    if not path:
        return ""
    path = Path(str(path))
    side = path.with_name(path.stem + ".report.md")
    try:
        if side.is_file():
            return side.read_text(encoding="utf-8", errors="replace").strip()
        if path.suffix != ".jsonl" or not path.is_file():
            return ""
        best = ""
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    t = _msg_text(json.loads(line)).strip()
                except ValueError:
                    continue
                if len(t) >= 40:
                    best = t
        return best
    except OSError:
        return ""


def _epoch(v, fallback=0.0):
    """A timestamp as seconds: a number, or the ISO string some adapters keep."""
    if isinstance(v, (int, float)):
        return float(v)
    try:
        from datetime import datetime
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return fallback


def gather_others(source="all", hours=72, now=None):
    """-> rows for every non-Claude-desktop provider (Codex, Antigravity, OpenCode, generic-contract agents) whose
    session changed in the last `hours`, through the same adapters `fieldkit rotate` reads."""
    from ..tokens import rotate, session_cost as sc
    rows = []
    for a in sc.adapters_for(source):
        if a.name == "claude-code":
            continue
        for _a, p in rotate.sessions(hours, [a], now):
            try:
                f = rotate.measure(a, p)
            except Exception:  # noqa: BLE001 - one unreadable store never stops the roundup
                f = {}
            prs = [{"url": u, "state": ""} for u in (f.get("prs") or [])] if isinstance(f.get("prs"), list) else []
            rows.append({
                "id": f"{a.name}:{p.stem}", "provider": a.name, "title": f.get("title") or p.stem, "archived": False,
                "cwd": f.get("cwd") or "", "last": _epoch(f.get("last"), p.stat().st_mtime), "parent": "", "prs": prs,
                "calls": f.get("calls") or 0, "last_user": f.get("task") or "", "last_report": last_report_any(p),
                "transcript": str(p)})
    return rows


def gather(include_archived=False, dirs=None, env=None, source="all", hours=72):
    rows = gather_desktop(include_archived, dirs, env) if source in ("all", "claude-code") else []
    rows += gather_others(source, hours)
    rows.sort(key=lambda r: -(r["last"] or 0))
    return rows


def gather_desktop(include_archived=False, dirs=None, env=None):
    """-> one dict per desktop session record, newest first, with the transcript facts."""
    from . import desktop
    rows = []
    me = (env or os.environ).get("CLAUDE_CODE_HOST_SESSION_ID", "")
    for s in desktop.sessions(dirs):
        if (s["archived"] and not include_archived) or (me and s["id"] == me):
            continue
        path = desktop.transcript(s["cli"], env)
        f = read_transcript(path, cache=_out_dir() / "transcript-facts.json")
        rows.append({
            "id": s["id"], "provider": "claude-code", "title": s["title"] or "(untitled)", "archived": s["archived"], "cwd": s["cwd"],
            "last": s["last"], "parent": s["parent"], "prs": s["prs"], "calls": f["calls"],
            "last_user": f["last_user"], "last_report": f["last_report"], "transcript": str(path or ""),
        })
    return rows


def _when(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "?"


def _clip(s, n=REPORT_CHARS):
    s = (s or "").strip()
    return s if len(s) <= n else s[:n].rstrip() + " ..."


def render(rows):
    out = [f"# Roundup of {len(rows)} sessions ({time.strftime('%Y-%m-%d %H:%M')}); nobody was woken", ""]
    for r in rows:
        prs = ", ".join(f"{p['url'].rsplit('/', 1)[-1]} {p['state']}" for p in r["prs"]) or "no PR"
        out += [f"## {r['title']}  [{r['id'][:22]}]",
                f"- provider {r.get('provider', 'claude-code')}; last activity {_when(r['last'])}; {r['calls']} tool calls; {prs}; cwd {r['cwd']}",
                f"- last asked: {_clip(r['last_user'], 300) or '-'}",
                "- last report:", "", _clip(r["last_report"]) or "(none)", ""]
    return "\n".join(out)


def _key(r):
    """The 8 characters a brief file name carries: a desktop session id's first 8 after `local_`, else the
    transcript stem's first 8 (other providers)."""
    i = r["id"]
    return i[6:14] if i.startswith("local_") else re.sub(r"\W", "", i.split(":", 1)[-1])[:8]


def brief(r):
    return "\n".join([
        f"# Brief: {r['title']}", "",
        f"Session {r['id']} on {r.get('provider', 'claude-code')} (stays asleep, never message it). Folder {r['cwd']}. Last activity {_when(r['last'])}.",
        "", "## What it was last asked", "", _clip(r["last_user"], 1200) or "-", "",
        "## Its last report, in full", "", kept(r["last_report"]) or "(none)", "",
        f"(the whole transcript, if a word was left out: {r.get('transcript') or 'none on disk'})", "",
        "## Rules for the finisher", "",
        "- Do only the LEFT items of the report above; skip anything the report says is done.",
        "- Owner-only decisions: `fieldkit inbox add TITLE WHY`, then continue.",
        "- Never touch fan or TPFanControl work, LFM2 work, or release publishing (held by the owner).", ""])


FINISHER = """# Finisher: close the open work of {n} sessions, one by one

You are ONE fresh session. The old sessions stay asleep: never message, resume or wake them. Read the briefs in
this folder ({folder}), in the order below, and finish each one's LEFT items. After each: commit, `fieldkit ship
push --auto`, then tick it in this file. Ask no questions: owner-only decisions go to `fieldkit inbox add`.
Run `fieldkit rotate check` between briefs; on ROTATE hand over and continue in the successor. When a brief is done,
`fieldkit roundup retire` lists its session as ready to archive.

{order}
"""


def handover(out=None, rows=None):
    rows = rows if rows is not None else gather()
    out = Path(out) if out else _out_dir() / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    names = []
    for i, r in enumerate(rows, 1):
        name = f"{i:02d}-{_key(r)}.md"
        (out / name).write_text(brief(r), encoding="utf-8")
        names.append(f"- [ ] {name}: {r['title']}")
    (out / "ROUNDUP.md").write_text(render(rows), encoding="utf-8")
    (out / "FINISHER.md").write_text(FINISHER.format(n=len(rows), folder=out, order="\n".join(names)),
                                     encoding="utf-8")
    return out


def retire(folder=None, rows=None, idle_minutes=30, now=None):
    """-> sessions that have a brief in the newest handover folder and are quiet: ready to archive."""
    base = _out_dir()
    folder = Path(folder) if folder else (sorted(p for p in base.glob("*") if p.is_dir())[-1:] or [None])[0]
    if not folder or not folder.is_dir():
        return [], "no handover folder: run `fieldkit roundup handover` first"
    briefed = {m.group(1) for p in folder.glob("*.md") for m in [re.match(r"\d+-(\w+)\.md$", p.name)] if m}
    rows = rows if rows is not None else gather()
    now = now or time.time()
    ready = [r for r in rows if _key(r) in briefed and now - r["last"] > idle_minutes * 60]
    return ready, ""


# -- the tool-router check ---------------------------------------------------------------------------------------

def _fanout_file():
    from ..core.settings import state_root
    return state_root(Path(__file__).resolve().parents[2]) / "state" / "roundup" / "fanout.json"


def _allow_file():
    return _fanout_file().with_name("allow.json")


def _allow_log():
    return _fanout_file().with_name("allow.jsonl")


def send_target(call):
    """-> (tool kind, target) for a message-sending tool call, else (None, None)."""
    tool = str(call.get("tool_name") or "")
    ti = call.get("tool_input") or {}
    if tool.endswith("send_message") and "ccd_session_mgmt" in tool:
        return "send_message", str(ti.get("session_id") or "")
    if tool == "SendMessage":
        return "SendMessage", str(ti.get("to") or "")
    return None, None


def _midnight(now):
    t = time.localtime(now)
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday + 1, 0, 0, 0, 0, 0, -1))


def allow_state(now=None):
    """-> the active up-chain allowance {until, scope, session, at}, or None (absent, ended or expired)."""
    now = time.time() if now is None else now
    try:
        a = json.loads(_allow_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(a, dict) or not a.get("up_chain") or now >= float(a.get("until") or 0):
        return None
    return a


def _log(event, now, **kw):
    p = _allow_log()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(kw, event=event, at=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)))) + "\n")


class Refused(Exception):
    pass


def allow(until, session="", now=None, owner_check=None):
    """OWNER ONLY: open the up-chain exception until midnight ('today') or for one session ('session')."""
    now = time.time() if now is None else now
    if owner_check is None:
        from ..buildh import task
        why = task.owner_terminal_why()
    else:
        why = owner_check()
    if why:  # not a person at a terminal
        raise Refused("only the owner, at a real terminal, grants the up-chain exception (owner, 2026-12-10, item "
                      f"417); an AI never does (refused because: {why})")
    if until not in ("today", "session"):
        raise Refused("--until is today or session")
    if until == "session" and not session:
        raise Refused("--until session needs --session ID (the session whose reports up are not counted)")
    a = {"up_chain": True, "scope": until, "session": session if until == "session" else "",
         "until": _midnight(now), "at": now}
    f = _allow_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(a), encoding="utf-8")
    _log("allow", now, scope=until, session=a["session"], until=a["until"])
    return a


def allow_off(now=None):
    now = time.time() if now is None else now
    try:
        _allow_file().unlink()
    except OSError:
        pass
    _log("off", now)


def allow_line(now=None, sid=""):
    """The hook line while the exception is active, else ""."""
    a = allow_state(now)
    if not a:
        return ""
    who = f"session {a['session']}" if a.get("scope") == "session" else "every session"
    return (f"FAN-OUT EXCEPTION ACTIVE (owner, until {time.strftime('%H:%M', time.localtime(a['until']))}): reports up "
            f"the chain from {who} are not counted. End it: fieldkit roundup allow --off")


def up_chain_targets(sender, recs=None, zero_session=None):
    """-> the targets a report from `sender` goes UP to: the Zero seat holder's session and the sender's parent."""
    out = set()
    try:
        if zero_session is None:
            from ..zero import net
            z = net.zero_of(net.load_net())
            zero_session = (net.load_stations().get("stations", {}).get(z) or {}).get("host_session") or ""
        if zero_session:
            out.add(zero_session)
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import nested
        recs = nested.load_records() if recs is None else recs
        for k, r in recs.items():
            if sender and (r.get("cliSessionId") == sender or k == sender):
                p = nested._parent(r)
                if p:
                    out.add(p)
    except Exception:  # noqa: BLE001
        pass
    return {t for t in out if t}


def _is_up(target, ups):
    return any(target == u or (len(u) >= 8 and u in target) for u in ups)


def station_of(target, stations=None):
    """-> the net station of the session a message was addressed to, or "". Never another station's name."""
    try:
        if stations is None:
            from ..zero import net
            stations = net.load_stations().get("stations", {})
        for name, rec in sorted(stations.items()):
            if not rec.get("off") and rec.get("host_session") and _is_up(target, {rec["host_session"]}):
                return name
    except Exception:  # noqa: BLE001
        pass
    return ""


def _fallback_line(target, stations=None):
    name = station_of(target, stations)
    if name:
        return (f" Queue it for the SAME target, its room hook delivers it without a wake: "
                f"`python -m fieldkit zero send --to {name} TEXT`.")
    return " This target has no net station, so it cannot be queued; send it again when the window has passed."


def _event_wake(target, now):
    """G11.42, the one narrow exemption: a wake the keeper registered for this exact session because the dispatcher
    held, sent back or merged its PR (deduplicated per event, at most prwake event_wakes_per_15min). Counted in its own
    file, never in the model's fan-out count; a message a model chose to send never matches. Fails closed (no pass)."""
    try:
        from . import prwake
        return prwake.fanout_event_ok(target, now)
    except Exception:  # noqa: BLE001
        return False


def fanout_refusal(call, now=None, recs=None, zero_session=None, stations=None):
    """A message to more than FANOUT_MAX different sessions inside FANOUT_MINUTES, from the SAME sender, is refused (one-line fix:
    roundup). Both send tools. Up-chain reports pass only while the owner's exception is active. Fails open."""
    try:
        kind, target = send_target(call)
        if not kind:
            return None
        sender = str(call.get("session_id") or "?")
        now = now or time.time()
        a = allow_state(now)
        if a and (a.get("scope") != "session" or a.get("session") in (sender, sender[:8])):
            if _is_up(target, up_chain_targets(sender, recs, zero_session)):
                return None
        f = _fanout_file()
        try:
            all_ = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            all_ = {}
        all_ = {s: w for s, w in all_.items() if isinstance(w, dict)}          # the old machine-wide shape is dropped
        seen = {k: v for k, v in (all_.get(sender) or {}).items() if now - v < FANOUT_MINUTES * 60}
        if target not in seen and _event_wake(target, now):
            return None                                   # G11.42: a system event wake, counted apart (prwake.py)
        if target not in seen and len(seen) >= FANOUT_MAX:
            return (f"SESSION FAN-OUT REFUSED: messaging more than {FANOUT_MAX} different sessions in "
                    f"{FANOUT_MINUTES} minutes wakes each one to re-read its whole context (2026-12-06: 9 sessions "
                    "cost 20% of the 5-hour limit). Read them instead, nobody is woken: "
                    "`python -m fieldkit roundup sitreps`." + _fallback_line(target, stations))
        seen[target] = now
        all_[sender] = seen
        all_ = {s: w for s, w in all_.items() if any(now - v < FANOUT_MINUTES * 60 for v in w.values())}
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(all_), encoding="utf-8")
    except Exception:  # noqa: BLE001
        return None
    return None


def hidden_rows(source="all"):
    """The hidden desktop sessions (lifecycle/hidden.py), listed FIRST in the roundup. Never raises."""
    if source not in ("all", "claude-code"):
        return []
    try:
        from . import hidden
        return hidden.summary_rows()
    except Exception:  # noqa: BLE001
        return []


def hidden_section(rows):
    if not rows:
        return ""
    out = [f"# HIDDEN sessions first: {len(rows)} the owner cannot see or stop (fieldkit sessions hidden)", ""]
    out += [f"- {x['id'][:22]} {x['state']}, idle {x['idle_days']}d: {'; '.join(x['why'])}" for x in rows]
    return "\n".join(out) + "\n\n"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fieldkit roundup", description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=["sitreps", "handover", "retire", "allow"])
    ap.add_argument("--all", action="store_true", help="sitreps: include archived sessions")
    ap.add_argument("--out", help="handover: the folder for the briefs")
    ap.add_argument("--source", default="all", help="one provider: claude-code, codex, antigravity, gorilla-opencode, "
                                                    "generic, ibm-bob (default all)")
    ap.add_argument("--hours", type=int, default=72, help="how far back non-desktop providers look (default 72)")
    ap.add_argument("--up-chain", action="store_true", help="allow: the up-chain exception (owner only)")
    ap.add_argument("--until", choices=["today", "session"], help="allow: until midnight, or for one --session")
    ap.add_argument("--session", default="", help="allow --until session: the session whose reports up pass")
    ap.add_argument("--off", action="store_true", help="allow: end the exception now")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:                                              # a redirected Windows console is cp1252: never crash on text
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    if a.action == "allow":
        if a.off:
            allow_off()
            print("FAN-OUT EXCEPTION OFF: every message counts again")
            return 0
        if a.up_chain:
            try:
                allow(a.until or "today", a.session)
            except Refused as e:
                print(f"REFUSED: {e}")
                return 3
        print(allow_line() or "no fan-out exception is active (owner: fieldkit roundup allow --up-chain --until today)")
        return 0
    if a.action == "sitreps":
        rows = gather(include_archived=a.all, source=a.source, hours=a.hours)
        hid = hidden_rows(a.source)
        if a.json:
            print(json.dumps(rows, indent=1))
        else:
            print(hidden_section(hid) + render(rows))
        print(f"NEXT: fieldkit roundup handover   ({len(rows)} sessions read, none woken)")
        return 0
    if a.action == "handover":
        out = handover(a.out, rows=gather(source=a.source, hours=a.hours))
        print(f"briefs in {out}\nNEXT: start one fresh session on {out / 'FINISHER.md'}")
        return 0
    ready, why = retire(rows=gather(source=a.source, hours=a.hours))
    if why:
        print(why)
        return 1
    if a.json:
        print(json.dumps([r["id"] for r in ready]))
    else:
        for r in ready:
            print(f"ready to archive: {r['id']}  {r['title']}"
                  + ("" if r.get("provider", "claude-code") == "claude-code" else "  (close it in its own tool)"))
    print("NEXT: archive each with the app's archive_session (the sitrep gate applies) or the app's button")
    return 0


if __name__ == "__main__":
    sys.exit(main())
