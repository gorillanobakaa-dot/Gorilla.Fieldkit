"""HDMI Harness entry: python -m fieldkit.kits.hdmi_harness [COMMAND]. Windows display drivers; `doctor` runs anywhere."""
import sys


def _bare(cmd):
    """doctor and setup must work before the optional Python packages are installed."""
    from fieldkit.kits.hdmi_harness import env
    if cmd == "doctor":
        ok = env.print_scan(env.scan())
        print("\nREADY" if ok else "\nMISSING REQUIRED ITEMS - run setup to install them")
    else:
        ok = env.setup()
        print("\nSETUP OK" if ok else "\nSETUP INCOMPLETE")
    return 0 if ok else 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    for s in (sys.stdout, sys.stderr):
        if s is not None and hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    if argv[:1] in (["-h"], ["--help"]):
        print("usage: python -m fieldkit.kits.hdmi_harness [doctor|setup|status|diag|test|connect|...]\n"
              "No command opens the menu. Windows 10/11 controls the display; elsewhere only `doctor` runs.")
        return 0
    args = [a for a in argv if not a.startswith("--")]
    if args[:1] == ["doctor"] or (args[:1] == ["setup"] and sys.platform == "win32"):
        return _bare(args[0])
    if sys.platform != "win32":
        print("HDMI Harness controls Windows display drivers (Windows 10/11 only). Here you can run: doctor")
        return 2
    from fieldkit.kits.hdmi_harness.cli import main as cli_main
    return cli_main(argv) or 0


if __name__ == "__main__":
    sys.exit(main())
