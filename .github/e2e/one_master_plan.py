"""E2E (fresh install, Windows and Linux): P77, one master plan. A new install has the hook, the gate, the keeper entry,
the YAML and the rule text, and the gate is red on a planted second list and green after `fk master merge`."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path.cwd()


def fk(*args, cwd=None):
    r = subprocess.run([sys.executable, "-m", "fieldkit", *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=300, cwd=cwd)
    print(" ".join(args), "->", r.returncode, (r.stdout + r.stderr)[-300:].strip())
    return r


import fieldkit  # noqa: E402

pkg = Path(fieldkit.__file__).parent
assert (pkg / "masterplan_allow.yaml").is_file(), "the allow list (YAML) ships with the package"
assert (pkg / "one_list_check.py").is_file()
for needle, where in (("fieldkit.method.hookrun", ROOT / "hooks" / "pre-commit"),          # G19.518: the hook runs its
                      ('_cli("plan", "master", "check")', pkg / "method" / "hookrun.py"),   # cheap gates as one program
                      ("plan master check", ROOT / ".github" / "workflows" / "tests.yml"),
                      ("masterplan.check", pkg / "lifecycle" / "keeper.py"),
                      ("ONE SOURCE OF TRUTH", ROOT / "rules" / "CORE.md")):
    assert needle in where.read_text(encoding="utf-8"), f"{needle!r} missing in {where}"

# the one number, read by the real command
left = json.loads(fk("plan", "master", "--json").stdout.split("\nNEXT")[0])
assert left["total"] > 0 and left["left"] >= 0
assert fk("plan", "master", "check").returncode == 0, "this checkout has one list"

# a project with a planted second list: red, then green after the merge
with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    subprocess.run(["git", "-C", str(t), "init", "-q"], check=True)
    (t / "docs").mkdir()
    (t / "docs" / "TODO.md").write_text("- [ ] one\n- [ ] two\n", encoding="utf-8")
    red = fk("plan", "master", "check", "--repo", str(t))
    assert red.returncode == 3 and "fk master merge docs/TODO.md" in red.stdout, red.stdout
    assert fk("plan", "master", "merge", "docs/TODO.md", "--repo", str(t)).returncode == 0
    assert fk("plan", "master", "check", "--repo", str(t)).returncode == 0

# a new project starts with the stdlib gate
with tempfile.TemporaryDirectory() as t:
    r = fk("project", "new", "demo", "--root", t)
    gate = Path(t) / "demo" / "tools" / "one_list_check.py"
    assert gate.is_file(), r.stdout
    assert subprocess.run([sys.executable, str(gate), str(Path(t) / "demo")], capture_output=True).returncode == 0
print("PASS: one master plan ships: hook, gate, keeper entry, YAML, rule text, new-project gate")
