"""G14.26: the Windows sensors dashboard parses PowerShell's JSON and renders every group, never a made-up number."""
import json

from fieldkit.thermal import dashboard

PS = json.dumps({"zones": [{"name": "ACPI\\ThermalZone\\THM0_0", "c": 41.9}],
                 "battery": {"pct": 87, "status": 2},
                 "disks": [{"name": "SAMSUNG MZVL2512", "c": 38, "wear": 3}, {"name": "USB", "c": None}]})


def snap(readers=None):
    return dashboard.snapshot(ps=lambda cmd: PS, readers=readers or {"tpfan_window": lambda: 55.0}, fan=lambda: 2900)


def test_snapshot_reads_every_group():
    s = snap()
    assert s["supported"] and s["cpu_c"] == 55.0 and s["cpu_source"] == "TPFanControl" and s["fan_rpm"] == 2900
    assert len(s["zones"]) == 1 and s["battery"][0]["pct"] == 87 and len(s["disks"]) == 2


def test_render_layout():
    text = "\n".join(dashboard.render(snap()))
    for want in ("CPU", "55.0 C  (TPFanControl)", "2900 RPM", "THM0_0", "41.9 C", "87 %  on mains",
                 "SAMSUNG MZVL2512", "38.0 C, wear 3 %", "not reported"):
        assert want in text, want


def _boom():
    raise OSError("reader down")


def test_cpu_falls_through_and_skips_placeholder():
    r = {"tpfan_window": lambda: 148.0, "hwinfo": lambda: None, "thermalzone": _boom, "msacpi": lambda: 47.0}
    assert dashboard.cpu(r) == (47.0, "ACPI zone")
    assert dashboard.cpu({k: (lambda: None) for k, _ in dashboard.CPU_SOURCES}) == (None, None)


def test_bad_json_is_empty_not_a_crash():
    assert dashboard.parse("not json") == {"zones": [], "battery": [], "disks": []}
    s = dashboard.snapshot(ps=lambda c: "", readers={k: (lambda: None) for k, _ in dashboard.CPU_SOURCES},
                           fan=lambda: None)
    text = "\n".join(dashboard.render(s))
    assert "none reported" in text and "no battery reported" in text and "not reported" in text


def test_unsupported_points_to_sensors_gorilla():
    assert "sensors-gorilla" in dashboard.render({"supported": False})[0]


def test_cli_has_sensors_action():
    from pathlib import Path
    src = (Path(dashboard.__file__).parents[1] / "cli.py").read_text(encoding="utf-8")
    assert '"budget", "sensors"]' in src and 'a.action == "sensors"' in src
