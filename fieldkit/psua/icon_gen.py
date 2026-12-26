"""Pure-stdlib multi-resolution icon generator (.ico, .png, .svg, .icns) for PSUA."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _encode_rgba_png(width: int, height: int, rgba_rows: list[bytearray]) -> bytes:
    raw = b"".join(b"\x00" + bytes(row) for row in rgba_rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    compressed = zlib.compress(raw, level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )


def _in_head(nx: float, ny: float) -> bool:
    head_d = ((nx - 0.42) ** 2 / (0.23**2) + (ny - 0.44) ** 2 / (0.24**2)) ** 0.5
    ear_l = ((nx - 0.20) ** 2 + (ny - 0.42) ** 2) ** 0.5 < 0.065
    ear_r = ((nx - 0.64) ** 2 + (ny - 0.42) ** 2) ** 0.5 < 0.065
    return head_d <= 1.0 or ear_l or ear_r


def _gorilla_rgb(nx: float, ny: float, inv: float) -> tuple[int, int, int] | None:
    """The head pixel at (nx, ny), or None outside the head. The later features paint over the earlier ones."""
    gx = 0.42
    if not _in_head(nx, ny):
        return None
    if 0.36 <= nx <= 0.48 and 0.53 <= ny <= 0.57:
        return (176, 190, 197)                                 # nostrils / muzzle bar
    eye_rad = max(0.032, 0.9 * inv)
    if ((nx - 0.35) ** 2 + (ny - 0.42) ** 2) ** 0.5 <= eye_rad or ((nx - 0.49) ** 2 + (ny - 0.42) ** 2) ** 0.5 <= eye_rad:
        return (0, 229, 255)                                   # bright friendly eyes
    if 0.28 <= nx <= 0.56 and 0.31 <= ny <= 0.37:
        return (236, 239, 241)                                 # brow
    face_d = ((nx - gx) ** 2 / (0.16**2) + (ny - 0.47) ** 2 / (0.16**2)) ** 0.5
    return (45, 58, 68) if face_d <= 1.0 else (207, 216, 220)  # inner face mask, else fur


def _bars_rgb(nx: float, ny: float) -> tuple[int, int, int] | None:
    """The rising analytics bars (bottom-right) and the status accent bar, or None."""
    if 0.56 <= nx <= 0.65 and 0.64 <= ny <= 0.82:
        return (255, 214, 0)       # bar 1: amber
    if 0.68 <= nx <= 0.77 and 0.52 <= ny <= 0.82:
        return (0, 176, 255)       # bar 2: cyan
    if 0.80 <= nx <= 0.89 and 0.38 <= ny <= 0.82:
        return (0, 230, 118)       # bar 3: emerald
    if 0.16 <= nx <= 0.50 and 0.76 <= ny <= 0.82:
        return (0, 230, 118)       # bottom status accent bar
    return None


def _icon_pixel(nx: float, ny: float, inv: float) -> tuple[int, int, int, int]:
    """One RGBA pixel of the badge at (nx, ny) in 0..1."""
    margin = 0.06
    rad = 0.20
    dx = max(0.0, abs(nx - 0.5) - (0.5 - margin - rad))
    dy = max(0.0, abs(ny - 0.5) - (0.5 - margin - rad))
    dist = (dx * dx + dy * dy) ** 0.5
    if dist > rad:
        return (0, 0, 0, 0)                                    # transparent outside the badge
    if dist > rad - max(0.045, 1.4 * inv):
        return (0, 229, 255, 255)                              # border ring, bright cyan
    rgb = _bars_rgb(nx, ny) or _gorilla_rgb(nx, ny, inv)
    if rgb is None:                                            # deep navy, a subtle vertical gradient
        rgb = (int(17 + 12 * ny), int(24 + 18 * ny), int(39 + 26 * ny))
    return (*rgb, 255)


def _render_icon_rgba(size: int) -> list[bytearray]:
    """Render a crisp Gorilla + Analytics Shield icon natively at `size` x `size`."""
    rows: list[bytearray] = []
    inv = 1.0 / float(size)
    for y in range(size):
        row = bytearray(size * 4)
        for x in range(size):
            row[x * 4 : x * 4 + 4] = bytes(_icon_pixel((x + 0.5) * inv, (y + 0.5) * inv, inv))
        rows.append(row)
    return rows


def build_ico(png_frames: dict[int, bytes]) -> bytes:
    """Pack multiple PNG frames into a standard Windows .ico container."""
    sizes = sorted(png_frames.keys())
    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries = []
    blobs = []
    for sz in sizes:
        data = png_frames[sz]
        w_byte = 0 if sz >= 256 else sz
        h_byte = 0 if sz >= 256 else sz
        entries.append(struct.pack("<BBBBHHII", w_byte, h_byte, 0, 0, 1, 32, len(data), offset))
        blobs.append(data)
        offset += len(data)
    return header + b"".join(entries) + b"".join(blobs)


def build_icns(png_frames: dict[int, bytes]) -> bytes:
    """Pack PNG frames into an Apple macOS .icns container."""
    type_map = {16: b"icp4", 32: b"icp5", 64: b"icp6", 128: b"ic07", 256: b"ic08"}
    chunks = []
    for sz, tag in type_map.items():
        if sz in png_frames:
            data = png_frames[sz]
            chunks.append(tag + struct.pack(">I", 8 + len(data)) + data)
    body = b"".join(chunks)
    return b"icns" + struct.pack(">I", 8 + len(body)) + body


SVG_TEMPLATE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <rect x="14" y="14" width="228" height="228" rx="48" fill="#141E30" stroke="#00E5FF" stroke-width="10"/>
  <circle cx="52" cy="108" r="16" fill="#CFD8DC"/>
  <circle cx="164" cy="108" r="16" fill="#CFD8DC"/>
  <ellipse cx="108" cy="112" rx="58" ry="60" fill="#CFD8DC"/>
  <ellipse cx="108" cy="120" rx="40" ry="40" fill="#2D3A44"/>
  <rect x="72" y="80" width="72" height="14" rx="6" fill="#ECEFF1"/>
  <circle cx="90" cy="108" r="9" fill="#00E5FF"/>
  <circle cx="126" cy="108" r="9" fill="#00E5FF"/>
  <rect x="92" y="136" width="32" height="9" rx="4" fill="#B0BEC5"/>
  <rect x="42" y="194" width="86" height="15" rx="6" fill="#00E676"/>
  <rect x="144" y="164" width="22" height="46" rx="5" fill="#FFD600"/>
  <rect x="174" y="132" width="22" height="78" rx="5" fill="#00B0FF"/>
  <rect x="204" y="96" width="22" height="114" rx="5" fill="#00E676"/>
</svg>
"""


def generate_all_icons(assets_dir: Path) -> dict[str, str]:
    """Generate crisp .ico, .png, .svg, and .icns files in assets_dir."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    sizes = (16, 24, 32, 48, 64, 128, 256)
    frames: dict[int, bytes] = {}
    for sz in sizes:
        frames[sz] = _encode_rgba_png(sz, sz, _render_icon_rgba(sz))

    ico_path = assets_dir / "psua.ico"
    png_path = assets_dir / "psua.png"
    svg_path = assets_dir / "psua.svg"
    icns_path = assets_dir / "psua.icns"

    # The Windows artwork is a build input. Never overwrite it during launcher refresh.
    # Inside Fieldkit there is no shipped artwork file, so the icon is drawn here.
    original = Path(__file__).resolve().parents[1] / "assets" / "psua.ico"
    if original.is_file() and ico_path.resolve() != original:
        ico_path.write_bytes(original.read_bytes())
    elif not original.is_file():
        ico_path.write_bytes(build_ico(frames))
    png_path.write_bytes(frames[256])
    svg_path.write_text(SVG_TEMPLATE, encoding="utf-8")
    icns_path.write_bytes(build_icns(frames))

    return {
        "ico": str(ico_path),
        "png": str(png_path),
        "svg": str(svg_path),
        "icns": str(icns_path),
    }
