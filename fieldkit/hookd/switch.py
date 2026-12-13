"""python -m fieldkit.hookd.switch on|off|status|rust|proof [--settings FILE] [--binary PATH]: point Claude Code's
tool-call and prompt hooks at the thin client, or back to `-m`. Only those two commands change; the file before the
change is kept beside it.
  rust   the same hooks through the Rust client (rust/gorilla-hook), only after the proof passes: every call of the
         corpus gives the same verdict through the Python hook and the Rust client (the Python client stays its fallback)
  proof  run that proof alone (fieldkit/hookd/rustproof.py); exit 3 on any difference"""
import json
import re
import sys
from pathlib import Path

from .client import HOOKS

CLIENT = Path(__file__).resolve().with_name("client.py")


def convert(command, on, client=CLIENT, rust=None):
    """-> the command for the wanted state; any other command is returned as it is. `rust`: the path of the Rust client,
    which then starts the hook (`"RUST" --python "PY" --client "CLIENT" MODULE --hook`); without it the Python client."""
    for module in HOOKS:
        tail = re.escape(module) + r"\s+--hook$"
        direct = re.match(r'^("[^"]+")\s+-m\s+' + tail, command)
        thin = re.match(r'^("[^"]+")\s+-S\s+"[^"]*client\.py"\s+' + tail, command)
        fast = re.match(r'^"[^"]*gorilla-hook(?:\.exe)?"\s+--python\s+("[^"]+")\s+--client\s+"[^"]*client\.py"\s+' + tail, command)
        python = (direct or thin or fast)
        if on and python and rust:
            return f'"{rust}" --python {python[1]} --client "{client}" {module} --hook'
        if on and python:
            return f'{python[1]} -S "{client}" {module} --hook'
        if not on and (thin or fast):
            return f"{(thin or fast)[1]} -m {module} --hook"
    return command


def apply(settings, on, client=CLIENT, rust=None):
    """-> the number of commands changed."""
    text = settings.read_text(encoding="utf-8")
    data = json.loads(text)
    changed = 0
    for groups in (data.get("hooks") or {}).values():
        for h in (h for g in groups for h in g.get("hooks", [])):
            new = convert(h.get("command") or "", on, client, rust)
            if new != h.get("command"):
                h["command"], changed = new, changed + 1
    if changed:
        settings.with_name(settings.name + ".before-hookd").write_text(text, encoding="utf-8")
        settings.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return changed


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
        print(__doc__)
        return 2
    if argv == ["status"]:
        text = settings.read_text(encoding="utf-8")
        print(f"{text.count('client.py')} hook command(s) use the thin client, {text.count('gorilla-hook')} of them through "
              f"the Rust client, in {settings}")
        print(cpu_line())
        return 0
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
    if argv == ["on"] and not CLIENT.is_file():
        print(f"no client at {CLIENT}: nothing changed")
        return 1
    print(f"{apply(settings, argv == ['on'])} hook command(s) changed in {settings}")
    print("NEXT: undo with: python -m fieldkit.hookd.switch off" if argv == ["on"] else "NEXT: nothing to do")
    return 0


if __name__ == "__main__":
    sys.exit(main())
