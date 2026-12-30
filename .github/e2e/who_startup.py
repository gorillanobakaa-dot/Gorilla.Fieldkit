"""e2e: the real `fieldkit who startup` entry point on this OS. It reads what starts with the computer (Run keys,
Startup folders, scheduled tasks and services on Windows; autostart files, systemd units and crontab on Linux) and
writes only its own remembered list (state/who/startup-seen.json of this checkout). The first look remembers, the
second compares; where Autoruns is not used the answer says so. Never a traceback."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import subprocess
import sys


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "who", "startup", *args], capture_output=True, text=True,
                       timeout=300, encoding="utf-8", errors="replace")   # waiter: a CI job's own limit
    print(r.stdout[-3000:], r.stderr[-3000:])
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout


def answer(out):
    return json.JSONDecoder().raw_decode(out[out.find("{"):])[0]


rc, out = fk("--json")
first = answer(out)
assert rc in (0, 3), rc
assert isinstance(first["total"], int) and first["sources"] and isinstance(first["findings"], list), first
assert first["total"] == 0 or first.get("remembered") or not first["first"], "the first look remembers by itself"
if sys.platform == "win32":
    assert first["total"] > 0 and first["kinds"].get("service"), first["kinds"]      # Windows always starts services
    used = "Autoruns" in first["sources"]                  # a runner has no accepted license; a person's computer may
    assert used or any("Autoruns" in n for n in first["notes"]), (first["sources"], first["notes"])
rc, out = fk("--json")
second = answer(out)
assert rc in (0, 3) and "remembered" not in second, "a later look never moves the list"
assert second["first"] is (first["total"] == 0), second["first"]
assert second["total"] == 0 or second["since"], "a later look says since when the list is remembered"
assert all(isinstance(second[k], list) for k in ("new", "changed", "gone")), second
rc, out = fk("--seen", "--json")
kept = answer(out)
assert rc in (0, 3) and (kept.get("remembered") or kept["total"] == 0), "--seen remembers the list as it is now"
rc, out = fk("--json")
assert (rc == 3) == bool(answer(out)["findings"]), "after --seen only a wrong entry of Fieldkit's own is a finding"
rc, out = fk("--all")
assert rc in (0, 3) and out.strip(), rc
print("E2E OK: who startup on", sys.platform, "entries", first["total"], "kinds", first["kinds"])
