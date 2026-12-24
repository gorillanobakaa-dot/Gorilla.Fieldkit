"""Screenshot the browser CHROME, and iterate on chrome CSS without rebuilding.

WHY THIS EXISTS
  `firefox -headless -screenshot` captures the CONTENT area only. It cannot
  show the toolbar, tab strip, menus or sidebar - which is exactly where a
  chrome theme goes wrong. Three separate "everything is invisible" defects
  shipped in this project, and no headless screenshot could have revealed any
  of them.

  So: launch the real GUI, capture the desktop, and look.

THE ITERATION TRICK
  The Gorilla chrome theme lives in master-redirect.css INSIDE omni.ja, so
  changing it normally means rebuild + repackage + reinstall - minutes per
  attempt, which is no way to debug CSS.

  userChrome.css is applied AFTER omni.ja's stylesheets and can therefore
  override them, given equal specificity and !important. So a candidate fix
  is tested in a throwaway profile in seconds, and only the fix that works
  gets baked into master-redirect.css and rebuilt once.

  Requires toolkit.legacyUserProfileCustomizations.stylesheets = true, which
  this script writes into the test profile's user.js.

  NOTE the limit: userChrome.css can ADD and OVERRIDE declarations, but it
  cannot REMOVE one. The root-cause fix for the invisible chrome was to stop
  blacking a token, and that could only be tested by rebuilding. Use this loop
  to find WHICH declaration matters, then rebuild once to change it.

WHY --click EXISTS
  Two rounds of invisible-foreground bugs were found by screenshotting the
  toolbar. The third was in the app menu - a popup that only exists once you
  click the hamburger, and which renders OUTSIDE #navigator-toolbox, so the
  toolbar fix never reached it. A screenshot of a closed menu proves nothing
  about an open one.

USAGE
    python "working scripts/capture_chrome.py" --out shot.png
    python "working scripts/capture_chrome.py" --out shot.png --css fix.css
    python "working scripts/capture_chrome.py" --out shot.png --url about:newtab
    python "working scripts/capture_chrome.py" --out shot.png --click hamburger
    python "working scripts/capture_chrome.py" --out shot.png --click 1888,68

Written 2026-09-09, debugging the FF154-era theme against FF155.
"""
from fieldkit import proc as fkproc
import argparse
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_EXE = r"C:\Program Files\Gorilla Unleashed\firefox.exe"

USER_JS = """\
user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.startup.homepage_override.mstone", "ignore");
user_pref("datareporting.policy.firstRunURL", "");
user_pref("browser.aboutwelcome.enabled", false);
user_pref("browser.startup.firstrunSkipsHomepage", true);
user_pref("trailhead.firstrun.didSeeAboutWelcome", true);
"""

# Kept as a raw string. An earlier version built this with "\n" inside a
# non-raw Python literal written by a patch script; the escapes were expanded
# at write time and the resulting file did not parse. If you edit this, keep
# it raw and keep the PowerShell on its own lines.
_WIN_API = r"""
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class W {
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint x, uint y, uint d, IntPtr e);
}
'@
$mine = @(Get-CimInstance Win32_Process -Filter "Name='firefox.exe'" |
          Where-Object { $_.CommandLine -and $_.CommandLine.Contains('PROFILE') } | ForEach-Object ProcessId)
$p = Get-Process -Id $mine -ErrorAction SilentlyContinue |
     Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
if (-not $p) { Write-Output "NOWINDOW"; exit }
[W]::ShowWindow($p.MainWindowHandle, 3) | Out-Null
[W]::SetForegroundWindow($p.MainWindowHandle) | Out-Null
Start-Sleep -Milliseconds 1200
"""

_CLICK = r"""
[W]::SetCursorPos($cx, $cy) | Out-Null
Start-Sleep -Milliseconds 400
[W]::mouse_event(0x0002, 0, 0, 0, [IntPtr]::Zero)
[W]::mouse_event(0x0004, 0, 0, 0, [IntPtr]::Zero)
Start-Sleep -Milliseconds 1600
"""


def maximize_and_click(click_spec, prof):
    """Maximize the browser window, then optionally click a point in it.

    click_spec is "hamburger" or "X,Y" in screen pixels. The window is
    maximized first so "hamburger" lands at a deterministic position rather
    than wherever the window happened to open. Only the browser started with
    the profile `prof` is touched, never a window of the person's own.
    """
    if sys.platform != "win32":
        return ['not-this-platform']
    ps = _WIN_API.replace("PROFILE", str(prof).replace("'", "''"))
    if click_spec == "hamburger":
        ps += ("$b = [System.Windows.Forms.SystemInformation]::VirtualScreen\n"
               "$cx = $b.Width - 32\n"
               "$cy = 68\n") + _CLICK
    elif click_spec:
        x, y = [int(v) for v in click_spec.split(",")]
        ps += "$cx = %d\n$cy = %d\n" % (x, y) + _CLICK
    ps += '\nWrite-Output "OK"\n'

    r = fkproc.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, text=True)
    return (r.stdout or r.stderr or "").strip().splitlines()[-1:] or ["?"]


def capture_screen(out):
    """Full-desktop PNG via .NET, so we see the window as the user does."""
    if sys.platform != "win32":
        return False
    ps = r"""
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
$b = [System.Windows.Forms.SystemInformation]::VirtualScreen
$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
$bmp.Save('%s', [System.Drawing.Imaging.ImageFormat]::Png)
$g.Dispose(); $bmp.Dispose()
""" % str(out).replace("\\", "\\\\")
    r = fkproc.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, text=True)
    return r.returncode == 0


def main():
    if sys.platform != "win32":
        print("not-this-platform: this step needs Windows")
        return 1
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", default=DEFAULT_EXE)
    ap.add_argument("--out", required=True, help="PNG to write")
    ap.add_argument("--css", help="userChrome.css to test (optional)")
    ap.add_argument("--url", default="about:blank")
    ap.add_argument("--settle", type=float, default=9.0,
                    help="seconds to wait for the window to paint")
    ap.add_argument("--click",
                    help='after launch, maximize and click: "hamburger" or "X,Y"')
    ap.add_argument("--keep-open", action="store_true")
    ap.add_argument("--profile", help="reuse this profile instead of a fresh one")
    args = ap.parse_args()

    exe = Path(args.exe)
    if not exe.is_file():
        print("no browser at %s" % exe)
        return 1

    if args.profile:
        prof = Path(args.profile)
    else:
        prof = (Path(os.environ.get("TEMP", "."))
                / ("chromeshot_%d" % random.randrange(1 << 30)))
    prof.mkdir(parents=True, exist_ok=True)

    (prof / "user.js").write_text(USER_JS, encoding="utf-8", newline="\n")

    chromedir = prof / "chrome"
    chromedir.mkdir(exist_ok=True)
    target = chromedir / "userChrome.css"
    if args.css:
        shutil.copyfile(args.css, target)
        print("userChrome.css : %s (%d bytes)" % (args.css, target.stat().st_size))
    elif target.exists():
        target.unlink()

    # -no-remote and a profile of its own: the browser the person has open is
    # neither used nor closed. Only a copy left over on THIS profile is ended.
    fkproc.stop_using(prof)
    time.sleep(1.5)

    fkproc.Popen([str(exe), "-no-remote", "-profile", str(prof), "-new-window", args.url],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("launched, settling %.1fs ..." % args.settle)
    time.sleep(args.settle)

    if args.click:
        print("click      : %s -> %s" % (args.click, maximize_and_click(args.click, prof)))

    out = Path(args.out).resolve()
    ok = capture_screen(out)
    print("screenshot : %s (%s)" % (out, "ok" if ok and out.exists() else "FAILED"))

    if not args.keep_open:
        fkproc.stop_using(prof)
        time.sleep(1.0)
    else:
        print("left running (--keep-open)")

    print("profile    : %s" % prof)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
