"""Best-HDMI-profile engine.

For every mode the GPU driver offers for the TV it works out:
  * the real pixel clock (from the TV's EDID, else CVT-RB estimate)
  * whether it fits the link as RGB 8-bit, only as YCbCr 4:2:0, or not at all
    (link limit = min(TV max TMDS, TV range limit, laptop port limit))
  * whether the TV shows it natively, integer-scaled, TV-scaled or GPU-scaled
then scores it for the chosen goal and returns a ranked list with reasons.

Profiles
  balanced : resolution and refresh weighted equally, text must stay sharp (default)
  clarity  : maximum sharpness (native resolution), accepts 30 Hz
  speed    : maximum refresh rate / smooth motion, resolution secondary
  media    : films (24/25/30 Hz fine), maximum resolution
  safe     : 1920x1080@60 - works on every TV
"""

import math
from dataclasses import dataclass, field

PROFILES = {
    #          res   fps   clarity  fps-table
    "balanced": (1.0, 1.0, 1.0, "desktop"),
    "clarity": (1.6, 0.35, 1.2, "desktop"),
    "speed": (0.4, 2.0, 0.8, "desktop"),
    "media": (1.3, 1.0, 0.8, "media"),
}

FPS_TABLES = {
    "desktop": [(100, 0.4), (59, 0.0), (50, -0.4), (30, -2.0), (24, -2.6), (0, -4.0)],
    "media": [(59, 0.0), (50, -0.1), (29, -0.2), (23, -0.3), (0, -2.0)],
}

# Default laptop-side limit when nothing better is known: HDMI 1.4 = 340 MHz TMDS.
DEFAULT_SOURCE_MAX_TMDS = {4: 340, 5: 340, 10: 540}


def fps_score(hz, table):
    for lim, s in FPS_TABLES[table]:
        if hz >= lim:
            return s
    return -4.0


def cvt_rb_clock_mhz(w, h, hz):
    """CVT reduced-blanking v1 estimate."""
    h_total = w + 160
    v_blank_lines = math.ceil(460e-6 * hz * h / (1 - 460e-6 * hz)) if hz < 2100 else 0
    v_total = h + max(v_blank_lines, 6 + 3 + 6)
    return round(h_total * v_total * hz / 1e6, 2)


@dataclass
class Candidate:
    w: int
    h: int
    hz: int
    pixel_clock_mhz: float
    clock_source: str
    encoding: str            # "RGB" | "YCbCr420" | "none"
    link_use: float          # fraction of link limit used
    scaling: str             # native | integer | tv-scaled | gpu-scaled
    score: float = -99.0
    reasons: list = field(default_factory=list)

    @property
    def feasible(self):
        return self.encoding != "none"

    def __str__(self):
        return (f"{self.w}x{self.h}@{self.hz}Hz {self.encoding:<8} {self.pixel_clock_mhz:>7.2f} MHz "
                f"({self.link_use * 100:3.0f}% link) {self.scaling:<10} score {self.score:+.2f}")


def link_limit_mhz(e, source_max_tmds=None):
    sink = e.max_tmds_mhz
    rl = e.range_limits.get("max_pixel_clock_mhz")
    if rl:
        sink = min(sink, rl)
    return min(sink, source_max_tmds) if source_max_tmds else sink


def _edid_timing(e, w, h, hz):
    """Match a driver mode (59 = 59.94 etc.) to an EDID timing."""
    best = None
    for t in e.timings:
        if (t.w, t.h) != (w, h) or t.interlaced or not t.pixel_clock_mhz:
            continue
        if abs(t.hz - hz) < 1.01:
            if best is None or (not t.ycbcr420_only and best.ycbcr420_only):
                best = t
    return best


def evaluate(e, modes, source_max_tmds=None, profile="balanced"):
    """modes: iterable of objects with w,h,hz,interlaced. Returns ranked candidates."""
    limit = link_limit_mhz(e, source_max_tmds)
    native = e.native or (1920, 1080)
    rw, fw, cw, table = PROFILES.get(profile, PROFILES["balanced"])
    edid_res = {(t.w, t.h) for t in e.timings if t.pixel_clock_mhz}
    out, seen = [], set()
    for m in modes:
        if getattr(m, "interlaced", False):
            continue
        key = (m.w, m.h, m.hz)
        if key in seen:
            continue
        seen.add(key)
        t = _edid_timing(e, m.w, m.h, m.hz)
        if t:
            clk = t.pixel_clock_mhz / (1.001 if m.hz in (23, 29, 59, 119) else 1)
            src = t.source
            y420_only, y420_ok = t.ycbcr420_only, t.ycbcr420_only or t.ycbcr420_also
        else:
            clk, src, y420_only, y420_ok = cvt_rb_clock_mhz(m.w, m.h, m.hz), "CVT-RB estimate", False, False

        if not y420_only and clk <= limit:
            enc, use = "RGB", clk / limit
        elif y420_ok and clk / 2 <= limit:
            enc, use = "YCbCr420", clk / 2 / limit
        else:
            enc, use = "none", clk / limit

        if (m.w, m.h) == native:
            scaling = "native"
        elif native[0] % m.w == 0 and native[1] % m.h == 0:
            scaling = "integer"
        elif (m.w, m.h) in edid_res:
            scaling = "tv-scaled"
        else:
            scaling = "gpu-scaled"

        c = Candidate(m.w, m.h, m.hz, round(clk, 3), src, enc, round(use, 3), scaling)
        if not c.feasible:
            c.reasons.append(f"needs {clk:.0f} MHz, link limit {limit:.0f} MHz")
            out.append(c)
            continue
        res = math.log2((m.w * m.h) / (1920 * 1080))
        fps = fps_score(m.hz, table)
        clar = {"native": 0.3, "integer": 0.3, "tv-scaled": -0.4, "gpu-scaled": -0.8}[scaling]
        if enc == "YCbCr420":
            clar -= 2.0 if table == "desktop" else 0.5
            c.reasons.append("4:2:0 chroma - blurry coloured text")
        if abs(m.w / m.h - native[0] / native[1]) > 0.02:
            clar -= 1.0
            c.reasons.append("aspect ratio differs from the panel (bars/stretch)")
        stab = -0.3 if use > 0.97 else 0.0
        if stab:
            c.reasons.append(f"uses {use * 100:.0f}% of the link - little margin for a long/cheap cable")
        c.score = round(rw * res + fw * fps + cw * clar + stab, 3)
        c.reasons.insert(0, f"res {res:+.2f}  fps {fps:+.2f}  clarity {clar:+.2f}")
        out.append(c)
    out.sort(key=lambda c: (c.feasible, c.score, c.hz), reverse=True)
    return out


def pick(e, modes, source_max_tmds=None, profile="balanced", exclude=()):
    if profile == "safe":
        for m in modes:
            if (m.w, m.h, m.hz) == (1920, 1080, 60):
                return evaluate(e, [m], source_max_tmds, "balanced")[0]
    for c in evaluate(e, modes, source_max_tmds, profile):
        if c.feasible and (c.w, c.h, c.hz) not in exclude:
            return c
    return None
