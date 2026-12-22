"""fieldkit kit NAME [args]: run one of the small stand-alone kits in fieldkit/kits.

  fieldkit kit                 list the kits and what each does
  fieldkit kit NAME --help     one kit's own options

NAME is the card id; the same program runs as `python -m fieldkit.kits.<module>`.
"""
import runpy
import sys

KITS = {
    "validate-json": "check that every JSON file in a folder parses",
    "validate-pwsh": "syntax-check every PowerShell script in a folder",
    "sweep-encoding": "find text files with broken characters",
    "preflight-backup": "is there a fresh backup of this file or folder?",
    "blast-radius": "replace a file only if the change is small",
    "duplicate-report": "find files with identical content",
    "citation-fixer": "turn local Microsoft Learn paths into real web addresses",
    "msdocs": "keep an offline copy of Microsoft Learn pages up to date",
    "prompt-audit": "what written instructions cost and where they contradict",
    "prompt-tokens": "count the tokens in a text or file",
    "tool-discipline-benchmark": "does a model use tools only when asked?",
    "markdir-ignore": "tell search tools to skip one folder, and prove it",
    "env-bootstrap": "list and install missing command-line tools",
    "nettriage": "why is the internet not working? (Windows)",
    "wifiradios": "which wifi radios are here and what each really is",
    "elevate": "run an admin script with one Yes from the person (Windows)",
    "gohang": "find the Go test package that hangs",
    "hdmi-harness": "diagnose and connect an HDMI TV (Windows)",
    "black-gorilla-theme": "a pure black, high-contrast desktop theme (Linux)",
    "agent-sandbox": "run an untrusted agent inside a locked-down folder",
    "firefox-scripts": "working scripts for Firefox patch sets, call logs and privacy audits",
    "windows-diagnostics": "read-only Windows 11 checks and citation verification",
    "fan-installer": "build and install helpers for the ThinkPad fan controller",
    "gpnh-bench": "network hub and hotspot bench tests",
}


def module(name):
    return "fieldkit.kits." + name.replace("-", "_")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv or argv[0] in ("list", "-h", "--help"):
        print((__doc__ or "").strip() + "\n")
        for name, text in KITS.items():
            print(f"  {name:<27} {text}")
        print("NEXT: fieldkit kit NAME --help")
        return 0
    if argv[0] not in KITS:
        from fieldkit.readable import err as _err
        _err(f"no kit named {argv[0]}\nNEXT: fieldkit kit list")
        return 2
    # in this process: a second process would lose a captured console on Windows and costs a start
    old = sys.argv
    sys.argv = [f"fieldkit kit {argv[0]}", *argv[1:]]
    try:
        runpy.run_module(module(argv[0]), run_name="__main__", alter_sys=False)
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
            return 1
        return e.code or 0
    finally:
        sys.argv = old
    return 0


if __name__ == "__main__":
    sys.exit(main())
