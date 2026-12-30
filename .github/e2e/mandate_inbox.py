"""e2e (G11.38): the mandate's inbox door from a FRESH install into an empty home, on Windows and Linux.

1. a new virtual environment with an empty HOME / USERPROFILE: `pip install -e` this checkout (what INSTALL.md says);
2. with no mandate signed, `fieldkit inbox add --covers add-protection` files an owner item and approves NOTHING;
   `fieldkit mandate inbox` says no door is in force; `check 1` keeps it; `fk inbox-auto --show` names the command;
3. a mandate with an `inbox:` block is placed in the fresh home and its seal check is replaced (signing needs the owner's
   passphrase and the guarded store's password, which no runner has): `sweep` approves the covered item, keeps the
   hard-line item, files a mandate-job for Zero, the review lists the approval, and `revoke` closes the door.
"""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run(cmd, env, ok=(0,), timeout=900):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=env, timeout=timeout)
    print(f"$ {' '.join(str(c) for c in cmd)} -> {r.returncode}\n{r.stdout[-2000:]}{r.stderr[-2000:]}")
    assert r.returncode in ok, r.returncode
    assert "Traceback" not in r.stderr, r.stderr
    return r.stdout


STEP3 = r'''
import json, sys
from pathlib import Path
from fieldkit.autopilot import inbox
from fieldkit.mandate import guarded, inboxauto as A, mandate as M
store = {"stopped.txt": ""}
guarded.read = lambda name: store.get(name, "")
guarded.write = lambda name, text, append=False: (store.__setitem__(name, store.get(name, "") + text + "\n"), (True, "e2e"))[1]
M.verify = lambda p, today=None: (True, "e2e: the seal check is the owner's")
A._notify_zero = lambda text: True
p = M.home() / "mandates" / "owner-wide.yaml"
p.parent.mkdir(parents=True, exist_ok=True)
p.write_text(json.dumps({"project": "owner-wide", "goal": "g", "expires": "2099-01-01", "never": [],
                         "repos": {"Gorilla.Fieldkit": {}},
                         "inbox": {"covers": ["add-protection", "parked-row"], "rows": ["G11.*"]}}), encoding="utf-8")
LABELS = dict(project="Fieldkit", plain="A step needs your yes.", approve_effect="It goes ahead.", leave_effect="It waits.",
              refuses="0 of the owner's tools: a test home holds none.")
hard = inbox.add("Disable the pre-push hook", "it is slow", kind="hardline", covers="add-protection", explain=LABELS)
assert hard["n"] > 0, hard                       # filed: a refused item (n 0) would pass the checks below unseen
approved, kept = A.sweep()
assert [i["n"] for i in approved] == [1], approved
assert hard["n"] in [i["n"] for i in kept] and not hard.get("mandate_approved"), kept
rows = [json.loads(x) for x in inbox.ledger_file().read_text(encoding="utf-8").splitlines()]
assert rows[-1]["kind"] == "mandate-job", rows[-1]
from fieldkit import review
lines = review.mandate_lines()
assert lines and "#1" in lines[1], lines
assert A.main(["revoke", "--why", "e2e"]) == 0 and A.open_doors() == []
new = inbox.add("Require a second check", "adds a required check", kind="hardline", covers="add-protection",
                explain=LABELS)
assert new["n"] > 0, new
assert not new.get("mandate_approved"), new
print("E2E MANDATE INBOX OK")
'''

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    home = d / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("FIELDKIT_", "CLAUDE_", "CODEX_", "GEMINI_"))}
    env.update(HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(home / "AppData" / "Local"),
               PYTHONIOENCODING="utf-8")
    run([sys.executable, "-m", "venv", str(d / "venv")], env)
    vbin = d / "venv" / ("Scripts" if os.name == "nt" else "bin")
    vpy = vbin / ("python.exe" if os.name == "nt" else "python")
    run([vpy, "-m", "pip", "install", "-q", "-e", str(ROOT)], env)
    exe = ".exe" if os.name == "nt" else ""
    fieldkit, fk = vbin / f"fieldkit{exe}", vbin / f"fk{exe}"

    out = run([fieldkit, "inbox", "add", "Turn on a required safety check", "adds a required check", "--kind", "hardline",
               "--covers", "add-protection",
               "--project", "Fieldkit", "--touches", "GitHub", "--plain", "A check is needed.",
               "--approve-effect", "It goes ahead.", "--drop-effect", "It is dropped.", "--leave-effect", "It waits.", "--ties-to", "Nothing.",
               "--recommend", "Approve: it is safe.", "--owner-only-because", "Only you hold the key.",
               "--story", "A pull request could merge without the check.", "--worst-case", "A broken change reaches main.",
               "--undo", "Turn the check off again in the branch settings.",
               "--refuses", "0 of the owner's tools: a fresh home holds none yet."], env)
    assert "APPROVED BY MANDATE" not in out and '"covers": "add-protection"' in out, out
    st = json.loads(run([fieldkit, "mandate", "inbox", "status", "--json"], env))
    assert st["doors"] == [] and st["open_items"] == 1, st
    assert "KEPT for the review" in run([fieldkit, "mandate", "inbox", "check", "1"], env)
    assert "fieldkit mandate inbox" in run([fk, "inbox-auto", "--show"], env)
    assert "E2E MANDATE INBOX OK" in run([vpy, "-c", STEP3], env)
print("e2e mandate inbox: PASS")
