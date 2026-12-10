"""win-kb fix recipes: the schema, the engine on a fake computer (every system), and the real registry (Windows CI)."""
import json
import sys
import uuid

import pytest

from fieldkit.winkb import cli, fixes


class Fake:
    def __init__(self, state=None, admin=True, stuck=None):
        self.state, self.admin, self.stuck = dict(state or {}), admin, stuck

    def read(self, op):
        return self.state.get(fixes.label(op))

    def write(self, op, state):
        if fixes.label(op) == self.stuck and state == fixes.wanted(op):
            raise OSError("access denied")
        if state is None:
            self.state.pop(fixes.label(op), None)
        else:
            self.state[fixes.label(op)] = state

    def is_admin(self):
        return self.admin


def recipe(fid):
    return next(f for f in fixes.load() if f["id"] == fid)


def test_every_recipe_passes_the_schema():
    assert len(fixes.load()) >= 5
    assert fixes.check(fixes.load()) == []


@pytest.mark.parametrize("change", [
    {"article": "https://example.com/x"},
    {"surprise": 1},
    {"words": []},
    {"ops": [{"command": "del"}]},
    {"ops": [{"registry": {"key": "HKCR\\x", "name": "n", "type": "dword", "value": 1}}]},
    {"ops": [{"registry": {"key": "HKCU\\x", "name": "n", "type": "dword", "value": "1"}}]},
    {"ops": [{"service": {"name": "Spooler", "start": "off"}}]},
    {"ops": [{"service": {"name": "a b", "start": "demand"}}]},
])
def test_the_schema_check_can_fail(change):
    assert fixes.check([{**recipe("long-paths"), **change}])


def test_apply_then_undo_returns_the_exact_earlier_state(tmp_path):
    fix = recipe("crash-dumps")
    first = fixes.label(fix["ops"][0])
    pc = Fake({first: {"type": "dword", "value": 2}})         # one value was already there, the other was not
    assert fixes.apply(fix, pc, tmp_path)[0] == 0 and fixes.verify(fix, pc) == []
    assert fixes.apply(fix, pc, tmp_path)[1].endswith("nothing was changed.")
    pc.state[first] = {"type": "dword", "value": 7}            # drifted, applied again: the first backup is kept
    assert fixes.apply(fix, pc, tmp_path)[0] == 0
    assert fixes.undo(fix, pc, tmp_path)[0] == 0
    assert pc.state == {first: {"type": "dword", "value": 2}}
    assert fixes.undo(fix, pc, tmp_path)[0] == 3               # nothing left to undo


def test_a_change_that_fails_half_way_is_rolled_back(tmp_path):
    fix = recipe("crash-dumps")
    pc = Fake(stuck=fixes.label(fix["ops"][1]))
    code, text = fixes.apply(fix, pc, tmp_path)
    assert code == 1 and "put back" in text and pc.state == {}


def test_without_admin_rights_nothing_changes(tmp_path):
    pc = Fake(admin=False)
    code, text = fixes.apply(recipe("long-paths"), pc, tmp_path)
    assert code == 3 and "administrator" in text and pc.state == {} and not list(tmp_path.iterdir())


def test_a_missing_service_is_left_alone(tmp_path):
    assert fixes.apply(recipe("print-spooler-off"), Fake(), tmp_path)[0] == 3


def test_find_names_the_fix_even_before_the_index_is_there(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_WINKB_DIR", str(tmp_path))
    assert cli.main(["find", "path", "too", "long"]) == 3
    assert "fieldkit win-kb fix preview long-paths" in capsys.readouterr().out
    assert fixes.search("CreateFile sharing mode") == []


def test_other_systems_preview_but_do_not_apply(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_WINKB_DIR", str(tmp_path))
    monkeypatch.setattr(fixes, "platform_backend", lambda: None)
    assert cli.main(["fix", "preview", "long-paths"]) == 0
    assert "would be 1" in capsys.readouterr().out
    for action in ("apply", "undo", "verify"):
        assert cli.main(["fix", action, "long-paths"]) == 3
        assert "not-this-platform" in capsys.readouterr().out
    assert cli.main(["fix", "apply"]) == 2
    assert cli.main(["fix", "preview", "nope"]) == 2


@pytest.mark.skipif(sys.platform != "win32", reason="the real registry")
def test_the_real_registry_round_trip(tmp_path):
    import winreg
    key = f"HKCU\\Software\\FieldkitTest-{uuid.uuid4().hex}"
    fix = {"id": "t", "ops": [{"registry": {"key": key, "name": "n", "type": "dword", "value": 1}},
                              {"registry": {"key": key, "name": "s", "type": "string", "value": "x"}}]}
    pc = fixes.Windows()
    try:
        assert fixes.apply(fix, pc, tmp_path)[0] == 0 and fixes.verify(fix, pc) == []
        assert json.loads((tmp_path / "t.json").read_text(encoding="utf-8"))["before"] == [None, None]
        assert fixes.undo(fix, pc, tmp_path)[0] == 0
        assert [pc.read(op) for op in fix["ops"]] == [None, None]
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key.partition("\\")[2])
