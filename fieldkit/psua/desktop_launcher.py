"""OS-agnostic, user-agnostic click-to-start icon & native taskbar/Task-Manager launcher (Windows, macOS, Linux)."""

from __future__ import annotations

import os
import shutil
import stat
import sys
from pathlib import Path

from fieldkit import many, proc as fkproc
from typing import Any

from .icon_gen import generate_all_icons

# Native C# launcher compiled via built-in Windows .NET Framework csc.exe:
# - Embeds psua.ico in PE resources -> shows Gorilla icon in Explorer, Taskbar & Task Manager!
# - Launches in conhost.exe -> bypasses Windows 11 wt.exe black ">_" terminal icon!
# - Sends WM_SETICON (ICON_SMALL + ICON_BIG) to GetConsoleWindow() + AppUserModelID!
# - Sets UTF-8 console codepage (65001) so the Unicode Gorilla emoji (\U0001F98D) renders cleanly!
# - Preserves the real user's USERPROFILE across UAC RunAs elevation!
# - Uses Win32 Job Object (KILL_ON_JOB_CLOSE) so ending "Gorilla PSUA" in Task Manager closes Python cleanly!
WINDOWS_CSHARP_LAUNCHER = r"""using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Principal;

[assembly: AssemblyTitle("Gorilla PSUA - AI Plugin & Cost Manager")]
[assembly: AssemblyDescription("Gorilla PSUA - AI Plugin, Skill & Dollar Cost Manager")]
[assembly: AssemblyProduct("Gorilla PSUA")]
[assembly: AssemblyVersion("1.3.0.0")]

internal static class GorillaLauncher
{
    [DllImport("kernel32.dll")] private static extern IntPtr GetConsoleWindow();
    [DllImport("kernel32.dll")] private static extern IntPtr GetStdHandle(int nStdHandle);
    [DllImport("kernel32.dll")] private static extern bool SetConsoleOutputCP(uint wCodePageID);
    [DllImport("kernel32.dll")] private static extern bool SetConsoleCP(uint wCodePageID);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] private static extern bool SetCurrentConsoleFontEx(IntPtr hConsoleOutput, bool bMaximumWindow, ref CONSOLE_FONT_INFOEX lpConsoleCurrentFontEx);
    [DllImport("user32.dll")] private static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll", CharSet = CharSet.Auto)] private static extern IntPtr SendMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern IntPtr LoadImage(IntPtr hInst, IntPtr lpszName, uint uType, int cxDesired, int cyDesired, uint fuLoad);
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)] private static extern int SetCurrentProcessExplicitAppUserModelID(string AppID);

    [StructLayout(LayoutKind.Sequential)]
    private struct COORD { public short X; public short Y; }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct CONSOLE_FONT_INFOEX
    {
        public uint cbSize;
        public uint nFont;
        public COORD dwFontSize;
        public uint FontFamily;
        public uint FontWeight;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)]
        public string FaceName;
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] private static extern IntPtr CreateJobObject(IntPtr lpJobAttributes, string lpName);
    [DllImport("kernel32.dll")] private static extern bool SetInformationJobObject(IntPtr hJob, int JobObjectInfoClass, ref JOBOBJECT_EXTENDED_LIMIT_INFORMATION lpJobObjectInfo, uint cbJobObjectInfoLength);
    [DllImport("kernel32.dll")] private static extern bool AssignProcessToJobObject(IntPtr hJob, IntPtr hProcess);

    [StructLayout(LayoutKind.Sequential)]
    private struct JOBOBJECT_BASIC_LIMIT_INFORMATION
    {
        public long PerProcessUserTimeLimit;
        public long PerJobUserTimeLimit;
        public uint LimitFlags;
        public UIntPtr MinimumWorkingSetSize;
        public UIntPtr MaximumWorkingSetSize;
        public uint ActiveProcessLimit;
        public UIntPtr Affinity;
        public uint PriorityClass;
        public uint SchedulingClass;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct IO_COUNTERS
    {
        public ulong ReadOperationCount, WriteOperationCount, OtherOperationCount;
        public ulong ReadTransferCount, WriteTransferCount, OtherTransferCount;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    {
        public JOBOBJECT_BASIC_LIMIT_INFORMATION BasicLimitInformation;
        public IO_COUNTERS IoInfo;
        public UIntPtr ProcessMemoryLimit;
        public UIntPtr JobMemoryLimit;
        public UIntPtr PeakProcessMemoryUsed;
        public UIntPtr PeakJobMemoryUsed;
    }

    private const uint WM_SETICON = 0x0080;
    private const uint IMAGE_ICON = 1;
    private const uint LR_SHARED = 0x8000;
    private const uint JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000;

    private static bool IsAdmin()
    {
        try
        {
            using (WindowsIdentity id = WindowsIdentity.GetCurrent())
            {
                return new WindowsPrincipal(id).IsInRole(WindowsBuiltInRole.Administrator);
            }
        }
        catch { return false; }
    }

    private static string FindPython(string userHome)
    {
        string pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (string dir in pathEnv.Split(';'))
        {
            if (string.IsNullOrWhiteSpace(dir)) continue;
            try
            {
                string cand = Path.Combine(dir.Trim(), "python.exe");
                if (File.Exists(cand) && cand.IndexOf("WindowsApps", StringComparison.OrdinalIgnoreCase) < 0)
                    return cand;
            }
            catch { }
        }
        string[] roots = new string[]
        {
            Path.Combine(userHome, "scoop", "apps"),
            Path.Combine(userHome, "AppData", "Local", "Programs", "Python")
        };
        foreach (string r in roots)
        {
            if (!Directory.Exists(r)) continue;
            try
            {
                string[] found = Directory.GetFiles(r, "python.exe", SearchOption.AllDirectories);
                if (found.Length > 0) return found[0];
            }
            catch { }
        }
        return "python";
    }

    private static void ApplyWindowIcon()
    {
        try
        {
            SetCurrentProcessExplicitAppUserModelID("Gorilla.PSUA.PluginManager");
            IntPtr hwnd = GetConsoleWindow();
            if (hwnd != IntPtr.Zero)
            {
                // The Framework C# compiler assigns /win32icon group ID 32512.
                IntPtr module = Marshal.GetHINSTANCE(typeof(GorillaLauncher).Module);
                IntPtr group = new IntPtr(32512);
                IntPtr hSmall = LoadImage(module, group, IMAGE_ICON, 16, 16, LR_SHARED);
                IntPtr hBig = LoadImage(module, group, IMAGE_ICON, 48, 48, LR_SHARED);
                if (hSmall != IntPtr.Zero) SendMessage(hwnd, WM_SETICON, (IntPtr)0, hSmall);
                if (hBig != IntPtr.Zero) SendMessage(hwnd, WM_SETICON, (IntPtr)1, hBig);
            }
        }
        catch { }
    }

    private static IntPtr CreateKillOnCloseJob()
    {
        try
        {
            IntPtr hJob = CreateJobObject(IntPtr.Zero, null);
            JOBOBJECT_EXTENDED_LIMIT_INFORMATION info = new JOBOBJECT_EXTENDED_LIMIT_INFORMATION();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            SetInformationJobObject(hJob, 9, ref info, (uint)Marshal.SizeOf(typeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION)));
            return hJob;
        }
        catch { return IntPtr.Zero; }
    }

    public static int Main(string[] args)
    {
        string exePath = Assembly.GetExecutingAssembly().Location;
        string appDir = Path.GetDirectoryName(exePath) ?? Environment.CurrentDirectory;
        string userHome = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        bool inConhost = false;
        bool noElevate = true;

        for (int i = 0; i < args.Length; i++)
        {
            if (args[i] == "--in-conhost") inConhost = true;
            else if (args[i] == "--no-elevate") noElevate = true;
            else if (args[i] == "--elevate") noElevate = false;
            else if (args[i] == "--user-home" && i + 1 < args.Length) { userHome = args[i + 1]; i++; }
        }

        string conhost = Path.Combine(Environment.SystemDirectory, "conhost.exe");

        // Step 1: Elevate via UAC (if not already admin) AND launch inside conhost.exe so Windows 11
        // shows our dedicated Gorilla icon on the Taskbar & Task Manager instead of black Windows Terminal!
        if (!inConhost)
        {
            string innerArgs = "\"" + exePath + "\" --in-conhost --user-home \"" + userHome + "\"";
            if (!noElevate && !IsAdmin())
            {
                try
                {
                    ProcessStartInfo psiAdmin = new ProcessStartInfo
                    {
                        FileName = File.Exists(conhost) ? conhost : exePath,
                        Arguments = File.Exists(conhost) ? innerArgs : ("--in-conhost --user-home \"" + userHome + "\""),
                        WorkingDirectory = appDir,
                        UseShellExecute = true,
                        Verb = "runas"
                    };
                    Process.Start(psiAdmin);
                    return 0;
                }
                catch
                {
                    // UAC declined: fall back cleanly without Admin
                }
            }
            if (File.Exists(conhost))
            {
                ProcessStartInfo psiCon = new ProcessStartInfo
                {
                    FileName = conhost,
                    Arguments = innerArgs + " --no-elevate",
                    WorkingDirectory = appDir,
                    UseShellExecute = false
                };
                Process.Start(psiCon);
                return 0;
            }
        }

        // Step 2: Inside dedicated conhost console: set TrueType readable 22px font, Maximize window, Gorilla icon & UTF-8
        SetConsoleOutputCP(65001);
        SetConsoleCP(65001);
        Console.OutputEncoding = System.Text.Encoding.UTF8;
        Console.Title = "Gorilla PSUA - AI Plugin, Skill & Dollar Cost Manager";
        try
        {
            CONSOLE_FONT_INFOEX cfi = new CONSOLE_FONT_INFOEX();
            cfi.cbSize = (uint)Marshal.SizeOf(typeof(CONSOLE_FONT_INFOEX));
            cfi.dwFontSize = new COORD { X = 0, Y = 22 };
            cfi.FontFamily = 54; // FF_MODERN | TMPF_FIXED_PITCH | TMPF_TRUETYPE (unlocks Ctrl+Wheel & crisp large glyphs!)
            cfi.FontWeight = 500;
            cfi.FaceName = "Consolas";
            SetCurrentConsoleFontEx(GetStdHandle(-11), false, ref cfi);
        }
        catch { }
        try
        {
            IntPtr hwnd = GetConsoleWindow();
            if (hwnd != IntPtr.Zero) ShowWindow(hwnd, 3); // SW_MAXIMIZE so widescreen 2-column view is big & comfortable!
        }
        catch { }

        ApplyWindowIcon();

        string pyExe = FindPython(userHome);
        IntPtr job = CreateKillOnCloseJob();

        try
        {
            ProcessStartInfo psiPy = new ProcessStartInfo
            {
                FileName = pyExe,
                Arguments = "-B -m psua tui --user-home \"" + userHome + "\"",
                WorkingDirectory = appDir,
                UseShellExecute = false
            };
            psiPy.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            psiPy.EnvironmentVariables["PSUA_USER_HOME"] = userHome;

            using (Process p = Process.Start(psiPy))
            {
                if (job != IntPtr.Zero && p != null) AssignProcessToJobObject(job, p.Handle);
                if (p != null)
                {
                    p.WaitForExit();
                    return p.ExitCode;
                }
            }
        }
        catch (Exception ex)
        {
            Console.WriteLine("\n  \U0001F98D Gorilla PSUA needs Python 3.10+ installed: " + ex.Message);
            Console.WriteLine("  Download Python from https://www.python.org/downloads/ and check 'Add to PATH'.");
            Console.WriteLine("\n  Press Enter to close...");
            Console.ReadLine();
            return 1;
        }
        return 0;
    }
}
"""

WINDOWS_BAT_LAUNCHER = r"""@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>&1
title Gorilla PSUA - AI Plugin ^& Skill Manager

set "PSUA_DIR=%~dp0"
if "%PSUA_DIR:~-1%"=="\" set "PSUA_DIR=%PSUA_DIR:~0,-1%"

:: If Gorilla PSUA.exe exists, launch it so Taskbar & Task Manager display the Gorilla icon!
if exist "%PSUA_DIR%\Gorilla PSUA.exe" (
    start "" "%PSUA_DIR%\Gorilla PSUA.exe" --user-home "%USERPROFILE%"
    exit /b 0
)

cd /d "%PSUA_DIR%"
python -B -m psua tui --user-home "%USERPROFILE%"
"""

MACOS_COMMAND_LAUNCHER = """#!/usr/bin/env bash
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR" || exit 1
export PYTHONIOENCODING=utf-8

PY_CMD=""
for cand in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  if command -v "$cand" >/dev/null 2>&1; then
    PY_CMD="$cand"
    break
  fi
done

if [ -z "$PY_CMD" ]; then
  echo "  Gorilla PSUA needs Python 3.10+ installed on this Mac (https://www.python.org/downloads/)."
  read -r -p "Press Enter to close..."
  exit 1
fi

"$PY_CMD" -B -m psua tui
"""

MACOS_APP_EXECUTABLE = """#!/usr/bin/env bash
APP_CONTENTS="$(cd "$(dirname "$0")/.." && pwd)"
PORTABLE_ROOT="$(cd "$APP_CONTENTS/../.." && pwd)"
CMD_SCRIPT="$PORTABLE_ROOT/Start PSUA.command"

if [ ! -f "$CMD_SCRIPT" ] && [ -f "$HOME/.psua_portable_root" ]; then
  PORTABLE_ROOT="$(cat "$HOME/.psua_portable_root")"
  CMD_SCRIPT="$PORTABLE_ROOT/Start PSUA.command"
fi

osascript -e "tell application \\"Terminal\\"
  activate
  do script \\"bash '\\"$CMD_SCRIPT\\"'\\"
end tell"
"""

MACOS_INFO_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDisplayName</key>
  <string>Gorilla PSUA</string>
  <key>CFBundleExecutable</key>
  <string>PSUA</string>
  <key>CFBundleIconFile</key>
  <string>psua.icns</string>
  <key>CFBundleIdentifier</key>
  <string>org.gorilla.psua</string>
  <key>CFBundleName</key>
  <string>Gorilla PSUA</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>1.3.0</string>
</dict>
</plist>
"""

LINUX_SH_LAUNCHER = """#!/usr/bin/env bash
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR" || exit 1
export PYTHONIOENCODING=utf-8

if [ ! -t 0 ]; then
  for term in gnome-terminal konsole xfce4-terminal mate-terminal tilix kitty alacritty x-terminal-emulator xterm; do
    if command -v "$term" >/dev/null 2>&1; then
      case "$term" in
        gnome-terminal) exec "$term" --title="Gorilla PSUA" -- bash "$0" ;;
        konsole|xfce4-terminal|tilix|kitty|alacritty|xterm|x-terminal-emulator) exec "$term" -T "Gorilla PSUA" -e bash "$0" ;;
        mate-terminal) exec "$term" -t "Gorilla PSUA" -x bash "$0" ;;
      esac
    fi
  done
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "  Gorilla PSUA needs Python 3.10+ (sudo apt install python3)."
  read -r -p "Press Enter to close..."
  exit 1
fi

python3 -B -m psua tui
"""


def _write_lf(path: Path, text: str, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    if executable:
        try:
            path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        except Exception:
            pass


def _write_crlf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = text.replace("\r\n", "\n").replace("\n", "\r\n")
    path.write_bytes(normalized.encode("utf-8"))


def _windows_desktop() -> Path | None:
    """Read the per-user Desktop path without starting a console subprocess."""
    import ctypes as ct
    from ctypes import wintypes
    from uuid import UUID

    get_folder = ct.WinDLL("shell32").SHGetKnownFolderPath
    get_folder.argtypes = [ct.c_void_p, wintypes.DWORD, wintypes.HANDLE, ct.POINTER(ct.c_void_p)]
    get_folder.restype = ct.c_long
    free = ct.WinDLL("ole32").CoTaskMemFree
    free.argtypes = [ct.c_void_p]
    free.restype = None
    desktop_id = (ct.c_ubyte * 16).from_buffer_copy(UUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641").bytes_le)
    value = ct.c_void_p()
    try:
        if get_folder(ct.byref(desktop_id), 0, None, ct.byref(value)) == 0 and value:
            return Path(ct.wstring_at(value))
        return None
    finally:
        if value:
            free(value)


def _windows_desktop_dir(home: Path) -> Path | None:
    if home == Path.home().resolve():
        try:
            desktop = _windows_desktop()
            if desktop is not None and desktop.is_dir():
                return desktop
        except OSError:
            pass
    return next((cand for cand in (home / "OneDrive" / "Desktop", home / "Desktop") if cand.exists()), None)


def _linux_desktop_dir() -> Path | None:
    if not shutil.which("xdg-user-dir"):
        return None
    try:
        out = fkproc.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True).stdout.strip()
    except Exception:
        return None
    return Path(out) if out and Path(out).exists() else None


def resolve_desktop_dir(user_home: Path | None = None) -> Path:
    """Resolve the real Desktop directory across Windows (including OneDrive), macOS, and Linux."""
    home = (user_home or Path.home()).resolve()
    found = None
    if sys.platform == "win32":
        found = _windows_desktop_dir(home)
    elif sys.platform.startswith("linux"):
        found = _linux_desktop_dir()
    return found or home / "Desktop"


def _build_windows_native_exe(app_root: Path, ico_path: Path) -> str:
    """Compile Gorilla PSUA.exe using built-in Windows .NET Framework csc.exe so Taskbar & Task Manager show Gorilla icon."""
    if sys.platform != "win32":
        return ""
    csc_candidates = [
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe",
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET" / "Framework" / "v4.0.30319" / "csc.exe",
    ]
    csc = next((c for c in csc_candidates if c.exists()), None)
    if not csc:
        return ""

    cs_path = app_root / "assets" / "GorillaLauncher.cs"
    exe_path = app_root / "Gorilla PSUA.exe"
    _write_crlf(cs_path, WINDOWS_CSHARP_LAUNCHER)

    cmd = [
        str(csc),
        "/nologo",
        "/optimize+",
        "/target:exe",
        f"/win32icon:{ico_path}",
        f"/out:{exe_path}",
        str(cs_path),
    ]
    proc = fkproc.run(cmd, capture_output=True, text=True)
    if proc.returncode == 0 and exe_path.exists():
        return str(exe_path)
    return ""


def write_portable_launchers(app_root: Path) -> dict[str, Any]:
    """Generate crisp icons + native launchers for Windows (.exe + .bat), macOS (.app + .command), and Linux (.sh)."""
    assets = generate_all_icons(app_root / "assets")

    exe_path = app_root / "Gorilla PSUA.exe"
    win_exe = str(exe_path) if sys.platform == "win32" and exe_path.is_file() else ""
    win_bat = app_root / "Start PSUA.bat"
    _write_crlf(win_bat, WINDOWS_BAT_LAUNCHER)

    mac_cmd = app_root / "Start PSUA.command"
    _write_lf(mac_cmd, MACOS_COMMAND_LAUNCHER, executable=True)

    mac_app = app_root / "PSUA.app"
    _write_lf(mac_app / "Contents" / "Info.plist", MACOS_INFO_PLIST)
    _write_lf(mac_app / "Contents" / "MacOS" / "PSUA", MACOS_APP_EXECUTABLE, executable=True)
    (mac_app / "Contents" / "Resources").mkdir(parents=True, exist_ok=True)
    shutil.copy2(assets["icns"], mac_app / "Contents" / "Resources" / "psua.icns")

    lin_sh = app_root / "Start_PSUA.sh"
    _write_lf(lin_sh, LINUX_SH_LAUNCHER, executable=True)

    return {
        "assets": assets,
        "windows_exe": win_exe,
        "windows_launcher": str(win_bat),
        "macos_command": str(mac_cmd),
        "macos_app": str(mac_app),
        "linux_launcher": str(lin_sh),
    }


def _create_windows_shortcut(lnk_path: Path, target_path: Path, icon_path: Path, work_dir: Path) -> tuple[bool, str]:
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{str(lnk_path).replace(chr(39), chr(39)*2)}'); "
        f"$s.TargetPath = '{str(target_path).replace(chr(39), chr(39)*2)}'; "
        f"$s.WorkingDirectory = '{str(work_dir).replace(chr(39), chr(39)*2)}'; "
        f"$s.IconLocation = '{str(icon_path).replace(chr(39), chr(39)*2)},0'; "
        "$s.Description = 'Gorilla PSUA - AI Plugin, Skill & Dollar Cost Manager'; "
        "$s.Save()"
    )
    if sys.platform != "win32":
        return False, "A .lnk shortcut is made only on Windows"
    proc = fkproc.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script], capture_output=True, text=True)
    if proc.returncode == 0 and lnk_path.exists():
        return True, str(lnk_path)
    return False, proc.stderr.strip() or "Failed to create .lnk shortcut"


def _install_windows(app_root: Path, bundle: dict[str, Any], desktop: Path) -> list[str]:
    exe_str = bundle.get("windows_exe", "")
    target = Path(exe_str) if exe_str and Path(exe_str).exists() else Path(bundle["windows_launcher"])
    ico = Path(exe_str) if exe_str and Path(exe_str).exists() else Path(bundle["assets"]["ico"])
    wanted = [app_root / "Click Here - Start PSUA.lnk"]
    if desktop.exists():
        wanted.append(desktop / "PSUA - Gorilla Plugin Manager.lnk")
    made = [_create_windows_shortcut(lnk, target, ico, app_root) for lnk in wanted]
    return [msg for ok, msg in made if ok]


def _install_macos(app_root: Path, bundle: dict[str, Any], desktop: Path, home: Path) -> list[str]:
    (home / ".psua_portable_root").write_text(str(app_root), encoding="utf-8")
    if not desktop.exists():
        return []
    desk_app = desktop / "PSUA.app"
    if desk_app.exists():
        shutil.rmtree(desk_app, ignore_errors=True)
    shutil.copytree(bundle["macos_app"], desk_app)
    return [str(desk_app)]


def _install_linux(app_root: Path, bundle: dict[str, Any], desktop: Path, home: Path) -> list[str]:
    desktop_entry = (
        "[Desktop Entry]\n"
        "Version=1.0\n"
        "Type=Application\n"
        "Name=Gorilla PSUA - Plugin Manager\n"
        "Comment=Check, Backup, Pause or Recycle AI Plugins & View Dollar Costs\n"
        f'Exec="{bundle["linux_launcher"]}"\n'
        f"Icon={bundle['assets']['png']}\n"
        f"Path={app_root}\n"
        "Terminal=false\n"
        "StartupWMClass=GorillaPSUA\n"
        "Categories=Utility;Development;\n"
    )
    targets = [app_root / "PSUA.desktop"]
    if desktop.exists():
        targets.append(desktop / "PSUA.desktop")
    apps_dir = home / ".local" / "share" / "applications"
    if apps_dir.exists() or (home / ".local").exists():
        targets.append(apps_dir / "psua.desktop")
    for t in targets:
        _write_lf(t, desktop_entry, executable=True)
    if shutil.which("gio"):
        many.run([["gio", "set", str(t), "metadata::trusted", "true"] for t in targets])
    return [str(t) for t in targets]


def _install_shim(home: Path) -> str:
    """A `psua` command in ~/.local/bin that runs `fieldkit psua`; "" when that folder is missing or not writable."""
    local_bin = home / ".local" / "bin"
    if not (local_bin.exists() and os.access(local_bin, os.W_OK)):
        return ""
    if sys.platform == "win32":
        shim = local_bin / "psua.cmd"
        _write_crlf(shim, '@echo off\npython -m fieldkit psua %*\n')
    else:
        shim = local_bin / "psua"
        _write_lf(shim, '#!/usr/bin/env sh\nexec python3 -m fieldkit psua "$@"\n', executable=True)
    return str(shim)


def install_desktop_icon(app_root: Path, user_home: Path | None = None) -> dict[str, Any]:
    """Create portable launchers AND place a clickable Gorilla icon on the current user's Desktop & ~/.local/bin."""
    home = (user_home or Path.home()).resolve()
    bundle = write_portable_launchers(app_root)
    desktop = resolve_desktop_dir(home)
    if sys.platform == "win32":
        desktop_shortcuts = _install_windows(app_root, bundle, desktop)
    elif sys.platform == "darwin":
        desktop_shortcuts = _install_macos(app_root, bundle, desktop, home)
    else:
        desktop_shortcuts = _install_linux(app_root, bundle, desktop, home)
    shim_installed = _install_shim(home)

    return {
        "ok": True,
        "platform": sys.platform,
        "desktop_dir": str(desktop),
        "desktop_shortcuts": desktop_shortcuts,
        "cli_shim": shim_installed,
        **bundle,
    }
