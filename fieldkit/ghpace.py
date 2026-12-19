"""ONE GitHub pace for every process on this computer (P59, owner 2026-12-18).

GitHub's secondary (burst) limit blocked the account while hourly use was tiny: ten jobs each pacing themselves meant
ten times the rate. Every `gh` child started through fieldkit.proc, and every call of analytics.ghclient, waits here
first. A lock file in ONE folder serialises the callers; a stamp file holds the time of the last call. Reads keep
READ_GAP_S apart, writes (pr create/merge, release, POST/PATCH/PUT/DELETE) WRITE_GAP_S apart (GitHub asks for about a
second between content-creating calls). Each call is also appended to calls.jsonl: the measured calls per minute.

Never kills anything: a lock older than STALE_S (a holder holds it for the gap only) is taken over, nothing else.
FIELDKIT_GH_PACE=off turns it off; FIELDKIT_GH_PACE_DIR moves the folder.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

READ_GAP_S = 0.25
WRITE_GAP_S = 1.5
STALE_S = 30.0
_WRITE_WORDS = {("pr", "create"), ("pr", "merge"), ("pr", "edit"), ("pr", "comment"), ("pr", "close"), ("pr", "ready"),
                ("release", "create"), ("release", "upload"), ("release", "delete"), ("release", "edit"),
                ("issue", "create"), ("issue", "comment"), ("issue", "edit"), ("issue", "close"),
                ("workflow", "run"), ("run", "rerun"), ("run", "cancel"), ("repo", "create"), ("repo", "delete"),
                ("label", "create"), ("gist", "create")}


def folder() -> Path:
    return Path(os.environ.get("FIELDKIT_GH_PACE_DIR") or Path.home() / ".fieldkit" / "gh-pace")


def kind(args) -> str:
    """'write' or 'read' for the arguments after `gh`."""
    a = [str(x) for x in args]
    if len(a) >= 2 and (a[0], a[1]) in _WRITE_WORDS:
        return "write"
    if a and a[0] == "api":
        for i, x in enumerate(a):
            if x in ("-X", "--method") and i + 1 < len(a) and a[i + 1].upper() != "GET":
                return "write"
    return "read"


def is_gh(argv) -> bool:
    if isinstance(argv, (list, tuple)) and argv:
        return Path(str(argv[0])).stem.lower() == "gh"
    return False


def _lock(d: Path, clock, sleep):
    path = d / "pace.lock"
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            return path
        except FileExistsError:
            try:
                if clock() - path.stat().st_mtime > STALE_S:
                    path.unlink()
                    continue
            except OSError:
                continue
            sleep(0.02)
        except OSError:
            sleep(0.05)


def wait(what: str = "read", clock=time.time, sleep=time.sleep) -> float:
    """Block until this caller may call GitHub; -> seconds waited. Never raises."""
    if os.environ.get("FIELDKIT_GH_PACE", "").lower() == "off":
        return 0.0
    try:
        d = folder()
        d.mkdir(parents=True, exist_ok=True)
        t0 = clock()
        lock = _lock(d, clock, sleep)
        try:
            stamp = d / "last.json"
            try:
                last = json.loads(stamp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                last = {}
            due = float(last.get("read", 0)) + READ_GAP_S
            if what == "write":
                due = max(due, float(last.get("write", 0)) + WRITE_GAP_S)
            left = due - clock()
            if left > 0:
                sleep(left)
            now = clock()
            last["read"] = now
            if what == "write":
                last["write"] = now
            stamp.write_text(json.dumps(last), encoding="utf-8")
            with open(d / "calls.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": round(now, 3), "kind": what, "pid": os.getpid()}) + "\n")
        finally:
            try:
                lock.unlink()
            except OSError:
                pass
        return max(0.0, clock() - t0)
    except Exception:
        return 0.0


def per_minute(since_s: float = 3600, clock=time.time) -> dict:
    """Measured calls per minute from the shared log: {peak, mean, calls, writes}."""
    try:
        lines = (folder() / "calls.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return {"peak": 0, "mean": 0.0, "calls": 0, "writes": 0}
    now, rows, buckets = clock(), [], {}
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if now - r["t"] <= since_s:
            rows.append(r)
            m = int(r["t"] // 60)
            buckets[m] = buckets.get(m, 0) + 1
    mins = max(1.0, since_s / 60)
    return {"peak": max(buckets.values(), default=0), "mean": round(len(rows) / mins, 2), "calls": len(rows),
            "writes": sum(1 for r in rows if r["kind"] == "write")}


# ---------------------------------------------------------------- step 2 (P59): in-flight cap, shared hold, shim
import contextlib
import random
import re
import subprocess
import sys

READ_SLOTS = 2          # most reads in flight per account (this machine's share when a peer shares the account)
WRITE_SLOTS = 1
HOLD_BASE_S = 60.0
HOLD_MAX_S = 3600.0
HOLD_FORGET_S = 3600.0  # a refusal this long after the last one starts the doubling again
REFUSED = re.compile(r"rate limit|abuse", re.I)   # judged on the BODY, never on /rate_limit (cannot see the secondary)
_TOKEN = re.compile(r"(?i)(authorization:\s*)(\S+\s+)?\S+|gh[opsu]_[A-Za-z0-9]{10,}|github_pat_\w+")
_SEEN = ("x-ratelimit-resource", "x-ratelimit-used", "x-ratelimit-remaining", "x-ratelimit-limit", "retry-after",
         "x-ratelimit-reset", "x-poll-interval")


def caps(peer: bool | None = None) -> dict:
    """In-flight caps for THIS machine: the account's share, halved when another machine shares the account."""
    if peer is None:
        peer = (folder() / "peer.on").exists() or os.environ.get("FIELDKIT_GH_PEER", "") == "1"
    return {"read": max(1, READ_SLOTS // 2) if peer else READ_SLOTS, "write": WRITE_SLOTS}


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        if sys.platform == "win32":
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not h:
                return ctypes.GetLastError() == 5      # access denied: it exists, we may not open it
            ctypes.windll.kernel32.CloseHandle(h)
            return True
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


@contextlib.contextmanager
def slot(what: str = "read", clock=time.time, sleep=time.sleep, peer: bool | None = None):
    """Hold one in-flight slot for the WHOLE call. A slot file names its owner pid; it is freed only when that process
    is gone (proof), never on age alone."""
    if os.environ.get("FIELDKIT_GH_PACE", "").lower() == "off":
        yield
        return
    mine = None
    try:
        d = folder() / "slots"
        d.mkdir(parents=True, exist_ok=True)
        n = caps(peer)["write" if what == "write" else "read"]
        group = "write" if what == "write" else "read"
        while mine is None:
            for i in range(n):
                p = d / f"{group}{i}.lock"
                try:
                    fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    os.write(fd, str(os.getpid()).encode())
                    os.close(fd)
                    mine = p
                    break
                except FileExistsError:
                    try:
                        owner = int(p.read_text())
                    except (OSError, ValueError):                # just created, its pid not written yet
                        try:
                            young = clock() - p.stat().st_mtime < 2
                        except OSError:
                            young = True
                        if young:
                            continue
                        owner = -1
                    if owner != os.getpid() and not _alive(owner):
                        try:
                            p.unlink()
                        except OSError:
                            pass
                except OSError:
                    pass
            if mine is None:
                sleep(0.05)
    except Exception:
        mine = None
    try:
        yield
    finally:
        if mine is not None:
            try:
                mine.unlink()
            except OSError:
                pass


def _hold_file() -> Path:
    return folder() / "hold.json"


def hold_left(clock=time.time) -> float:
    """Seconds every caller must still wait (0 when none): the own hold or one a peer sent."""
    left = 0.0
    for name in ("hold.json", "peer-hold.json"):
        try:
            left = max(left, float(json.loads((folder() / name).read_text(encoding="utf-8")).get("until", 0)) - clock())
        except (OSError, ValueError, AttributeError):
            pass
    return max(0.0, left)


def wait_hold(clock=time.time, sleep=time.sleep) -> float:
    """Block through the shared hold; -> seconds waited. No caller retries on its own meanwhile."""
    t0, left = clock(), hold_left(clock)
    while left > 0:
        sleep(min(left, 5.0))
        left = hold_left(clock)
    return max(0.0, clock() - t0)


def is_refusal(status, body: str) -> bool:
    try:
        s = int(status)
    except (TypeError, ValueError):
        s = 0
    return s in (403, 429) and bool(REFUSED.search(body or ""))


def _log_line(msg: str) -> None:
    try:
        with open(folder() / "hold.log", "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


def note_refusal(status, body: str, retry_after=None, caller: str = "", clock=time.time, rnd=random.random,
                 send_peer=True) -> dict | None:
    """A 403/429 whose body names a rate limit/abuse -> write the one shared hold (Retry-After, else 60 s, doubling with
    jitter on each repeat). One log line per hold. -> the hold, or None when this is no rate-limit refusal."""
    if not is_refusal(status, body):
        return None
    try:
        d = folder()
        d.mkdir(parents=True, exist_ok=True)
        now = clock()
        try:
            cur = json.loads(_hold_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cur = {}
        if float(cur.get("until", 0)) > now:           # a hold is running: every caller waits it, no new line
            return cur
        n = int(cur.get("n", 0)) + 1 if now - float(cur.get("until", 0)) < HOLD_FORGET_S else 1
        try:
            secs = float(retry_after)
        except (TypeError, ValueError):
            secs = min(HOLD_MAX_S, HOLD_BASE_S * (2 ** (n - 1)))
        secs = min(HOLD_MAX_S, secs * (1 + 0.25 * rnd()))
        hold = {"until": round(now + secs, 3), "n": n, "secs": round(secs, 1), "at": round(now, 3), "status": int(status),
                "caller": caller, "body": (body or "")[:200]}
        _hold_file().write_text(json.dumps(hold), encoding="utf-8")
        _log_line(f"GitHub refused ({status}); every gh call holds {secs:.0f} s (refusal {n})")
        if send_peer:
            send_hold_to_peer(hold)
        return hold
    except Exception:
        return None


def send_hold_to_peer(hold: dict) -> bool:
    """Tell the other machine over the cable link (best effort, never blocks a caller on failure)."""
    if not (folder() / "peer.on").exists():
        return False
    try:
        from fieldkit import proc
        proc.Popen([sys.executable, "-m", "fieldkit", "peers", "link", "send",
                          "GHHOLD " + json.dumps({"until": hold["until"], "n": hold["n"]})],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def accept_peer_hold(text: str) -> bool:
    """A note 'GHHOLD {json}' from the peer -> honour it here."""
    m = re.search(r"GHHOLD\s+(\{.*\})", text or "")
    if not m:
        return False
    try:
        h = json.loads(m.group(1))
        d = folder()
        d.mkdir(parents=True, exist_ok=True)
        (d / "peer-hold.json").write_text(json.dumps({"until": float(h["until"]), "n": int(h.get("n", 1))}), encoding="utf-8")
        return True
    except (ValueError, KeyError, OSError):
        return False


def mask(text: str) -> str:
    return _TOKEN.sub(lambda m: (m.group(1) + "***") if m.group(1) else "***", text or "")


def parse_debug(stderr: str) -> dict:
    """GH_DEBUG=api output -> {status, headers of interest}. Tokens never leave this function."""
    out, status = {}, None
    for ln in (stderr or "").splitlines():
        s = ln.strip()
        m = re.match(r"< HTTP/[\d.]+ (\d{3})", s)
        if m:
            status = int(m.group(1))
            continue
        m = re.match(r"< ([A-Za-z-]+):\s*(.*)", s)
        if m and m.group(1).lower() in _SEEN:
            out[m.group(1).lower()] = m.group(2).strip()
    return {"status": status, **out}


def record(row: dict) -> None:
    try:
        d = folder()
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "api.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass


def paced_call(argv, runner=None, caller: str = "", debug: bool = False, **kw):
    """The whole path for one `gh` call: hold -> pace -> slot (kept to the end) -> run -> note a refusal. -> CompletedProcess.
    With debug=True GH_DEBUG=api is set so the response headers reach api.jsonl (masked); stderr is cleaned afterwards."""
    what = kind(list(argv)[1:])
    wait_hold()
    with slot(what):
        wait(what)
        env = dict(kw.pop("env", None) or os.environ)
        if debug:
            env["GH_DEBUG"] = "api"
        if runner is None:
            from fieldkit import proc
            r = proc.run(argv, env=env, nopace=True, **kw)
        else:
            r = runner(argv, env=env, **kw)
    err = getattr(r, "stderr", "") or ""
    if isinstance(err, bytes):
        err = err.decode("utf-8", "replace")
    info = parse_debug(err) if debug else {}
    body = mask(err + (getattr(r, "stdout", "") if isinstance(getattr(r, "stdout", ""), str) else ""))
    status = info.get("status") or (429 if "HTTP 429" in body else 403 if "HTTP 403" in body else 0)
    if getattr(r, "returncode", 0) and not status and REFUSED.search(body):
        status = 403
    if getattr(r, "returncode", 0) or info:
        note_refusal(status, body, info.get("retry-after"), caller or what)
    if debug:
        record({"t": round(time.time(), 3), "caller": caller, "kind": what, "rc": getattr(r, "returncode", None), **info})
    return r


def _per_caller(since_s: float = 3600, clock=time.time) -> dict:
    out, now = {}, clock()
    try:
        lines = (folder() / "api.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if now - r.get("t", 0) <= since_s:
            k = (r.get("caller") or "?", r.get("x-ratelimit-resource") or "?")
            out[k] = out.get(k, 0) + 1
    mins = max(1.0, since_s / 60)
    return {f"{c}/{res}": round(n / mins, 2) for (c, res), n in out.items()}


def api_report(since_s: float = 3600, clock=time.time) -> dict:
    """fk gh-limits --api: calls per minute by caller and resource, the hold now, the last refusal with its headers."""
    last = None
    try:
        for ln in (folder() / "api.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if r.get("status") in (403, 429):
                last = r
    except OSError:
        pass
    try:
        hold = json.loads(_hold_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        hold = None
    return {"per_minute": per_minute(since_s, clock), "by_caller_per_min": _per_caller(since_s, clock),
            "hold_left_s": round(hold_left(clock), 1), "last_hold": hold, "last_refusal": last, "caps": caps()}


# ---------------------------------------------------------------- one poll per repo and question (step 2, item 6)
POLL_TTL_S = 20.0
_POLLED = ({"pr", "checks"}, {"run", "view"}, {"run", "list"})   # never pr view: a merge is proven by it, fresh


def pollable(args) -> bool:
    a = [str(x) for x in args]
    return kind(a) == "read" and (len(a) >= 2 and {a[0], a[1]} in _POLLED or (
        bool(a) and a[0] == "api" and any("/actions/runs" in x or "/commits/" in x for x in a)))


def shared_read(args, fetch, ttl: float = POLL_TTL_S, clock=time.time):
    """-> (rc, out, err). Waiters that ask the same question inside ttl seconds share ONE answer (a fixed schedule), so ten
    waiters on one repo cost one call per ttl, not ten. Only successful answers are shared."""
    import hashlib
    key = hashlib.sha256("\x00".join(str(x) for x in args).encode("utf-8")).hexdigest()[:24]
    try:
        d = folder() / "poll"
        d.mkdir(parents=True, exist_ok=True)
        f = d / (key + ".json")
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            if clock() - float(c["t"]) < ttl:
                return 0, c["out"], ""
        except (OSError, ValueError, KeyError):
            pass
    except OSError:
        return fetch()
    rc, out, err = fetch()
    if rc == 0:
        try:
            f.write_text(json.dumps({"t": clock(), "out": out}), encoding="utf-8")
        except OSError:
            pass
    return rc, out, err


# ---------------------------------------------------------------- the `gh` shim (agents and job shells)
def shim_dir() -> Path:
    return Path.home() / ".fieldkit" / "gh-shim"


def install_shim() -> Path:
    """Write the shim (Windows gh.cmd, Linux/macOS gh sh) that goes through ghpace, then the real gh."""
    d = shim_dir()
    d.mkdir(parents=True, exist_ok=True)
    py = sys.executable
    (d / "gh.cmd").write_text(f'@echo off\r\n"{py}" -m fieldkit.ghpace shim %*\r\nexit /b %ERRORLEVEL%\r\n', encoding="utf-8")
    sh = d / "gh"
    sh.write_text(f'#!/bin/sh\nexec "{py}" -m fieldkit.ghpace shim "$@"\n', encoding="utf-8", newline="\n")
    try:
        sh.chmod(0o755)
    except OSError:
        pass
    return d


def shim_first(path_env: str | None = None) -> bool:
    """True when the shim folder comes before any other folder holding a `gh`."""
    parts = (path_env if path_env is not None else os.environ.get("PATH", "")).split(os.pathsep)
    sd = os.path.normcase(str(shim_dir()))
    for p in parts:
        if os.path.normcase(p) == sd:
            return True
        if any((Path(p) / n).exists() for n in ("gh", "gh.exe", "gh.cmd")):
            return False
    return False


def with_shim(env: dict | None = None) -> dict:
    """The environment for Fieldkit sessions and jobs: the shim folder first on PATH. The owner's terminal is untouched."""
    e = dict(env if env is not None else os.environ)
    sd = str(shim_dir())
    if shim_dir().exists() and os.path.normcase(e.get("PATH", "").split(os.pathsep)[0]) != os.path.normcase(sd):
        e["PATH"] = sd + os.pathsep + e.get("PATH", "")
    return e


def real_gh() -> str | None:
    import shutil
    sd = os.path.normcase(str(shim_dir()))
    path = os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep) if os.path.normcase(p) != sd)
    return shutil.which("gh", path=path)


def shim_main(args) -> int:
    gh = real_gh()
    if not gh:
        sys.stderr.write("gh: not installed\n")
        return 127
    env = dict(os.environ)
    if env.get("FIELDKIT_GH_PACED") == "1":          # fieldkit.proc already paced this call and holds its slot
        from fieldkit import proc
        return proc.run([gh, *args], env=env, nopace=True).returncode
    r = paced_call([gh, *args], caller=os.environ.get("FIELDKIT_CALLER", "shim"), debug=True,
                   capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    sys.stdout.write(r.stdout or "")
    clean = [ln for ln in (r.stderr or "").splitlines() if not re.match(r"^(\* |< |> |\{|\}|\s*$)", ln)
             and not ln.startswith(("[debug]", "HTTP/")) or ln.startswith("gh:")]
    sys.stderr.write(mask("\n".join(clean) + ("\n" if clean else "")))
    return r.returncode


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "shim":
        sys.exit(shim_main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "install-shim":
        print(install_shim())
        sys.exit(0)
    if len(sys.argv) > 2 and sys.argv[1] == "hold-from-peer":
        sys.exit(0 if accept_peer_hold(sys.argv[2]) else 1)
    print(json.dumps(api_report(), indent=1))
