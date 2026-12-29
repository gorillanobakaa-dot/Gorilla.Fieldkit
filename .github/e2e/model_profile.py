"""e2e (P78): model profiles on a real runner, from the installed package (the fresh-install proof): the profile file
ships, the menu shows the price and tier of all three agents, `use budget` changes the model a job starts on, `use
crunch` is refused without a terminal, and the price check runs. Linux and Windows run the same steps."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(tempfile.mkdtemp())
env = dict(os.environ, FIELDKIT_MODEL_PROFILE=str(root / "active.json"), FIELDKIT_MODEL_EXCEPTIONS=str(root / "ex.json"))
env.pop("FIELDKIT_AUTOPILOT", None)


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "models", "profile", *args], capture_output=True, text=True,
                       env=env, stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr


import fieldkit.lifecycle.profiles as p
assert p.DATA.is_file(), "profiles.yaml did not ship"
rc, out = fk()
assert rc == 0, out
for word in ("claude", "antigravity", "codex", "crunch", "economy", "budget", "extreme-fable", "[cheap]", "[ruin]"):
    assert word in out, word
rc, out = fk("use", "crunch")
assert rc == 3 and "terminal" in out, out                      # a model without a terminal cannot pick it
rc, out = fk("use", "extreme-fable", "--ceiling", "300")
assert rc == 3 and "terminal" in out, out                      # the mode that can drain an account: the owner only
rc, out = fk("ceiling", "600")
assert rc == 2 and "extreme-fable" in out, out                 # no mode with a ceiling is active: nothing to raise
rc, out = fk("use", "budget")
assert rc == 0, out
rc, out = fk("show", "--json")
assert json.loads(out)["roles"]["claude"]["executor"] == "claude-haiku-5-5", out
rc, out = fk("cost", "light", "--agent", "codex")
assert rc == 0 and "GPT-6.1 Terra" in out, out
rc, out = fk("check")
assert rc in (0, 3), out
print("PASS model profile: menu, use, show, cost, check on", sys.platform)
