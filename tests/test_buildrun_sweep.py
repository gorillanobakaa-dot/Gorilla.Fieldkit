"""The dist/bin sweep removes excised files from dist/bin AND dist/bin/browser (browser/omni.ja's source)."""
import pytest

from fieldkit.buildh import buildrun


def test_sweep_reaches_the_browser_folder(tmp_path):
    stale = tmp_path / "browser" / "chrome" / "browser" / "content" / "builtin-themes" / "alpenglow"
    stale.mkdir(parents=True)
    (stale / "icon.svg").write_text("<svg/>", encoding="utf-8")
    removed = buildrun.sweep_excised_dist(tmp_path, lambda m: None)
    assert not stale.exists()
    assert any(r.startswith("browser/chrome/browser/content/builtin-themes/alpenglow") for r in removed)


def test_a_pref_the_patch_added_counts_when_a_decision_locked_it():
    from fieldkit.buildh import verify
    have = {'pref("a.b", false, locked);'}
    assert verify._locked_variant('pref("a.b", false);', have)
    assert not verify._locked_variant('pref("a.b", true);', have)
    assert not verify._locked_variant('pref("a.b", false, locked);', {'pref("a.b", false);'})


def test_an_unsorted_mozbuild_list_is_found_sorted_and_comments_travel(tmp_path):
    from fieldkit.buildh import mozbuild_rules as m
    p = tmp_path / "moz.build"
    p.write_text('EXTRA_JS_MODULES += [\n    "AboutNewTab.sys.mjs",\n    # mode\n    "Gorilla.sys.mjs",\n'
                 '    "AIWindowStub.sys.mjs",\n]\nSOURCES["a.c"].flags += [\n    "-z",\n    "-a",\n]\n', encoding="utf-8")
    assert [v for _, _, v in m.unsorted_lists(p.read_text(encoding="utf-8"))] == ["AIWindowStub.sys.mjs"]
    assert m.fix_unsorted_lists(p) == ["EXTRA_JS_MODULES"]
    t = p.read_text(encoding="utf-8")
    assert t.index("AboutNewTab") < t.index("AIWindowStub") < t.index("# mode") < t.index("Gorilla.sys.mjs")
    assert m.unsorted_lists(t) == [] and '"-z",\n    "-a"' in t


def test_a_hot_laptop_cools_before_any_load():
    from fieldkit.buildh import buildrun
    temps = iter([86.0, 80.0, 70.0])
    waited = []
    assert buildrun.cool_down(lambda m: None, sleep=waited.append, read=lambda: next(temps)) == 70.0
    assert waited == [2, 2]


def _sensor_env(monkeypatch, tmp_path, proven, temp):
    import json
    from fieldkit.buildh import buildrun
    from fieldkit.thermal import governor, sensors
    c = tmp_path / "proof.json"
    monkeypatch.setenv("FIELDKIT_THERMAL_PROOF", str(c))
    monkeypatch.setattr(buildrun, "_boot_time", lambda: 1000)   # psutil reads the clock these tests replace
    if proven:
        c.write_text(json.dumps({"boot": buildrun._boot_time(), "when": 0, "name": "die", "detail": "x"}))
    monkeypatch.setattr(governor, "restore_stale_cap", lambda say: None)
    monkeypatch.setattr(governor, "read_cap", lambda: 100)
    monkeypatch.setattr(governor, "set_cap", lambda pct: None)
    monkeypatch.setattr(buildrun, "wait_for_idle", lambda say: 0)
    monkeypatch.setattr(sensors, "PROVIDERS", [("die", lambda: temp)])
    monkeypatch.setattr(sensors, "best", lambda **k: ("die", lambda: temp, "[die sensor]"))
    waits = []
    monkeypatch.setattr(buildrun.time, "sleep", waits.append)
    ticks = iter(range(0, 10**6, 700))             # always the fake clock: on the real one a broken limit spins 30 min
    monkeypatch.setattr(buildrun.time, "time", lambda: next(ticks))
    return buildrun, waits


def test_proven_sensor_at_82_starts_at_once(monkeypatch, tmp_path):
    b, waits = _sensor_env(monkeypatch, tmp_path, True, 82.0)
    b.thermal_sensor(lambda m: None)
    assert waits == []


def test_proven_sensor_at_91_waits(monkeypatch, tmp_path):
    b, waits = _sensor_env(monkeypatch, tmp_path, True, 91.0)
    said = []
    b.thermal_sensor(said.append)
    # the new proof waits at 75 C too: only the line that names 90 C shows the proven sensor itself waited
    assert waits and "91 C >= 90 C" in " ".join(said), said


def test_a_boot_time_two_seconds_off_is_the_same_boot(monkeypatch, tmp_path):
    b, waits = _sensor_env(monkeypatch, tmp_path, True, 82.0)
    monkeypatch.setattr(b, "_boot_time", lambda: 1002)
    b.thermal_sensor(lambda m: None)
    assert waits == []
    assert not b._same_boot(1000, 5000) and not b._same_boot(None, 5000)


@pytest.mark.parametrize("busy, new_proof", [(80.0, False), (10.0, True), (None, True)])
def test_an_old_proof_is_renewed_only_on_an_idle_computer(monkeypatch, tmp_path, busy, new_proof):
    b, waits = _sensor_env(monkeypatch, tmp_path, True, 60.0)
    from fieldkit.thermal import sensors
    monkeypatch.setattr(b.time, "time", lambda: 13 * 3600.0)
    monkeypatch.setattr(b, "cpu_busy_percent", lambda: busy)
    proofs = []
    monkeypatch.setattr(sensors, "best", lambda **k: proofs.append(1) or ("die", lambda: 60.0, "[die sensor]"))
    assert b.thermal_sensor(lambda m: None)[0] == "die" and bool(proofs) is new_proof and waits == []


def test_a_busy_computer_never_trusts_a_sensor_that_stopped_reading(monkeypatch, tmp_path):
    b, _ = _sensor_env(monkeypatch, tmp_path, True, 60.0)
    monkeypatch.setattr(b, "cpu_busy_percent", lambda: 90.0)
    prev = {"boot": 1000, "when": 0, "name": "die"}
    assert b._still_proven(prev, {"die": lambda: 60.0}) is True
    assert b._still_proven(prev, {"die": lambda: None}) is False
    assert b._still_proven({**prev, "boot": 90000}, {"die": lambda: 60.0}) is False


def test_a_tests_own_home_still_finds_the_sensor_proof_of_this_computer():
    import os
    from pathlib import Path
    from fieldkit.buildh import buildrun
    assert buildrun._proof_cache() != Path.home() / ".fieldkit" / "thermal-proof.json"
    assert os.environ["FIELDKIT_THERMAL_PROOF"].endswith("thermal-proof.json")


def test_new_proof_at_82_waits(monkeypatch, tmp_path):
    b, waits = _sensor_env(monkeypatch, tmp_path, False, 82.0)
    b.thermal_sensor(lambda m: None)
    assert waits


def test_a_compiled_resource_older_than_the_icons_is_removed(tmp_path):
    import os
    import time
    from fieldkit.buildh import buildrun
    od, br = tmp_path / "obj", tmp_path / "branding"
    (od / "browser" / "app").mkdir(parents=True)
    br.mkdir()
    res = od / "browser" / "app" / "firefox.exe.res"
    res.write_bytes(b"old")
    old = time.time() - 3600
    os.utime(res, (old, old))
    (br / "newtab.ico").write_bytes(b"new")
    assert buildrun.stale_resources(od, br, lambda m: None) == [str(res)]
    assert not res.exists()
