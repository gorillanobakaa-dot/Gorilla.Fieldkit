"""Windows Connecting-and-Configuring-Displays (CCD) API wrapper.

Everything topology-related goes through here: which displays are connected,
which are active, extend/clone, and adding the TV to the desktop with the
configuration saved to Windows' display database (so Windows doesn't revert it).
"""

from fieldkit import proc as fkproc
import ctypes
import ctypes.wintypes as wintypes
import subprocess
import os
import time
from dataclasses import dataclass

user32 = ctypes.windll.user32


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class RATIONAL(ctypes.Structure):
    _fields_ = [("Numerator", ctypes.c_uint32), ("Denominator", ctypes.c_uint32)]


class PATH_SOURCE_INFO(ctypes.Structure):
    _fields_ = [("adapterId", LUID), ("id", ctypes.c_uint32),
                ("modeInfoIdx", ctypes.c_uint32), ("statusFlags", ctypes.c_uint32)]


class PATH_TARGET_INFO(ctypes.Structure):
    _fields_ = [("adapterId", LUID), ("id", ctypes.c_uint32),
                ("modeInfoIdx", ctypes.c_uint32), ("outputTechnology", ctypes.c_uint32),
                ("rotation", ctypes.c_uint32), ("scaling", ctypes.c_uint32),
                ("refreshRate", RATIONAL), ("scanLineOrdering", ctypes.c_uint32),
                ("targetAvailable", wintypes.BOOL), ("statusFlags", ctypes.c_uint32)]


class PATH_INFO(ctypes.Structure):
    _fields_ = [("sourceInfo", PATH_SOURCE_INFO), ("targetInfo", PATH_TARGET_INFO),
                ("flags", ctypes.c_uint32)]


class REGION2D(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_uint32), ("cy", ctypes.c_uint32)]


class VIDEO_SIGNAL_INFO(ctypes.Structure):
    _fields_ = [("pixelRate", ctypes.c_uint64), ("hSyncFreq", RATIONAL),
                ("vSyncFreq", RATIONAL), ("activeSize", REGION2D),
                ("totalSize", REGION2D), ("videoStandard", ctypes.c_uint32),
                ("scanLineOrdering", ctypes.c_uint32)]


class POINTL(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class SOURCE_MODE(ctypes.Structure):
    _fields_ = [("width", ctypes.c_uint32), ("height", ctypes.c_uint32),
                ("pixelFormat", ctypes.c_uint32), ("position", POINTL)]


class MODE_UNION(ctypes.Union):
    _fields_ = [("targetMode", VIDEO_SIGNAL_INFO), ("sourceMode", SOURCE_MODE)]


class MODE_INFO(ctypes.Structure):
    _fields_ = [("infoType", ctypes.c_uint32), ("id", ctypes.c_uint32),
                ("adapterId", LUID), ("u", MODE_UNION)]


class DEVICE_INFO_HEADER(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("size", ctypes.c_uint32),
                ("adapterId", LUID), ("id", ctypes.c_uint32)]


class TARGET_DEVICE_NAME(ctypes.Structure):
    _fields_ = [("header", DEVICE_INFO_HEADER), ("flags", ctypes.c_uint32),
                ("outputTechnology", ctypes.c_uint32),
                ("edidManufactureId", ctypes.c_uint16), ("edidProductCodeId", ctypes.c_uint16),
                ("connectorInstance", ctypes.c_uint32),
                ("monitorFriendlyDeviceName", ctypes.c_wchar * 64),
                ("monitorDevicePath", ctypes.c_wchar * 128)]


class SOURCE_DEVICE_NAME(ctypes.Structure):
    _fields_ = [("header", DEVICE_INFO_HEADER), ("viewGdiDeviceName", ctypes.c_wchar * 32)]


class ADAPTER_NAME(ctypes.Structure):
    _fields_ = [("header", DEVICE_INFO_HEADER), ("adapterDevicePath", ctypes.c_wchar * 128)]


QDC_ALL_PATHS = 0x1
QDC_ONLY_ACTIVE_PATHS = 0x2

SDC_TOPOLOGY_INTERNAL = 0x1
SDC_TOPOLOGY_CLONE = 0x2
SDC_TOPOLOGY_EXTEND = 0x4
SDC_TOPOLOGY_EXTERNAL = 0x8
SDC_USE_SUPPLIED_DISPLAY_CONFIG = 0x20
SDC_VALIDATE = 0x40
SDC_APPLY = 0x80
SDC_SAVE_TO_DATABASE = 0x200
SDC_ALLOW_CHANGES = 0x400

PATH_ACTIVE = 0x1
MODE_IDX_INVALID = 0xFFFFFFFF
MODE_TYPE_SOURCE = 1
MODE_TYPE_TARGET = 2

GET_SOURCE_NAME = 1
GET_TARGET_NAME = 2
GET_ADAPTER_NAME = 4

INTERNAL_TECH = {0x80000000, 6, 11, 13}  # internal, LVDS, eDP, UDI embedded
TECH_NAMES = {
    0xFFFFFFFF: "other", 0: "VGA", 1: "S-Video", 2: "Composite", 3: "Component",
    4: "HDMI (DP++ / DVI signalling)", 5: "HDMI", 6: "LVDS", 8: "D-Jpn",
    9: "SDI", 10: "DisplayPort", 11: "eDP (internal)", 12: "UDI", 13: "UDI (internal)",
    14: "SDTV", 15: "Miracast", 16: "Indirect wired", 17: "Indirect virtual",
    0x80000000: "internal",
}
ERRORS = {0: "OK", 5: "ACCESS_DENIED", 31: "GEN_FAILURE", 50: "NOT_SUPPORTED",
          87: "INVALID_PARAMETER (no saved config for this combination)",
          122: "INSUFFICIENT_BUFFER",
          1610: "BAD_CONFIGURATION (driver rejected the path - stuck driver?)"}


def err_name(rc):
    return f"{rc} {ERRORS.get(rc, '')}".strip()


def luid_key(l):
    return (l.LowPart, l.HighPart)


@dataclass
class Target:
    key: tuple               # (adapter luid, target id)
    adapter: tuple
    target_id: int
    name: str
    device_path: str
    tech: int
    tech_name: str
    external: bool
    available: bool
    active: bool
    edid_mfg: int = 0
    edid_product: int = 0


def query(flags):
    for _ in range(5):
        n_paths, n_modes = ctypes.c_uint32(), ctypes.c_uint32()
        rc = user32.GetDisplayConfigBufferSizes(flags, ctypes.byref(n_paths), ctypes.byref(n_modes))
        if rc != 0:
            raise OSError(f"GetDisplayConfigBufferSizes: {err_name(rc)}")
        paths = (PATH_INFO * n_paths.value)()
        modes = (MODE_INFO * n_modes.value)()
        rc = user32.QueryDisplayConfig(flags, ctypes.byref(n_paths), paths,
                                       ctypes.byref(n_modes), modes, None)
        if rc == 0:
            return list(paths[:n_paths.value]), list(modes[:n_modes.value])
        if rc != 122:
            raise OSError(f"QueryDisplayConfig: {err_name(rc)}")
    raise OSError("QueryDisplayConfig: buffer size kept changing")


def target_name(adapter, tid):
    t = TARGET_DEVICE_NAME()
    t.header.type, t.header.size = GET_TARGET_NAME, ctypes.sizeof(t)
    t.header.adapterId, t.header.id = adapter, tid
    return t if user32.DisplayConfigGetDeviceInfo(ctypes.byref(t)) == 0 else None


def source_gdi_name(adapter, sid):
    s = SOURCE_DEVICE_NAME()
    s.header.type, s.header.size = GET_SOURCE_NAME, ctypes.sizeof(s)
    s.header.adapterId, s.header.id = adapter, sid
    return s.viewGdiDeviceName if user32.DisplayConfigGetDeviceInfo(ctypes.byref(s)) == 0 else None


def adapter_path(adapter):
    a = ADAPTER_NAME()
    a.header.type, a.header.size = GET_ADAPTER_NAME, ctypes.sizeof(a)
    a.header.adapterId = adapter
    return a.adapterDevicePath if user32.DisplayConfigGetDeviceInfo(ctypes.byref(a)) == 0 else ""


def tkey(p):
    return (luid_key(p.targetInfo.adapterId), p.targetInfo.id)


def skey(p):
    return (luid_key(p.sourceInfo.adapterId), p.sourceInfo.id)


def is_external(p):
    return p.targetInfo.outputTechnology not in INTERNAL_TECH


def targets():
    """All display targets (connected or not) with their state."""
    allp, _ = query(QDC_ALL_PATHS)
    act, _ = query(QDC_ONLY_ACTIVE_PATHS)
    active = {tkey(p) for p in act}
    out = {}
    for p in allp:
        k = tkey(p)
        if k in out:
            if p.targetInfo.targetAvailable:
                out[k].available = True
            continue
        tn = target_name(p.targetInfo.adapterId, p.targetInfo.id)
        tech = p.targetInfo.outputTechnology
        out[k] = Target(
            key=k, adapter=k[0], target_id=p.targetInfo.id,
            name=(tn.monitorFriendlyDeviceName if tn else "") or "",
            device_path=tn.monitorDevicePath if tn else "",
            tech=tech, tech_name=TECH_NAMES.get(tech, str(tech)),
            external=tech not in INTERNAL_TECH,
            available=bool(p.targetInfo.targetAvailable),
            active=k in active,
            edid_mfg=tn.edidManufactureId if tn else 0,
            edid_product=tn.edidProductCodeId if tn else 0,
        )
    return list(out.values())


def external_targets():
    """Connected external displays (the TV)."""
    try:
        return [t for t in targets() if t.external and t.available]
    except OSError:
        return []


def status():
    """(connected, active) for external displays."""
    ext = external_targets()
    return bool(ext), any(t.active for t in ext)


def topology():
    """'extend' | 'clone' | 'internal' | 'external' | 'none'."""
    try:
        act, modes = query(QDC_ONLY_ACTIVE_PATHS)
    except OSError:
        return "none"
    pos = {True: set(), False: set()}
    for p in act:
        i = p.sourceInfo.modeInfoIdx
        if i == MODE_IDX_INVALID or i >= len(modes):
            continue
        m = modes[i].u.sourceMode
        pos[is_external(p)].add((m.position.x, m.position.y))
    if pos[True] and pos[False]:
        return "clone" if pos[True] & pos[False] else "extend"
    if pos[True]:
        return "external"
    return "internal" if pos[False] else "none"


def active_external_paths():
    act, modes = query(QDC_ONLY_ACTIVE_PATHS)
    return [(p, modes) for p in act if is_external(p)]


def tv_gdi_name():
    try:
        for p, _ in active_external_paths():
            return source_gdi_name(p.sourceInfo.adapterId, p.sourceInfo.id)
    except OSError:
        pass
    return None


def tv_signal():
    """Actual timing sent to the TV: dict(w,h,hz,pixel_clock_hz) or None."""
    try:
        for p, modes in active_external_paths():
            i = p.targetInfo.modeInfoIdx
            if i == MODE_IDX_INVALID or i >= len(modes):
                continue
            tm = modes[i].u.targetMode
            v = tm.vSyncFreq
            return {"w": tm.activeSize.cx, "h": tm.activeSize.cy,
                    "hz": round(v.Numerator / v.Denominator, 3) if v.Denominator else 0,
                    "pixel_clock_hz": tm.pixelRate}
    except OSError:
        pass
    return None


def add_external_extend(log=print):
    """Add every connected-but-inactive external display to the desktop as
    EXTEND, saved to the database. Returns (ok, detail)."""
    allp, _ = query(QDC_ALL_PATHS)
    act, modes = query(QDC_ONLY_ACTIVE_PATHS)
    used_src = {skey(p) for p in act}
    act_t = {tkey(p) for p in act}
    cands = [p for p in allp if p.targetInfo.targetAvailable and is_external(p)
             and tkey(p) not in act_t and skey(p) not in used_src]
    if not cands:
        return False, "no inactive external display to add"
    last = None
    for c in cands:
        new = PATH_INFO()
        ctypes.pointer(new)[0] = c
        new.flags = PATH_ACTIVE
        new.sourceInfo.modeInfoIdx = MODE_IDX_INVALID
        new.targetInfo.modeInfoIdx = MODE_IDX_INVALID
        new.sourceInfo.statusFlags = new.targetInfo.statusFlags = 0
        paths = (PATH_INFO * (len(act) + 1))(*act, new)
        ms = (MODE_INFO * len(modes))(*modes)
        base = SDC_USE_SUPPLIED_DISPLAY_CONFIG | SDC_ALLOW_CHANGES
        rc = user32.SetDisplayConfig(len(paths), paths, len(ms), ms, base | SDC_VALIDATE)
        if rc != 0:
            last = rc
            log(f"  CCD: source {c.sourceInfo.id} -> target {c.targetInfo.id}: rejected {err_name(rc)}")
            continue
        rc = user32.SetDisplayConfig(len(paths), paths, len(ms), ms, base | SDC_APPLY | SDC_SAVE_TO_DATABASE)
        log(f"  CCD: source {c.sourceInfo.id} -> target {c.targetInfo.id}: apply {err_name(rc)}")
        if rc == 0:
            time.sleep(2)
            return True, "path added"
        last = rc
    return False, f"all {len(cands)} paths rejected (last {err_name(last)})"


def set_topology(kind, log=print):
    """kind in extend/clone/internal/external via DisplaySwitch, then CCD fallback."""
    flag = {"extend": "/extend", "clone": "/clone", "internal": "/internal",
            "external": "/external"}[kind]
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "DisplaySwitch.exe")
    fkproc.run([exe, flag], timeout=15, check=False)
    for _ in range(8):
        time.sleep(0.75)
        if topology() == kind:
            return True
    if kind == "extend":
        if not status()[1]:
            ok, _ = add_external_extend(log)
            if ok and topology() == "extend":
                return True
        topo = {"extend": SDC_TOPOLOGY_EXTEND}[kind]
        rc = user32.SetDisplayConfig(0, None, 0, None,
                                     SDC_APPLY | topo | SDC_ALLOW_CHANGES | SDC_SAVE_TO_DATABASE)
        log(f"  CCD topology fallback: {err_name(rc)}")
        time.sleep(2)
    return topology() == kind
