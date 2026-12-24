"""fieldkit icons: crisp transparent icons for any project (G17.32). One master picture -> background to full
transparency -> trim the empty margin -> a Lanczos frame per size -> checks that fail closed.

Why: a picture with a solid black or white square behind the subject shows as a square on the desktop and the subject
looks small and blurred. So: corners transparent, subject fills >= 90 % of the frame, every size its own Lanczos
frame, a simplified small variant when 16-32 px turns to mush. Works the same on Windows, Linux and macOS (Pillow)."""
import re
from pathlib import Path
from fieldkit.core.settings import load_yaml


try:
    import numpy as np
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, IcoImagePlugin
except ImportError:  # the CLI says so plainly
    Image = None

HERE = Path(__file__).parent
# section -> words one of which must be in a [HEADING]; the owner's worked example names them its own way
SECTIONS = {"format and composition": ("FORMAT", "COMPOSITION"), "subject": ("SUBJECT",),
            "materials and texture": ("TEXTURE", "MATERIAL", "HEADWEAR", "FABRIC"), "frame or badge": ("FRAME", "BADGE", "WREATH"),
            "accent": ("ACCENT",), "lighting and rendering": ("LIGHTING", "RENDERING")}
HEX = re.compile(r"#[0-9A-Fa-f]{6}\b")
MIN_DESCRIPTION_CHARS = 900
MIN_HEX = 6


def sizes_data() -> dict:
    return load_yaml((HERE / "sizes.yaml").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- per-product flame palettes
BASE_FLAMES = ["#C94312", "#F06E18", "#FAAC28"]     # the orange the master and the SVG fallback are drawn in
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def palettes_data(path=None) -> dict:
    """{product name: {project|recipe, flames: [dark, mid, light]}} from fieldkit/icons/palettes.yaml."""
    return load_yaml(Path(path or HERE / "palettes.yaml").read_text(encoding="utf-8")) or {}


def palette_problems(products: dict, looks: dict | None = None) -> list:
    """Fail closed: a palette with no product name, a bad colour, two products sharing a palette, or a project's
    `look.palettes` that differs from the shared file (looks = {project id: look block})."""
    out, seen = [], {}
    for name, entry in (products or {}).items():
        if not isinstance(name, str) or not name.strip() or not isinstance(entry, dict):
            out.append(f"palette with no product name: {entry!r}")
            continue
        flames = entry.get("flames")
        if not isinstance(flames, list) or len(flames) != 3 or not all(isinstance(c, str) and _HEX.match(c) for c in flames):
            out.append(f"{name}: flames must be three #RRGGBB colours (dark, mid, light)")
            continue
        key = tuple(c.upper() for c in flames)
        if key in seen:
            out.append(f"{name} and {seen[key]} share one palette: every product has its own flames")
        seen.setdefault(key, name)
    for pid, look in (looks or {}).items():
        pals = (look or {}).get("palettes")
        if pals is None:
            continue
        if not isinstance(pals, dict) or not pals:
            out.append(f"{pid}: look.palettes must name its product")
            continue
        for name, flames in pals.items():
            if name not in (products or {}):
                out.append(f"{pid}: look.palettes product {name!r} is not in fieldkit/icons/palettes.yaml")
            elif [c.upper() for c in flames or []] != [c.upper() for c in products[name].get("flames") or []]:
                out.append(f"{pid}: look.palettes {name!r} differs from fieldkit/icons/palettes.yaml")
            elif products[name].get("project") not in (None, pid):
                out.append(f"{pid}: product {name!r} belongs to project {products[name]['project']}")
    return out


def recolour_profile(look: dict, source, crop=None, name="icon") -> dict:
    """An icon kit profile (iconkit.load_profile shape) with one colour per product of this look: `fieldkit icons
    build` then makes each product's variant from the one master. The mid flame tone is the recolour colour."""
    pals = (look or {}).get("palettes") or {}
    if not pals:
        raise ValueError("look has no palettes: name the product and its flames in project.yaml")
    slug = lambda s: re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return {"name": name, "source": str(source), "crop": list(crop or [0, 0, 1024, 1024]),
            "colours": {slug(p): flames[1] for p, flames in pals.items()},
            "flames": {slug(p): list(flames) for p, flames in pals.items()}}


def recolour_svg(svg: str, flames) -> str:
    """The offline fallback picture in a product's flames: the base orange tones swapped for the product's."""
    for old, new in zip(BASE_FLAMES, flames):
        svg = re.sub(re.escape(old), new, svg, flags=re.I)
    return svg


# ---------------------------------------------------------------- description
def template(name, purpose="", words="") -> str:
    return (HERE / "description_template.md").read_text(encoding="utf-8").format(
        name=name, purpose=purpose or "(one line: what the program does)", words=words or "(a few words from the user)")


def description_problems(text) -> list:
    """A one-line prompt is refused: too short means generic. Needs every section, enough text, exact hex colours."""
    out = []
    t = text or ""
    heads = [h.upper() for h in re.findall(r"^\[([^\]\n]+)\]", t, re.M)]
    for name, words in SECTIONS.items():
        if not any(w in h for h in heads for w in words):
            out.append(f"missing section: {name}")
    if len(t.strip()) < MIN_DESCRIPTION_CHARS:
        out.append(f"too short ({len(t.strip())} characters, need {MIN_DESCRIPTION_CHARS}): a short description makes a generic icon")
    if len(set(h.upper() for h in HEX.findall(t))) < MIN_HEX:
        out.append(f"needs at least {MIN_HEX} different exact hex colours (#RRGGBB)")
    if "(Hex colours for every part.)" in t or "Describe " in t and "Fill every section" in t:
        out.append("the template text is still there: write what the icon looks like")
    return out


# ---------------------------------------------------------------- reading
def read_frames(path) -> list:
    """-> [(size, RGBA image)] of an .ico, or the one picture of a .png."""
    p = Path(path)
    if p.suffix.lower() == ".ico":
        with open(p, "rb") as fh:
            ico = IcoImagePlugin.IcoFile(fh)
            return [(s[0], ico.getimage(s).convert("RGBA")) for s in sorted(ico.sizes())]
    im = Image.open(p).convert("RGBA")
    return [(im.size[0], im)]


# ---------------------------------------------------------------- picture steps
def remove_background(img, tol=40, soft=60):
    """Solid background -> full transparency with a soft edge and no fringe. The background colour is the corners'
    (they must agree); only the area connected to the border goes, so black parts of the subject stay."""
    im = img.convert("RGBA")
    rgb = im.convert("RGB")
    w, h = rgb.size
    corners = [rgb.getpixel(c) for c in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
    bg = tuple(int(sum(c[i] for c in corners) / 4) for i in range(3))
    if max(abs(c[i] - bg[i]) for c in corners for i in range(3)) > tol:
        raise ValueError("the four corners are not one solid colour: ask the picture step for a plain solid background")
    marker = (255, 0, 255) if bg != (255, 0, 255) else (0, 255, 0)
    work = rgb.copy()
    for c in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        if work.getpixel(c) != marker:
            ImageDraw.floodfill(work, c, marker, thresh=tol)
    a = np.asarray(work).astype(np.int16)
    gone = (a[..., 0] == marker[0]) & (a[..., 1] == marker[1]) & (a[..., 2] == marker[2])
    gm = Image.fromarray((gone * 255).astype(np.uint8))
    band = np.asarray(gm.filter(ImageFilter.MaxFilter(5))) > 0
    band &= ~gone
    src = np.asarray(rgb).astype(np.float32)
    dist = np.abs(src - np.array(bg, np.float32)).max(axis=2)
    alpha = np.full((h, w), 255.0, np.float32)
    ramp = np.clip((dist - tol / 2) / max(soft, 1), 0, 1) * 255
    alpha[band] = ramp[band]
    alpha[gone] = 0
    out = src.copy()
    af = (alpha / 255.0)[..., None]
    band3 = band[..., None] & (af > 0.02)
    un = (src - (1 - af) * np.array(bg, np.float32)) / np.maximum(af, 0.02)
    out = np.where(band3, np.clip(un, 0, 255), out)
    out[gone] = 0
    res = np.dstack([out, alpha]).clip(0, 255).astype(np.uint8)
    return Image.fromarray(res, "RGBA")


def trim(img, margin=0.02, thresh=8):
    """Crop to the subject, pad to a square with a small margin so the subject fills the frame."""
    im = img.convert("RGBA")
    box = im.getchannel("A").point(lambda v: 255 if v > thresh else 0).getbbox()
    if not box:
        raise ValueError("the picture is empty: nothing is left after the background was removed")
    sub = im.crop(box)
    side = max(sub.size)
    full = int(round(side / (1 - 2 * margin)))
    out = Image.new("RGBA", (full, full), (0, 0, 0, 0))
    out.paste(sub, ((full - sub.size[0]) // 2, (full - sub.size[1]) // 2))
    need = sizes_data()["min_master"]
    return out.resize((need, need), Image.LANCZOS) if full < need else out


def frame(master, size):
    return master.resize((size, size), Image.LANCZOS)


def write_ico(master, path, sizes, small=None, small_max=None):
    """Every frame its own Lanczos downsample; sizes <= small_max come from the simplified `small` picture if given."""
    sizes = sorted(set(int(s) for s in sizes if 1 <= int(s) <= 256))
    lim = small_max if small_max is not None else sizes_data()["small_variant_max"]
    frames = [frame(small if (small is not None and s <= lim) else master, s) for s in sizes]
    frames[-1].save(path, format="ICO", sizes=[(s, s) for s in sizes], append_images=frames[:-1])
    return sizes


# ---------------------------------------------------------------- checks
def _alpha(im):
    return np.asarray(im.getchannel("A")).astype(np.int16)


def check_corners(im, size_note="") -> list:
    lim = sizes_data()["corner_alpha_max"]
    a = _alpha(im)
    h, w = a.shape
    bad = [v for v in (a[0, 0], a[0, w - 1], a[h - 1, 0], a[h - 1, w - 1]) if v > lim]
    if bad:
        return [f"{size_note}corner pixels opaque (alpha {max(bad)}, must be <= {lim}): a solid background, not transparent"]
    return []


def check_fill(im, size_note="") -> list:
    need = sizes_data()["fill_min"]
    box = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    if not box:
        return [f"{size_note}empty picture"]
    share = max(box[2] - box[0], box[3] - box[1]) / im.size[0]
    if share < need:
        return [f"{size_note}subject fills {share:.0%} of the frame (need {need:.0%}): trim the empty margin"]
    return []


def check_halo(im, size_note="") -> list:
    """Dark or light fringe: semi-transparent edge pixels much darker/lighter than the subject next to them."""
    a = np.asarray(im).astype(np.float32)
    al = a[..., 3]
    edge = (al > 8) & (al < 247)
    solid = al >= 247
    if edge.sum() < 8 or solid.sum() < 8:
        return []
    lum = a[..., :3] @ np.array([0.299, 0.587, 0.114], np.float32)
    inner = float(np.median(lum[solid]))
    ring = float(np.median(lum[edge]))
    if inner > 70 and ring < 20:
        return [f"{size_note}dark fringe on the edge (edge luminance {ring:.0f} vs subject {inner:.0f})"]
    if inner < 185 and ring > 240:
        return [f"{size_note}light fringe on the edge (edge luminance {ring:.0f} vs subject {inner:.0f})"]
    return []


def edge_score(im) -> float:
    """How much of a silhouette a small frame keeps: edge energy of the frame over mid-grey. A blank square is 0."""
    flat = Image.new("RGBA", im.size, (128, 128, 128, 255))
    flat.alpha_composite(im.convert("RGBA"))
    g = np.asarray(flat.convert("L")).astype(np.float32)
    return float(np.abs(np.diff(g, axis=0)).mean() + np.abs(np.diff(g, axis=1)).mean())


def check_small(frames) -> list:
    need = sizes_data()["small_edge_min"]
    small = [im for s, im in frames if s <= 24]
    if not small:
        return []
    im = min(small, key=lambda x: x.size[0])
    sc = edge_score(im)
    if sc < need:
        return [f"{im.size[0]} px silhouette edge score {sc:.1f} (need {need}): use a simplified small variant"]
    return []


def check_distinct(frames) -> list:
    """A frame that is a plain nearest-neighbour copy of the next size up was not made by a Lanczos downsample."""
    out = []
    by = {s: im for s, im in frames}
    ss = sorted(by)
    for a, b in zip(ss, ss[1:]):
        near = np.asarray(by[b].resize(by[a].size, Image.NEAREST)).astype(np.int16)
        if np.abs(near - np.asarray(by[a]).astype(np.int16)).max() == 0:
            out.append(f"{a} px frame is a nearest-neighbour copy of the {b} px frame: every size must be its own Lanczos frame")
    return out


def check_file(path) -> list:
    """-> [problem]; [] = a crisp transparent icon. Every frame is checked."""
    frames = read_frames(path)
    out = []
    for s, im in frames:
        note = f"{s} px: "
        out += check_corners(im, note) + check_fill(im, note) + check_halo(im, note)
    out += check_small(frames) + (check_distinct(frames) if len(frames) > 1 else [])
    return out


def check_master(path) -> list:
    im = Image.open(path)
    out = [] if min(im.size) >= sizes_data()["min_master"] else [f"master is {im.size[0]} px: make it {sizes_data()['min_master']} px or more"]
    return out


def sizes_problems(path, target) -> list:
    """The frames of an .ico (target windows) or the PNG sizes in a folder must be exactly the target's set."""
    want = set(sizes_data()["windows_ico" if target == "windows" else "linux_hicolor"])
    if target == "windows":
        got = {s for s, _ in read_frames(path)}
    else:
        got = {Image.open(f).size[0] for f in Path(path).glob("*.png")}
    miss = sorted(want - got)
    return [f"missing sizes for {target}: {miss}"] if miss else []


def branding_required(folder) -> list:
    """The exact files a source tree's branding folder carries (read from the tree, never from memory)."""
    return sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob("*") if p.is_file())


def branding_problems(folder, required) -> list:
    """Run before the build: a missing required file fails here, not after hours of compiling."""
    have = {p.relative_to(folder).as_posix() for p in Path(folder).rglob("*")} if Path(folder).is_dir() else set()
    return [f"branding file missing: {n}" for n in required if n not in have]


# ---------------------------------------------------------------- the workflow
def make_set(picture, outdir, small_picture=None, solid_background=True, svg=None):
    """picture -> transparent, trimmed master; writes master.png and icon.ico (windows set). -> (paths, problems)."""
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    im = Image.open(picture).convert("RGBA")
    if solid_background:
        im = remove_background(im)
    master = trim(im)
    small = trim(remove_background(Image.open(small_picture).convert("RGBA"))) if small_picture else None
    mp = out / "master.png"
    master.save(mp)
    ico = out / "icon.ico"
    write_ico(master, ico, sizes_data()["windows_ico"], small=small)
    paths = {"master": mp, "ico": ico}
    paths.update(write_linux(master, out, small, svg))
    paths["icns"] = write_icns(master, out / "icon.icns")
    probs = check_master(mp) + check_file(ico) + sizes_problems(ico, "windows")
    probs += linux_problems(out) + icns_problems(paths["icns"])
    return paths, probs


def write_linux(master, outdir, small=None, svg=None) -> dict:
    """hicolor PNG per size (each its own Lanczos frame). The scalable SVG is written only when the user's master is
    a real SVG (copied as is); a PNG inside an SVG is not scalable, so otherwise it is left out."""
    d = sizes_data()
    out = {}
    for s in d["linux_hicolor"]:
        src = small if (small is not None and s <= d["small_variant_max"]) else master
        f = Path(outdir) / "hicolor" / f"{s}x{s}" / "apps" / "icon.png"
        f.parent.mkdir(parents=True, exist_ok=True)
        frame(src, s).save(f)
        out[f"png{s}"] = f
    if svg is not None and d.get("linux_scalable_svg"):
        dst = Path(outdir) / "hicolor" / "scalable" / "apps" / "icon.svg"
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(Path(svg).read_text(encoding="utf-8"), encoding="utf-8")
        out["svg"] = dst
    return out


def write_icns(master, path):
    """macOS .icns written here (Pillow's writer has no 16/32 at 1x): every entry its own Lanczos PNG frame."""
    import io
    import struct
    entries = sizes_data()["macos_icns"]
    cache, body = {}, b""
    for typ, px in entries.items():
        if px not in cache:
            buf = io.BytesIO()
            frame(master, px).save(buf, "PNG")
            cache[px] = buf.getvalue()
        body += typ.encode() + struct.pack(">I", 8 + len(cache[px])) + cache[px]
    Path(path).write_bytes(b"icns" + struct.pack(">I", 8 + len(body)) + body)
    return Path(path)


def linux_problems(outdir) -> list:
    out = []
    d = sizes_data()
    for s in d["linux_hicolor"]:
        f = Path(outdir) / "hicolor" / f"{s}x{s}" / "apps" / "icon.png"
        if not f.is_file():
            out.append(f"linux hicolor {s}x{s} missing")
        else:
            with Image.open(f) as im:
                if im.size != (s, s):
                    out.append(f"linux hicolor {s}x{s} has size {im.size}")
    svg = Path(outdir) / "hicolor" / "scalable" / "apps" / "icon.svg"
    if svg.is_file() and "<image" in svg.read_text(encoding="utf-8", errors="replace"):
        out.append("linux scalable svg is a picture in an svg, not a vector: write it only from a real svg master")
    return out


def icns_problems(path) -> list:
    """Read the container itself: every entry in sizes.yaml present, a PNG of exactly its size."""
    import struct
    try:
        data = Path(path).read_bytes()
    except OSError:
        return ["macos icns missing"]
    if data[:4] != b"icns":
        return ["macos icns is not an icns file"]
    got, i = {}, 8
    while i + 8 <= len(data):
        typ, ln = data[i:i + 4].decode("latin1"), struct.unpack(">I", data[i + 4:i + 8])[0]
        if ln < 8:
            break
        if data[i + 8:i + 12] == b"\x89PNG":
            w, h = struct.unpack(">II", data[i + 24:i + 32])
            got[typ] = (w, h)
        i += ln
    out = []
    for typ, px in sizes_data()["macos_icns"].items():
        if typ not in got:
            out.append(f"macos icns lacks {typ} ({px} px)")
        elif got[typ] != (px, px):
            out.append(f"macos icns {typ} is {got[typ]}, want {px} px")
    return out


def write_branding(master, source_folder, outdir, small=None) -> tuple:
    """In-app page images (e.g. Firefox about: logo): for every file of the project's branding folder, a file of the
    same name and pixel size made from the master. Square .png and .ico are made; the rest is named in `left`.
    -> (made names, left [(name, why)])"""
    out = Path(outdir) / "branding"
    out.mkdir(parents=True, exist_ok=True)
    made, left = [], []
    root = Path(source_folder)
    for f in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = f.relative_to(root)
        key = rel.as_posix()
        ext = f.suffix.lower()
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        try:
            if ext == ".png":
                with Image.open(f) as im:
                    w, h = im.size
                if w != h:
                    left.append((key, f"not square ({w}x{h}): needs your wordmark or text"))
                    continue
                frame(small if small is not None and w <= sizes_data()["small_variant_max"] else master, w).save(out / rel)
            elif ext == ".ico":
                sizes = [s for s, _ in read_frames(f)]
                write_ico(master, out / rel, sizes, small=small)
            else:
                left.append((key, f"{ext or 'no extension'} is not made from a picture"))
                continue
        except Exception as e:
            left.append((key, f"unreadable: {e}"))
            continue
        made.append(key)
    return made, left


def branding_check(source_folder, built_folder) -> list:
    """A project's own required files: the list is read from its source tree; run before the build."""
    return branding_problems(built_folder, branding_required(source_folder))


def repair_ico(src, dst):
    """Repair an icon with a solid background (psua.ico): the 256 frame is the master; rebuild every frame."""
    frames = read_frames(src)
    sizes = [s for s, _ in frames]
    big = max(frames, key=lambda f: f[0])[1]
    master = trim(remove_background(big))
    write_ico(master, dst, sizes, small=None)
    return check_file(dst)


def picture_plan(description_file, out_png, fallback=None, flames=None) -> dict:
    """The picture step: which image role makes the picture, from which whole description, and the offline fallback.
    A short or unfilled description is refused here, before any model is paid."""
    text = Path(description_file).read_text(encoding="utf-8")
    probs = description_problems(text)
    if probs:
        raise ValueError("description refused: " + "; ".join(probs))
    from ..lifecycle import roles
    role = roles.load().get("image") or {}
    return {"role": "image", "model": role.get("model"), "provider": role.get("provider"), "prompt": text,
            "background": role.get("background", "plain solid"), "out": str(out_png),
            "flames": list(flames) if flames else None,
            "fallback": (f"python {fallback} {Path(out_png).with_suffix('.svg')}"
                         + (f" {','.join(flames)}" if flames else "")) if fallback else None}



# ---------------------------------------------------------------- step 1: the user's own pictures first
PICTURE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".ico")
ASK = "Where are your pictures? Give a folder or one file (a logo, drawing, photo or old icon), for example: C:/Users/you/Pictures/mylogo.png"


def find_pictures(source) -> list:
    """Every picture under SOURCE (a file or a folder), biggest first. No model, no network, no account."""
    src = Path(source)
    if src.is_file():
        files = [src] if src.suffix.lower() in PICTURE_EXT else []
    elif src.is_dir():
        files = [p for p in src.rglob("*") if p.is_file() and p.suffix.lower() in PICTURE_EXT]
    else:
        files = []

    def area(p):
        try:
            with Image.open(p) as im:
                return im.size[0] * im.size[1]
        except Exception:
            return -1
    sized = [(area(p), p) for p in files]
    return [p for a, p in sorted(sized, key=lambda t: (-t[0], str(t[1]))) if a > 0]


def rasterise_svg(svg, out_png, size=1024):
    """SVG -> PNG master with whatever rasteriser is installed (no runtime compile). -> path, or None."""
    import shutil
    from fieldkit import proc as fkproc
    svg, out_png = str(svg), str(out_png)
    cargo_bin = str(Path.home() / ".cargo" / "bin")      # where `fieldkit emerge run resvg` puts it
    for exe, args in (("resvg", ["-w", str(size), "-h", str(size), svg, out_png]),
                      ("rsvg-convert", ["-w", str(size), "-h", str(size), "-o", out_png, svg]),
                      ("inkscape", [svg, "-w", str(size), "-h", str(size), "-o", out_png])):
        found = shutil.which(exe) or shutil.which(exe, path=cargo_bin)
        if found:
            try:
                fkproc.run([found, *args], check=True, capture_output=True, timeout=120)
                if Path(out_png).is_file():
                    return out_png
            except Exception:
                continue
    try:                                                  # last resort, only when already present
        import cairosvg
        cairosvg.svg2png(url=svg, write_to=out_png, output_width=size, output_height=size)
        return out_png
    except Exception:
        return None


RASTERISER_HINT = "Your picture is an SVG and no SVG rasteriser is built yet. Build it once: fieldkit emerge run resvg, then run this again."


def start(source, outdir, name="MyProgram", purpose="", words="", branding=None):
    """The one entry. SOURCE given and holding a picture -> straight to transparency, trim, sizes, checks.
    Otherwise OFFER an image model with the filled description template; never required, never hangs.
    -> dict(mode='own'|'offer', ...)"""
    pics = find_pictures(source) if source else []
    svg_note = []
    if not pics and source:
        sp = Path(source)
        svgs0 = sorted(sp.rglob("*.svg")) if sp.is_dir() else ([sp] if sp.is_file() and sp.suffix.lower() == ".svg" else [])
        if svgs0:
            Path(outdir).mkdir(parents=True, exist_ok=True)
            ras = rasterise_svg(svgs0[0], Path(outdir) / "svg-master.png")
            if ras:
                pics = [Path(ras)]
            else:
                return {"mode": "no-rasteriser", "ask": ASK, "say": RASTERISER_HINT, "picture": str(svgs0[0]), "problems": []}
    if pics:
        pic = pics[0]
        with Image.open(pic) as im:
            rgba = im.convert("RGBA")
        a = _alpha(rgba)
        solid = max(int(a[0, 0]), int(a[0, -1]), int(a[-1, 0]), int(a[-1, -1])) >= 250   # opaque corners = solid background
        svgs = sorted(Path(source).rglob("*.svg")) if Path(source).is_dir() else ([Path(source)] if str(source).lower().endswith(".svg") else [])
        svg = next((p for p in svgs if "<image" not in p.read_text(encoding="utf-8", errors="replace")), None)
        paths, probs = make_set(pic, outdir, solid_background=solid, svg=svg)
        notes = [] if svg else ["Scalable SVG left out: your master is not an SVG (a picture inside an SVG would not scale)."]
        res = {"mode": "own", "picture": str(pic), "found": len(pics), "paths": paths, "problems": probs, "notes": notes}
        if branding:
            made, left = write_branding(Image.open(Path(outdir) / "master.png"), branding, outdir)
            res["branding"] = {"made": made, "left": left}
            probs += branding_problems(Path(outdir) / "branding", branding_required(branding))
        return res
    return {"mode": "offer", "ask": ASK, "description": template(name, purpose, words),
            "say": "No picture found. An image model can draw one from the description below (optional). "
                   "No model reachable? Use the offline vector sketch; nothing here waits for a model.",
            "problems": []}
