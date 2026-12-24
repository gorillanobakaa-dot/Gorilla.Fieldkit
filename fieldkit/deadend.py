"""fk deadend: walk the screens a first-time user meets, headless, and fail when one ends with no way on.

A screen has a way on when its last visible lines name a key (Enter, Esc, q, Up/Down, a number to press) or a command
to type (fk NAME, fieldkit NAME). Exit 0 fine, 3 a dead end. --json prints the table."""
import json
from fieldkit import readable
import re
import subprocess

from fieldkit import proc
import sys

TAIL = 8                                   # the last visible lines a reader sees
WAY_ON = re.compile(r"(\bfk\s+[a-z\-]+(?![a-z\-:])|\bfieldkit\s+[a-z\-]+(?![a-z\-:])|\bNEXT:|\bNext:|\bType:|\bCopy this|\bEnter\b|\bEsc\b|"
                    r"\bUp/Down\b|\bpress\b|\bq\s*=|\bq to\b)", re.I)

# What a first-time user types, in the order they meet it.
SCREENS = [
    ("fk", []), ("fk what", ["what", "sleep"]), ("fk what, no match", ["what", "qzxqzxqzx"]),
    ("fk inbox", ["inbox"]), ("fk review", ["review"]), ("fk theme", ["theme"]), ("fk man", ["man", "inbox"]),
    ("fk man, no page", ["man", "nosuchpage"]), ("fk NAME, unknown", ["nosuchthing"]), ("fk --all", ["--all"]),
]


def has_way_on(text: str) -> bool:
    """True when the last TAIL non-blank lines of `text` name a key or a command to go on."""
    lines = [x for x in text.splitlines() if x.strip()]
    return bool(WAY_ON.search("\n".join(lines[-TAIL:])))


def run_screen(args, timeout=90) -> str:
    done = proc.run([sys.executable, "-m", "fieldkit.aliases", *args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return (done.stdout or "") + (done.stderr or "")


def walk(screens=None, runner=run_screen) -> list:
    out = []
    for name, args in (SCREENS if screens is None else screens):
        try:
            text = runner(args)
        except (OSError, subprocess.SubprocessError) as ex:
            text = f"(could not run: {ex})"
        out.append({"screen": name, "ok": has_way_on(text), "last": [x for x in text.splitlines() if x.strip()][-3:]})
    return out


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if a[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    rows = walk()
    if "--json" in a:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            print(("ok   " if r["ok"] else "DEAD ") + r["screen"])
            if not r["ok"]:
                print("       ends: " + " | ".join(r["last"]))
    bad = [r for r in rows if not r["ok"]]
    readable.err(f"NEXT: {'fix the dead ends above, then fk deadend again' if bad else 'fk deadend runs again any time'}", stream=sys.stdout)
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
