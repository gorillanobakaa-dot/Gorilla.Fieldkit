"""G14.26: the sensors-gorilla dashboard on Windows (the ThinkPad L15).

sensors-gorilla (the owner's Linux tool) reads sysfs, hwmon and smartctl; Windows has none of them. This module gives
the same one-screen view from Windows readers, with no admin and no extra program:
  CPU      - the proven sources in sensors.py (TPFanControl window, HWiNFO, the thermal-zone counter, MSAcpi), the
             first that answers; the source name is shown, so a chassis zone is never mistaken for the die.
  Fan      - sensors.fan_speed (TPFanControl's status file).
  Zones    - every ACPI thermal zone (MSAcpi_ThermalZoneTemperature, WMI root/wmi).
  Battery  - Win32_Battery (charge %, on mains or not).
  Disks    - Get-PhysicalDisk | Get-StorageReliabilityCounter (temperature, wear) where the disk reports it.
One PowerShell call for zones, battery and disks (rules: one console, not a process per reading). A reading that does
not come is shown as "not reported", never a made-up number. On Linux, sensors-gorilla itself is the dashboard.
"""
import json
import sys

from . import sensors

PS_SCRIPT = (
    "$o=@{};"
    "try{$o.zones=@(Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction Stop|"
    "ForEach-Object{@{name=$_.InstanceName;c=[math]::Round(($_.CurrentTemperature/10)-273.15,1)}})}catch{$o.zones=@()};"
    "try{$o.battery=@(Get-CimInstance Win32_Battery -ErrorAction Stop|ForEach-Object{@{pct=$_.EstimatedChargeRemaining;"
    "status=$_.BatteryStatus}})}catch{$o.battery=@()};"
    "try{$o.disks=@(Get-PhysicalDisk -ErrorAction Stop|ForEach-Object{$r=$_|Get-StorageReliabilityCounter -ErrorAction "
    "SilentlyContinue;@{name=$_.FriendlyName;c=$r.Temperature;wear=$r.Wear}})}catch{$o.disks=@()};"
    "$o|ConvertTo-Json -Depth 4 -Compress"
)
CPU_SOURCES = (("tpfan_window", "TPFanControl"), ("hwinfo", "HWiNFO"), ("thermalzone", "thermal zone"),
               ("msacpi", "ACPI zone"))
MAINS = {2, 3, 6, 7, 8, 9}        # Win32_Battery.BatteryStatus values that mean "on mains"


def parse(text):
    """PowerShell's JSON -> {zones, battery, disks}, each a list; anything unreadable is an empty list."""
    try:
        d = json.loads(text or "{}")
    except ValueError:
        d = {}
    if not isinstance(d, dict):
        d = {}
    out = {}
    for k in ("zones", "battery", "disks"):
        v = d.get(k) or []
        out[k] = [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, dict)]
    return out


def cpu(readers=None):
    """-> (celsius, source label) from the first source that answers, or (None, None)."""
    for name, label in CPU_SOURCES:
        fn = (readers or {}).get(name) or getattr(sensors, name)
        try:
            v = fn()
        except Exception:  # noqa: BLE001 - one broken reader never blanks the dashboard
            v = None
        if isinstance(v, tuple):
            v = v[0] if v else None
        if isinstance(v, (int, float)) and 0 < v < sensors.DUMMY_SENSOR:
            return round(float(v), 1), label
    return None, None


def snapshot(ps=None, readers=None, fan=None):
    """Every reading at once. `ps`, `readers`, `fan` are for tests; the defaults read this computer."""
    if sys.platform != "win32" and ps is None:
        return {"platform": sys.platform, "supported": False}
    d = parse((ps or sensors._ps)(PS_SCRIPT))
    c, src = cpu(readers)
    d.update(platform="win32", supported=True, cpu_c=c, cpu_source=src,
             fan_rpm=(fan or sensors.fan_speed)())
    return d


def _c(v):
    return f"{float(v):.1f} C" if isinstance(v, (int, float)) and v > 0 else "not reported"


def _zone(z):
    return str(z.get("name") or "?").replace("\\", "/").split("/")[-1][:24]


def render(s):
    """The dashboard as lines of text, the sensors-gorilla layout: one heading per group, one reading per line."""
    if not s.get("supported"):
        return ["sensors: this view is for Windows; on Linux run sensors-gorilla (fk sensors-gorilla)."]
    lines = ["CPU", f"  package   {_c(s.get('cpu_c'))}" + (f"  ({s['cpu_source']})" if s.get("cpu_source") else ""),
             f"  fan       {s['fan_rpm']} RPM" if s.get("fan_rpm") else "  fan       not reported", "Thermal zones"]
    lines += [f"  {_zone(z):<24}  {_c(z.get('c'))}" for z in s.get("zones") or []] or ["  none reported"]
    lines.append("Battery")
    for b in s.get("battery") or []:
        lines.append(f"  charge    {b.get('pct', '?')} %  " + ("on mains" if b.get("status") in MAINS else "on battery"))
    if not s.get("battery"):
        lines.append("  no battery reported")
    lines.append("Disks")
    for k in s.get("disks") or []:
        wear = f", wear {k['wear']} %" if isinstance(k.get("wear"), (int, float)) else ""
        lines.append(f"  {str(k.get('name') or '?')[:24]:<24}  {_c(k.get('c'))}{wear}")
    if not s.get("disks"):
        lines.append("  none reported")
    return lines
