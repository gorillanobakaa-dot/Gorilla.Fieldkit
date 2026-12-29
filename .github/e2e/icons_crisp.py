"""e2e: the real entry point `fieldkit icons crisp` fails on a solid-background picture and passes the repaired icon."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

tmp = Path(tempfile.mkdtemp())
pic = tmp / "black.png"
im = Image.new("RGBA", (1024, 1024), (0, 0, 0, 255))
ImageDraw.Draw(im).ellipse((120, 120, 904, 904), fill=(200, 90, 20, 255))
im.save(pic)


def run(*a):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "icons", "crisp", *a], capture_output=True, text=True)
    print(r.stdout, r.stderr)
    return r.returncode


assert run("check", str(pic)) == 3, "a black-background picture must fail"
assert run("make", str(pic), "--out", str(tmp / "o")) == 0
assert run("check", str(tmp / "o" / "icon.ico")) == 0, "the transparent icon must pass"
print("PASS icons crisp e2e")
