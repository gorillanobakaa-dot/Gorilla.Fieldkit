"""P79: the three-OS alias e2e script passes on the real data and fails when an old name drifts."""
import subprocess
import sys

from fieldkit.core import settings

SCRIPT = settings.ROOT / ".github" / "e2e" / "unified_aliases.py"


def _run(cwd):
    return subprocess.run([sys.executable, str(SCRIPT)], cwd=cwd, capture_output=True, text=True)


def test_passes_on_the_real_data():
    assert _run(settings.ROOT).returncode == 0


def test_fails_when_an_alias_drifts(tmp_path):
    desk = tmp_path / "fieldkit" / "desk"
    desk.mkdir(parents=True)
    (desk / "tools.yaml").write_text(
        "tools:\n- id: parity\n  modes:\n    helpers: [python, -m, fieldkit, parity, helpers]\n", encoding="utf-8")
    (desk / "aliases.yaml").write_text(
        "aliases:\n  parity-helpers:\n    run: parity wrong\n", encoding="utf-8")
    r = _run(tmp_path)
    assert r.returncode == 1 and "parity-helpers" in r.stdout
