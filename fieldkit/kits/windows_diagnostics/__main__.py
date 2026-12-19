"""Windows read-only diagnostics: read-only Windows 11 checks and citation verification (change nothing).

  fieldkit kit windows-diagnostics                  list the scripts
  fieldkit kit windows-diagnostics SCRIPT [args]    run one
"""
import os
import sys

from fieldkit.kits import scriptdir

def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    return scriptdir.main(os.path.dirname(os.path.abspath(__file__)), argv, __doc__)

if __name__ == "__main__":
    sys.exit(main())
