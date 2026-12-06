"""End to end: test and build fieldkit-find, then use it only through `fieldkit find`, on the real list."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for verb in ("test", "build"):
    subprocess.run(["cargo", verb, "--release", "--offline", "--locked"], cwd=ROOT / "rust" / "fieldkit-find", check=True)


def find(*words, typed=None):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "find", *words], input=typed, capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    assert r.returncode == 0, (words, r.stdout, r.stderr)
    return r.stdout


def ids(*words):
    line = find("--json", *words)
    assert len(line.encode()) < 513, line
    return [x["id"] for x in json.loads(line)["results"]]


# The searches that went wrong in the audit of 2026-12-05, and the one on the opening screen.
for words, want in (
        ("tool lmstudio", "tool:lmstudio-log"),
        ("why is my local model slow", "tool:lmstudio-log"),
        ("LLM", "tool:models-menu"),
        ("my computer gets too hot", "tool:thermal-monitor"),
        ("keep my laptop cool", "tool:thermal-monitor"),
        ("word file safe to send", "tool:office-deliver"),
        ("calculatorul se incinge", "tool:thermal-monitor"),
        ("delete a file", "tool:gorilla-size-recycle"),
        ("fna", "tool:thermal-monitor"),
        ("SITREP", "tool:sitrep")):
    got = ids(*words.split())
    assert want in got[:1], (words, want, got)
assert "build-recipe:firefox-windows" in ids("build", "firefox", "windows"), ids("build", "firefox", "windows")
assert "build-recipe:firefox-windows" in ids("firfox", "bild", "windos"), ids("firfox", "bild", "windos")
assert "did you mean" in find("lmstudoi"), find("lmstudoi")
assert "fieldkit cards show lmstudio-log" in find("--show", "tool:lmstudio-log")
guided = find(typed="my computer gets too hot\n1\n0\n")
assert "What do you want to do?" in guided and "1. thermal-monitor" in guided, guided
print("E2E fieldkit-find: PASS")
