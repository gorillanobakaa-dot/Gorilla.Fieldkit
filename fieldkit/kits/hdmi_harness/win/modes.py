"""GDI display-mode enumeration and switching (per \\\\.\\DISPLAYn)."""

import ctypes
import ctypes.wintypes as wintypes
from dataclasses import dataclass

user32 = ctypes.windll.user32


class POINTL(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class DEVMODEW(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", ctypes.c_wchar * 32), ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD),
        ("dmPosition", POINTL), ("dmDisplayOrientation", wintypes.DWORD),
        ("dmDisplayFixedOutput", wintypes.DWORD), ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short),
        ("dmFormName", ctypes.c_wchar * 32), ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD), ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD), ("dmICMMethod", wintypes.DWORD),
        ("dmICMIntent", wintypes.DWORD), ("dmMediaType", wintypes.DWORD),
        ("dmDitherType", wintypes.DWORD), ("dmReserved1", wintypes.DWORD),
        ("dmReserved2", wintypes.DWORD), ("dmPanningWidth", wintypes.DWORD),
        ("dmPanningHeight", wintypes.DWORD),
    ]


ENUM_CURRENT_SETTINGS = -1
DM_INTERLACED = 0x2
DM_BITSPERPEL = 0x40000
DM_PELSWIDTH = 0x80000
DM_PELSHEIGHT = 0x100000
DM_DISPLAYFLAGS = 0x200000
DM_DISPLAYFREQUENCY = 0x400000
CDS_UPDATEREGISTRY = 0x1
CDS_TEST = 0x2
DISP_CHANGE = {0: "SUCCESSFUL", 1: "RESTART", -1: "FAILED", -2: "BADMODE",
               -3: "NOTUPDATED", -4: "BADFLAGS", -5: "BADPARAM", -6: "BADDUALVIEW"}


@dataclass(frozen=True)
class Mode:
    w: int
    h: int
    hz: int
    bpp: int = 32
    interlaced: bool = False

    def __str__(self):
        return f"{self.w}x{self.h}@{self.hz}{'i' if self.interlaced else ''}"


def _dm():
    d = DEVMODEW()
    d.dmSize = ctypes.sizeof(d)
    return d


def list_modes(gdi):
    """Progressive 32-bpp modes the driver offers for this display."""
    out, i = set(), 0
    while True:
        d = _dm()
        if not user32.EnumDisplaySettingsW(gdi, i, ctypes.byref(d)):
            break
        i += 1
        if d.dmBitsPerPel != 32:
            continue
        out.add(Mode(d.dmPelsWidth, d.dmPelsHeight, d.dmDisplayFrequency, 32,
                     bool(d.dmDisplayFlags & DM_INTERLACED)))
    return sorted(out, key=lambda m: (-m.w * m.h, -m.hz))


def current_mode(gdi):
    d = _dm()
    if not gdi or not user32.EnumDisplaySettingsW(gdi, ENUM_CURRENT_SETTINGS, ctypes.byref(d)):
        return None
    return Mode(d.dmPelsWidth, d.dmPelsHeight, d.dmDisplayFrequency, d.dmBitsPerPel,
                bool(d.dmDisplayFlags & DM_INTERLACED))


def set_mode(gdi, mode, persist=True, test_only=False):
    """Returns (rc, name). rc 0 = success."""
    d = _dm()
    d.dmPelsWidth, d.dmPelsHeight = mode.w, mode.h
    d.dmDisplayFrequency, d.dmBitsPerPel = mode.hz, 32
    d.dmDisplayFlags = DM_INTERLACED if mode.interlaced else 0
    d.dmFields = (DM_PELSWIDTH | DM_PELSHEIGHT | DM_DISPLAYFREQUENCY | DM_BITSPERPEL
                  | DM_DISPLAYFLAGS)
    flags = CDS_TEST if test_only else (CDS_UPDATEREGISTRY if persist else 0)
    rc = user32.ChangeDisplaySettingsExW(gdi, ctypes.byref(d), None, flags, None)
    return rc, DISP_CHANGE.get(rc, str(rc))
