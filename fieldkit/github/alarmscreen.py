"""An alarm for the person, shown on the screen (G19.470).

Owner, 2026-12-27: a spoken alarm does not reach a person who cannot hear, or whose sound is off. The same alarm is
shown by the system's own notice, in three short lines: what is happening, the numbers, and the sentence to say to the
AI to get work going again. No new program, no network: Windows shows a tray notice through PowerShell, Linux through
notify-send, macOS through osascript. The words are data (alarmscreen.yaml), in the five languages."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

LANGS = ("en", "es", "it", "pt", "ro")
TITLE_MAX, BODY_MAX = 63, 250          # what a Windows tray notice shows; the others show more

PS = ("Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
      "$n = New-Object System.Windows.Forms.NotifyIcon; $n.Icon = [System.Drawing.SystemIcons]::Warning; "
      "$n.Visible = $true; $n.ShowBalloonTip(30000, $env:FK_ALARM_TITLE, $env:FK_ALARM_BODY, 'Warning'); "
      "Start-Sleep -Seconds 30; $n.Dispose()")


def words():
    from ..core import settings
    return settings.load_yaml((Path(__file__).with_name("alarmscreen.yaml")).read_text(encoding="utf-8"))


def _lang():
    try:
        from ..desk import finder
        code = str(finder.language() or "en")[:2].lower()
    except Exception:  # noqa: BLE001 - the language is a comfort; English always works
        code = "en"
    return code if code in LANGS else "en"


def three_lines(cause, numbers, lang=None):
    """-> (title, [what, the numbers, the sentence to say]) for one alarm, in `lang` (the person's own by default)."""
    w, lang = words(), lang or _lang()
    c = w["causes"].get(cause) or w["causes"]["default"]
    return w["title"][lang], [c["what"][lang], str(numbers or "").strip(), f"{w['say_label'][lang]} {c['say'][lang]}"]


def command(platform=None, which=shutil.which):
    """-> the program that shows a notice on this system, or [] when it has none. The words go in by argument or by
    environment, never pasted into a script."""
    platform = platform or sys.platform
    if platform == "win32":
        return ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", PS]
    if platform == "darwin":
        return ["osascript", "-e", "on run argv", "-e", "display notification (item 2 of argv) with title (item 1 of argv)",
                "-e", "end run"] if which("osascript") else []
    return [which("notify-send"), "-u", "critical"] if which("notify-send") else []


def show(title, lines, platform=None, start=None, which=shutil.which):
    """Ask the system to show the notice. -> "shown" when the program was started, else "not-shown: why". Never raises,
    never waits for the notice to close."""
    platform = platform or sys.platform
    cmd = command(platform, which)
    if not cmd:
        return "not-shown: this system has no notice program (notify-send or osascript)"
    if start is None and os.environ.get("FIELDKIT_ALARM_SCREEN") == "off":     # a person's switch; the tests set it too
        return "not-shown: switched off (FIELDKIT_ALARM_SCREEN=off)"
    title, body = title[:TITLE_MAX], "\n".join(x for x in lines if x)
    env = dict(os.environ, FK_ALARM_TITLE=title, FK_ALARM_BODY=body[:BODY_MAX])
    args = cmd if platform == "win32" else cmd + [title, body]
    try:
        from .. import proc                               # the one door that never opens a console window
        (start or proc.Popen)(args, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
    except Exception as e:  # noqa: BLE001 - an alarm is never lost to its own display
        return f"not-shown: {type(e).__name__}: {str(e)[:80]}"
    return "shown"


def show_alarm(cause, numbers):
    """The door the alarm ladder uses: the three lines of `cause` on the screen. -> "shown" or "not-shown: why"."""
    try:
        title, lines = three_lines(cause, numbers)
    except Exception as e:  # noqa: BLE001
        return f"not-shown: {type(e).__name__}: {str(e)[:80]}"
    return show(title, lines)
