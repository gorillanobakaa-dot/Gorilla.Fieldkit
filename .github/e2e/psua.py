"""e2e: the real `fieldkit psua` entry point on this OS, on a made-up home only. The same fourteen steps that were
run against the owner's original before it moved in (G19.200): the practice folder lists, every item lies inside it,
backup, pause and undo, remove (refused without --yes) and undo, keep-only (refused without --yes) and undo, the cost
report, and a wrong name that changes nothing. The self-check comes first. Exit 1 names every failed step."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

d = Path(tempfile.mkdtemp(prefix="psua-e2e-")).resolve()      # the long name: a runner's temp folder has a short one too
sb = str(d / "sandbox")
env = dict(os.environ, FIELDKIT_HOME=str(d / "home"), HOME=str(d), USERPROFILE=str(d))
out = []


def run(*words):
    cmd = [sys.executable, "-m", "fieldkit", "psua", *words, "--sandbox", sb, "--user-home", sb, "--json"]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                       stdin=subprocess.DEVNULL)
    try:
        data = json.loads(r.stdout)
    except ValueError:
        data = {"_raw": r.stdout[-300:]}
    return r.returncode, data, r.stderr.strip()[-300:]


def items():
    rows = []
    for kind in ("plugins", "skills"):
        data = run("list", kind)[1]
        rows += data if isinstance(data, list) else data.get("items") or data.get(kind) or []
    return rows


def states():
    return {i.get("name"): i.get("status") for i in items()}


def step(name, ok, note=""):
    out.append("%-4s %s%s" % ("PASS" if ok else "FAIL", name, (": " + str(note)) if note else ""))


def inside(item):
    return any(os.path.realpath(str(v)).lower().startswith(sb.lower()) for k, v in item.items() if "path" in k.lower() and v)


def end():
    bad = sum(line.startswith("FAIL") for line in out)
    print("\n".join(out) + "\npsua e2e: %d steps, %d failed" % (len(out), bad))
    sys.exit(1 if bad else 0)


code, data, err = subprocess.run([sys.executable, "-m", "fieldkit", "psua", "self-check", "--json"], env=env,
                                 stdin=subprocess.DEVNULL).returncode, None, ""
step("self-check", code == 0, "exit %d" % code)
code, data, err = run("practice-setup")
step("practice folder made", code == 0, err)
first = items()
step("list shows the practice items", len(first) >= 10, "%d items" % len(first))
held = [i for i in first if inside(i)]
step("every item lies inside the practice folder", bool(first) and len(held) == len(first), "%d of %d" % (len(held), len(first)))
if not first or len(held) != len(first):
    end()                                               # stopped before any change

names = [i["name"] for i in first if i.get("status") == "enabled"]
a, b, c = names[0], names[1], names[2]
before = states()

code, data, err = run("backup", a, "--out", os.path.join(sb, "_backups"))
step("backup", code == 0 and data.get("ok"), err)
code, data, err = run("pause", a)
step("pause turns the item off", code == 0 and states().get(a) != "enabled", err)
code, data, err = run("undo")
step("undo turns it back on", code == 0 and states().get(a) == "enabled", err)

code, data, err = run("remove", b)
step("remove without --yes is refused", code == 3 and data.get("code") == "CONFIRMATION_REQUIRED", "exit %d" % code)
step("the refused remove took nothing away", states().get(b) == "enabled")
code, data, err = run("remove", b, "--yes")
step("remove with --yes takes the item away", code == 0 and states().get(b) != "enabled", err)
code, data, err = run("undo")
step("undo brings the removed item back", code == 0 and states().get(b) == "enabled", err)

code, data, err = run("keep-only", c)
step("keep-only without --yes is refused", code == 3, "exit %d" % code)
code, data, err = run("keep-only", c, "--yes")
step("keep-only leaves the kept item on", code == 0 and states().get(c) == "enabled", err)
code, data, err = run("undo")
step("undo puts everything back", code == 0 and states() == before, err)

code, data, err = run("analytics", "30d")
step("cost report", code == 0 and isinstance(data, dict) and "_raw" not in data, err)
code, data, err = run("remove", "no-such-item-xyz", "--yes")
step("a wrong name changes nothing", code == 2 and states() == before, "exit %d" % code)
journals = [str(j) for j in Path(__file__).resolve().parents[2].joinpath("fieldkit", "psua").rglob("undo_journal.json")]
step("no journal beside the code", not journals, ", ".join(journals))
step("the journal of a practice run lies in the made-up home", bool(list(d.rglob("undo_journal.json"))))
end()
