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
import subprocess
import sys
import time
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.core.settings import load_yaml

DATA = Path(__file__).with_name("hook.yaml")
STALE_S = 600           # an entry older than this was left by a process that died: it is not news any more
LOG_LINES = 200


def home_dir(env=None):
    env = os.environ if env is None else env
    if env.get("FIELDKIT_VOICE_HOME"):
        return Path(env["FIELDKIT_VOICE_HOME"])
    return Path.home() / ".fieldkit"


def data():
    return load_yaml(DATA.read_text(encoding="utf-8"))


def user_file():
    return home_dir() / "voice.yaml"


def _user():
    import yaml
    try:
        got = load_yaml(user_file().read_text(encoding="utf-8"))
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


def _newest_first(folders):
    """The session that speaks was written last: found at the first look, not after hundreds of old records."""
    return sorted((p for f in folders for p in f.glob("local_*.json")), key=lambda p: -p.stat().st_mtime)


def desktop_record(cli, host, dirs=None):
    """The desktop app's record of this session: by its own id when the environment names it, else by the CLI id."""
    from ..lifecycle import desktop
    folders = desktop.store_dirs(dirs)
    paths = [f / f"{host}.json" for f in folders] if host and re.fullmatch(r"[\w-]+", host) else []
    paths = [p for p in paths if p.is_file()]
    if not paths and cli:
        paths = (p for p in _newest_first(folders) if cli.encode() in p.read_bytes())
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


_PR = re.compile(r"(?i)\b(?:pull request|PR)\s*#?\s*(\d{1,5})\b|#(\d{1,5})\b")
_ID = re.compile(r"(?i)\b(?:[A-Z]-\d[\w-]{8,}|local_[\w-]+|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
                 r"|(?=[a-z]*\d)(?=\d*[a-f])[0-9a-f]{7,}|\w*\d{6,}\w*)\b")

def scrub(text):
    """Words fit to be heard: a pull request number is read as such; any id, hash or long number is dropped."""
    t = _PR.sub(lambda m: "pull request " + (m.group(1) or m.group(2)), text or "")
    keep = re.compile(r"pull request \d+")
    parts, last = [], 0
    for m in keep.finditer(t):
        parts.append(_ID.sub("", t[last:m.start()]) + m.group(0))
        last = m.end()
    parts.append(_ID.sub("", t[last:]))
    return re.sub(r"\s{2,}", " ", "".join(parts)).strip(" ,;:-")

from .speakable import name_for_speech as speakable   # ONE rule for every spoken name, every agent (finding 4)
from fieldkit.hookd import hookline

GENERIC = {"session", "sessions", "conversation", "chat", "job", "task", "the"}

def half_name(text, data_=None):
    """Spoken name: generic words dropped, then about half the words (rounded up, 3 at most); Zero is just Zero."""
    words = [w for w in text.split() if w.lower() not in GENERIC]
    if words and words[0].lower() == "zero":
        return "Zero"
    return " ".join(words[:min(3, (len(words) + 1) // 2)])

def machine_words(title, d=None):
    """-> 'L15 Linux' when the title's leading tag names ANOTHER machine than this one, else ''."""
    m = re.match(r"\s*\[([^\]]+)\]", title or "")
    if not m:
        return ""
    tag = m.group(1).strip().upper()
    try:
        from ..peers import machine
        mine = (machine.current() or "").strip("[]").upper()
    except Exception:  # noqa: BLE001
        mine = ""
    if not mine or mine == tag:
        return ""
    return str(((d or data()).get("machines") or {}).get(tag, ""))

def short_title(title, limit):
    title = scrub(title)
    t = re.sub(r"^(\s*\[[^\]]*\])+\s*", "", title or "").strip()
    head = re.split(r":\s|\s[-–—(]\s?", t)[0].strip()
    t = speakable(head if len(head) >= 6 else t)
    t = t if t.lower().startswith("a background job") else half_name(t)   # the folder fallback stays whole
    if len(t) <= limit:
        return t
    return t[:limit + 1].rsplit(" ", 1)[0]


def ancestors():
    """[(name, argv)] of the processes above this one; [] when psutil cannot say."""
    try:
        import psutil
        return [(p.name(), p.cmdline()) for p in psutil.Process().parents()[:8]]
    except Exception:  # noqa: BLE001 - unknown is not headless
        return []


def headless_process(ad, chain):
    """True when an ancestor is this agent, started with one of its headless arguments."""
    agent, flags = ad.get("agent_process"), ad.get("headless_args")
    if not agent or not flags:
        return False
    for name, argv in chain:
        if any(agent in Path(str(x)).name.lower() for x in [name] + list(argv[:2])):
            if any(a in flags for a in argv[1:]):
                return True
    return False


def looked_up_title(ad, agent, d, session, env):
    """A title the agent keeps in its own index file (Codex thread names), "" when it keeps none."""
    t = ad.get("title_file")
    if not t or not session:
        return ""
    try:
        for line in lines_backwards(agent_home(d["wiring"][agent], env) / t["path"]):
            if session.encode() in line:
                rec = json.loads(line)
                if rec.get(t["id"]) == session:
                    return str(rec.get(t["title"]) or "")
    except (OSError, ValueError, KeyError):
        pass
    return ""


def decide(payload, event, agent="claude", env=None, d=None, dirs=None, chain=None):
    """-> ({"kind": "done"|"needs", "title", "session"}, "") to say something, or (None, why it stays silent)."""
    env = os.environ if env is None else env
    d = d or data()
    cfg = config(d)
    ad = d["adapters"].get(agent)
    if not ad:
        return None, f"no adapter for {agent}"
    if not cfg["enabled"]:
        return None, "voice is off"
    if ad.get("env_payload"):                     # an agent that hands the facts over in variables, not on stdin
        payload = dict(payload, **{k: env.get(v, "") for k, v in ad["env_payload"].items()})
        payload.setdefault("cwd", os.getcwd())
    why = silent_early(payload, ad, env)
    if why:
        return None, why
    if event == "notification":
        kind = payload.get(ad.get("notify_field") or "")
        msg = str(payload.get("message") or "").lower()
        if not (ad.get("notify_always") or (kind in ad.get("notify_types", []) if kind else
                any(m in msg for m in ad.get("notify_messages", [])))):
            return None, "not waiting on a person"
    elif any(payload.get(k) for k in ad.get("continuation_payload", [])):
        return None, "a Stop hook kept the turn going"

    cli = _first(payload, ad.get("session_id"))
    path = _first(payload, ad.get("transcript"))
    who, entry = read_tail(path, ad) if path else (None, "")
    if ad.get("origin_payload"):
        who = "human" if payload.get(ad["origin_payload"]) in ad["human_origins"] else "machine"
    if ad.get("turns") == "person":               # this agent starts a turn only when a person asks
        who = "human"
    if event == "stop" and ad.get("finished_reasons") and payload.get("finish_reason") not in ad["finished_reasons"]:
        return None, f"the turn did not finish ({payload.get('finish_reason') or 'unknown'})"
    entry = entry or env.get(ad.get("entrypoint_env") or "", "")

    title, session = str(_first(payload, ad.get("title_payload") or ["session_title"]) or
                         env.get("FIELDKIT_TASK_TITLE") or ""), cli
    if ad.get("visible") == "payload":
        if payload.get("visible") is not True:
            return None, "not a visible session"
    elif ad.get("visible") == "unless_headless":
        if headless_process(ad, ancestors() if chain is None else chain):
            return None, "a headless run"
        title = title or looked_up_title(ad, agent, d, cli, env)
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
    folder = scrub(Path(str(payload.get("cwd") or "")).name)
    title = scrub(title) or ("a background job " + folder).strip()
    if any(str(m).lower() in title.lower() or str(m) == session for m in cfg["mute"] or []):
        return None, f"muted: {title}"
    return {"kind": "needs" if event == "notification" else "done", "session": session,
            "where": machine_words(title, d),
            "title": short_title(title, int(cfg["title_chars"]))}, ""


# -- one line for everything that happened together --------------------------------------------------------------
def scrub_line(line):
    """The last guard: nothing that is an id or a long number reaches the speaker."""
    return scrub(line) if _ID.search(_PR.sub("", line)) else line

def fit(phrase, name, machine, cfg, _n=0):
    """One session's phrase, machine first when remote; words leave the name first until the line fits."""
    from .speakable import SPOKEN_LIMIT
    words = name.split()
    while True:
        label = ", ".join(x for x in (machine, " ".join(words)) if x)
        line = phrase.format(title=label)
        if len(f"{cfg['name']}. {line}.") <= SPOKEN_LIMIT or not words:
            return line
        words.pop()

def compose(entries, cfg, phrases):
    said, parts = set(), []
    needs = {e["session"]: e["title"] for e in entries if e["kind"] == "needs"}
    done = {e["session"]: e["title"] for e in entries if e["kind"] == "done" and e["session"] not in needs}
    where = {e["session"]: e.get("where") or "" for e in entries}
    for kind, group in (("needs", needs), ("done", done)):
        titles = [t for t in group.values() if (kind, t) not in said and not said.add((kind, t))]
        if not titles:
            continue
        if len(titles) == 1:
            sess = next(k for k, v in group.items() if v == titles[0])
            parts.append(fit(phrases[kind], titles[0], where.get(sess, ""), cfg, len(parts)))
            continue
        cap = int(cfg["max_titles"])
        shown = ", ".join(titles[:cap])
        if len(titles) > cap:
            shown += ", " + phrases["more"].format(n=len(titles) - cap)
        parts.append(phrases["many_" + kind].format(n=len(titles), titles=shown))
    line = ". ".join(parts)
    line = scrub_line(line)
    return f"{cfg['name']}. {line}." if line and cfg["name"] else (line + "." if line else line)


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


def queue_box():
    return home_dir() / "voice-queue"


def enqueue(entry, clock=time.time):
    box = queue_box()
    box.mkdir(parents=True, exist_ok=True)
    name = f"{time.time_ns()}-{os.getpid()}"
    (box / f"{name}.tmp").write_text(json.dumps(dict(entry, at=clock())), encoding="utf-8")
    os.replace(box / f"{name}.tmp", box / f"{name}.json")


def drain(d=None, speak=None, sleep=time.sleep, clock=time.time):
    """Whoever holds the lock waits the batch window and says everything queued as one line. -> the lines said."""
    d = d or data()
    cfg = config(d)
    phrases = d["phrases"].get(cfg["language"]) or d["phrases"]["en"]
    speak = speak or (lambda text: say(text, d, cfg))
    box = queue_box()
    box.mkdir(parents=True, exist_ok=True)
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


def announce(entry, d=None, speak=None, sleep=time.sleep, clock=time.time):
    enqueue(entry, clock)
    return drain(d, speak, sleep, clock)


def spawn_drain(popen=None):
    """A speaker of its own, for an agent that waits for its hook: the turn is not held up while it talks."""
    from ..core import nowindow
    argv = [nowindow.windowless(sys.executable), "-m", "fieldkit", "voice", "drain"]
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
             "cwd": str(Path(__file__).resolve().parents[2])}
    popen = popen or fkproc.Popen
    if sys.platform == "win32":                   # out of the agent's job object where it allows that
        try:
            popen(argv, creationflags=0x01000000 | 0x08000000, **quiet)
            return
        except OSError:
            popen(argv, creationflags=0x08000000, **quiet)
            return
    popen(argv, start_new_session=True, **quiet)


def log(line):
    p = home_dir() / "voice.log"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        old = p.read_text(encoding="utf-8").splitlines() if p.is_file() else []
        p.write_text("\n".join((old + [f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}"])[-LOG_LINES:]) + "\n",
                     encoding="utf-8")
    except (OSError, ValueError):
        pass


def run(payload, event, agent="claude", env=None, speak=None, sleep=time.sleep, dirs=None, chain=None,
        spawn=spawn_drain):
    """One hook call. -> the lines this process spoke ([] when silent, or when another process says it)."""
    try:
        d = data()
        entry, why = decide(payload, event, agent, env, d, dirs, chain)
        if not entry:
            if why not in ("a headless job", "a subagent", "a subagent ended"):
                log(f"silent ({event}): {why}")
            return []
        log(f"queued ({event}): {entry['kind']} {entry['title']}")
        if d["adapters"][agent].get("detach") and speak is None:
            enqueue(entry)
            spawn()
            return []
        return announce(entry, d, speak, sleep)
    except Exception as e:  # noqa: BLE001 - a hook never breaks the agent's turn
        log(f"silent: {type(e).__name__}: {e}")
        return []


# -- what starts it: every agent's own hook file ------------------------------------------------------------------
def agent_home(w, env=None, home=None):
    env = os.environ if env is None else env
    if w.get("env") and env.get(w["env"]):
        base = Path(env[w["env"]])
        return base / w["env_sub"] if w.get("env_sub") else base
    return Path(home or Path.home()) / w["dir"]


def command(event, python=None, agent="claude", w=None, platform=None):
    """The hook's command line. -P: never an old checkout in the folder the agent works in."""
    from ..core import nowindow
    platform = platform or sys.platform
    shell = (w or {}).get("windows_shell") if platform == "win32" else None
    py = python or sys.executable
    if not shell:                                 # PowerShell does not wait for pythonw, so it gets python.exe
        py = nowindow.windowless(py)
    py = py.replace("\\", "/")
    if agent == "claude" or " " in py or shell:
        py = f'& "{py}"' if shell else f'"{py}"'
    tail = "" if agent == "claude" else f" --agent {agent}"
    return f"{py} -P -m fieldkit voice hook --event {event}{tail}"


def _rewrite(conf, w, wanted, bare, add):
    """Put `wanted` {native event: (our event, command)} into one agent's settings, in its own shape.
    A bare speech hook goes, ours is not added twice, every other entry stays. -> the events changed."""
    changed = []

    def is_bare(cmd):
        return "voice hook --event" not in cmd and bool(bare.search(cmd))

    for native, (ours, cmd) in wanted.items():
        mark = f"voice hook --event {ours}"
        entry = {"type": "command", "command": cmd, "timeout": w["timeout"]}
        if w["format"] == "events":
            hooks = conf.get("hooks") if isinstance(conf.get("hooks"), dict) else {}
            old = hooks.get(native, [])
            groups = [dict(g, hooks=[h for h in g.get("hooks", []) if not is_bare(hookline.line(h))])
                      for g in old]
            had_bare = groups != old
            groups = [g for g in groups if g["hooks"]]
            had_ours = any(mark in hookline.line(h) for g in groups for h in g["hooks"])
            if (had_bare or add) and not had_ours:
                if w.get("async"):
                    entry["async"] = True
                groups.append({"hooks": [entry]})
            elif not had_bare:
                continue
            conf["hooks"] = dict(hooks, **{native: groups})
        elif w["format"] == "group":
            had_bare = had_ours = False
            for name, g in list(conf.items()):
                if not isinstance(g, dict) or not isinstance(g.get(native), list):
                    continue
                kept = [h for h in g[native] if not is_bare(hookline.line(h))]
                had_bare = had_bare or kept != g[native]
                had_ours = had_ours or any(mark in hookline.line(h) for h in kept)
                conf[name] = dict(g, **{native: kept})
            if (had_bare or add) and not had_ours:
                conf.setdefault("fieldkit-voice", {}).setdefault(native, []).append(entry)
            elif not had_bare:
                continue
        elif w["format"] == "list":
            old = conf.get("hooks") if isinstance(conf.get("hooks"), list) else []
            kept = [h for h in old if not (h.get("event") == native and is_bare(hookline.line(h)))]
            had_bare = kept != old
            had_ours = any(mark in hookline.line(h) for h in kept)
            if (had_bare or add) and not had_ours:
                kept.append({"event": native, "command": cmd, "timeout_seconds": w["timeout"]})
            elif not had_bare:
                continue
            conf["hooks"] = kept
        elif w["format"] == "kiro":               # one file per hook set: bare ones are dropped wherever they are
            old = conf.get("hooks") if isinstance(conf.get("hooks"), list) else []
            kept = [h for h in old if not is_bare((h.get("action") or {}).get("command") or "")]
            had_bare = kept != old
            had_ours = any(mark in ((h.get("action") or {}).get("command") or "") for h in kept)
            if add and not had_ours:
                kept.append({"name": "fieldkit-voice", "trigger": native, "timeout": w["timeout"],
                             "action": {"type": "command", "command": cmd}})
            elif not had_bare:
                continue
            conf.update(version=conf.get("version") or "v1", hooks=kept)
        changed.append(native)
    return changed


def install(settings_path=None, add=False, apply=True, python=None, d=None, agent="claude", env=None, home=None):
    """One agent's hook file: our hook where a bare speech hook is (with `add`, also where there is none). The old file
    is kept for `fk undo`. -> {"agent", "settings", "changed": [events], "written"}."""
    d = d or data()
    w = d["wiring"][agent]
    folder = agent_home(w, env, home)
    p = Path(settings_path or folder / w["file"])
    r = {"agent": agent, "settings": str(p), "changed": [], "written": False}
    if settings_path is None and not folder.is_dir():
        return r                                                  # that agent is not on this computer
    bare = re.compile("|".join(d["bare_speech"]), re.I)
    files = {p: add}
    if w["format"] == "kiro" and p.parent.is_dir():
        files.update({other: False for other in p.parent.glob("*.json") if other != p})
    writes = {}
    for path, adding in files.items():
        try:
            conf = json.loads(path.read_text(encoding="utf-8") or "{}") if path.is_file() else {}
            wanted = {native: (ours, command(ours, python, agent, w)) for ours, native in w["events"].items()}
            changed = _rewrite(conf, w, wanted, bare, adding)
        except (OSError, ValueError, AttributeError, TypeError) as e:
            return dict(r, error=f"{path.name} is not readable as this agent's settings: {e}")
        if changed:
            r["changed"] += [c for c in changed if c not in r["changed"]]
            writes[path] = conf
    if apply and writes:
        from ..method import undo
        for path in writes:
            path.parent.mkdir(parents=True, exist_ok=True)
        with undo.record("setting", list(writes), what=f"the voice hooks in {agent}'s settings"):
            for path, conf in writes.items():
                path.write_text(json.dumps(conf, indent=2) + "\n", encoding="utf-8")
        r["written"] = True
    return r


def wire(add=False, python=None, env=None, home=None, d=None):
    """Every agent on this computer. add=True is a fresh install; False (update) only replaces bare speech hooks."""
    d = d or data()
    out = []
    for agent in d["wiring"]:
        try:
            r = install(add=add, python=python, d=d, agent=agent, env=env, home=home)
        except Exception as e:  # noqa: BLE001 - one agent's broken file never stops the others or an install
            r = {"agent": agent, "settings": "", "changed": [], "written": False, "error": f"{type(e).__name__}: {e}"}
        if r["changed"] or r.get("error"):
            out.append(r)
    return out


def wire_lines(results):
    out = []
    for r in results:
        if r.get("error"):
            out.append(f"voice: {r['agent']} not changed: {r['error']}")
        else:
            out.append(f"voice: {r['agent']} ({', '.join(r['changed'])}) now speaks only when there is something new "
                       "(fk undo takes it back)")
            if r["agent"] == "codex":
                out.append("voice: in Codex type /hooks once and approve the new hook, or it stays silent")
    return out


def _lines(node):
    """Every hook of a settings file as one command line, also one stored as a program and its words."""
    if isinstance(node, dict):
        yield hookline.line(node)
    for x in node.values() if isinstance(node, dict) else node if isinstance(node, list) else ():
        yield from _lines(x)


def hooked(agent, d=None, env=None, home=None):
    """True when this agent's hook file already calls the voice hook."""
    try:
        d = d or data()
        w = d["wiring"][agent]
        conf = json.loads((agent_home(w, env, home) / w["file"]).read_text(encoding="utf-8") or "{}")
        return any("voice hook --event" in line for line in _lines(conf))
    except (OSError, KeyError, ValueError):
        return False


def after_update(run=None):
    """`fk update`: the NEW code (a fresh process from this folder) replaces bare speech hooks."""
    from ..core import editable
    if editable.install_mode()[0] == "wheel":     # the hook runs the installed copy: it must carry the new command
        editable.wheel()
    root = str(Path(__file__).resolve().parents[2])
    r = (run or fkproc.run)([sys.executable, "-m", "fieldkit", "voice", "wire"], cwd=root, capture_output=True,
                            text=True, timeout=120)
    return (r.stdout or "").strip()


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
