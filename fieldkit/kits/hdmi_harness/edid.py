"""EDID / CTA-861 parser - everything the TV tells the laptop over the cable.

Reads: identity + model year, detailed timings, range limits, standard and
established timings, CTA data blocks (video VICs, HDMI 1.x VSDB with max TMDS
and deep colour, HDMI 2.x HF-VSDB, YCbCr 4:2:0 blocks, HDR static metadata,
colorimetry). From the HF-VSDB presence we can infer the Samsung setting
"Input Signal Plus" (HDMI UHD Color) for the port.
"""

import winreg
from dataclasses import dataclass, field

# VIC -> (w, h, hz, interlaced, pixel clock MHz) - CTA-861 subset that matters for PCs/TVs
VIC = {
    1: (640, 480, 60, False, 25.175), 2: (720, 480, 60, False, 27.0), 3: (720, 480, 60, False, 27.0),
    4: (1280, 720, 60, False, 74.25), 5: (1920, 1080, 60, True, 74.25), 16: (1920, 1080, 60, False, 148.5),
    17: (720, 576, 50, False, 27.0), 18: (720, 576, 50, False, 27.0), 19: (1280, 720, 50, False, 74.25),
    20: (1920, 1080, 50, True, 74.25), 31: (1920, 1080, 50, False, 148.5), 32: (1920, 1080, 24, False, 74.25),
    33: (1920, 1080, 25, False, 74.25), 34: (1920, 1080, 30, False, 74.25), 60: (1280, 720, 24, False, 59.4),
    61: (1280, 720, 25, False, 74.25), 62: (1280, 720, 30, False, 74.25), 63: (1920, 1080, 120, False, 297.0),
    64: (1920, 1080, 100, False, 297.0), 93: (3840, 2160, 24, False, 297.0), 94: (3840, 2160, 25, False, 297.0),
    95: (3840, 2160, 30, False, 297.0), 96: (3840, 2160, 50, False, 594.0), 97: (3840, 2160, 60, False, 594.0),
    98: (4096, 2160, 24, False, 297.0), 99: (4096, 2160, 25, False, 297.0), 100: (4096, 2160, 30, False, 297.0),
    101: (4096, 2160, 50, False, 594.0), 102: (4096, 2160, 60, False, 594.0), 117: (3840, 2160, 100, False, 1188.0),
    118: (3840, 2160, 120, False, 1188.0),
}

ESTABLISHED = [  # bytes 35-37, MSB first
    (720, 400, 70), (720, 400, 88), (640, 480, 60), (640, 480, 67), (640, 480, 72), (640, 480, 75),
    (800, 600, 56), (800, 600, 60), (800, 600, 72), (800, 600, 75), (832, 624, 75), (1024, 768, 87),
    (1024, 768, 60), (1024, 768, 70), (1024, 768, 75), (1280, 1024, 75), (1152, 870, 75),
]


@dataclass
class Timing:
    w: int
    h: int
    hz: float
    pixel_clock_mhz: float
    interlaced: bool = False
    source: str = ""
    ycbcr420_only: bool = False
    ycbcr420_also: bool = False

    @property
    def key(self):
        return (self.w, self.h, round(self.hz))

    def __str__(self):
        return f"{self.w}x{self.h}@{self.hz:g}{'i' if self.interlaced else ''} ({self.pixel_clock_mhz:g} MHz, {self.source})"


@dataclass
class EDID:
    raw: bytes
    valid_header: bool = False
    checksums_ok: list = field(default_factory=list)
    manufacturer: str = ""
    product_code: int = 0
    serial: int = 0
    week: int = 0
    year: int = 0
    version: str = ""
    digital: bool = False
    bits_per_color: int = 0
    size_cm: tuple = (0, 0)
    name: str = ""
    serial_text: str = ""
    range_limits: dict = field(default_factory=dict)
    timings: list = field(default_factory=list)
    vics: list = field(default_factory=list)
    native_vics: list = field(default_factory=list)
    y420_only_vics: list = field(default_factory=list)
    y420_cap_vics: list = field(default_factory=list)
    hdmi_vsdb: dict = field(default_factory=dict)
    hf_vsdb: dict = field(default_factory=dict)
    hdr: dict = field(default_factory=dict)
    colorimetry: list = field(default_factory=list)
    cta_flags: dict = field(default_factory=dict)
    audio_formats: list = field(default_factory=list)
    problems: list = field(default_factory=list)

    # ---- derived facts ----
    @property
    def is_hdmi(self):
        return bool(self.hdmi_vsdb)

    @property
    def max_tmds_mhz(self):
        """Highest TMDS clock the sink accepts on this port."""
        vals = [v for v in (self.hf_vsdb.get("max_tmds_mhz"), self.hdmi_vsdb.get("max_tmds_mhz")) if v]
        if vals:
            return max(vals)
        return self.range_limits.get("max_pixel_clock_mhz") or 165.0

    @property
    def native(self):
        """Panel-native resolution: EDID's first DTD (spec: preferred/native),
        else the largest timing (DCI 4096 VICs are not panel-native on TVs)."""
        if not self.timings:
            return None
        for t in self.timings:
            if t.source == "DTD1":
                return (t.w, t.h)
        t = max(self.timings, key=lambda t: (t.w * t.h, t.hz))
        return (t.w, t.h)

    @property
    def preferred(self):
        for t in self.timings:
            if t.source == "DTD1":
                return t
        return self.timings[0] if self.timings else None

    @property
    def input_signal_plus(self):
        """Samsung 'Input Signal Plus' / UHD Color -> TV exposes HDMI 2.0 HF-VSDB."""
        if not self.is_hdmi:
            return None
        return bool(self.hf_vsdb)

    def summary(self):
        return {
            "manufacturer": self.manufacturer, "product_code": f"{self.product_code:04X}",
            "name": self.name, "year": self.year, "version": self.version,
            "native": self.native, "preferred": str(self.preferred) if self.preferred else None,
            "hdmi": self.is_hdmi, "max_tmds_mhz": self.max_tmds_mhz,
            "hdmi_2x_hf_vsdb": bool(self.hf_vsdb), "input_signal_plus": self.input_signal_plus,
            "y420_only": [VIC.get(v, (v,))[:3] for v in self.y420_only_vics],
            "deep_color": self.hdmi_vsdb.get("deep_color", []),
            "hdr": self.hdr.get("eotf", []), "range_limits": self.range_limits,
            "checksums_ok": self.checksums_ok, "problems": self.problems,
        }


def _dtd(b, source):
    pc = (b[0] | b[1] << 8) * 10  # kHz
    if pc == 0:
        return None
    ha = b[2] | (b[4] & 0xF0) << 4
    hb = b[3] | (b[4] & 0x0F) << 8
    va = b[5] | (b[7] & 0xF0) << 4
    vb = b[6] | (b[7] & 0x0F) << 8
    inter = bool(b[17] & 0x80)
    if not (ha and va):
        return None
    hz = pc * 1000 / ((ha + hb) * (va + vb))
    if inter:
        va *= 2
        hz *= 2
    return Timing(ha, va, round(hz, 2), pc / 1000, inter, source)


def parse(raw):
    raw = bytes(raw)
    e = EDID(raw=raw)
    if len(raw) < 128:
        e.problems.append(f"EDID too short ({len(raw)} bytes)")
        return e
    e.valid_header = raw[:8] == b"\x00\xff\xff\xff\xff\xff\xff\x00"
    if not e.valid_header:
        e.problems.append("bad EDID header")
    for i in range(0, len(raw) // 128):
        e.checksums_ok.append(sum(raw[i * 128:(i + 1) * 128]) % 256 == 0)
    if not all(e.checksums_ok):
        e.problems.append(f"checksum error in block(s) {[i for i, ok in enumerate(e.checksums_ok) if not ok]}")

    m = raw[8] << 8 | raw[9]
    e.manufacturer = "".join(chr(((m >> s) & 0x1F) + 64) for s in (10, 5, 0))
    e.product_code = raw[10] | raw[11] << 8
    e.serial = int.from_bytes(raw[12:16], "little")
    e.week, e.year = raw[16], raw[17] + 1990
    e.version = f"{raw[18]}.{raw[19]}"
    e.digital = bool(raw[20] & 0x80)
    if e.digital and raw[19] >= 4:
        e.bits_per_color = {1: 6, 2: 8, 3: 10, 4: 12, 5: 14, 6: 16}.get((raw[20] >> 4) & 7, 0)
    e.size_cm = (raw[21], raw[22])

    est = raw[35] << 16 | raw[36] << 8 | raw[37]
    for i, (w, h, hz) in enumerate(ESTABLISHED):
        if est & (1 << (23 - i)):
            e.timings.append(Timing(w, h, hz, 0, False, "established"))

    for i in range(8):
        b1, b2 = raw[38 + 2 * i], raw[39 + 2 * i]
        if (b1, b2) in ((1, 1), (0, 0)):
            continue
        w = (b1 + 31) * 8
        ar = (b2 >> 6) & 3
        h = {0: w * 10 // 16 if raw[19] >= 3 else w, 1: w * 3 // 4, 2: w * 4 // 5, 3: w * 9 // 16}[ar]
        e.timings.append(Timing(w, h, (b2 & 0x3F) + 60, 0, False, "standard"))

    for n in range(4):
        d = raw[54 + 18 * n: 72 + 18 * n]
        if d[0] or d[1]:
            t = _dtd(d, f"DTD{n + 1}")
            if t:
                e.timings.append(t)
            continue
        tag = d[3]
        text = d[5:18].split(b"\x0a")[0].decode("ascii", "ignore").strip()
        if tag == 0xFC:
            e.name = text
        elif tag == 0xFF:
            e.serial_text = text
        elif tag == 0xFD:
            off = d[4]
            e.range_limits = {
                "v_min_hz": d[5] + (255 if off & 1 else 0),
                "v_max_hz": d[6] + (255 if off & 2 else 0),
                "h_min_khz": d[7], "h_max_khz": d[8] + (255 if off & 8 else 0),
                "max_pixel_clock_mhz": d[9] * 10,
            }

    for bi in range(1, len(raw) // 128):
        blk = raw[bi * 128:(bi + 1) * 128]
        if blk[0] == 0x02:
            _parse_cta(e, blk)

    # mark 4:2:0 facts on timings / add VIC timings
    for v in e.vics:
        if v in VIC:
            w, h, hz, inter, pc = VIC[v]
            e.timings.append(Timing(w, h, hz, pc, inter, f"VIC{v}",
                                    ycbcr420_also=v in e.y420_cap_vics))
    for v in e.y420_only_vics:
        if v in VIC:
            w, h, hz, inter, pc = VIC[v]
            e.timings.append(Timing(w, h, hz, pc, inter, f"VIC{v}(4:2:0)", ycbcr420_only=True))
    return e


def _parse_cta(e, blk):
    rev, dtd_off = blk[1], blk[2]
    if rev >= 2:
        e.cta_flags = {"underscan": bool(blk[3] & 0x80), "basic_audio": bool(blk[3] & 0x40),
                       "ycbcr444": bool(blk[3] & 0x20), "ycbcr422": bool(blk[3] & 0x10)}
    i = 4
    while rev >= 3 and i < dtd_off and i < 127:
        hdr = blk[i]
        tag, ln = hdr >> 5, hdr & 0x1F
        body = blk[i + 1:i + 1 + ln]
        if tag == 1:
            for j in range(0, ln - 2, 3):
                fmt = (body[j] >> 3) & 0xF
                e.audio_formats.append({1: "LPCM", 2: "AC-3", 7: "DTS", 10: "E-AC-3", 11: "DTS-HD",
                                        12: "MAT/TrueHD"}.get(fmt, f"fmt{fmt}"))
        elif tag == 2:
            for s in body:  # CTA-861-F SVD encoding
                if 129 <= s <= 192:
                    vic = s & 0x7F
                    e.native_vics.append(vic)
                elif s in (0, 128, 254, 255):
                    continue
                else:
                    vic = s
                e.vics.append(vic)
        elif tag == 3 and ln >= 3:
            oui = body[0] | body[1] << 8 | body[2] << 16
            if oui == 0x000C03:
                v = {"physical_address": f"{body[3] >> 4}.{body[3] & 15}.{body[4] >> 4}.{body[4] & 15}"
                     if ln >= 5 else "?"}
                if ln >= 6:
                    f = body[5]
                    v["supports_ai"] = bool(f & 0x80)
                    v["deep_color"] = [n for bit, n in ((0x40, "48bit"), (0x20, "36bit"), (0x10, "30bit"))
                                       if f & bit]
                    v["dc_y444"] = bool(f & 0x08)
                if ln >= 7 and body[6]:
                    v["max_tmds_mhz"] = body[6] * 5
                e.hdmi_vsdb = v
            elif oui == 0xC45DD8:
                v = {"version": body[3] if ln > 3 else 0}
                if ln > 4:
                    v["max_tmds_mhz"] = body[4] * 5
                if ln > 5:
                    f = body[5]
                    v["scdc"] = bool(f & 0x80)
                    v["lte_340_scramble"] = bool(f & 0x08)
                if ln > 7:
                    v["allm"] = bool(body[7] & 0x02)
                    v["frl_max"] = body[6] >> 4
                e.hf_vsdb = v
        elif tag == 7 and ln >= 1:
            ext = body[0]
            if ext == 0x06 and ln >= 3:
                e.hdr = {"eotf": [n for bit, n in ((1, "SDR"), (2, "HDR-gamma"), (4, "PQ/HDR10"), (8, "HLG"))
                                  if body[1] & bit]}
            elif ext == 0x05 and ln >= 2:
                e.colorimetry = [n for bit, n in ((0x80, "BT2020RGB"), (0x40, "BT2020YCC"), (0x20, "BT2020cYCC"),
                                                  (0x10, "opRGB"), (0x08, "opYCC601"), (0x04, "sYCC601"),
                                                  (0x02, "xvYCC709"), (0x01, "xvYCC601")) if body[1] & bit]
            elif ext == 0x0E:
                e.y420_only_vics.extend(s & 0x7F if 129 <= s <= 192 else s for s in body[1:])
            elif ext == 0x0F:
                # bitmap over the SVD list
                bits = body[1:]
                for idx in range(len(bits) * 8):
                    if bits[idx // 8] & (1 << (idx % 8)) and idx < len(e.vics):
                        e.y420_cap_vics.append(e.vics[idx])
                if not bits:
                    e.y420_cap_vics = list(e.vics)
        i += 1 + ln
    j = dtd_off
    n = 1
    while dtd_off and j + 18 <= 127:
        t = _dtd(blk[j:j + 18], f"CTA-DTD{n}")
        if not t:
            break
        e.timings.append(t)
        j += 18
        n += 1


def read_all_from_registry():
    """{instance_path: bytes} for every monitor Windows has seen (current first)."""
    out = {}
    base = r"SYSTEM\CurrentControlSet\Enum\DISPLAY"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as k:
        i = 0
        while True:
            try:
                model = winreg.EnumKey(k, i)
            except OSError:
                break
            i += 1
            with winreg.OpenKey(k, model) as mk:
                j = 0
                while True:
                    try:
                        inst = winreg.EnumKey(mk, j)
                    except OSError:
                        break
                    j += 1
                    try:
                        with winreg.OpenKey(mk, inst + r"\Device Parameters") as dp:
                            out[f"{model}\\{inst}"] = bytes(winreg.QueryValueEx(dp, "EDID")[0])
                    except OSError:
                        pass
    return out


def edid_for_device_path(device_path):
    r"""device_path from CCD: \\?\DISPLAY#SAM720D#5&2d5959eb&0&UID4353#{guid}"""
    parts = device_path.split("#")
    if len(parts) < 3:
        return None
    key = f"{parts[1]}\\{parts[2]}".lower()
    for k, v in read_all_from_registry().items():
        if k.lower() == key:
            return v
    return None
