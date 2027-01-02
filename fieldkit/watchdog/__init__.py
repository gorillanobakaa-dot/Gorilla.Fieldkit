"""Keep this laptop online, or say so out loud when it cannot.

    fieldkit watchdog status             online now? what network? is it running?
    fieldkit watchdog run                the loop, in this terminal
    fieldkit watchdog test               say the alarm once and stop
    fieldkit watchdog pause MINUTES      no alarms for a while (a deliberate offline test)
    fieldkit watchdog install [--apply]  start it at login

# WHY THIS EXISTS

From the original Windows script, 2026-09-23: while testing the Portable Network
Hub, an AI session repeatedly took the laptop off its only internet, the owner's
phone hotspot, by switching the wifi radio off to measure the hotspot in "bush"
conditions. The owner had no idea the laptop needed help, and the AI could not
ask, because the thing it would have asked through was the connection it had
just broken.

So this is deliberately NOT an AI tool. It is a dead simple loop that opens a
TCP socket, and if it cannot, rejoins the wifi by itself and then shouts.

# WHAT CHANGED, 2026-10-13

It was Windows-only, and it lived as a loose script in Documents/Scripts rather
than in the harness. This is the same logic as one cross-platform module, which
is what the handover asked for: "Fieldkit is meant to be one cross-platform
codebase, not duplicated scripts."

Windows behaviour is unchanged: same netsh calls, same PowerShell radio
incantation, same wording. Only Linux is new (nmcli, and a systemd user unit
instead of a scheduled task).

It also no longer carries its own speak(). It calls the herald, which goes
through whatever voice the machine is configured to use. On Linux that is now
the neural voice (see fieldkit/voice), so the alarm sounds like a person rather
than a 1995 robot, without this module knowing anything about it.
"""
import datetime as dt
import os
import socket
import sys
import time

from .. import standing
from .net import (
    current_ssid,
    fallback_saved_ssid,
    saved_ssids,
    manual_switch_active,
    read_remembered_ssid,
    reconnect,
    state_dir,
    tools_present,
    write_remembered_ssid,
)

PROBES = [("1.1.1.1", 443), ("8.8.8.8", 53), ("9.9.9.9", 443), ("208.67.222.222", 443)]

# SHORT, AND CALM. Measured 2026-10-13: the old danger alert took 8.58 seconds
# and the rewritten one takes 3.39, with NO change of pace, purely by removing
# words that were not information.
#
# The alarm repeats while nobody is in the room, so every word is paid for on
# every repetition. "and cannot get back on the internet" restates "offline",
# and "Claude needs your help" is the program talking about itself rather than
# telling you what to do.
#
# It is NOT hurried. A calm voice is correct for an emergency: aviation and
# medical alarm practice settled this long ago, because a panicked voice
# induces panic and degrades comprehension. Urgency comes from what is said
# and from repetition, never from delivery. Do not "fix" this to sound urgent.
ALARM = "The laptop is offline. Switch the hotspot on."
RECOVERED = "The laptop is back online."
TEST = "This is a test of the offline alarm."


def log_path(platform=None):
    return state_dir(platform) / "online-watchdog.log"


def pause_path(platform=None):
    return state_dir(platform) / "online-watchdog.pause"


def log(line, platform=None):
    d = state_dir(platform)
    d.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with (d / "online-watchdog.log").open("a", encoding="utf-8") as f:
        f.write(f"{stamp}  {line}\n")


def online(timeout=2.5, probes=None):
    """A TCP connection opens to one of several well-known addresses.

    A socket, deliberately, not an HTTP request: it proves the route works
    without fetching anything, so nothing is sent anywhere and no page is read.
    """
    for host, port in (probes or PROBES):
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


def speak(text, platform=None):
    """Say it through the machine's configured voice.

    This used to be a PowerShell System.Speech call inlined here. It now defers
    to the herald, so on Linux it goes through speech-dispatcher and inherits
    whatever voice the owner set up, and on Windows it is the same System.Speech
    path as before.
    """
    try:
        from ..buildh import herald
        herald.say(text)
    except Exception as e:                      # never let a mute machine stop the loop
        log(f"could not speak ({e}): {text}", platform)
        return "not-spoken"
    log(f"spoke: {text}", platform)
    return "spoken"


def paused(platform=None):
    try:
        return time.time() < float(pause_path(platform).read_text().strip())
    except (OSError, ValueError):
        return False


def set_pause(minutes, platform=None):
    d = state_dir(platform)
    d.mkdir(parents=True, exist_ok=True)
    (d / "online-watchdog.pause").write_text(str(time.time() + minutes * 60))
    log(f"alarms paused for {minutes} minutes", platform)
    return {"paused_minutes": minutes, "file": str(pause_path(platform))}


def clear_pause(platform=None):
    p = pause_path(platform)
    try:
        if p.exists():
            p.unlink()
    except OSError:
        pass
    log("alarms resumed (pause cleared)", platform)
    return {"paused": False, "file": str(p)}


def status(platform=None):
    """What a person wants to know without reading a log."""
    missing = tools_present(platform)
    cur = current_ssid(platform)
    rem = read_remembered_ssid(platform)
    if cur and not rem:
        rem = cur
    return {"online": online(), "ssid": cur, "remembered_ssid": rem,
            "paused": paused(platform), "manual_switch_grace": manual_switch_active(platform),
            "log": str(log_path(platform)), "missing_tools": missing,
            "ok": not missing}


# How often the network name is re-read while online. 2026-11-22: it was read on EVERY 5 s pass, and on Windows
# each read is a `netsh` child with its own console host: 720 console hosts an hour, the largest single source of
# console-host churn on the laptop, for a value that is only used once the link drops. It is now read on the first
# online pass, on every return from offline, and then once per SSID_EVERY_S. Reconnect and alarm are unchanged.
SSID_EVERY_S = 300


def ssid_due(last_read, now, just_back, every=SSID_EVERY_S):
    """-> True when the loop should read the network name on this online pass."""
    return last_read is None or just_back or now - last_read >= every


def _reconnect_target(remembered, tries, saved, platform, forever):
    """-> (the network to reconnect to, the saved profile names). With none remembered, or after two tries, a saved
    network in range is tried; the profile names are read once per offline episode, the scan is fresh each time."""
    if not (forever and (not remembered or tries >= 2)):
        return remembered, saved
    saved = saved_ssids(platform) if saved is None else saved
    alt = fallback_saved_ssid(exclude=(remembered,) if tries >= 2 and remembered else (), platform=platform, saved=saved)
    if alt:
        log(f"reconnect fallback: trying saved network '{alt}' in range", platform)
        return alt, saved
    return remembered, saved


#: the alarm is spoken this often in one offline time, each gap twice the last (1, 2, 4, 8, 16 minutes). It was spoken
#: every minute without an end: a laptop left offline overnight would speak 480 times (2027-01-02, before new users got it).
SPOKEN_AT_MOST = 6


def alarm_due(now, last, spoken, repeat):
    """-> True when the alarm is spoken now; `spoken`: how often it was already spoken in this offline time."""
    return spoken < SPOKEN_AT_MOST and now - last >= repeat * 2 ** max(spoken - 1, 0)


ONLINE_EVERY_S = 30     # while online the link is checked this often; while offline, every `interval` (G19.49)


def loop(interval=5, reconnect_after=20, alarm_after=90, repeat=60, ssid="",
         platform=None, forever=True, _now=time.time, _sleep=time.sleep, online_interval=ONLINE_EVERY_S,
         _code=standing.Code):
    """The watchdog itself. `forever=False` runs one pass, which is what tests use. It ends when an update replaced its
    code: what started it (the timer, systemd, launchd) starts it again on the new one."""
    log(f"watchdog started (pid {os.getpid()}), reconnect after {reconnect_after} s, "
        f"alarm after {alarm_after} s", platform)
    remembered = ssid or (read_remembered_ssid(platform) if forever else "")
    offline_since = None
    last_try = last_alarm = 0.0
    tries = 0
    alarmed = False
    ssid_read = None
    saved = None                       # the saved profile names, read once per offline episode
    code, n = _code(120), 0             # looks about once an hour; not measured, one stat of each loaded file
    while code.goes_on(n):
        n += 1
        is_online = online()
        if is_online:
            saved = None
            just_back = offline_since is not None
            if just_back:
                log(f"back online after {int(_now() - offline_since)} s", platform)
                if alarmed:
                    speak(RECOVERED, platform)
            offline_since, alarmed, tries = None, False, 0
            now = _now()
            if not ssid and ssid_due(ssid_read, now, just_back):
                ssid_read = now
                seen = current_ssid(platform)
                if seen and seen != remembered:
                    remembered = seen
                    if forever:
                        write_remembered_ssid(seen, platform)
                    log(f"online via '{seen}'", platform)
        else:
            now = _now()
            if offline_since is None:
                offline_since = now
                log(f"offline (last network: '{remembered or 'unknown'}')", platform)
            down = now - offline_since
            if down >= reconnect_after and now - last_try >= 15:
                last_try = now
                if forever and manual_switch_active(platform, now=now):
                    log("reconnect skipped: manual Wi-Fi switch in progress", platform)
                else:
                    target, saved = _reconnect_target(remembered, tries, saved, platform, forever)
                    tries += 1
                    reconnect(target, platform, log=lambda s: log(s, platform), radio=tries == 1)   # tries was just counted
            if down >= alarm_after and alarm_due(now, last_alarm, alarmed, repeat) and not paused(platform):
                last_alarm, alarmed = now, alarmed + 1
                speak(ALARM, platform)
        if not forever:
            return {"offline_since": offline_since, "remembered": remembered, "alarmed": bool(alarmed)}
        _sleep(online_interval if is_online else interval)
    log("Fieldkit was updated: this watchdog ends, the next start runs the new code", platform)
    return None
