"""List every icon group in a PE and save each one, so you can SEE them.

WHY
  Windows Explorer shows the icon group with the LOWEST id. Shortcuts created
  by the installer inherit that. So "the branding icon is embedded" is not the
  question - "which group is first" is.

  This project already got that wrong once in the other direction: .NET's
  ExtractAssociatedIcon returned a blue globe for firefox.exe, and byte-
  matching proved every gorilla image WAS embedded, so the globe was written
  off as a measurement artifact. It was not. The shell really does show that
  globe, because it is in a lower-numbered group than the gorilla.

  Byte-matching answers "is it in there". It cannot answer "which one wins".

  The PE resource directory is parsed by hand: EnumResourceNames through
  ctypes crashed the interpreter outright on a datafile-loaded module
  (_PyThreadState_Attach), and parsing needs no callbacks and no LoadLibrary.

USAGE
    python "working scripts/dump_pe_icons.py" <file.exe> --out DIR
"""
import argparse
import struct
import sys
from pathlib import Path

RT_ICON = 3
RT_GROUP_ICON = 14


def _sections_and_resdir(data):
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    if data[e_lfanew:e_lfanew + 4] != b"PE\0\0":
        raise ValueError("not a PE file")
    coff = e_lfanew + 4
    nsections, = struct.unpack_from("<H", data, coff + 2)
    opt_size, = struct.unpack_from("<H", data, coff + 16)
    opt = coff + 20
    magic, = struct.unpack_from("<H", data, opt)
    dd = opt + (96 if magic == 0x10B else 112)
    res_rva, _ = struct.unpack_from("<II", data, dd + 2 * 8)
    sec = opt + opt_size
    sections = []
    for i in range(nsections):
        off = sec + i * 40
        va, = struct.unpack_from("<I", data, off + 12)
        rawsz, = struct.unpack_from("<I", data, off + 16)
        rawptr, = struct.unpack_from("<I", data, off + 20)
        sections.append((va, rawsz, rawptr))
    return sections, res_rva


def _rva_to_off(sections, rva):
    for va, rawsz, rawptr in sections:
        if va <= rva < va + rawsz:
            return rawptr + (rva - va)
    return None


def _entries(data, base, off):
    nnamed, nid = struct.unpack_from("<HH", data, off + 12)
    out = []
    for i in range(nnamed + nid):
        e = off + 16 + i * 8
        name, child = struct.unpack_from("<II", data, e)
        out.append((name, child))
    return out


def resources(path):
    """{type: {id: bytes}} for RT_ICON and RT_GROUP_ICON."""
    data = Path(path).read_bytes()
    sections, res_rva = _sections_and_resdir(data)
    base = _rva_to_off(sections, res_rva)
    found = {RT_ICON: {}, RT_GROUP_ICON: {}}
    if base is None:
        return found
    for tname, tchild in _entries(data, base, base):
        if not (tchild & 0x80000000):
            continue
        t = tname & 0x7FFFFFFF
        if t not in found or (tname & 0x80000000):
            continue
        toff = base + (tchild & 0x7FFFFFFF)
        for nname, nchild in _entries(data, base, toff):
            if nname & 0x80000000:
                continue
            noff = base + (nchild & 0x7FFFFFFF)
            for _l, lchild in _entries(data, base, noff):
                if lchild & 0x80000000:
                    continue
                doff = base + lchild
                drva, dsize = struct.unpack_from("<II", data, doff)
                o = _rva_to_off(sections, drva)
                if o is not None:
                    found[t][nname] = data[o:o + dsize]
                break
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("exe")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    res = resources(args.exe)
    groups = res[RT_GROUP_ICON]
    icons = res[RT_ICON]

    print("%s" % args.exe)
    print("icon groups: %d, icon images: %d" % (len(groups), len(icons)))
    print("")
    print("Windows shows the LOWEST-numbered group:")
    made = []
    for gid in sorted(groups):
        blob = groups[gid]
        _r, _t, count = struct.unpack("<HHH", blob[:6])
        best, best_w = None, -1
        for i in range(count):
            o = 6 + i * 14
            bw, bh, _c, _rr, _pl, bc, size, iid = struct.unpack("<BBBBHHIH", blob[o:o + 14])
            w = bw or 256
            if w > best_w:
                best_w, best = w, (w, bh or 256, bc, size, iid)
        marker = "  <-- SHELL USES THIS" if gid == min(groups) else ""
        print("  group %-5s %d image(s), largest %dx%d%s"
              % (gid, count, best[0], best[1], marker))
        payload = icons.get(best[4])
        if not payload:
            continue
        ico = (struct.pack("<HHH", 0, 1, 1)
               + struct.pack("<BBBBHHII", best[0] if best[0] < 256 else 0,
                             best[1] if best[1] < 256 else 0, 0, 0, 1, best[2],
                             len(payload), 22) + payload)
        p = out / ("group_%s.ico" % gid)
        p.write_bytes(ico)
        made.append((gid, p))

    try:
        from PIL import Image, ImageDraw
        S = 96
        sheet = Image.new("RGB", (S * len(made), S + 22), (235, 235, 240))
        d = ImageDraw.Draw(sheet)
        for i, (gid, p) in enumerate(made):
            im = Image.open(p).convert("RGBA").resize((S, S), Image.LANCZOS)
            sheet.paste(im, (i * S, 0), im)
            d.text((i * S + 4, S + 5), "group %s" % gid, fill=(20, 20, 20))
        sp = out / "icon_groups.png"
        sheet.save(sp)
        print("")
        print("contact sheet: %s" % sp)
    except ImportError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
