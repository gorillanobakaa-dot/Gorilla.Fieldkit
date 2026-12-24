# Version: 1.0.0 · updated 26-12-10-15-20
"""fieldkit hub: the Gorilla Portable Network Hub as the live net the sessions coordinate on (I-54/I-55, P74/P75).

Owner, 2026-12-10: the sessions coordinate through a room log and messages that WAKE whole sessions, and that burns
millions of tokens. The Hub (field-tested offline: #main, private chats, comms check, briefing, messages.txt) becomes
the net: `hub agents` runs it with no radio, on this computer (and the cable) only, ZERO operating; every agent joins
as a signed member and PULLS "anything after N" in a few bytes instead of having whole messages pushed into it.

    fieldkit hub start [--cable IP] [--no-window]   start the agents' net (the Hub's `hub agents`)
    fieldkit hub join [--as NAME]       say you are here (a line in #main); prints your member name and the cursor
    fieldkit hub say TEXT [--to @NAME]  one short line to #main, or a private line to one member (ZERO: to anyone)
    fieldkit hub read [--wait S] [--max N] [--all]   the lines after your cursor, then the cursor moves
    fieldkit hub who                    who is on the net, who answered the comms check
    fieldkit hub check                  ZERO: call a comms check;  fieldkit hub answer: "I read you"
    fieldkit hub hook                   the few bytes a hook shows (new #main lines, an open comms check)
    fieldkit hub status                 is the net up, where, the key file, this station's member name

The wire (the Hub's src/hub/src/members.rs): X-Hub-Member, X-Hub-Time, X-Hub-Nonce and X-Hub-Sig = HMAC-SHA256 with
members.key over "member\\ntime\\nnonce\\nMETHOD\\npath?query\\n" + body. Nothing leaves this computer and the cable;
no telemetry. Bridge: `fieldkit zero send` posts to the Hub too and, when it did, wakes nobody (fieldkit/zero/net.py).
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path
from fieldkit.core.settings import load_yaml

DEFAULT_ADDR = "127.0.0.1:8099"
HOOK_TIMEOUT_S = 0.4            # a hook never waits on a net that is not there
LOCAL_KNOCK_S = 0.05            # this computer answers in under 1 ms; Windows never says a port is closed, it lets you wait
DOWN_REST_S = 60                # after "it is down" the hook asks again only a minute later
HOOK_MAX_LINES = 4
HOOK_MAX_BYTES = 400
BRIDGED_KEPT = 500


class HubError(Exception):
    pass


# ---------------------------------------------------------------- where, who, the key

def hub_dir(env=None):
    """The Hub's own data folder (members.rs default_dir): the key and agents-net.addr are read from here."""
    env = os.environ if env is None else env
    if env.get("FIELDKIT_HUB_DIR"):
        return Path(env["FIELDKIT_HUB_DIR"])
    base = env.get("LOCALAPPDATA") or env.get("XDG_DATA_HOME")
    if not base:
        home = env.get("HOME") or str(Path.home())
        base = str(Path(home) / ".local" / "share")
    return Path(base) / "PortableNetworkHub"


def address(env=None):
    env = os.environ if env is None else env
    if env.get("FIELDKIT_HUB_ADDR"):
        return env["FIELDKIT_HUB_ADDR"]
    try:
        text = (hub_dir(env) / "agents-net.addr").read_text(encoding="utf-8").strip()
        return text.split(",")[0].strip() or DEFAULT_ADDR
    except OSError:
        return DEFAULT_ADDR


def key(env=None):
    try:
        raw = (hub_dir(env) / "members.key").read_text(encoding="utf-8").strip()
        return bytes.fromhex(raw)
    except (OSError, ValueError):
        raise HubError(f"no members key in {hub_dir(env)} (start the net first: fieldkit hub start)")


_AGENTS = []   # agents.yaml is read once per process (G19.48)


def _agents():
    if _AGENTS:
        return _AGENTS[0]
    try:
        table = (load_yaml((Path(__file__).with_name("agents.yaml")).read_text(encoding="utf-8")) or {}).get("agents") or {}
    except Exception:  # noqa: BLE001 - the table is a convenience; --as always works
        return {}
    _AGENTS.append(table)
    return table


def session_of(env=None):
    """-> (agent, session id) from the environment, by agents.yaml; (None, None) when none is set."""
    env = os.environ if env is None else env
    for agent, row in _agents().items():
        for var in (row or {}).get("env") or ():
            if env.get(var):
                return agent, env[var]
    return None, None


def member_of_station(station, zero=None):
    """claude:ab12cd34@HOST -> claude:ab12cd34; the Zero station -> ZERO. The Hub allows letters, digits . _ - : @"""
    if not station:
        return ""
    if zero and station == zero:
        return "ZERO"
    name = station.split("@", 1)[0]
    return re.sub(r"[^A-Za-z0-9._:@-]", "-", name)[:48]


def _zero_station():
    try:
        from ..zero import net as zn
        net = zn.load_net()
        return zn.zero_of(net) if zn.is_open(net) else None
    except Exception:  # noqa: BLE001
        return None


def member(as_name=None, env=None):
    if as_name:
        return member_of_station(as_name)
    agent, sid = session_of(env)
    if sid:
        station = None
        try:
            from ..zero import net as zn
            station = zn.hook_station(sid, kind=agent)
        except Exception:  # noqa: BLE001
            pass
        return member_of_station(station or f"{agent}:{sid[:8]}", zero=_zero_station())
    env = os.environ if env is None else env
    return member_of_station(f"shell:{env.get('USERNAME') or env.get('USER') or 'me'}")


# ---------------------------------------------------------------- the wire

def sign(k, name, t, nonce, method, target, body=b""):
    msg = f"{name}\n{t}\n{nonce}\n{method}\n{target}\n".encode() + body
    return hmac.new(k, msg, hashlib.sha256).hexdigest()


def request(method, path, params=None, form=None, as_name=None, env=None, timeout=5.0, k=None, now=None, name=None):  # waiter: the caller's own read of the room
    """-> (status, text). Signed as this station's member (`name`: already worked out by the caller). Raises HubError when the net is not reachable."""
    import urllib.error                  # lazy: the hook's hook_line never sends a signed request (hook speed)
    import urllib.request
    name = name or member(as_name, env)
    k = key(env) if k is None else k
    target = path + ("?" + urllib.parse.urlencode(params) if params else "")
    body = urllib.parse.urlencode(form).encode() if form is not None else b""
    t = int(time.time() if now is None else now)
    nonce = secrets.token_hex(8)
    req = urllib.request.Request(f"http://{address(env)}{target}", data=body if method == "POST" else None, method=method)
    req.add_header("X-Hub-Member", name)
    req.add_header("X-Hub-Time", str(t))
    req.add_header("X-Hub-Nonce", nonce)
    req.add_header("X-Hub-Sig", sign(k, name, t, nonce, method, target, body if method == "POST" else b""))
    if method == "POST":
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
    # Loopback and the cable only: never a proxy from the environment.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise HubError(f"the agents' net is not reachable at {address(env)} ({e}): fieldkit hub start")


# ---------------------------------------------------------------- the cursor ("anything after N")

def _state_dir(env=None):
    env = os.environ if env is None else env
    d = Path(env.get("FIELDKIT_HUB_STATE") or (Path.home() / ".fieldkit" / "hub"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cursor_path(name, env=None):
    return _state_dir(env) / f"cursor-{re.sub(r'[^A-Za-z0-9._-]', '_', name)}.json"


def cursor(name, env=None):
    try:
        c = json.loads(_cursor_path(name, env).read_text(encoding="utf-8"))
        return int(c.get("main", 0)), int(c.get("priv", 0))
    except (OSError, ValueError):
        return 0, 0


def _save_cursor(name, main, priv, env=None):
    _cursor_path(name, env).write_text(json.dumps({"main": main, "priv": priv, "at": int(time.time())}), encoding="utf-8")


def parse_lines(text):
    """The Hub's /net/lines answer -> {"main", "priv", "on", "check", "owes", "more", "reset", "lines"}."""
    rows = text.splitlines()
    head = rows[0] if rows else ""
    if not head.startswith("@ "):
        raise HubError(f"not a Hub answer: {head[:80]!r}")
    f = dict(p.split("=", 1) for p in head[2:].split() if "=" in p)
    check = f.get("check", "-")
    return {"main": int(f.get("main", 0)), "priv": int(f.get("priv", 0)), "on": int(f.get("on", 0)),
            "check": check.rstrip("!"), "owes": check.endswith("!"), "more": int(f.get("more", 0)),
            "reset": f.get("reset") == "1", "lines": [r for r in rows[1:] if r.strip()]}


# ---------------------------------------------------------------- the verbs

def say(text, to="#main", as_name=None, env=None):
    text = " ".join(str(text).split())
    if not text:
        raise HubError("nothing to say")
    code, body = request("POST", "/net/say", form={"to": to, "text": text, "token": secrets.token_hex(6)},
                         as_name=as_name, env=env)
    if code != 200 or body.strip() not in ("ok", "sent"):
        raise HubError(f"the Hub said {code} {body.strip()[:80]}")
    return body.strip()


def read(as_name=None, env=None, wait=0, max_lines=0, advance=True, from_start=False, timeout=None):
    name = member(as_name, env)
    main, priv = (0, 0) if from_start else cursor(name, env)
    params = {"after": main, "pafter": priv}
    if wait:
        params["wait"] = int(wait)
    if max_lines:
        params["max"] = int(max_lines)
    code, body = request("GET", "/net/lines", params=params, as_name=as_name, env=env,
                         timeout=timeout or (float(wait) + 5.0), name=name)
    if code != 200:
        raise HubError(f"the Hub said {code} {body.strip()[:80]}")
    got = parse_lines(body)
    if got["reset"] and not from_start:
        # The Hub was started again and its ids began at 1: both cursors belong to the old run. Everything of the new
        # run is read once from the start (the private cursor would otherwise skip its first lines).
        return read(as_name=as_name, env=env, wait=0, max_lines=max_lines, advance=advance, from_start=True,
                    timeout=timeout)
    if advance:
        _save_cursor(name, got["main"], got["priv"], env)
    got["member"] = name
    return got


def who(as_name=None, env=None):
    code, body = request("GET", "/net/wait", params={"since": 0, "line": 2 ** 62}, as_name=as_name, env=env)
    if code != 200:
        raise HubError(f"the Hub said {code} {body.strip()[:80]}")
    st = json.loads(body)
    return {"me": st.get("me"), "check": st.get("check"), "topic": st.get("topic"),
            "people": [{"name": p.get("n"), "on": bool(p.get("on")), "op": bool(p.get("op")), "answered": p.get("ans") or ""}
                       for p in st.get("people") or []]}


def check(as_name=None, env=None):
    code, body = request("POST", "/net/check", form={}, as_name=as_name, env=env)
    if body.strip() != "ok":
        raise HubError("only ZERO calls a comms check" if body.strip() == "no" else f"the Hub said {code} {body.strip()[:80]}")
    return "ok"


def answer(as_name=None, env=None):
    code, body = request("POST", "/net/answer", form={}, as_name=as_name, env=env)
    if code != 200:
        raise HubError(f"the Hub said {code} {body.strip()[:80]}")
    return "ok"


def up(env=None, timeout=HOOK_TIMEOUT_S):
    """Is the agents' net listening? A plain connect, nothing signed, nothing sent."""
    import socket
    host, _, port = address(env).rpartition(":")
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


# ---------------------------------------------------------------- the hook: a few bytes, never a transcript

def hook_text(got, max_lines=HOOK_MAX_LINES, max_bytes=HOOK_MAX_BYTES):
    """-> "HUB #main +3: 12 14:02 ZERO: ... | 13 ..." within max_bytes; "" when there is nothing new."""
    parts = []
    if got["lines"]:
        shown = got["lines"][-max_lines:]
        extra = len(got["lines"]) - len(shown) + got.get("more", 0)
        parts.append(f"HUB +{len(got['lines']) + got.get('more', 0)}: " + " | ".join(shown)
                     + (f" | +{extra} more: fk hub read" if extra else ""))
    if got.get("owes"):
        parts.append(f"HUB: comms check {got['check']} open - fk hub answer")
    text = "\n".join(parts)
    raw = text.encode("utf-8")
    if len(raw) > max_bytes:
        text = raw[: max_bytes - 20].decode("utf-8", "ignore") + "… fk hub read"
    return text


def _up_lately(env=None, now=None):
    """`up`, asked at most once in DOWN_REST_S while the net is down: a closed port on Windows costs 0.4 s, and the hook
    asked at every prompt."""
    said, now = _state_dir(env) / "down", time.time() if now is None else now
    try:
        if -1 <= now - said.stat().st_mtime < DOWN_REST_S:      # a file made just now can be some ms "later" on Windows
            return False
    except OSError:
        pass
    if up(env, LOCAL_KNOCK_S if address(env).startswith("127.") else HOOK_TIMEOUT_S):
        return True
    said.parent.mkdir(parents=True, exist_ok=True)
    said.write_text("", encoding="utf-8")
    return False


def hook_line(as_name=None, env=None):
    """What a hook shows. Never raises, never waits more than HOOK_TIMEOUT_S on a net that is down."""
    try:
        if not (hub_dir(env) / "members.key").exists() or not _up_lately(env):
            return ""
        got = read(as_name=as_name, env=env, max_lines=HOOK_MAX_LINES * 3, timeout=2.0)
        got["lines"] = [ln for ln in got["lines"] if not _is_mine(ln, got["member"])]
        return hook_text(got)
    except Exception:  # noqa: BLE001 - a hook informs; it never fails a tool call
        return ""


def _is_mine(line, name):
    m = re.match(r"^p?\d+ \S+ ([^:>]+)[:>]", line)
    return bool(m) and m.group(1) == name


# ---------------------------------------------------------------- the bridge from fieldkit zero send

def _bridged_path(env=None):
    return _state_dir(env) / "bridged.json"


def bridged(entry_id, env=None):
    try:
        return entry_id in json.loads(_bridged_path(env).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False


def bridge_send(entry, env=None):
    """Post a `fieldkit zero send` entry to the Hub: to "*" -> #main, to a station -> its member, privately when the
    sender is ZERO. -> True when posted (the caller then wakes nobody; the reader pulls it). Never raises."""
    try:
        if not up(env):
            return False
        zero = _zero_station()
        frm = entry.get("from") or ""
        to = entry.get("to") or "*"
        text = f"{entry.get('id', '')} {entry.get('text', '')}".strip()
        as_name = member_of_station(frm, zero=zero)
        if to == "*":
            target = "#main"
        elif frm == zero or to == zero:                # the Hub's private chats are ZERO and one member
            target = "@" + member_of_station(to, zero=zero)
        else:                                          # member to member: #main, addressed
            target, text = "#main", f"@{member_of_station(to, zero=zero)} {text}"
        say(text, to=target, as_name=as_name if as_name != "ZERO" else "ZERO", env=env)
        try:
            ids = json.loads(_bridged_path(env).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            ids = []
        ids = (ids + [entry.get("id")])[-BRIDGED_KEPT:]
        _bridged_path(env).write_text(json.dumps(ids), encoding="utf-8")
        return True
    except Exception:  # noqa: BLE001 - the zero log is the record; the Hub is the live line
        return False


# ---------------------------------------------------------------- start

def hub_binary(env=None):
    """A Hub program that has the `agents` verb: FIELDKIT_HUB_EXE or fieldkit.local.json "hub_exe". None -> the room
    in Python (fieldkit/hub/server.py), which every computer has; no installed hub.exe speaks `agents` yet."""
    env = os.environ if env is None else env
    if env.get("FIELDKIT_HUB_EXE"):
        return env["FIELDKIT_HUB_EXE"]
    try:
        from ..core.settings import local_settings
        return (local_settings() or {}).get("hub_exe") or None
    except Exception:  # noqa: BLE001
        return None


def start(cable=None, window=True, port=None, env=None, wait=True):
    """Start the room unless one is up (never touches a room it did not start). wait=False: return at once (hooks)."""
    if up(env):
        return {"started": False, "address": address(env), "why": "already up"}
    from . import server
    server.ensure_key(hub_dir(env))                       # the member key is made on first use
    exe = hub_binary(env)
    port = port or address(env).rpartition(":")[2]
    if exe:
        argv = [exe, "agents"] + (["--cable", cable] if cable else []) + (["--port", str(port)] if port else []) \
            + ([] if window else ["--no-window"])
    else:
        argv = [sys.executable, "-m", "fieldkit.hub.server"] + (["--cable", cable] if cable else []) \
            + (["--port", str(port)] if port else []) + ["--dir", str(hub_dir(env))]
    from fieldkit import proc as fkproc
    # Windows: its own hidden console and process group, so it outlives this command and opens no console window.
    # Elsewhere: its own session.
    flags = {"creationflags": fkproc.BACKGROUND} if sys.platform == "win32" else {"start_new_session": True}
    p = fkproc.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
    if not wait:
        return {"started": True, "pid": p.pid, "address": address(env)}
    for _ in range(50):
        if up(env, timeout=0.2):
            return {"started": True, "pid": p.pid, "address": address(env)}
        time.sleep(0.1)
    raise HubError(f"the Hub (pid {p.pid}) did not start listening at {address(env)}")


def ensure(env=None):
    """SessionStart: make sure the room runs, at once, no window. Reuses a room that is up. Never raises."""
    try:
        if up(env) or not address(env).startswith("127."):    # up, or the room is the other computer's: reuse it
            return False
        if (env or os.environ).get("FIELDKIT_HUB_NOAUTO") == "1":
            return False
        return bool(start(window=False, env=env, wait=False).get("started"))
    except Exception:  # noqa: BLE001 - a down room never blocks work; the old path stays
        return False


def link(addr, key_file=None, env=None):
    """The second computer on the cable joins the room the first one runs: point at ADDRESS:PORT (a private address)
    and take over the first computer's key file. Nothing is started here: the room is one."""
    import ipaddress
    host, _, port = str(addr).strip().rpartition(":")
    if not host or not port.isdigit():
        raise HubError("give the room as ADDRESS:PORT, e.g. fk hub link 10.77.0.1:8099 --key-file FILE")
    try:
        a = ipaddress.ip_address(host)
    except ValueError:
        raise HubError(f"{host} is not an address")
    if a.is_unspecified or a.is_multicast or not (a.is_private or a.is_link_local or a.is_loopback):
        raise HubError(f"{host} is not a private cable address")
    d = hub_dir(env)
    d.mkdir(parents=True, exist_ok=True)
    mine = d / "members.key"
    if key_file:
        raw = Path(key_file).read_text(encoding="utf-8").strip()
        try:
            bytes.fromhex(raw)
        except ValueError:
            raise HubError("that file is not the room's key file")
        mine.write_text(raw, encoding="utf-8")
    elif not mine.exists():
        raise HubError("copy the key file from the computer that runs the room and pass --key-file")
    (d / "agents-net.addr").write_text(f"{host}:{port}", encoding="utf-8")
    return {"address": f"{host}:{port}", "dir": str(d)}
