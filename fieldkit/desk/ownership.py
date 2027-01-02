"""Windows ownership recovery for a selected file, directory, or drive."""
import argparse
import csv
import os
import re
import stat
import subprocess
from fieldkit import proc as fkproc
import sys
from contextlib import ExitStack
from pathlib import Path, PureWindowsPath

VERB = r"Software\Classes\{}\shell\Fieldkit.TakeOwnership"
DEVICE = re.compile(r"(?i)(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?")


def target_path(value, *, drive=False):
    path = PureWindowsPath(value)
    if not re.fullmatch(r"[A-Za-z]:", path.drive) or not path.is_absolute():
        raise ValueError("Select a file or directory on a local drive.")
    if drive != (len(path.parts) == 1):
        raise ValueError("Select a drive root, such as D:\\." if drive else
                         "Drive roots use the recursive take-drive action.")
    for part in path.parts[1:]:
        if (part == ".." or part.endswith((" ", ".")) or DEVICE.fullmatch(part)
                or any(ord(c) < 32 or c in '<>:"|?*' for c in part)):
            raise ValueError("Select a literal file or directory path.")
    return path


def _native():
    import ctypes as C
    from ctypes import wintypes as W

    def bind(dll, name, result, *params):
        api = getattr(C.WinDLL(dll, use_last_error=True), name)
        api.restype = result
        api.argtypes = params
        return api

    close = bind("kernel32", "CloseHandle", W.BOOL, W.HANDLE)
    local_free = bind("kernel32", "LocalFree", W.HLOCAL, W.HLOCAL)
    create = bind("kernel32", "CreateFileW", W.HANDLE, W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID,
                  W.DWORD, W.DWORD, W.HANDLE)
    attrs = bind("kernel32", "GetFileInformationByHandleEx", W.BOOL, W.HANDLE, C.c_int, W.LPVOID, W.DWORD)
    security = bind("advapi32", "GetSecurityInfo", W.DWORD, W.HANDLE, C.c_int, W.DWORD,
                    W.LPVOID, W.LPVOID, W.LPVOID, W.LPVOID, C.POINTER(W.LPVOID))
    sid_string = bind("advapi32", "ConvertSidToStringSidW", W.BOOL, W.LPVOID, C.POINTER(W.LPWSTR))
    as_string = bind("advapi32", "ConvertSecurityDescriptorToStringSecurityDescriptorW", W.BOOL,
                     W.LPVOID, W.DWORD, W.DWORD, C.POINTER(W.LPWSTR), W.LPVOID)
    system_dir = bind("kernel32", "GetSystemDirectoryW", W.UINT, W.LPWSTR, W.UINT)
    drive_type = bind("kernel32", "GetDriveTypeW", W.UINT, W.LPCWSTR)
    wait = bind("kernel32", "WaitForSingleObject", W.DWORD, W.HANDLE, W.DWORD)
    exit_code = bind("kernel32", "GetExitCodeProcess", W.BOOL, W.HANDLE, C.POINTER(W.DWORD))

    class Execute(C.Structure):
        _fields_ = [("cbSize", W.DWORD), ("fMask", W.ULONG), ("hwnd", W.HWND), ("lpVerb", W.LPCWSTR),
                    ("lpFile", W.LPCWSTR), ("lpParameters", W.LPCWSTR), ("lpDirectory", W.LPCWSTR),
                    ("nShow", C.c_int), ("hInstApp", W.HINSTANCE), ("lpIDList", W.LPVOID),
                    ("lpClass", W.LPCWSTR), ("hkeyClass", W.HKEY), ("dwHotKey", W.DWORD),
                    ("hIcon", W.HANDLE), ("hProcess", W.HANDLE)]

    execute = bind("shell32", "ShellExecuteExW", W.BOOL, C.POINTER(Execute))

    def lock(path, stack, *, selected=False):
        # Pin each directory before opening the next component. FILE_SHARE_READ excludes
        # renames and opens for file data writes. WRITE_OWNER and READ_CONTROL are metadata access.
        flags = 0x02000000 | 0x00200000  # BACKUP_SEMANTICS | OPEN_REPARSE_POINT
        handle = create(str(path), 0x20000 if selected else 0, 1, None, 3, flags, None)
        if handle == C.c_void_p(-1).value:
            raise C.WinError(C.get_last_error())
        stack.callback(close, handle)
        info = (W.DWORD * 2)()
        if not attrs(handle, 9, C.byref(info), C.sizeof(info)):  # FileAttributeTagInfo
            raise C.WinError(C.get_last_error())
        if info[0] & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Refusing a reparse point: {path}")
        return handle

    def descriptor(handle):
        sd = W.LPVOID()
        sid = W.LPVOID()
        error = security(handle, 1, 5, C.byref(sid), None, None, None, C.byref(sd))  # OWNER | DACL
        if error:
            raise C.WinError(error)
        try:
            owner = W.LPWSTR()
            if not sid_string(sid, C.byref(owner)):
                raise C.WinError(C.get_last_error())
            try:
                acl = W.LPWSTR()
                if not as_string(sd, 1, 4, C.byref(acl), None):
                    raise C.WinError(C.get_last_error())
                try:
                    return owner.value, acl.value
                finally:
                    local_free(C.cast(acl, W.HLOCAL))
            finally:
                local_free(C.cast(owner, W.HLOCAL))
        finally:
            local_free(sd)

    def elevate(exe, arguments, *, show=False):
        from fieldkit.core.adminask import may_ask_admin, refusal
        if not may_ask_admin():
            raise OSError(refusal("Take Ownership", "python -m fieldkit.desk.ownership take PATH"))
        request = Execute()
        request.cbSize = C.sizeof(request)
        request.fMask = 0x40 | 0x100 | 0x400  # NOCLOSEPROCESS | NOASYNC | FLAG_NO_UI
        request.lpVerb = "runas"
        request.lpFile = str(exe)
        request.lpParameters = subprocess.list2cmdline(arguments)
        request.lpDirectory = str(exe.parent)
        request.nShow = 1 if show else 0
        if not execute(C.byref(request)):
            raise C.WinError(C.get_last_error())
        if not request.hProcess:
            raise OSError("Windows returned no takeown process handle.")
        try:
            code = W.DWORD()
            if wait(request.hProcess, 0xFFFFFFFF) != 0 or not exit_code(request.hProcess, C.byref(code)):
                raise C.WinError(C.get_last_error())
            return code.value
        finally:
            close(request.hProcess)

    folder = C.create_unicode_buffer(32768)
    if not 0 < system_dir(folder, len(folder)) < len(folder):
        raise C.WinError(C.get_last_error())
    return Path(folder.value), drive_type, lock, descriptor, elevate


def _takeown_args(path, *, drive=False, recover_inaccessible=False):
    args = ["/f", str(path)]
    if drive:
        args.extend(["/r", "/skipsl", "/d", "Y" if recover_inaccessible else "N"])
    return args


def _confirm_drive(path, recover_inaccessible):
    from ctypes import windll

    detail = ("Windows may also replace permissions on directories it cannot list."
              if recover_inaccessible else "Windows skips directories it cannot list.")
    prompt = f"Take ownership recursively on the entire {path} drive?\n\n{detail}"
    return windll.user32.MessageBoxW(None, prompt, "Fieldkit Take Ownership",
                                    0x04 | 0x30 | 0x100) == 6  # Yes/No, warning, default No


CANCELLED = ("Take Ownership cancelled. You said no at the Windows prompt, so nothing was changed. "
             "Nothing was lost. To try again, right-click the folder and choose Take Ownership.")


def _plain_failure(exc):
    return (f"Take Ownership did not finish. {exc}\n\nNothing was lost, and nothing was changed that "
            "could not be checked. Next: right-click the folder and try again, or ask Zero.")


def take(value, *, drive=False, recover_inaccessible=False):
    target = target_path(value, drive=drive)
    system, drive_type, lock, descriptor, elevate = _native()
    if drive_type(target.anchor) not in (2, 3, 6):
        raise ValueError("Select a file or directory on a local drive.")
    user = fkproc.run([str(system / "whoami.exe"), "/user", "/fo", "csv", "/nh"],
                          capture_output=True, text=True, timeout=5, check=True)
    sid = next(csv.reader(user.stdout.splitlines()))[1]
    if not re.fullmatch(r"S-1-(?:\d+-)+\d+", sid):
        raise OSError("Could not verify the requesting user's SID.")
    path = Path(target)
    with ExitStack() as stack:
        for parent in reversed(path.parents):
            lock(parent, stack)
        handle = lock(path, stack, selected=True)
        if path.is_file() and path.lstat().st_nlink != 1:
            raise ValueError("Refusing a file with multiple hard links.")
        _, before_acl = descriptor(handle)
        args = _takeown_args(path, drive=drive, recover_inaccessible=recover_inaccessible)
        if code := elevate(system / "takeown.exe", args, show=drive):
            raise OSError(f"takeown exited {code}.")
        after_owner, after_acl = descriptor(handle)
        if after_acl != before_acl and not recover_inaccessible:
            raise OSError("Ownership action completed, but the discretionary ACL changed.")
        if after_owner != sid:
            raise OSError("Ownership action completed, but the owner did not match the requesting user's SID.")
    if drive:
        detail = ("Windows may have reset who can open folders it could not list." if recover_inaccessible else
                  "Folders Windows could not list were skipped.")
        return (f"The drive {path} is now yours. {detail} Nothing was lost. "
                "You can close this window.")
    return (f"This folder is now yours: {path}\n\nWho else may open it did not change. "
            "Nothing was lost.\nYou can close this window.")


def _windowless_python():
    """The python that opens no console (pythonw.exe beside python.exe), so Explorer shows only the dialog."""
    exe = Path(sys.executable).absolute()
    quiet = exe.with_name("pythonw.exe")
    return str(quiet if quiet.is_file() else exe)


def install_explorer():
    import winreg

    exe = _windowless_python()
    if any(c in exe for c in '"%\r\n'):
        raise ValueError("The Python executable path cannot be used in this Explorer verb.")
    verbs = [("*", False), ("Directory", False), ("Drive", False), ("Drive", True)]
    for item_type, recover in verbs:
        is_drive = item_type == "Drive"
        action = "take-drive" if is_drive else "take"
        # The final dot keeps the drive-root backslash from escaping the argument quote.
        argument = r"%1\." if is_drive else "%1"
        flags = "--explorer --recover-inaccessible" if recover else "--explorer"
        command = f'"{exe}" -I -m fieldkit ownership {action} {flags} "{argument}"'
        title = "Take Ownership of Drive..." if is_drive else "Take Ownership"
        key_name = VERB.format(item_type)
        if recover:
            key_name += ".RecoverAccess"
            title = "Take Ownership and Recover Drive Access..."
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_name) as key:
            for name, value in (("", title), ("HasLUAShield", ""), ("MultiSelectModel", "Single"),
                                ("NeverDefault", ""), ("NoWorkingDirectory", "")):
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_name + r"\command") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, command)
            if winreg.QueryValueEx(key, "")[0] != command:
                raise OSError("Explorer registration could not be verified.")
    return "Registered Fieldkit Take Ownership for files, folders and drives."


KEYS = [VERB.format(t) for t in ("*", "Directory", "Drive")] + [VERB.format("Drive") + ".RecoverAccess"]


def in_explorer():
    """Is every right-click entry there? (Windows only; elsewhere there is none.)"""
    if sys.platform != "win32":
        return False
    import winreg
    try:
        for name in KEYS:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, name + r"\command"))
    except OSError:
        return False
    return True


def uninstall_explorer():
    """Take the right-click entries out again."""
    import winreg
    gone = 0
    for name in KEYS:
        for key in (name + r"\command", name):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
                gone += 1
            except FileNotFoundError:
                pass
    return "Removed Fieldkit Take Ownership from the right-click menu." if gone else "Nothing to remove."


def _install_helper(paths, drives):
    """One UAC prompt (a person is there): write the allow-list, pin its hash, create the elevated task."""
    from . import ownership_helper as helper
    if not helper.interactive():
        print("Setting up the helper needs a person at the screen once; nothing was changed.", file=sys.stderr)
        return 3
    system = _native()[0]
    exe = Path(sys.executable).absolute()
    args = ["-I", "-m", "fieldkit", "ownership", "install-helper-elevated", *paths]
    for d in drives:
        args += ["--drive", d]
    code = _native()[4](exe, args, show=False)
    print("Helper installed." if code == 0 else f"Helper setup failed ({code}).")
    return 0 if code == 0 else 3


def _click(args):
    """The right-click is a person asking (core/adminask.py)."""
    return {"FIELDKIT_PERSON_CLICK": "1"} if getattr(args, "explorer", False) else {}


def main(argv=None):
    parser = argparse.ArgumentParser(prog="fieldkit ownership")
    sub = parser.add_subparsers(dest="action", required=True)
    single = sub.add_parser("take", help="request UAC and verify the owner and discretionary ACL")
    single.add_argument("path")
    single.add_argument("--explorer", action="store_true", help=argparse.SUPPRESS)
    drive = sub.add_parser("take-drive", help="request UAC and take ownership recursively on a local drive")
    drive.add_argument("path", help="absolute drive root such as D:/")
    drive.add_argument("--recover-inaccessible", action="store_true",
                       help="let Windows replace permissions on directories it cannot list")
    drive.add_argument("--explorer", action="store_true", help=argparse.SUPPRESS)
    helper = sub.add_parser("install-helper", help="one UAC prompt: approve a helper that takes ownership of listed folders unattended")
    helper.add_argument("paths", nargs="*", help="folders the helper may take ownership of")
    helper.add_argument("--drive", action="append", default=[], help="a drive root the helper may take recursively")
    run_q = sub.add_parser("run-queue", help="helper side: run the queued, allow-listed requests")
    run_q.add_argument("--pin", required=True)
    elev = sub.add_parser("install-helper-elevated", help=argparse.SUPPRESS)
    elev.add_argument("paths", nargs="*")
    elev.add_argument("--drive", action="append", default=[])
    sub.add_parser("install-explorer", help="register the current user's Take Ownership Explorer action")
    sub.add_parser("uninstall-explorer", help="take the Take Ownership entries out of the right-click menu again")
    args = parser.parse_args(argv)
    click = _click(args)
    before = {k: os.environ.get(k) for k in click}
    os.environ.update(click)
    try:
        return _run(args)
    finally:  # the click mark is for this request only
        for k, v in before.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def _helper_actions(args):
    """The actions the helper answers: an exit code, or None when the prompt route goes on."""
    if args.action in ("take", "take-drive"):
        from . import ownership_helper as helper
        drive = args.action == "take-drive"
        route, text = helper.request(args.path, drive=drive, recover=getattr(args, "recover_inaccessible", False))
        if route != "prompt":
            print(text)
            return 0
    if args.action == "install-helper":
        return _install_helper(args.paths, args.drive)
    if args.action == "install-helper-elevated":
        from . import ownership_helper as helper
        digest = helper.write_allow(args.paths, drives=args.drive)
        user = fkproc.run([str(_native()[0] / "whoami.exe")], capture_output=True, text=True, check=True).stdout.strip()
        return helper.create_task(digest, user)
    if args.action == "uninstall-explorer":
        print(uninstall_explorer())
        return 0
    if args.action == "run-queue":
        from . import ownership_helper as helper
        done, refused = helper.drain(take, pinned=args.pin)
        print(f"{len(done)} done, {len(refused)} refused.")
        return 3 if refused else 0
    return None


def _take_message(args):
    """The message of a take, a drive take or the Explorer install; None when the drive confirmation was cancelled."""
    if args.action == "take-drive":
        target = target_path(args.path, drive=True)
        if args.explorer and not _confirm_drive(target, args.recover_inaccessible):
            return None
        message = take(args.path, drive=True, recover_inaccessible=args.recover_inaccessible)
    elif args.action == "take":
        message = take(args.path)
    else:
        message = install_explorer()
    return message


def _run(args):
    if sys.platform != "win32":
        print("Take Ownership is available on Windows.")
        return 2
    code = 0
    try:
        done = _helper_actions(args)
        if done is not None:
            return done
        message = _take_message(args)
        if message is None:
            return 2
    except (OSError, ValueError, subprocess.SubprocessError, IndexError, StopIteration) as exc:
        cancelled = getattr(exc, "winerror", None) == 1223
        message, code = (CANCELLED, 2) if cancelled else (_plain_failure(exc), 3)
    if getattr(args, "explorer", False):
        from ctypes import windll

        windll.user32.MessageBoxW(None, message, "Fieldkit Take Ownership", 0x10 if code == 3 else 0x40)
    else:
        print(message, file=sys.stderr if code else sys.stdout)
    return code
