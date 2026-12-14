"""env-bootstrap: which common command-line tools are missing on this computer, and install them.

  python -m fieldkit.kits.env_bootstrap           list what is present and missing (changes nothing)
  python -m fieldkit.kits.env_bootstrap --apply   install the missing ones (winget and pip on Windows, apt on Linux)

Whoever runs the package source (Microsoft for winget, your distribution's mirror for apt) learns which packages
this computer asks for. On Linux it never waits for a password: without passwordless sudo it fails and prints the
command.
Exit codes: 0 nothing missing (or all installed), 1 an install failed, 3 something is missing.
"""
import argparse
import shutil
import sys

from fieldkit import proc as fkproc
from fieldkit.core import nowindow

# command -> winget id
WINGET_TOOLS = {
    "fd": "sharkdp.fd", "rg": "BurntSushi.ripgrep.MSVC", "eza": "eza-community.eza", "wget": "JernejSimoncic.Wget",
    "curl": "cURL.cURL", "pandoc": "JohnMacFarlane.Pandoc", "tesseract": "UB-Mannheim.TesseractOCR",
    "magick": "ImageMagick.ImageMagick", "ffmpeg": "Gyan.FFmpeg", "7z": "7zip.7zip", "jq": "jqlang.jq",
    "fzf": "junegunn.fzf",
}
# command -> pip package
PIP_TOOLS = {"oiiotool": "OpenImageIO"}


# command -> apt package (Linux)
APT_TOOLS = {
    "fd": "fd-find", "rg": "ripgrep", "eza": "eza", "wget": "wget", "curl": "curl", "pandoc": "pandoc",
    "tesseract": "tesseract-ocr", "magick": "imagemagick", "ffmpeg": "ffmpeg", "7z": "p7zip-full", "jq": "jq",
    "fzf": "fzf", "oiiotool": "openimageio-tools",
}
# Debian installs some of them under another command name
OTHER_NAMES = {"fd": "fdfind", "magick": "convert", "7z": "7zz"}


def wanted():
    if sys.platform == "win32":
        return [(c, "winget", p) for c, p in WINGET_TOOLS.items()] + [(c, "pip", p) for c, p in PIP_TOOLS.items()]
    return [(c, "apt", p) for c, p in APT_TOOLS.items()]


def missing(which=shutil.which):
    return [t for t in wanted() if not (which(t[0]) or (t[1] == "apt" and which(OTHER_NAMES.get(t[0], t[0]))))]


def command(manager, package):
    if manager == "winget":
        return ["winget", "install", "--id", package, "--exact", "--accept-source-agreements",
                "--accept-package-agreements", "--disable-interactivity"]
    return nowindow.pip("install", package)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="install the missing tools (without it: only list)")
    a = ap.parse_args(argv)
    todo = missing()
    total = len(wanted())
    print(f"{total - len(todo)} of {total} tools present")
    for cmd, manager, package in todo:
        print(f"  missing {cmd}  ({manager}: {package})")
    if not todo:
        return 0
    if not a.apply:
        print("NEXT: python -m fieldkit.kits.env_bootstrap --apply")
        return 3
    if sys.platform != "win32":
        cmd = ["sudo", "-n", "apt-get", "install", "-y", *(p for _, _, p in todo)]
        try:
            code = fkproc.run(cmd).returncode
        except OSError:
            code = 1
        print("failed; run it yourself: " + " ".join(cmd[:1] + cmd[2:]) if code else "all installed")
        return 1 if code else 0
    failed = []
    for cmd, manager, package in todo:
        try:
            if fkproc.run(command(manager, package)).returncode:
                failed.append(cmd)
        except OSError:
            failed.append(cmd)
    print("failed: " + ", ".join(failed) if failed else "all installed; open a new terminal so PATH is read again")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
