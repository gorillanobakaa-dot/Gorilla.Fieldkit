"""An alarm for the person, seen on the screen (plan row G19.470): three short lines, one text for the voice and the
screen. The system's own notice is asked for (notify-send, osascript, a PowerShell balloon); no new program, no network.
Sound off or no speakers changes nothing. Stage 1: English text, the notice, the line the keeper status can print."""
import sys

MAX_WORDS = 25


def lines(cause_text):
    """-> [WHAT, WHY, SAY THIS]: each 25 words or fewer, in everyday words."""
    what = "Work is slowing down. " + " ".join(str(cause_text).split())[:120]
    why = "The model that runs the work has stopped, or is waiting."
    say = "Say to the model: Job places are idle. Find out why and fix it now."
    return [" ".join(x.split()[:MAX_WORDS]) for x in (what, why, say)]


def text(cause_text):
    return "\n".join(lines(cause_text))


def command(body, platform=None):
    """The command that shows `body` with the system's own notice, or None. A pure function: a test reads it."""
    platform = platform or sys.platform
    if platform == "darwin":
        q = body.replace("\\", "\\\\").replace('"', '\\"')
        return ["osascript", "-e", f'display notification "{q}" with title "Fieldkit: ALARM"']
    if platform.startswith("win"):
        q = body.replace("'", "''").replace("\n", " ")
        ps = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;$n=New-Object System.Windows.Forms.NotifyIcon;"
              "$n.Icon=[System.Drawing.SystemIcons]::Warning;$n.Visible=$true;"
              f"$n.ShowBalloonTip(60000,'Fieldkit: ALARM','{q}','Warning');Start-Sleep 60;$n.Dispose()")
        return ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps]
    return ["notify-send", "-u", "critical", "Fieldkit: ALARM", body]


def show(cause_text, run=None, platform=None):
    """Ask the system for the notice. -> True when asked; a missing program is False, never an error."""
    cmd = command(text(cause_text), platform)
    try:
        if run is None:
            from .. import proc as fkproc
            fkproc.Popen(cmd, stdin=fkproc.subprocess.DEVNULL, stdout=fkproc.subprocess.DEVNULL, stderr=fkproc.subprocess.DEVNULL)
        else:
            run(cmd)
        return True
    except OSError:
        return False
