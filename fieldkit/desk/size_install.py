"""Install the two already-built Gorilla Size executables for the current user."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
from fieldkit import proc as fkproc
import sys


RECYCLE_BIN_VERB = (
    r"Software\Classes\CLSID\{645FF040-5081-101B-9F08-00AA002F954E}"
    r"\shell\Fieldkit.GorillaTrash"
)


def path_has(directory, value):
    wanted = os.path.normcase(os.path.normpath(str(directory)))
    return any(os.path.normcase(os.path.normpath(os.path.expandvars(entry.strip('"')))) == wanted
               for entry in value.split(os.pathsep) if entry)


def places():
    """-> (the folder on the PATH, the folder that holds the two programs, their ending) for this person."""
    if sys.platform == "win32":
        bindir = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Fieldkit" / "bin"
        return bindir, bindir, ".exe"
    return Path.home() / ".local" / "bin", Path.home() / ".local" / "share" / "fieldkit" / "gorilla-size", ""


NAMES = ("gorilla-size", "gorilla-trash")


def integrated():
    """Both programs are in their place and, on Windows, the Recycle Bin has its entry."""
    bindir, _payload, suffix = places()
    if not all((bindir / f"{n}{suffix}").is_file() for n in NAMES):
        return False
    if sys.platform != "win32":
        return True
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RECYCLE_BIN_VERB + r"\command") as key:
            return bool(winreg.QueryValueEx(key, "")[0])
    except OSError:
        return False


def _forget_windows(bindir):
    """The Recycle Bin entry goes, and our folder leaves the person's PATH; every other entry of it stays as written."""
    import winreg
    for name in (RECYCLE_BIN_VERB + r"\command", RECYCLE_BIN_VERB):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, name)
        except FileNotFoundError:
            pass
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        try:
            current, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            return
        kept = os.pathsep.join(e for e in current.split(os.pathsep) if not path_has(bindir, e))
        if kept != current:
            winreg.SetValueEx(key, "Path", 0, kind, kept)


def remove():
    """Take the two programs, their PATH entry and the Recycle Bin entry out again. -> the files removed"""
    bindir, payload, suffix = places()
    gone = []
    for name in NAMES:
        for path in dict.fromkeys((bindir / f"{name}{suffix}", payload / f"{name}{suffix}")):
            ours = path.parent == payload or (path.is_symlink() and path.readlink() == payload / path.name)
            if ours and os.path.lexists(path):
                path.unlink()
                gone.append(str(path))
    if sys.platform == "win32":
        _forget_windows(bindir)
    elif payload != bindir:
        _drop_empty(payload, payload.parent)
    return gone


def _drop_empty(*folders):
    for folder in folders:
        try:
            folder.rmdir()                              # only an empty folder goes
        except OSError:
            return


def install_windows(bindir, trash):
    import ctypes
    from ctypes import wintypes
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        try:
            current, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            current, kind = "", winreg.REG_EXPAND_SZ
        if kind not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
            raise OSError("the current user's Path is not a string")
        if not path_has(bindir, current):
            updated = f"{current};{bindir}" if current else str(bindir)
            winreg.SetValueEx(key, "Path", 0, kind, updated)
        saved, _ = winreg.QueryValueEx(key, "Path")
        if not path_has(bindir, saved):
            raise OSError("the current user's Path did not retain the new directory")

    command = f'"{trash}" empty'
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RECYCLE_BIN_VERB) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "Empty with Gorilla Trash...")
        winreg.SetValueEx(key, "Icon", 0, winreg.REG_SZ, str(trash))
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RECYCLE_BIN_VERB + r"\command") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, command)
        if winreg.QueryValueEx(key, "")[0] != command:
            raise OSError("the Recycle Bin menu command did not persist")

    notify = ctypes.windll.user32.SendMessageTimeoutW
    notify.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPCWSTR,
                       wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    notify.restype = wintypes.LPARAM
    notify(0xFFFF, 0x001A, 0, "Environment", 0x0002, 1000, ctypes.byref(ctypes.c_size_t()))


def command(argv, default_source):
    """`fieldkit size integrate`: with --remove both programs and the Recycle Bin entry go again, else they are installed."""
    if "--remove" in argv and sys.platform in ("win32", "linux"):
        print("removed: " + (", ".join(remove()) or "nothing was there"))
        return 0
    return main(argv, default_source)


def main(argv, default_source):
    parser = argparse.ArgumentParser(prog="fieldkit size integrate")
    parser.add_argument("--from-dir", type=Path, default=default_source,
                        help="directory containing both already-built native programs")
    parser.add_argument("--skip-preflight", action="store_true",
                        help="skip the read-only installer preflight check")
    args = parser.parse_args(argv)
    if sys.platform not in ("win32", "linux"):
        print("Gorilla Size integration supports Windows and Linux", file=sys.stderr)
        return 2

    if not args.skip_preflight:
        from . import install_preflight
        preflight = install_preflight.run_preflight()
        if preflight.get("status") == "service_discovery_failed":
            print(install_preflight.format_report(preflight), file=sys.stderr)
            return 3

    windows = sys.platform == "win32"
    suffix = ".exe" if windows else ""
    home = Path.home()
    if windows and not os.environ.get("LOCALAPPDATA"):
        print("LOCALAPPDATA is missing", file=sys.stderr)
        return 1
    bindir = Path(os.environ["LOCALAPPDATA"]) / "Fieldkit" / "bin" if windows else home / ".local" / "bin"
    payload_dir = bindir if windows else home / ".local" / "share" / "fieldkit" / "gorilla-size"
    sources = [args.from_dir.resolve() / f"{name}{suffix}" for name in ("gorilla-size", "gorilla-trash")]
    for binary, flag in zip(sources, ("--version", "--help")):
        try:
            result = fkproc.run([str(binary), flag], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"Cannot open {binary}: {exc}", file=sys.stderr)
            return 1
        if result.returncode or not result.stdout.startswith(binary.stem + " "):
            print(f"Unexpected {flag} output from {binary}", file=sys.stderr)
            return 1

    try:
        if not windows:
            for binary in sources:
                link = bindir / binary.name
                if os.path.lexists(link) and not (link.is_symlink() and link.readlink() == payload_dir / binary.name):
                    raise OSError(f"{link} already exists. Move it aside before integrating.")
        payload_dir.mkdir(parents=True, exist_ok=True)
        for binary in sources:
            dest = payload_dir / binary.name
            if dest.is_symlink():
                raise OSError(f"Refusing to replace a symlink at {dest}")
            if binary != dest:
                staging = dest.with_name(dest.name + ".fieldkit-new")
                if staging.is_symlink():
                    raise OSError(f"Refusing to write through a symlink at {staging}")
                shutil.copy2(binary, staging)
                staging.replace(dest)
        if windows:
            install_windows(bindir, bindir / sources[1].name)
        else:
            bindir.mkdir(parents=True, exist_ok=True)
            for binary in sources:
                link = bindir / binary.name
                if not link.is_symlink():
                    link.symlink_to(payload_dir / binary.name)
    except OSError as exc:
        print(f"Gorilla Size integration: {exc}", file=sys.stderr)
        return 1

    print(f"Installed gorilla-size and gorilla-trash in {bindir}")
    if windows:
        print("Registered the current user's Recycle Bin menu. Open a fresh terminal from Explorer.")
    elif not path_has(bindir, os.environ.get("PATH", "")):
        print(f"Add {bindir} to your shell's PATH if it is still missing after logging in again.")
    return 0
