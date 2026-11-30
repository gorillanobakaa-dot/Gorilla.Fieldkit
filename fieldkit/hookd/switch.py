"""python -m fieldkit.hookd.switch on|off|status [--settings FILE]: point Claude Code's tool-call and prompt hooks at
the thin client, or back to `-m`. Only those two commands change; the file before the change is kept beside it."""
import json
import re
import sys
from pathlib import Path

from .client import HOOKS

CLIENT = Path(__file__).resolve().with_name("client.py")


def convert(command, on, client=CLIENT):
    """-> the command for the wanted state; any other command is returned as it is."""
    for module in HOOKS:
        tail = re.escape(module) + r"\s+--hook$"
        direct = re.match(r'^("[^"]+")\s+-m\s+' + tail, command)
        thin = re.match(r'^("[^"]+")\s+-S\s+"[^"]*client\.py"\s+' + tail, command)
        if on and (direct or thin):
            return f'{(direct or thin)[1]} -S "{client}" {module} --hook'
        if not on and thin:
            return f"{thin[1]} -m {module} --hook"
    return command


def apply(settings, on, client=CLIENT):
    """-> the number of commands changed."""
    text = settings.read_text(encoding="utf-8")
    data = json.loads(text)
    changed = 0
    for groups in (data.get("hooks") or {}).values():
        for h in (h for g in groups for h in g.get("hooks", [])):
            new = convert(h.get("command") or "", on, client)
            if new != h.get("command"):
                h["command"], changed = new, changed + 1
    if changed:
        settings.with_name(settings.name + ".before-hookd").write_text(text, encoding="utf-8")
        settings.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return changed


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
    if argv not in (["on"], ["off"], ["status"]):
        print(__doc__)
        return 2
    if argv == ["status"]:
        n = settings.read_text(encoding="utf-8").count("client.py")
        print(f"{n} hook command(s) use the thin client in {settings}")
        return 0
    if argv == ["on"] and not CLIENT.is_file():
        print(f"no client at {CLIENT}: nothing changed")
        return 1
    print(f"{apply(settings, argv == ['on'])} hook command(s) changed in {settings}")
    print("NEXT: undo with: python -m fieldkit.hookd.switch off" if argv == ["on"] else "NEXT: nothing to do")
    return 0


if __name__ == "__main__":
    sys.exit(main())
