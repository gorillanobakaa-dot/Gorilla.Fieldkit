"""`fk integrate` writes what the integration check names, and the check (unchanged) then agrees (2026-12-11)."""
import pytest

from fieldkit.integration import core, fix
from fieldkit.method import shippreflight

CARDS = """tools:
- id: demo-thing
  title: Shows a demo "thing" at 100% speed
  harness: core
  entry: [python, demo.py]
  path: ${FIELDKIT}/demo.py
  platforms: [windows]
  test: [python, -m, pytest, "${FIELDKIT}/tests/test_demo.py"]
  e2e: {windows: job}
"""


def _repo(tmp_path):
    files = {"fieldkit/desk/tools.yaml": CARDS, "fieldkit/cli.py": "CARD_COMMANDS = {\n}\n",
             "skills/fieldkit-tools/SKILL.md": "# Tools\n", "demo.py": "", "tests/test_demo.py": "",
             "fieldkit/gdocs/releasepage.py": "tools.yaml\n", "fieldkit/pycache/hotpath.yaml": "modules: []\n"}
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return tmp_path


def _surfaces(root):
    return {g["surface"] for g in core.run_check(root)["gaps"] if g["capability"] == "demo-thing"}


def test_fix_writes_the_skill_line_the_command_and_the_reason(tmp_path):
    root = _repo(tmp_path)
    assert {"2-skill", "3-help", "5-platforms"} <= _surfaces(root)
    fix.fix(root, whys={"demo-thing": 'only "Windows" has it'}, regen=lambda r: "")
    assert not {"2-skill", "3-help", "5-platforms"} & _surfaces(root)
    cli = (root / "fieldkit/cli.py").read_text(encoding="utf-8")
    scope = {}
    exec(compile(cli, "cli", "exec"), scope)
    assert scope["CARD_COMMANDS"]["demo-thing"] == 'Shows a demo "thing" at 100% speed'
    before = cli
    fix.fix(root, regen=lambda r: "")
    assert (root / "fieldkit/cli.py").read_text(encoding="utf-8") == before


def test_a_platform_reason_is_never_made_up(tmp_path):
    root = _repo(tmp_path)
    r = fix.fix(root, regen=lambda r: "")
    assert not r["ok"] and "5-platforms" in _surfaces(root) and any("5-platforms" in x for x in r["left"])


def test_a_card_command_is_in_help_and_runs_the_card(monkeypatch):
    from fieldkit import cli
    monkeypatch.setitem(cli.CARD_COMMANDS, "zz-demo", "demo at 100%")
    assert "zz-demo" in cli.build_parser().format_help()
    seen = []
    monkeypatch.setattr(cli, "cmd_agent", lambda a: seen.append((a.action, a.args)) or 0)
    assert cli.main(["zz-demo"]) == 0 and seen == [("run", ["zz-demo"])]


def test_preflight_refuses_a_branch_with_a_gap(monkeypatch, capsys):
    from fieldkit.integration import gate
    (g,) = [g for g in shippreflight.load() if g["id"] == "integration"]
    code = g["cmd"][2]
    for ok, status in ((False, 3), (True, 0)):
        monkeypatch.setattr(gate, "guard", lambda root, base: {"ok": ok, "lines": [] if ok else ["GAP tool:x [2-skill]"]})
        with pytest.raises(SystemExit) as e:
            exec(code, {})
        assert e.value.code == status
    assert "GAP tool:x" in capsys.readouterr().out


def test_a_skill_line_is_never_written_for_a_command_that_does_not_exist(tmp_path):
    root = _repo(tmp_path)
    (root / "fieldkit/cli.py").write_text('"demo-thing"\n', encoding="utf-8")     # no help gap, so no command is added
    (root / "fieldkit/core").mkdir(parents=True)
    (root / "fieldkit/core/cmdtree.json").write_text('{"v": {}}', encoding="utf-8")
    fix.fix(root, regen=lambda r: "")
    assert "demo-thing" not in (root / "skills/fieldkit-tools/SKILL.md").read_text(encoding="utf-8")
    assert "2-skill" in _surfaces(root)
