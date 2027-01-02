"""python -m fieldkit.hookd.switch on|off|status|rust|proof|ready|noshell|shell [--settings FILE] [--binary PATH]: point Claude Code's
hooks (client.HOOKS) at the thin client, or back to `-m`. Only those commands change; the file before the
change is kept beside it.
  rust   the same hooks through the Rust client (rust/gorilla-hook), only after the proof passes: every call of the
         corpus gives the same verdict through the Python hook and the Rust client (the Python client stays its fallback)
  proof  run that proof alone (fieldkit/hookd/rustproof.py); exit 3 on any difference
  ready  the same switch with the program that came with Fieldkit: the release ran the proof on it, and only the listed
         SHA-256 is taken, so the computer does not run it again (98 s on a 2022 laptop, 2027-01-02)
  noshell  every Fieldkit hook is stored as a program and its argument list, so Claude Code starts it itself and no
         shell is started for it (two programs fewer per hook call; hookline.py). Only on a Claude Code version it was
         proven on; `shell` puts the command lines back"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from .. import proc as fkproc
from . import hookline
from .client import HOOKS, argv_of

CLIENT = Path(__file__).resolve().with_name("client.py")
#: G17.86: a hook starts from this copy (autopilot/hook_launch.py), never by `-m` from the folder the session stands in
LAUNCH = Path(__file__).resolve().parent.parent / "autopilot" / "hook_launch.py"
INSTALLED = "Fieldkit-installed"
OLD_RUST = ("fieldkit.autopilot.toolrouter", "fieldkit.autopilot.room")     # what every Rust client takes


def convert(command, on, client=CLIENT, rust=None):
    """-> the command for the wanted state; any other command is returned as it is. `rust`: the path of the Rust client,
    which then starts the hook (`"RUST" --python "PY" --client "CLIENT" MODULE --hook`); without it the Python client."""
    for key in HOOKS:
        words = argv_of(key)
        tail = r"\s+".join(re.escape(w) for w in words) + "$"
        direct = (re.match(r'^("[^"]+")\s+(?:-P\s+)?-m\s+' + tail, command)
                  or re.match(r'^("[^"]+")\s+"[^"]*hook_launch\.py"\s+' + tail, command))
        thin = re.match(r'^("[^"]+")\s+-S\s+"[^"]*client\.py"\s+' + tail, command)
        fast = re.match(r'^"[^"]*gorilla-hook(?:\.exe)?"\s+--python\s+("[^"]+")\s+--client\s+"[^"]*client\.py"\s+' + tail, command)
        python = (direct or thin or fast)
        args = " ".join(words)
        if on and python and rust:
            return f'"{rust}" --python {python[1]} --client "{client}" {args}'
        if on and python:
            return f'{python[1]} -S "{client}" {args}'
        if not on and (thin or fast):          # back to this copy's launcher, not `-m` from the session's folder
            return f'{(thin or fast)[1]} "{LAUNCH}" {args}'
    return command

def knows(binary):
    """True when this Rust client takes every hook; an older one answers with its usage and exit 2, and as a Stop
    hook that would block the session."""
    try:
        r = fkproc.run([str(binary), "--knows"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and set(HOOKS) <= set(r.stdout.splitlines())

def broken(command):
    """True when a hook command names a program or client file that is not there: that hook does not run at all."""
    return any(not Path(p).is_file() for p in re.findall(r'"([^"]*(?:client\.py|gorilla-hook(?:\.exe)?))"', command))

def chosen_rust(data):
    """-> the Rust client the settings already name and that is there, or None. Never one the settings did not name."""
    for groups in (data.get("hooks") or {}).values():
        for h in (h for g in groups for h in g.get("hooks", [])):
            m = re.match(r'"([^"]*gorilla-hook(?:\.exe)?)"\s', hookline.line(h))
            if m and Path(m[1]).is_file():
                return Path(m[1])
    return None

def convert_data(data, on=True, client=CLIENT, rust=None, keep_working=False):
    """Change the hook commands of a loaded settings file in place. -> the number changed. A Rust client too old for a
    hook leaves that one on the Python client."""
    full = bool(rust) and knows(rust)
    changed = 0
    for groups in (data.get("hooks") or {}).values():
        for h in (h for g in groups for h in g.get("hooks", [])):
            command = hookline.line(h)
            if keep_working and "client.py" in command and not broken(command):
                continue                      # an update never moves a hook that works
            old_rust = not full and not any(f" {m} --hook" in command for m in OLD_RUST)
            new = convert(command, on, client, None if old_rust else rust)
            if new != command:
                hookline.put(h, new)
                changed += 1
    return changed

def apply(settings, on, client=CLIENT, rust=None, keep_working=False):
    """-> the number of commands changed."""
    text = settings.read_text(encoding="utf-8")
    data = json.loads(text)
    changed = convert_data(data, on, client, rust, keep_working)
    if changed:
        settings.with_name(settings.name + ".before-hookd").write_text(text, encoding="utf-8")
        settings.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return changed

def noshell(settings, on, version=None):
    """`noshell` / `shell`: store the Fieldkit hooks as program + argument list, or as command lines again. The file before
    the change is kept beside it. Refused on a Claude Code version the exec form was not proven on: there a hook with an
    argument list might not run, and a guard that does not run guards nothing."""
    version = version or (hookline.claude_version() if on else None)
    if on and not hookline.proven(version):
        print(f"nothing changed: Claude Code {'.'.join(map(str, version)) if version else '(version not read)'} is not a "
              f"version this was proven on ({'.'.join(map(str, hookline.PROVEN))} or newer)")
        return 3
    text = settings.read_text(encoding="utf-8")
    data = json.loads(text)
    changed = hookline.shellless(data) if on else hookline.shelled(data)
    if changed:
        settings.with_name(settings.name + ".before-noshell").write_text(text, encoding="utf-8")
        settings.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"{changed} hook(s) changed in {settings}")
    print("NEXT: undo with: python -m fieldkit.hookd.switch shell" if on else "NEXT: nothing to do")
    return 0

def ready(settings, client=CLIENT):
    """Point the hooks at the ready program that came with Fieldkit. Nothing changes when there is none for this kind of
    computer, when it does not start here or when it does not know every hook."""
    from ..desk import readybin
    binary = readybin.program("gorilla-hook")
    if not binary or not knows(binary):
        print("nothing changed: no ready hook program runs on this computer; the hooks go on as they are")
        return 3
    print(f"{apply(settings, True, client, binary)} hook command(s) changed in {settings}")
    print("NEXT: undo with: fieldkit hookd on")
    return 0

def noshell_or_usage(settings, argv):
    """The verbs main does not know itself, else the usage text and exit 2."""
    if argv == ["ready"]:
        return ready(settings)
    if argv in (["noshell"], ["shell"]):
        return noshell(settings, argv == ["noshell"])
    print(__doc__)
    return 2

def permanent(client=CLIENT):
    """A hook must not point into a job's worktree: it is recycled, and then every hook fails. (.git is a file there.)
    The installed copy (INSTALLED) is a worktree too and stays: it is what the hooks and the command run."""
    root = Path(client).parents[2]
    return root.name == INSTALLED or not (root / ".git").is_file()

def chosen_client(data):
    """-> the client.py the settings already name (this machine's chosen copy), or this one."""
    for groups in (data.get("hooks") or {}).values():
        for h in (h for g in groups for h in g.get("hooks", [])):
            m = re.search(r'(?:--client|-S)\s+"([^"]*client\.py)"', hookline.line(h))
            if m and Path(m[1]).is_file():
                return Path(m[1])
    return CLIENT

def takes_all(client):
    """A copy older than a hook answers it with exit 2, which as a Stop hook blocks the session."""
    try:
        text = Path(client).read_text(encoding="utf-8")
    except OSError:
        return False
    return all(f'"{k}"' in text for k in HOOKS)

def off_mark():
    from . import client
    return Path(client.home()) / "off"

def mark_off(off):
    """`hookd off` is remembered, so an update never switches the server back on."""
    mark = off_mark()
    if off:
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.touch()
    else:
        mark.unlink(missing_ok=True)

def upgrade(settings=None):
    """An update's half (every session start): every hook the server answers goes to it, unless `hookd off` said no; a
    server that predates them is stopped (ours, by the pid it wrote; the next call starts the new one). -> changed."""
    settings = Path(settings or (Path.home() / ".claude" / "settings.json"))
    try:
        text = settings.read_text(encoding="utf-8")
        data = json.loads(text)
        client = chosen_client(data)
        if off_mark().exists() or not permanent(client) or not takes_all(client):
            return 0
        changed = apply(settings, True, client, chosen_rust(data), keep_working=True)
    except (OSError, ValueError):
        return 0
    if changed:
        retire_old_server()
    return changed

def retire_old_server():
    import psutil

    from . import client, server
    try:
        with open(os.path.join(client.home(), "stats.json"), encoding="utf-8") as f:
            stats = json.load(f)
        if stats.get("proto") == server.PROTO:
            return False
        proc = psutil.Process(int(stats["pid"]))
        if "fieldkit.hookd.server" not in " ".join(proc.cmdline()):
            return False
        proc.terminate()
        return True
    except Exception:  # noqa: BLE001 - nothing to stop
        return False


def cpu_line(path=None, now=None):
    """One plain line: what the resident server has cost in CPU, per call and per hour. GO or WAIT with the reason."""
    import os
    import time
    from . import client
    path = path or os.path.join(client.home(), "stats.json")
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        hours = max(((now or time.time()) - float(d["started"])) / 3600, 1 / 60)
        per_h, per_call = float(d["cpu_s"]) / hours, float(d["cpu_s"]) / max(int(d["calls"]), 1)
    except (OSError, ValueError, KeyError, TypeError):
        return "hookd CPU: no figures (the server has not run, or has not written them yet)"
    slow, calls = int(d.get("slow_calls") or 0), max(int(d["calls"]), 1)
    lat = f"; {slow} of {calls} calls over 100 ms, slowest {d.get('wall_max_s', 0)} s" if "slow_calls" in d else ""
    verdict = "GO" if per_h <= HOT_CPU_S_PER_H else "WAIT"
    return (f"hookd CPU: {verdict}: {d['cpu_s']} s in {hours:.1f} h ({per_h:.0f} s/h, {per_call:.2f} s per call, "
            f"{d['calls']} calls{lat})" + ("" if verdict == "GO" else f"; over {HOT_CPU_S_PER_H} s/h: something it re-reads is too big"))


HOT_CPU_S_PER_H = 120
SHORT_LIVES = 3          # this many servers in a row ...
SHORT_CALLS = 2          # ... each ending by itself after this many calls or fewer: no server is really running


def short_lives(path=None):
    """-> (count, why) when the last SHORT_LIVES servers each ended by themselves after SHORT_CALLS calls or fewer, else
    (0, ""). Then every hook call pays the cold start and starts one more server. Never raises."""
    import os
    from . import client
    try:
        with open(path or os.path.join(client.home(), "stats.json"), encoding="utf-8") as f:
            past = list(json.load(f).get("past") or [])[-SHORT_LIVES:]
        short = [p for p in past if int(p[0]) <= SHORT_CALLS and str(p[1]) not in ("", "idle")]
    except (OSError, ValueError, TypeError, IndexError):
        return 0, ""
    if len(past) < SHORT_LIVES or len(short) < SHORT_LIVES:
        return 0, ""
    return len(short), str(short[-1][1])


def lives_line(path=None):
    n, why = short_lives(path)
    if not n:
        return "hookd lives: GO: the server stays up between calls"
    return (f"hookd lives: NO-GO: the last {n} servers each ended after {SHORT_CALLS} call(s) or fewer ({why}): every "
            "hook call pays a cold start and starts one more server; what the hooks read is too big")


def lives_exit(path=None):
    return 3 if short_lives(path)[0] else 0


def hog_findings(path=None):
    """The hog's row (fieldkit hog check calls this on its live pass): one small file read."""
    from ..hog import rules
    n, why = short_lives(path)
    if not n:
        return []
    return [rules._f("hookd", "warn", lives_line(path) + ": fieldkit hookd status", {"servers": n, "why": why})]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    settings = Path.home() / ".claude" / "settings.json"
    if "--settings" in argv:
        i = argv.index("--settings")
        settings = Path(argv[i + 1])
        del argv[i:i + 2]
    if argv in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    binary = None
    if "--binary" in argv:
        i = argv.index("--binary")
        binary = Path(argv[i + 1])
        del argv[i:i + 2]
    if argv not in (["on"], ["off"], ["status"], ["rust"], ["proof"]):
        return noshell_or_usage(settings, argv)
    if argv == ["status"]:
        text = settings.read_text(encoding="utf-8")
        print(f"{text.count('client.py')} hook command(s) use the thin client, {text.count('gorilla-hook')} of them through "
              f"the Rust client, in {settings}")
        print(cpu_line())
        print(lives_line())
        return lives_exit()
    if argv in (["rust"], ["proof"]):
        from . import rustproof
        binary = binary or rustproof.binary_path()
        try:
            code = rustproof.main(["--binary", str(binary)])
        except (OSError, RuntimeError) as e:
            print(f"the proof could not run: {e}")
            return 1
        if argv == ["proof"] or code:
            print("NEXT: nothing changed" if code else "NEXT: fieldkit hookd rust (switches the hooks only after this proof)")
            return code
        if not CLIENT.is_file():
            print(f"no client at {CLIENT}: nothing changed")
            return 1
        print(f"{apply(settings, True, CLIENT, binary)} hook command(s) changed in {settings}")
        print("NEXT: undo with: fieldkit hookd on (the Python client) or fieldkit hookd off")
        return 0
    if argv in (["on"], ["off"]):
        mark_off(argv == ["off"])
    if argv == ["on"] and not CLIENT.is_file():
        print(f"no client at {CLIENT}: nothing changed")
        return 1
    print(f"{apply(settings, argv == ['on'])} hook command(s) changed in {settings}")
    print("NEXT: undo with: python -m fieldkit.hookd.switch off" if argv == ["on"] else "NEXT: nothing to do")
    return 0


if __name__ == "__main__":
    sys.exit(main())
