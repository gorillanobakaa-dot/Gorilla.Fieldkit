"""e2e: the experience layer (G11.36) on a runner, offline. `fieldkit fit` finds a kernel tree and GitHub CI planted
in a temporary folder and names their cards; `fit setup --run` runs only the read-only steps, each exit 0; and
`fieldkit cards distill` sorts a planted local/tools.yaml into merge, publish-or-local and local."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def fk(*a):
    r = subprocess.run([sys.executable, "-m", "fieldkit", *a], capture_output=True, text=True, cwd=ROOT,
                       encoding="utf-8", errors="replace")
    print(f"$ fieldkit {' '.join(a)} -> {r.returncode}\n{r.stdout[-3000:]}{r.stderr[-2000:]}")
    return r


with tempfile.TemporaryDirectory() as t:
    tree = Path(t) / "src" / "linux"
    tree.mkdir(parents=True)
    for f in ("Kbuild", "Kconfig", "MAINTAINERS"):
        (tree / f).write_text("x", encoding="utf-8")
    (Path(t) / "proj" / ".github" / "workflows").mkdir(parents=True)
    r = fk("fit", "--json", "--root", t)
    assert r.returncode == 0, r.returncode
    out = json.loads(r.stdout)
    assert "kernel-tree" in out["matches"] and "github-ci" in out["matches"], out["matches"]
    assert out["next"].startswith("fieldkit fit setup "), out["next"]
    kt = next(p for p in out["patterns"] if p["name"] == "kernel-tree")
    assert "debian-kernel-project" in kt["cards"] and not kt["cards_missing"], kt

r = fk("fit", "setup", "kernel-tree", "--run", "--json")
assert r.returncode == 0, r.returncode
steps = json.loads(r.stdout)["steps"]
assert steps and all(s["ran"] and s["exit"] == 0 for s in steps if s["read_only"]), steps

r = fk("fit", "setup", "no-such-pattern")
assert r.returncode == 2, r.returncode

local = ROOT / "local"
local.mkdir(exist_ok=True)
planted = local / "tools.yaml"
assert not planted.exists(), "a runner never has a local/tools.yaml of its own"
planted.write_text(
    "tools:\n"
    "- {id: prog-git, title: git, path: /usr/bin/git, entry: [git]}\n"
    "- {id: my-tweak, title: step, path: /x/toolbox/windows-tweaks/modules/06-services/Apply-ServiceProfile.ps1}\n"
    "- {id: my-mystery, title: something of mine, path: /x/mine/tool.py, entry: [python, /x/mine/tool.py]}\n",
    encoding="utf-8")
try:
    r = fk("cards", "distill", "--json", "--write")
    assert r.returncode == 0, r.returncode
    rows = {x["id"]: x for x in json.loads(r.stdout)["tools"]}
    assert (rows["prog-git"]["group"], rows["prog-git"]["into"]) == ("merge", "installed"), rows["prog-git"]
    assert (rows["my-tweak"]["group"], rows["my-tweak"]["into"]) == ("merge", "win11-services"), rows["my-tweak"]
    assert rows["my-mystery"]["group"] == "local", rows["my-mystery"]
    assert (local / "distill" / "ledger.json").is_file()
    r = fk("cards", "rationale", "--scope", "private")
    if os.environ.get("GITHUB_ACTIONS") or os.environ.get("CI"):
        assert r.returncode == 0 and "never runs in public CI" in r.stdout, r.stdout
finally:
    planted.unlink()
print("e2e experience: PASS")
