# Version: 1.0.0 · updated 26-12-10-02-15
"""The always-on ear: one supervisor per computer that never stops hearing, kept alive by the service manager.

Owner order, 2026-12-10 (via Zero): both laptops must read their inboxes. Session ears (`relay listen --as STATION`)
live and die with their sessions, so a note that came while no session listened waited for a person. This ear is not
a session: it is a service (the same way the cable listener is kept alive, link_keepalive.py) that every ROUND_S

    1. hands the cable's net notes to this computer's net log (link_relay.ingest_net)
    2. takes every new net and cable note into the unread ledger (unread_ledger.sync): owner, age, read state
    3. escalates what is past a deadline (unread_ledger.escalate): Zero first, then the owner's inbox
    4. writes a heartbeat (<link home>/unread/ear.json: pid, time)

It never marks a note read: hearing is not reading (unread_ledger.py "read").

    fieldkit peers ear [status] [--json]   exit 0 the ear runs (fresh heartbeat, live pid), 3 it is DOWN (a finding)
    fieldkit peers ear run [--once]        the loop itself (what the service starts)
    fieldkit peers ear install             Linux: systemd user unit fieldkit-ear.service (Restart=always) + linger;
                                           Windows: scheduled task "fieldkit-ear" every 5 min (a running ear is left
                                           alone, a dead one started again), no window (pythonw)
    fieldkit peers ear units DIR           write the Linux unit into DIR only (offline review)
"""
import argparse
import getpass
import json
import os
import sys
import time
from pathlib import Path

from .. import proc as fkproc
from . import link
from ..core import heldfile
from fieldkit.core.settings import load_yaml

ROUND_S = 30
STALE_S = 3 * ROUND_S + 30      # a heartbeat older than this is a dead ear
SERVICE = "fieldkit-ear.service"
TASK = "fieldkit-ear"

UNIT = """[Unit]
Description=fieldkit always-on ear (unread notes: take in, escalate)
After=network-online.target
StartLimitIntervalSec=0

[Service]
Type=simple
WorkingDirectory={root}
ExecStart={py} -m fieldkit peers ear run
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
"""


def beat_path():
    return link.home() / "unread" / "ear.json"


def _pid_alive(pid):
    try:
        from . import peers as local_peers
        return local_peers.pid_alive(pid)
    except Exception:  # noqa: BLE001
        return False


def beat(now=None):
    now = time.time() if now is None else now
    p = beat_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"pid": os.getpid(), "at": now,
                               "when": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))}), encoding="utf-8")
    heldfile.replace_quiet(tmp, p)


def state(now=None, alive=None):
    """-> {"up": bool, "pid", "age_s", "why"}."""
    now = time.time() if now is None else now
    alive = alive or _pid_alive
    try:
        d = json.loads(beat_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"up": False, "pid": None, "age_s": None, "why": "it never ran on this computer (no heartbeat)"}
    age = now - float(d.get("at") or 0)
    pid = d.get("pid")
    if age > STALE_S:
        return {"up": False, "pid": pid, "age_s": int(age), "why": f"its last heartbeat is {int(age)} s old"}
    if pid and not alive(int(pid)):
        return {"up": False, "pid": pid, "age_s": int(age), "why": f"its process {pid} is gone"}
    return {"up": True, "pid": pid, "age_s": int(age), "why": "listening"}


def one_round(now=None, ingest=None, sync=None, escalate=None):
    """The work of one round; every step is guarded so one failure never stops the ear. -> {step: result}."""
    from . import link_relay, unread_ledger
    res = {}
    for name, fn in (("ingest", ingest or link_relay.ingest_net),
                     ("sync", sync or (lambda: len(unread_ledger.sync(now)))),
                     ("escalate", escalate or (lambda: {k: len(v) for k, v in unread_ledger.escalate(now).items()}))):
        try:
            res[name] = fn()
        except Exception as e:  # noqa: BLE001 - the ear keeps hearing
            res[name] = f"error {type(e).__name__}: {e}"[:200]
    beat(now)
    return res


def run(once=False, sleep=time.sleep, rounds=None, seconds=None):
    """The service manager and explicit check-in fallback share one nonblocking lifetime lock."""
    from . import ear_hub, link_relay
    slot = ear_hub.admission.try_take(1, kind="ear", label="machine reader", root=ear_hub.root())
    if slot is None:
        return 2
    reader = ear_hub.Reader()
    end = None if seconds is None else time.monotonic() + seconds
    n, due = 0, 0
    try:
        while True:
            if time.monotonic() >= due:
                one_round()
                n += 1
                due = time.monotonic() + ROUND_S
            try:
                reader.tick()
            except (OSError, ValueError, KeyError, TypeError) as exc:
                print(f"ear delivery pending: {type(exc).__name__}", file=sys.stderr, flush=True)
            if once or (rounds and n >= rounds) or (end is not None and time.monotonic() >= end):
                return 0
            sleep(link_relay.POLL)
    finally:
        try:
            reader.close()
        finally:
            slot.release()


# ---------------------------------------------------------------- service managers

def repo_root():
    return Path(__file__).resolve().parents[2]


def python_for_service(platform=sys.platform, exe=None):
    """The venv's Python; on Windows its pythonw (no console window: rules/CORE.md one console)."""
    exe = Path(exe or sys.executable)
    if platform.startswith("win"):
        w = exe.with_name("pythonw.exe")
        return str(w if w.is_file() else exe)
    return str(exe)


def unit_text(root=None, py=None):
    return UNIT.format(root=root or repo_root(), py=py or python_for_service("linux"))


def unit_dir(home=None):
    return Path(home or Path.home()) / ".config" / "systemd" / "user"


def write_unit(d, root=None, py=None):
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    p = d / SERVICE
    p.write_text(unit_text(root, py), encoding="utf-8")
    return p


def _ok(run, argv):
    try:
        r = run(argv, capture_output=True, text=True, timeout=60)
        return r.returncode == 0, ((r.stdout or "") + (r.stderr or "")).strip()
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"


def task_argv(py=None, root=None):
    py = py or python_for_service("win32")
    return ["schtasks", "/Create", "/F", "/TN", TASK, "/SC", "MINUTE", "/MO", "5",
            "/TR", f'"{py}" -m fieldkit peers ear run']


def install(platform=sys.platform, run=fkproc.run, home=None):
    """-> (code, lines). Both systems, no administrator: a user unit / a user task."""
    lines = []
    if platform.startswith("linux"):
        lines.append(f"wrote {write_unit(unit_dir(home))}")
        steps = (["systemctl", "--user", "daemon-reload"], ["systemctl", "--user", "enable", "--now", SERVICE],
                 ["loginctl", "enable-linger", getpass.getuser()])
    elif platform.startswith("win"):
        steps = (task_argv(), ["schtasks", "/Run", "/TN", TASK])
    else:
        return 3, [f"not-this-platform: {platform} has no service manager recipe here"]
    for argv in steps:
        ok, out = _ok(run, argv)
        lines.append(f"{'ok  ' if ok else 'FAIL'} {' '.join(argv)}" + ("" if ok else f": {out[:200]}"))
    return (3 if any(x.startswith("FAIL") for x in lines) else 0), lines


def manager_status(platform=sys.platform, run=fkproc.run):
    """-> (installed: bool, detail)."""
    if platform.startswith("linux"):
        ok, out = _ok(run, ["systemctl", "--user", "is-enabled", SERVICE])
        return ok, f"{SERVICE}: {out or 'not installed'}"
    if platform.startswith("win"):
        ok, out = _ok(run, ["schtasks", "/Query", "/TN", TASK])
        return ok, f"task {TASK}: {'installed' if ok else 'not installed'}"
    return False, f"not-this-platform: {platform}"


def _w(key, **kw):
    """One summary line in the person's language (ear_words.yaml, G17.50); English where one is missing."""
    from ..core import uilang
    d = load_yaml(Path(__file__).with_name("ear_words.yaml").read_text(encoding="utf-8")) or {}
    return ((d.get(uilang.pick()) or {}).get(key) or d["en"][key]).format(**kw)


def status_report(now=None, platform=sys.platform, run=fkproc.run, alive=None):
    """-> (code, lines). 3 when the ear is down OR no service manager keeps it alive."""
    st = state(now, alive)
    inst, detail = manager_status(platform, run)
    lines = [f"ear      {'UP' if st['up'] else 'DOWN'}: {st['why']}" + (f" (pid {st['pid']})" if st["pid"] else ""),
             f"keeper   {detail}"]
    if st["up"] and inst:
        return 0, lines + [_w("ok")]
    return 3, lines + [_w("down", fix=f"{sys.executable} -m fieldkit peers ear install")]


def uninstall(platform=sys.platform, run=fkproc.run, home=None):
    """-> (code, lines). The way back from `install`: stop and remove the user unit / the user task (what fk undo runs)."""
    lines = []
    if platform.startswith("linux"):
        steps = (["systemctl", "--user", "disable", "--now", SERVICE],)
        p = unit_dir(home) / SERVICE
    elif platform.startswith("win"):
        steps, p = (["schtasks", "/End", "/TN", TASK], ["schtasks", "/Delete", "/F", "/TN", TASK]), None
    else:
        return 3, [f"not-this-platform: {platform} has no service manager recipe here"]
    for argv in steps:
        ok, out = _ok(run, argv)
        lines.append(f"{'ok  ' if ok else 'FAIL'} {' '.join(argv)}" + ("" if ok else f": {out[:200]}"))
    if p is not None and p.is_file():
        p.unlink()
        lines.append(f"removed {p}")
        ok, out = _ok(run, ["systemctl", "--user", "daemon-reload"])
    return (3 if any(x.startswith("FAIL") for x in lines) else 0), lines


def _journal_install(code):
    """After a good install: one journal line whose inverse is `uninstall` (the journal never breaks the change)."""
    if code:
        return
    try:
        from ..method import undo
        undo.record_command("setting", "you installed the always-on ear",
                            [sys.executable, "-m", "fieldkit", "peers", "ear", "uninstall"])
    except Exception:  # noqa: BLE001
        pass


def main(argv=None, out=print):
    ap = argparse.ArgumentParser(prog="fieldkit peers ear", description=__doc__.split("\n")[0])
    ap.add_argument("action", nargs="?", default="status", choices=["status", "run", "install", "uninstall", "units"])
    ap.add_argument("dir", nargs="?", help="units: the directory to write the unit into")
    ap.add_argument("--once", action="store_true", help="run: one round, then exit")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--seconds", type=float, help="bounded fallback lifetime for an explicit check-in")
    a = ap.parse_args(argv)
    if a.action == "run":
        return run(once=a.once, seconds=a.seconds)
    if a.action == "units":
        if not a.dir:
            ap.error("units DIR")
        out(f"wrote {write_unit(a.dir)}")
        return 0
    if a.action == "install":
        code, lines = install()
        _journal_install(code)
    elif a.action == "uninstall":
        code, lines = uninstall()
    else:
        code, lines = status_report()
    out(json.dumps({"code": code, "lines": lines}) if a.json else "\n".join(lines))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
