"""Ask the Windows shell what icon it resolves for a file, at a given size.

Not "what is embedded in the exe" - that has already been verified. This asks
SHDefExtractIconW, which is the path Explorer itself uses, so it accounts for
the .lnk indirection and the icon cache. Three separate checks today passed
while the user was looking at the wrong picture, so this measures the thing
that is actually on screen.
"""
import ctypes
import ctypes.wintypes as w
import sys
from pathlib import Path

shell32 = ctypes.WinDLL("shell32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

shell32.SHDefExtractIconW.argtypes = [w.LPCWSTR, ctypes.c_int, w.UINT,
                                      ctypes.POINTER(w.HICON),
                                      ctypes.POINTER(w.HICON), w.UINT]
shell32.SHDefExtractIconW.restype = ctypes.c_long


class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", w.BOOL), ("xHotspot", w.DWORD), ("yHotspot", w.DWORD),
                ("hbmMask", w.HBITMAP), ("hbmColor", w.HBITMAP)]


class BITMAP(ctypes.Structure):
    _fields_ = [("bmType", ctypes.c_long), ("bmWidth", ctypes.c_long),
                ("bmHeight", ctypes.c_long), ("bmWidthBytes", ctypes.c_long),
                ("bmPlanes", w.WORD), ("bmBitsPixel", w.WORD),
                ("bmBits", ctypes.c_void_p)]


def shell_icon(path, size, out_png):
    big = w.HICON()
    small = w.HICON()
    hr = shell32.SHDefExtractIconW(str(path), 0, 0,
                                   ctypes.byref(big), ctypes.byref(small),
                                   (size << 16) | size)
    if hr != 0 or not big:
        return None, "SHDefExtractIcon returned 0x%08x" % (hr & 0xFFFFFFFF)

    info = ICONINFO()
    if not user32.GetIconInfo(big, ctypes.byref(info)):
        return None, "GetIconInfo failed"

    bm = BITMAP()
    gdi32.GetObjectW(info.hbmColor, ctypes.sizeof(BITMAP), ctypes.byref(bm))
    W, H = bm.bmWidth, bm.bmHeight

    # Pull the colour bitmap as 32-bit BGRA.
    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", w.DWORD), ("biWidth", ctypes.c_long),
                    ("biHeight", ctypes.c_long), ("biPlanes", w.WORD),
                    ("biBitCount", w.WORD), ("biCompression", w.DWORD),
                    ("biSizeImage", w.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", w.DWORD),
                    ("biClrImportant", w.DWORD)]

    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth = W
    bi.biHeight = -H          # top-down
    bi.biPlanes = 1
    bi.biBitCount = 32
    bi.biCompression = 0

    hdc = user32.GetDC(None)
    buf = ctypes.create_string_buffer(W * H * 4)
    got = gdi32.GetDIBits(hdc, info.hbmColor, 0, H, buf, ctypes.byref(bi), 0)
    user32.ReleaseDC(None, hdc)
    if not got:
        return None, "GetDIBits failed"

    from PIL import Image
    im = Image.frombuffer("RGBA", (W, H), buf.raw, "raw", "BGRA", 0, 1)
    im.save(out_png)
    return (W, H), None


if __name__ == "__main__":
    target = sys.argv[1]
    size = int(sys.argv[2]) if len(sys.argv) > 2 else 256
    out = sys.argv[3]
    dims, err = shell_icon(target, size, out)
    if err:
        print("  FAILED: %s" % err)
        sys.exit(1)
    print("  shell resolved %s at %dx%d -> %s" % (Path(target).name, dims[0], dims[1], out))
