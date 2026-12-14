"""The voice alert that speaks only when a person has something new to see, and says where.

    fieldkit voice hook --event stop|notification [--agent claude|antigravity|generic]   the agent's hook (JSON on stdin)
    fk voice status|on|off|mute NAME|unmute NAME|test

It stays silent for: headless and keeper jobs, subagents, a turn a notification, another session or a Stop hook
started, and an idle ping. Sessions finishing together are said in one line. Every probe is data: voice/hook.yaml.
The owner's words (2026-12-14) behind it: "Yo Gorilla, done" dozens of times an hour with nothing new on screen.
The hook never fails the agent: any problem means silence, and `fk voice status` says why the last ones were silent.
"""
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

from fieldkit import proc as fkproc

DATA = Path(__file__).with_name("hook.yaml")
STALE_S = 600           # an entry older than this was left by a process that died: it is not news any more
LOG_LINES = 200


def home_dir(env=None):
    env = os.environ if env is None else env
    if env.get("FIELDKIT_VOICE_HOME"):
        return Path(env["FIELDKIT_VOICE_HOME"])
    return Path.home() / ".fieldkit"


def data():
    import yaml
    return yaml.safe_load(DATA.read_text(encoding="utf-8"))


def user_file():
    return home_dir() / "voice.yaml"


def _user():
    import yaml
    try:
        got = yaml.safe_load(user_file().read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError):
        return {}
    return got if isinstance(got, dict) else {}


def config(d=None):
    d = d or data()
    cfg = dict(d["settings"])
    try:                                    # the name already set for the older alerts
        from ..core import settings
        cfg["name"] = (settings.local_settings().get("alerts") or {}).get("name") or cfg["name"]
    except Exception:  # noqa: BLE001 - a broken local file never breaks a hook
        pass
    cfg.update({k: v for k, v in _user().items() if k in cfg})
    return cfg


def set_setting(key, value):
    import yaml
    got = _user()
    got[key] = value
    user_file().parent.mkdir(parents=True, exist_ok=True)
    user_file().write_text(yaml.safe_dump(got, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _dig(rec, dotted):
    for part in dotted.split("."):
        if not isinstance(rec, dict):
            return None
        rec = rec.get(part)
    return rec


def _first(payload, keys):
    return next((str(payload[k]) for k in keys or [] if payload.get(k)), "")


def _text(content):
    if isinstance(content, str):
        return content.lstrip()
    return " ".join(c.get("text", "") for c in content or [] if isinstance(c, dict)).lstrip()


# -- the transcript ----------------------------------------------------------------------------------------------
def lines_backwards(path, chunk=262144):
    """The lines of a file, last first, read in blocks: a long turn costs more, a long session does not."""
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        pos, rest = f.tell(), b""
        while pos:
            step = min(chunk, pos)
            pos -= step
            f.seek(pos)
            parts = (f.read(step) + rest).split(b"\n")
            rest = parts[0]
            for line in reversed(parts[1:]):
                yield line
            chunk *= 2
        if rest:
            yield rest


def turn_of(rec, ad):
    """-> "human", "machine", "continuation" when this record says who started the running turn, else None."""
    if ad.get("transcript_kind") == "antigravity":
        source = rec.get("source")
        return "human" if source in ad["human_origins"] else "machine" if source in ad["machine_origins"] else None
    if rec.get("type") == "attachment":
        a = rec.get("attachment") or {}
        if a.get("type") == "queued_command" and _dig(a, "origin.kind") in ad.get("human_origins", []):
            return "human"                  # the person typed while it worked: there is an answer for them
        return None
    if rec.get("type") != "user" or any(rec.get(k) for k in ad.get("skip_flags", [])):
        return None
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
        return None
    text = _text(content)
    if text.startswith(tuple(ad.get("continuation_prefixes", []))):
        return "continuation"
    if text.startswith(tuple(ad.get("skip_prefixes", []))):
        return None
    origins = [_dig(rec, f) for f in ad.get("origin_fields", [])]
    if any(o in ad.get("machine_origins", []) for o in origins):
        return "machine"
    if any(o in ad.get("human_origins", []) for o in origins):
        return "human"
    if rec.get("isMeta"):
        return None
    return "machine" if text.startswith(tuple(ad.get("machine_prefixes", []))) else "human"


def read_tail(path, ad):
    """-> (who started the turn or None, the newest entrypoint seen or "")."""
    who, entry = None, ""
    field = ad.get("entrypoint_field")
    try:
        for line in lines_backwards(path):
            try:
                rec = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            entry = entry or (rec.get(field) if field else "") or ""
            who = who or turn_of(rec, ad)
            if who and (entry or not field):
                break
    except OSError:
        pass
    return who, entry


# -- visible? ----------------------------------------------------------------------------------------------------
def silent_early(payload, ad, env):
    """The cheap probes, before any file is read: 46 headless jobs must cost nothing."""
    if payload.get("hook_event_name") in ad.get("silent_events", []):
        return "a subagent ended"
    if any(payload.get(k) for k in ad.get("silent_payload", [])):
        return "a subagent"
    if any(env.get(k) for k in ad.get("silent_env", [])):
        return "a headless job"
    for k, values in ad.get("silent_env_values", {}).items():
        if env.get(k) in values:
            return "nobody attends this session"
    return ""


def desktop_record(cli, host, dirs=None):
    """The desktop app's record of this session: by its own id when the environment names it, else by the CLI id."""
    from ..lifecycle import desktop
    folders = desktop.store_dirs(dirs)
    paths = [f / f"{host}.json" for f in folders] if host and re.fullmatch(r"[\w-]+", host) else []
    paths = [p for p in paths if p.is_file()]
    if not paths and cli:
        paths = (p for f in folders for p in f.glob("local_*.json") if cli.encode() in p.read_bytes())
    for p in paths:
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        sid = rec.get("sessionId") or p.stem
        if host != sid and rec.get("cliSessionId") != cli:
            continue
        return {"title": rec.get("title") or "", "id": sid,
                "archived": bool(rec.get("isArchived")) or sid in desktop._archived_idx(p.parent)}
    return None


def short_title(title, limit):
    t = re.sub(r"^(\s*\[[^\]]*\])+\s*", "", title or "").strip()
    head = re.split(r":\s|\s[-–—(]\s?", t)[0].strip()
    t = head if len(head) >= 6 else t
    if len(t) <= limit:
        return t
    return t[:limit + 1].rsplit(" ", 1)[0].rstrip(",;.")


def decide(payload, event, agent="claude", env=None, d=None, dirs=None):
    """-> ({"kind": "done"|"needs", "title", "session"}, "") to say something, or (None, why it stays silent)."""
    env = os.environ if env is None else env
    d = d or data()
    cfg = config(d)
    ad = d["adapters"].get(agent)
    if not ad:
        return None, f"no adapter for {agent}"
    if not cfg["enabled"]:
        return None, "voice is off"
    why = silent_early(payload, ad, env)
    if why:
        return None, why
    if event == "notification":
        kind = payload.get(ad.get("notify_field") or "")
        msg = str(payload.get("message") or "").lower()
        if not (kind in ad.get("notify_types", []) if kind else
                any(m in msg for m in ad.get("notify_messages", []))):
            return None, "not waiting on a person"
    elif any(payload.get(k) for k in ad.get("continuation_payload", [])):
        return None, "a Stop hook kept the turn going"

    cli = _first(payload, ad.get("session_id"))
    path = _first(payload, ad.get("transcript"))
    who, entry = read_tail(path, ad) if path else (None, "")
    if ad.get("origin_payload"):
        who = "human" if payload.get(ad["origin_payload"]) in ad["human_origins"] else "machine"
    entry = entry or env.get(ad.get("entrypoint_env") or "", "")

    title, session = str(payload.get("session_title") or ""), cli
    if ad.get("visible") == "payload":
        if payload.get("visible") is not True:
            return None, "not a visible session"
    elif ad.get("visible") != "always":
        if entry in ad.get("desktop_entrypoints", []):
            rec = desktop_record(cli, env.get(ad.get("host_env") or "", ""), dirs)
            if not rec or rec["archived"]:
                return None, "no open desktop session for it"
            title, session = rec["title"] or title, rec["id"]
        elif entry not in ad.get("terminal_entrypoints", []):
            return None, f"headless ({entry or 'unknown entrypoint'})"
    if event == "stop" and who != "human":
        return None, f"the turn was not started by a person ({who or 'unknown'})"
    title = title or Path(str(payload.get("cwd") or "")).name or "a session"
    if any(str(m).lower() in title.lower() or str(m) == session for m in cfg["mute"] or []):
        return None, f"muted: {title}"
    return {"kind": "needs" if event == "notification" else "done", "session": session,
            "title": short_title(title, int(cfg["title_chars"]))}, ""


# -- one line for everything that happened together --------------------------------------------------------------
def compose(entries, cfg, phrases):
    said, parts = set(), []
    needs = {e["session"]: e["title"] for e in entries if e["kind"] == "needs"}
    done = {e["session"]: e["title"] for e in entries if e["kind"] == "done" and e["session"] not in needs}
    for kind, group in (("needs", needs), ("done", done)):
        titles = [t for t in group.values() if (kind, t) not in said and not said.add((kind, t))]
        if not titles:
            continue
        if len(titles) == 1:
            parts.append(phrases[kind].format(title=titles[0]))
            continue
        cap = int(cfg["max_titles"])
        shown = ", ".join(titles[:cap])
        if len(titles) > cap:
            shown += ", " + phrases["more"].format(n=len(titles) - cap)
        parts.append(phrases["many_" + kind].format(n=len(titles), titles=shown))
    line = ". ".join(parts)
    return f"{cfg['name']}: {line}" if line and cfg["name"] else line


def speaker(d, platform=None, which=shutil.which):
    platform = platform or sys.platform
    for argv in d["speakers"].get("linux" if platform.startswith("linux") else platform, []):
        exe = which(argv[0])
        if exe:
            return [exe] + argv[1:]
    return None


def say(text, d=None, cfg=None, platform=None, which=shutil.which, run=None):
    """-> True when a speech program ran; False (silence) when there is none or it failed."""
    d = d or data()
    cfg = cfg or config(d)
    platform = platform or sys.platform
    argv = speaker(d, platform, which)
    if not argv or not text:
        return False
    env = dict(os.environ, FIELDKIT_SAY=text, FIELDKIT_VOICE=str(cfg["voice_name"]),
               FIELDKIT_VOLUME=str(int(cfg["volume"])), FIELDKIT_RATE=str(int(cfg["rate"])))
    if platform != "win32":
        if platform == "darwin" and cfg["voice_name"]:
            argv += ["-v", str(cfg["voice_name"])]
        argv.append(text)
    try:
        return (run or fkproc.run)(argv, env=env, capture_output=True, timeout=30).returncode == 0
    except Exception:  # noqa: BLE001 - no voice is silence, never an error
        return False


def _born(pid):
    try:
        import psutil
    except ImportError:
        return 0
    try:
        return int(psutil.Process(pid).create_time())
    except psutil.Error:
        return -1


def _lock(path):
    """One speaker at a time. A lock is taken over only on proof that its process is gone, never on its age."""
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                pid, born = map(int, path.read_text().split())
            except (OSError, ValueError):
                return False
            from ..buildh.herald import _pid_alive
            if _pid_alive(pid) and born in (0, _born(pid)):
                return False
            path.unlink(missing_ok=True)
            continue
        except OSError:
            return False
        os.write(fd, f"{os.getpid()} {_born(os.getpid())}".encode())
        os.close(fd)
        return True
    return False


def announce(entry, d=None, speak=None, sleep=time.sleep, clock=time.time):
    """Queue the entry; whoever holds the lock waits the batch window and says everything queued as one line."""
    d = d or data()
    cfg = config(d)
    phrases = d["phrases"].get(cfg["language"]) or d["phrases"]["en"]
    speak = speak or (lambda text: say(text, d, cfg))
    box = home_dir() / "voice-queue"
    box.mkdir(parents=True, exist_ok=True)
    name = f"{time.time_ns()}-{os.getpid()}"
    (box / f"{name}.tmp").write_text(json.dumps(dict(entry, at=clock())), encoding="utf-8")
    os.replace(box / f"{name}.tmp", box / f"{name}.json")
    said, lock = [], box / "speaking.lock"
    while any(box.glob("*.json")) and _lock(lock):
        try:
            sleep(float(cfg["batch_seconds"]))
            entries = []
            for p in sorted(box.glob("*.json")):
                try:
                    e = json.loads(p.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    e = None
                p.unlink(missing_ok=True)
                if e and clock() - e.get("at", 0) < STALE_S:
                    entries.append(e)
            line = compose(entries, cfg, phrases)
            if line:
                speak(line)
                said.append(line)
        finally:
            lock.unlink(missing_ok=True)
    return said


def log(line):
    p = home_dir() / "voice.log"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        old = p.read_text(encoding="utf-8").splitlines() if p.is_file() else []
        p.write_text("\n".join((old + [f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}"])[-LOG_LINES:]) + "\n",
                     encoding="utf-8")
    except (OSError, ValueError):
        pass


def run(payload, event, agent="claude", env=None, speak=None, sleep=time.sleep, dirs=None):
    """One hook call. -> the lines this process spoke ([] when silent, or when another process says it)."""
    try:
        d = data()
        entry, why = decide(payload, event, agent, env, d, dirs)
        if not entry:
            if why not in ("a headless job", "a subagent", "a subagent ended"):
                log(f"silent ({event}): {why}")
            return []
        log(f"queued ({event}): {entry['kind']} {entry['title']}")
        return announce(entry, d, speak, sleep)
    except Exception as e:  # noqa: BLE001 - a hook never breaks the agent's turn
        log(f"silent: {type(e).__name__}: {e}")
        return []


# -- what starts it ----------------------------------------------------------------------------------------------
def command(event, python=None):
    from ..core import nowindow
    py = nowindow.windowless(python or sys.executable).replace("\\", "/")
    return f'"{py}" -P -m fieldkit voice hook --event {event}'   # -P: never an old checkout in the cwd


def install(settings_path=None, add=False, apply=True, python=None, d=None):
    """In Claude Code's settings, put this hook where a bare speech hook is (with `add`, also where there is none).
    Every other hook stays; the old file is kept for `fk undo`. -> {"settings", "changed": [events], "written"}."""
    d = d or data()
    p = Path(settings_path or Path.home() / ".claude" / "settings.json")
    if settings_path is None and not p.parent.is_dir():
        return {"settings": str(p), "changed": [], "written": False}      # no Claude Code on this computer
    try:
        conf = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError) as e:
        return {"settings": str(p), "changed": [], "written": False, "error": f"not readable JSON: {e}"}
    bare = re.compile("|".join(d["bare_speech"]), re.I)
    hooks = conf.get("hooks") or {}
    changed = []
    for event, ours in (("Stop", "stop"), ("Notification", "notification")):
        groups, had_bare, had_ours = [], False, False
        for g in hooks.get(event, []):
            kept = []
            for h in g.get("hooks", []):
                cmd = h.get("command") or ""
                if f"voice hook --event {ours}" in cmd:
                    had_ours = True
                elif bare.search(cmd):
                    had_bare = True
                    continue
                kept.append(h)
            if kept:
                groups.append(dict(g, hooks=kept))
        if (had_bare or add) and not had_ours:
            groups.append({"hooks": [{"type": "command", "command": command(ours, python), "timeout": 90,
                                      "async": True}]})
        elif not had_bare:
            continue
        hooks[event] = groups
        changed.append(event)
    if apply and changed:
        from ..method import undo
        conf["hooks"] = hooks
        p.parent.mkdir(parents=True, exist_ok=True)
        with undo.record("setting", [p], what="the voice hooks in Claude Code's settings"):
            p.write_text(json.dumps(conf, indent=2) + "\n", encoding="utf-8")
    return {"settings": str(p), "changed": changed, "written": bool(apply and changed)}


def status():
    cfg = config()
    try:
        last = (home_dir() / "voice.log").read_text(encoding="utf-8").splitlines()[-5:]
    except OSError:
        last = []
    return {"enabled": cfg["enabled"], "name": cfg["name"], "language": cfg["language"], "mute": cfg["mute"],
            "settings_file": str(user_file()), "speaker": bool(speaker(data())), "last": last}


def read_payload(stdin=None):
    stdin = stdin or sys.stdin
    try:
        raw = stdin.buffer.read() if hasattr(stdin, "buffer") else stdin.read()
        got = json.loads(raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw or "{}")
    except (OSError, ValueError, AttributeError):
        return {}
    return got if isinstance(got, dict) else {}
