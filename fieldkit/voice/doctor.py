"""What this machine has, what it needs, and crucially HOW IT SOUNDS.

The grading is the point. A check that only confirms a speech program exists
returns ok for espeak, which is why Linux sounded like 1995 here for months
while the check said everything was fine. See note 9 in __init__.py.
"""
import json
import os
import shutil
import subprocess
from fieldkit import proc as fkproc
import sys
from pathlib import Path

# Engines ranked by what a person actually hears, worst first. "modern" is the
# only grade that does not warrant a warning.
GRADE = {
    "espeak-ng": ("robotic", "formant synthesis, 1980s lineage. Works, but metallic."),
    "espeak": ("robotic", "formant synthesis, older still."),
    "flite": ("robotic", "festival-lite, 2001."),
    "festival": ("dated", "diphone concatenation, 1996."),
    "mbrola": ("dated", "diphone concatenation, 1996. Better than espeak, still metallic."),
    "pico": ("dated", "SVOX Pico, from early Android."),
    "piper": ("modern", "neural. This is the one worth having."),
}

HOME = Path.home()
PIPER_DIR = HOME / ".local/share/piper"
SD_USER_DIR = HOME / ".config/speech-dispatcher"


def _run(args, timeout=20):
    try:
        r = fkproc.run(args, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:                                    # fail closed: unknown is not ok
        return 1, str(e)


def _onnxruntime_present():
    """Is onnxruntime already installed anywhere we could reuse? 55 MB saved if so (note 3)."""
    for py in (sys.executable, shutil.which("python3"), shutil.which("python")):
        if not py:
            continue
        # stdout ONLY: onnxruntime prints a GPU-probe warning to stderr on machines
        # with no discrete graphics, and _run merges the streams, so reading both
        # put that warning in the version field.
        try:
            r = fkproc.run([py, "-c", "import onnxruntime;print(onnxruntime.__version__)"],
                               capture_output=True, text=True, timeout=20)
        except Exception:
            continue
        if r.returncode == 0 and r.stdout.strip():
            return {"found": True, "python": py, "version": r.stdout.strip().splitlines()[-1]}
    return {"found": False}


def doctor(platform=None):
    """-> a report. Never raises: a check that cannot run is a finding, not a crash."""
    plat = platform or sys.platform
    if plat == "win32":
        from . import WHY_LINUX_ONLY
        return {"platform": "windows", "status": "not-this-platform", "why": WHY_LINUX_ONLY,
                "checks": [], "missing": [], "ok": True}

    from . import VOICE
    checks, missing = [], []

    def check(name, ok, detail, fix=None, fatal=True):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok and fatal:
            missing.append({"name": name, "fix": fix or ""})
        return ok

    # --- the machine ------------------------------------------------------
    check("python", sys.version_info >= (3, 10), f"{sys.version.split()[0]}, need >= 3.10")
    check("debian-family", Path("/etc/debian_version").exists(),
          "apt is available" if Path("/etc/debian_version").exists() else "not a Debian-family system",
          "this installer uses apt; on another distro install sox and speech-dispatcher by hand", fatal=False)

    # --- players: the aplay/paplay trap (note 1) ---------------------------
    has_paplay, has_aplay = bool(shutil.which("paplay")), bool(shutil.which("aplay"))
    check("paplay", has_paplay,
          "present: audio goes THROUGH PipeWire, so the owner's loudness filter applies"
          if has_paplay else "MISSING: without it audio must use aplay, which bypasses PipeWire and is quieter",
          "sudo apt install pulseaudio-utils")
    if has_aplay and not has_paplay:
        checks.append({"name": "player-warning", "ok": False,
                       "detail": "only aplay is present. It talks straight to ALSA and SKIPS any loudness "
                                 "filter chain, which sounds like a volume problem and is not one."})

    # --- the loudness chain the owner may already have ---------------------
    rc, sinks = _run(["pactl", "list", "sinks", "short"])
    loud = "loudness" in sinks.lower()
    checks.append({"name": "loudness-filter", "ok": True,
                   "detail": "a loudness filter chain is present; play through paplay so it is used"
                             if loud else "no loudness filter chain found (optional)"})

    # --- sox, for pitch and loudness (note 4) ------------------------------
    check("sox", shutil.which("sox"),
          "present" if shutil.which("sox") else "MISSING: piper has no pitch control, sox does it",
          "sudo apt install sox")

    # --- onnxruntime: reuse before downloading (note 3) --------------------
    ort = _onnxruntime_present()
    checks.append({"name": "onnxruntime", "ok": True,
                   "detail": f"already present ({ort['version']}), reuse it with --system-site-packages "
                             f"and save 55 MB" if ort["found"] else "not present; piper will bring its own"})

    # --- piper and its voice ----------------------------------------------
    piper_py = PIPER_DIR / "venv/bin/python"
    check("piper", piper_py.exists(),
          f"installed at {piper_py}" if piper_py.exists() else "MISSING",
          "fieldkit voice install --apply")
    model = PIPER_DIR / "voices" / f"{VOICE}.onnx"
    check("voice-model", model.exists(),
          f"{VOICE} present ({model.stat().st_size // 1048576} MB)" if model.exists()
          else f"MISSING: {VOICE}", "fieldkit voice install --apply")

    # --- speech-dispatcher: the layer that makes it system-wide ------------
    rc, mods = _run(["spd-say", "-O"])
    module_list = [m.strip() for m in mods.splitlines()[1:] if m.strip()] if rc == 0 else []
    check("speech-dispatcher", bool(module_list),
          f"modules: {', '.join(module_list)}" if module_list else "MISSING or no modules",
          "sudo apt install speech-dispatcher")
    wired = "piper-generic" in module_list
    check("piper-wired", wired,
          "piper is registered as a speech-dispatcher module" if wired
          else "piper is not wired in, so other programs will not use it",
          "fieldkit voice install --apply")

    # --- the grade: what will a person actually HEAR? (note 9) -------------
    engine = "piper" if wired else (module_list[0].split("-")[0] if module_list else None)
    grade, why = GRADE.get(engine, ("unknown", "could not tell which engine is configured"))
    checks.append({"name": "sound-quality", "ok": grade == "modern",
                   "detail": f"{engine or 'none'}: {grade}. {why}"})
    if grade != "modern":
        missing.append({"name": "sound-quality",
                        "fix": "fieldkit voice install --apply   (the voice will be metallic until then)"})

    ok = not missing
    return {"platform": "linux", "status": "ready" if ok else "needs-setup", "engine": engine,
            "grade": grade, "checks": checks, "missing": missing, "ok": ok}


def on_windows(text):
    """Windows speaks through the voice it already has (System.Speech, offline: buildh/herald.py). Nothing is installed
    and no setting changes. The owner's decision of 2026-10-13 stands for install, doctor and clean; the owner's yes of
    2026-12-28 (inbox 733) lets the say command be heard: an AI asked to answer aloud could not. -> 'spoken' | 'no-voice'."""
    from ..buildh import herald
    return "spoken" if herald.say(text, platform="win32", out=lambda *_: None) == "spoken" else "no-voice"


SAID = {"spoken": "spoken aloud",
        "no-voice": "NOT spoken: this computer has no voice for it. The words above are the message",
        "not-this-platform": "NOT spoken on this system. The words above are the message"}


def written(x):
    """What the say command writes: the sentence itself, every time, then whether it was heard. A person who cannot hear
    reads it; a person who cannot read hears it (owner, 2026-12-28: speak and write, both)."""
    return f"{x['text']}\n[{x['result']}] {SAID.get(x['result'], x['result'])}"


def speak(text, platform=None):
    """Say one sentence through whatever is configured. -> 'spoken' | 'no-voice'."""
    if (platform or sys.platform) == "win32":
        return on_windows(text)
    if not shutil.which("spd-say"):
        return "no-voice"
    rc, _ = _run(["spd-say", "--wait", text], timeout=120)
    return "spoken" if rc == 0 else "no-voice"


def lines(d):
    out = [f"voice: {d['status']}"]
    if d["status"] == "not-this-platform":
        return out + ["  " + d["why"]]
    for c in d["checks"]:
        out.append(f"  {'ok  ' if c['ok'] else 'MISS'} {c['name']:<18} {c['detail']}")
    if d["missing"]:
        out.append("")
        out.append(f"{len(d['missing'])} thing(s) to fix:")
        for m in d["missing"]:
            out.append(f"  {m['name']}: {m['fix']}")
        out.append("NEXT: fieldkit voice install --apply")
    else:
        out.append("NEXT: nothing. fieldkit voice say \"hello\" to hear it.")
    return out


def exit_code(d):
    return 0 if d.get("ok") else 3


# G19.516 steps 3-4: which of the five languages of Fieldkit (en, es, it, pt, ro) this Windows computer can speak.
# Read only: no voice is added and no setting changes (the owner's 2026-10-13 decision).
FIVE_LANGUAGES = ("en", "es", "it", "pt", "ro")
WIN_CULTURES = ("Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer)"
                ".GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Culture.Name }")
ADD_VOICE = ("Settings, then Time & language, then Speech, then Manage voices, then Add voices: pick the language, "
             "wait until it says installed.")


def windows_cultures(run=fkproc.run, platform=None):
    """The culture of each voice installed here (e.g. en-US), sorted. None when Windows could not be asked."""
    if (platform or sys.platform) != "win32":
        return None                         # Linux and macOS have no System.Speech: nothing to read here
    try:
        # waiter: PowerShell answers in seconds; the limit only ends this read, nothing is killed or installed
        r = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", WIN_CULTURES], capture_output=True,
                text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return sorted({c.strip() for c in (r.stdout or "").splitlines() if c.strip()})


def has_voice(lang, cultures):
    return any(c.split("-")[0].lower() == lang for c in cultures or [])


def windows_doctor(run=fkproc.run, platform=None):
    """-> {status, ok, voices, languages: {code: bool}, why}. Never raises."""
    cultures = windows_cultures(run, platform)
    if cultures is None:
        return {"platform": "windows", "status": "not-read", "ok": False, "voices": [], "languages": {},
                "why": "Windows speech could not be read (PowerShell did not answer). Nothing was changed."}
    langs = {code: has_voice(code, cultures) for code in FIVE_LANGUAGES}
    return {"platform": "windows", "status": "ready" if cultures else "needs-setup", "ok": bool(cultures),
            "voices": cultures, "languages": langs, "why": "" if cultures else "No voice is installed. " + ADD_VOICE}


def windows_lines(d):
    if d["status"] == "not-read":
        return ["voice: not-read", "  " + d["why"]]
    out = [f"voice: {d['status']} ({len(d['voices'])} voice(s): {', '.join(d['voices']) or 'none'})"]
    for code, ok in d["languages"].items():
        out.append(f"  {'ok  ' if ok else 'NONE'} {code}  " + ("can be spoken here" if ok else
                   "no voice here. " + ADD_VOICE))
    out.append("NEXT: nothing. Changing nothing: this report only reads." if d["ok"] else "NEXT: " + ADD_VOICE)
    return out


def language_note(lang, cultures_d):
    """One plain line when the language of the sentence has no voice here, else ''."""
    if not cultures_d or cultures_d.get("status") == "not-read" or cultures_d["languages"].get(lang, True):
        return ""
    return f"NOT spoken in {lang}: this computer has no {lang} voice. " + ADD_VOICE


def doctor_for_this_system():
    """-> (report, text to print, exit code): the Windows language report, or the Linux doctor."""
    if sys.platform == "win32":
        d = windows_doctor()
        return d, "\n".join(windows_lines(d)), 0 if d["ok"] else 3
    d = doctor()
    return d, "\n".join(lines(d)), exit_code(d)


def language_note_here():
    """The one line the say command adds on Windows when the set language has no voice; '' elsewhere."""
    if sys.platform != "win32":
        return ""
    from .hook import config
    return language_note(config().get("language", "en"), windows_doctor())
