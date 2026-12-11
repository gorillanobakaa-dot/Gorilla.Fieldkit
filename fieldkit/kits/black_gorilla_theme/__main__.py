"""Black Gorilla Theme: a pure black, high-contrast GTK theme (Linux). Runs the install.sh beside this file.

  python -m fieldkit.kits.black_gorilla_theme            apply (colours only)
  python -m fieldkit.kits.black_gorilla_theme --fonts    also set the desktop font
  python -m fieldkit.kits.black_gorilla_theme --check    what is applied (changes nothing)
  python -m fieldkit.kits.black_gorilla_theme --revert   undo everything
"""
from fieldkit import proc as fkproc
import os
import subprocess
import sys

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "install.sh")
OPTIONS = ("--fonts", "--check", "--revert", "--apply-once")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__.strip())
        return 0
    if len(argv) > 1 or (argv and argv[0] not in OPTIONS):
        print("unknown option; use one of: " + " ".join(OPTIONS), file=sys.stderr)
        return 2
    if not sys.platform.startswith("linux"):
        print("not-this-platform: the theme styles GTK desktops on Linux only")
        return 0
    return fkproc.run(["bash", SCRIPT, *argv]).returncode


if __name__ == "__main__":
    sys.exit(main())
