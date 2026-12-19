"""fieldkit wintweak (G9.3): every old id answered, and apply/undo proven on a registry in memory."""
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from fieldkit.wintweak import cli, data, engine

BS = "\\"
TB = "tb-windows-tweaks-"


class FakeRegistry:
    def __init__(self, values=None):
        self.values = dict(values or {})
        self.keys = {k for key, _ in self.values for k in _chain(key)}

    def key_exists(self, key):
        return key in self.keys or BS not in key

    def read(self, key, name):
        return self.values.get((key, name))

    def write(self, key, name, kind, value):
        self.keys.update(_chain(key))
        self.values[(key, name)] = (kind, value)

    def delete(self, key, name):
        self.values.pop((key, name), None)

    def delete_key_if_empty(self, key):
        if not any(k == key for k, _ in self.values) and not any(k.startswith(key + BS) for k in self.keys):
            self.keys.discard(key)

    def snapshot(self):
        return dict(self.values), set(self.keys)


def _chain(key):
    parts = key.split(BS)
    return [BS.join(parts[:n]) for n in range(2, len(parts) + 1)]


@pytest.fixture(autouse=True)
def private_state(tmp_path, monkeypatch):
    monkeypatch.setattr(engine, "backup_root", lambda: tmp_path / "backups")


def slug(rel):
    return TB + re.sub(r"[^a-z0-9]+", "-", rel.rsplit(".", 1)[0].lower()).strip("-")


def test_every_old_id_is_answered():
    ids = data.ids()
    assert len([i for i in ids if i.startswith(TB)]) == 195
    assert len([i for i in ids if i.startswith("tweaks-")]) == 11
    tweaks = data.tweaks()
    for old, entry in ids.items():
        if old.startswith(TB):
            ext = entry["file"].rsplit(".", 1)[-1].lower()
            assert old in (slug(entry["file"]), f"{slug(entry['file'])}-{ext}"), old
        if entry["op"] == "run":
            assert entry["file"], old
        else:
            assert entry["op"] in cli.OPS and entry["tweak"] in tweaks, old


def test_every_tweak_has_preview_apply_undo_verify():
    for tweak in data.tweaks().values():
        module = data.module(tweak)
        if not module.get("no_script"):          # a data-only tweak is done by the engine, no script behind it
            assert module["apply"] and module["undo"] and module["check"], tweak["id"]
        assert tweak["engine"] in ("registry", "script")
        if tweak["engine"] == "registry":
            assert tweak["values"], tweak["id"]


def test_launcher_values_are_kept():
    ids = data.ids()
    six = ids[TB + "modules-07-update-deferral-4-hold-feature-updates-6-months"]
    assert (six["tweak"], six["op"], six["params"]) == ("update-deferral", "apply", {"months": "6"})
    light = ids[TB + "modules-06-services-5-apply-profile-light"]
    assert light["calls"] == [["Apply-ServiceProfile.ps1", "-Profile", "light"]]
    assert Counter(len(v) for v in data.tweaks()["services"]["services"].values()) == Counter([54, 53, 50])   # light: WerSvc and wercplsupport removed (2026-12-11)


def test_crash_reporting_is_never_switched_off():
    """2026-12-11: with WerSvc off, Explorer crashed 13 times and Windows kept no crash record to diagnose it."""
    for profile, names in data.tweaks()["services"]["services"].items():
        low = {n.lower() for n in names}
        assert not low & {"wersvc", "wercplsupport"}, profile


@pytest.mark.parametrize("tweak_id,params", [("recommendations", {"include_observed": True}), ("copilot", {}),
                                             ("update-deferral", {"months": "3"})])
def test_apply_then_undo_gives_back_the_same_registry(tweak_id, params):
    tweak = data.tweaks()[tweak_id]
    version = BS.join(["HKLM", "SOFTWARE", "Microsoft", "Windows NT", "CurrentVersion"])
    first = tweak["values"][0]
    reg = FakeRegistry({(version, "DisplayVersion"): ("string", "25H2"),
                        (first["key"], first["name"]): ("dword", 7)})
    before = reg.snapshot()
    assert engine.verify(tweak, params, reg)
    done = engine.apply(tweak, params, reg)
    assert done["changed"] and Path(done["backup"]).is_file()
    assert engine.verify(tweak, params, reg) == []
    # applying again writes no backup: the memory of the original stays the only one
    assert engine.apply(tweak, params, reg)["backup"] is None
    assert len(engine.backups(tweak_id)) == 1
    assert engine.undo(tweak, reg)["refused"] == []
    assert reg.snapshot() == before
    assert engine.backups(tweak_id) == []


def test_verify_can_fail():
    """The check is not a constant yes: one value changed behind its back is reported."""
    tweak = data.tweaks()["recommendations"]
    reg = FakeRegistry()
    engine.apply(tweak, {}, reg)
    value = tweak["values"][0]
    reg.write(value["key"], value["name"], "dword", 99)
    assert [r["name"] for r in engine.verify(tweak, {}, reg)] == [value["name"]]


def test_an_edited_backup_cannot_steer_the_undo():
    tweak = data.tweaks()["recommendations"]
    reg = FakeRegistry()
    done = engine.apply(tweak, {}, reg)
    saved = json.loads(Path(done["backup"]).read_text(encoding="utf-8"))
    saved["values"].append({"key": BS.join(["HKCU", "Software", "Evil"]), "name": "x", "before": ["dword", 1]})
    Path(done["backup"]).write_text(json.dumps(saved), encoding="utf-8")
    out = engine.undo(tweak, reg)
    assert [e["name"] for e in out["refused"]] == ["x"]
    assert reg.read(BS.join(["HKCU", "Software", "Evil"]), "x") is None


def test_admin_values_are_skipped_without_admin():
    done = engine.apply(data.tweaks()["copilot"], {}, FakeRegistry(), admin=False)
    assert [r["key"][:4] for r in done["skipped"]] == ["HKLM"]
    assert all(r["key"].startswith("HKCU") for r in done["changed"])


def test_perform_on_the_fake_registry(capsys):
    tweak = data.tweaks()["recommendations"]
    reg = FakeRegistry()
    kw = {"registry": reg, "platform": "win32", "admin": False}
    assert cli.perform(tweak, "preview", {}, **kw) == 0 and not reg.values
    assert cli.perform(tweak, "verify", {}, **kw) == 3
    assert cli.perform(tweak, "apply", {}, **kw) == 0
    assert cli.perform(tweak, "verify", {}, **kw) == 0
    assert cli.perform(tweak, "undo", {}, **kw) == 0 and not reg.values


def _framework(tmp_path, *relative):
    for rel in relative:
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    return tmp_path


class Runner:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        return type("R", (), {"returncode": 0, "stdout": "ok", "stderr": ""})()


def test_a_script_tweak_alias_runs_what_the_launcher_ran(tmp_path):
    old = TB + "modules-06-services-5-apply-profile-light"
    repo = _framework(tmp_path, "modules/06-services/Apply-ServiceProfile.ps1")
    runner = Runner()
    assert cli.run_old(old, None, {}, repo, platform="win32", runner=runner, admin=True) == 0
    line = runner.calls[0][-1]
    assert "Apply-ServiceProfile.ps1' -Profile light" in line


def test_a_diagnostic_alias_runs_its_file_and_has_no_undo(tmp_path):
    old = TB + "read-only-diagnostics-scan-system"
    entry = data.ids()[old]
    runner = Runner()
    repo = _framework(tmp_path, entry["file"])
    assert cli.run_old(old, None, {}, repo, platform="win32", runner=runner) == 0
    assert "Scan-System.ps1" in runner.calls[0][-1]
    assert cli.run_old(old, "undo", {}, repo, platform="win32", runner=runner) == 2


@pytest.mark.parametrize("op", ["apply", "undo", "verify"])
def test_another_system_changes_nothing(op, capsys):
    for tweak in data.tweaks().values():
        assert cli.perform(tweak, op, {}, platform="linux", runner=None) == 3
    assert "not-this-platform" in capsys.readouterr().out


def test_another_system_still_previews_the_data(capsys):
    assert cli.perform(data.tweaks()["update-deferral"], "preview", {"months": "12"}, platform="linux") == 0
    out = capsys.readouterr().out
    assert "DeferFeatureUpdatesPeriodInDays = 365" in out and "not-this-platform" in out


def test_old_cards_start_the_tool():
    card = {"id": "tweaks-recommendations", "title": "t", "entry": ["powershell"], "path": "x"}
    other = {"id": "something-else", "entry": ["python"]}
    new, same = data.overlay([card, other])
    assert new["entry"] == ["python", "-m", "fieldkit", "wintweak", "tweaks-recommendations"]
    assert new["modes"]["undo"][-1] == "--undo" and new["path"] == "x"
    assert same is other


WU = BS.join(["HKLM", "SOFTWARE", "Policies", "Microsoft", "Windows", "WindowsUpdate"])
NO_RESTART = {(WU + BS + "AU", "NoAutoRebootWithLoggedOnUsers"): ("dword", 1), (WU, "SetActiveHours"): ("dword", 1),
              (WU, "ActiveHoursStart"): ("dword", 6), (WU, "ActiveHoursEnd"): ("dword", 0)}


def test_update_no_restart_loads_and_writes_exactly_these_values():
    tweak = data.tweaks()["update-no-restart"]
    reg = FakeRegistry()
    assert len(engine.verify(tweak, {}, reg)) == 4          # all four missing on an empty registry
    engine.apply(tweak, {}, reg)
    assert reg.values == NO_RESTART
    assert engine.verify(tweak, {}, reg) == []
    assert engine.undo(tweak, reg)["refused"] == [] and not reg.values


def test_update_no_restart_verify_can_fail():
    tweak = data.tweaks()["update-no-restart"]
    reg = FakeRegistry(NO_RESTART)
    assert engine.verify(tweak, {}, reg) == []
    reg.write(WU, "ActiveHoursEnd", "dword", 5)             # one value changed behind its back
    assert [r["name"] for r in engine.verify(tweak, {}, reg)] == ["ActiveHoursEnd"]


def test_update_no_restart_needs_admin_and_doctor_names_it(capsys):
    from fieldkit.core import doctor
    tweak = data.tweaks()["update-no-restart"]
    reg = FakeRegistry()
    assert cli.perform(tweak, "apply", {}, registry=reg, platform="win32", admin=False) == 1 and not reg.values
    assert "administrator" in doctor.restart_policy_finding(reg, "win32")
    assert doctor.restart_policy_finding(reg, "linux") is None
    cli.perform(tweak, "apply", {}, registry=reg, platform="win32", admin=True)
    assert doctor.restart_policy_finding(reg, "win32") is None
