"""env-bootstrap: which common command-line tools are missing on this Windows computer, and install them with winget.

  python -m fieldkit.kits.env_bootstrap           list what is present and missing (changes nothing)
  python -m fieldkit.kits.env_bootstrap --apply   install the missing ones with winget (pip for the Python one)

winget downloads from Microsoft's package source: Microsoft learns which packages this computer asks for.
Exit codes: 0 nothing missing (or all installed), 1 an install failed, 3 something is missing.
"""
import argparse
import shutil
import sys

from fieldkit import proc as fkproc

# command -> winget id
WINGET_TOOLS = {
    "fd": "sharkdp.fd", "rg": "BurntSushi.ripgrep.MSVC", "eza": "eza-community.eza", "wget": "JernejSimoncic.Wget",
    "curl": "cURL.cURL", "pandoc": "JohnMacFarlane.Pandoc", "tesseract": "UB-Mannheim.TesseractOCR",
    "magick": "ImageMagick.ImageMagick", "ffmpeg": "Gyan.FFmpeg", "7z": "7zip.7zip", "jq": "jqlang.jq",
    "fzf": "junegunn.fzf",
}
# command -> pip package
PIP_TOOLS = {"oiiotool": "OpenImageIO"}


def missing(which=shutil.which):
    return [(c, "winget", p) for c, p in WINGET_TOOLS.items() if not which(c)] + \
           [(c, "pip", p) for c, p in PIP_TOOLS.items() if not which(c)]


def command(manager, package):
    if manager == "winget":
        return ["winget", "install", "--id", package, "--exact", "--accept-source-agreements",
                "--accept-package-agreements", "--disable-interactivity"]
    return [sys.executable, "-m", "pip", "install", package]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="install the missing tools (without it: only list)")
    a = ap.parse_args(argv)
    todo = missing()
    total = len(WINGET_TOOLS) + len(PIP_TOOLS)
    print(f"{total - len(todo)} of {total} tools present")
    for cmd, manager, package in todo:
        print(f"  missing {cmd}  ({manager}: {package})")
    if not todo:
        return 0
    if not a.apply:
        print("NEXT: python -m fieldkit.kits.env_bootstrap --apply")
        return 3
    if sys.platform != "win32":
        print("not-this-platform: winget installs on Windows only")
        return 0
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
