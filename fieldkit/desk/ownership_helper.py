"""Take Ownership with no person at the keyboard (row G13.5).

A person answers UAC ONCE, at install: an elevated scheduled task is created that can run only `take` on the
paths of an allow-list file, which sits where only an administrator can write and whose SHA-256 is pinned in the task.
Later requests go through a queue folder and the task, with no prompt. No helper and no person (no interactive
desktop): the request is queued, reported once, the job goes on. Linux follow-up: polkit or a sudoers rule, set up once.
"""
import hashlib
import json
import os
import re
import subprocess

from fieldkit import proc as fkproc
import sys
import time
from pathlib import Path, PureWindowsPath

TASK = "FieldkitTakeOwnership"


def allow_file():
    return Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Fieldkit" / "ownership-allow.json"


def queue_dir():
    from fieldkit.core.settings import state_root
    return Path(state_root()) / "ownership"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def interactive():
    """True only when a visible desktop can show a UAC prompt. No console or hidden/service window station: False."""
    if sys.platform != "win32" or os.environ.get("FIELDKIT_NO_UI") == "1":
        return False
    import ctypes as C
    from ctypes import wintypes as W
    user32 = C.WinDLL("user32", use_last_error=True)
    user32.GetProcessWindowStation.restype = W.HANDLE
    user32.GetUserObjectInformationW.argtypes = [W.HANDLE, C.c_int, C.c_void_p, W.DWORD, C.POINTER(W.DWORD)]
    station = user32.GetProcessWindowStation()
    flags = (W.DWORD * 3)()  # USEROBJECTFLAGS: fInherit, fReserved, dwFlags
    need = W.DWORD()
    if not station or not user32.GetUserObjectInformationW(station, 1, flags, C.sizeof(flags), C.byref(need)):
        return False
    return bool(flags[2] & 1)  # WSF_VISIBLE


def allowed(path, entries, *, drive=False):
    """The allow-list decision: only `take` on a path under a listed folder; a drive only if listed as a drive."""
    p = PureWindowsPath(str(path))
    for entry in entries:
        root = PureWindowsPath(entry["path"])
        if bool(entry.get("drive")) != drive:      # a drive entry is the drive only, never every folder on it
            continue
        if drive:
            if p == root:
                return True
        elif p == root or root in p.parents:
            return True
    return False


def load_allow(allow=None, pinned=None):
    """Read the allow-list; with a pinned hash a changed file is refused (the helper never trusts a swapped list)."""
    f = Path(allow or allow_file())
    if pinned is not None and sha(f) != pinned:
        raise ValueError("The Take Ownership allow-list changed since it was approved; refusing everything.")
    return json.loads(f.read_text(encoding="utf-8"))["entries"]


def queue_request(path, *, drive=False, recover=False, folder=None):
    folder = Path(folder or queue_dir())
    folder.mkdir(parents=True, exist_ok=True)
    item = {"path": str(path), "drive": bool(drive), "recover": bool(recover), "at": time.time()}
    with open(folder / "queue.jsonl", "a", encoding="utf-8") as out:
        out.write(json.dumps(item) + "\n")
    seen = folder / "reported"
    first = not seen.exists()
    seen.write_text("1", encoding="utf-8")
    return item, first


def pending(folder=None):
    f = Path(folder or queue_dir()) / "queue.jsonl"
    if not f.is_file():
        return []
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]


def sudoers_rule(digest, user=None):
    """Linux follow-up (G13.5): the one sudoers line a person adds once (visudo -f /etc/sudoers.d/fieldkit-ownership).
    It lets USER run only the pinned queue drain as root, with no password; nothing else."""
    user = user or os.environ.get("USER") or "user"
    if not re.fullmatch(r"[a-z_][a-z0-9_-]*", user):
        raise ValueError(f"Not a plain user name: {user}")
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("The pin must be a SHA-256 hex digest")
    return f"{user} ALL=(root) NOPASSWD: {helper_command(digest).replace(chr(34), '')}"

def _linux_command(digest):
    return ["sudo", "-n"] + helper_command(digest).replace('"', "").split()

def helper_installed(run=fkproc.run, digest=None):
    if sys.platform.startswith("linux"):         # sudoers rule set up once: `sudo -n -l CMD` succeeds without a prompt
        if not digest:
            return False
        cmd = _linux_command(digest)
        return run(cmd[:2] + ["-l"] + cmd[2:], capture_output=True).returncode == 0
    if sys.platform != "win32":
        return False
    return run(["schtasks", "/query", "/tn", TASK], capture_output=True).returncode == 0


def drain(take, *, allow=None, pinned=None, folder=None):
    """Helper side: run each queued request that the allow-list approves; keep the rest. Returns (done, refused)."""
    folder = Path(folder or queue_dir())
    entries = load_allow(allow, pinned)
    done, refused, keep = [], [], []
    for item in pending(folder):
        if not allowed(item["path"], entries, drive=item["drive"]):
            refused.append(item)
            continue
        try:
            done.append((item, take(item["path"], drive=item["drive"], recover_inaccessible=item["recover"])))
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            keep.append(item)
            refused.append({**item, "error": str(exc)})
    q = folder / "queue.jsonl"
    q.write_text("".join(json.dumps(i) + "\n" for i in keep), encoding="utf-8")
    (folder / "last-run.json").write_text(json.dumps({"done": len(done), "refused": refused}), encoding="utf-8")
    return done, refused


def write_allow(paths, *, drives=(), allow=None):
    """Elevated install step: write the allow-list, lock it to administrators, return its hash."""
    f = Path(allow or allow_file())
    f.parent.mkdir(parents=True, exist_ok=True)
    entries = [{"path": str(PureWindowsPath(p)), "drive": False} for p in paths]
    entries += [{"path": str(PureWindowsPath(d)), "drive": True} for d in drives]
    for e in entries:
        if not re.fullmatch(r"[A-Za-z]:\\.*|[A-Za-z]:\\", e["path"]):
            raise ValueError(f"Not a local absolute path: {e['path']}")
    f.write_text(json.dumps({"entries": entries}, indent=2), encoding="utf-8")
    return sha(f)


def helper_command(digest):
    exe = str(Path(sys.executable).absolute())
    return f'"{exe}" -I -m fieldkit ownership run-queue --pin {digest}'


def create_task(digest, user, run=fkproc.run):
    """Elevated install step: the task runs with highest rights as the same user, on demand and at logon."""
    if sys.platform != "win32":                 # Windows ownership only: no scheduled task elsewhere (not installed)
        return 1
    cmd = ["schtasks", "/create", "/f", "/tn", TASK, "/sc", "onlogon", "/rl", "highest", "/ru", user,
           "/tr", helper_command(digest)]
    return run(cmd, capture_output=True, text=True).returncode


def sudoers_rule(user, digest, python=None):
    """Linux set-up-once step (G13.5): the one sudoers line letting `user` run only the pinned queue runner as root.

    A person installs it once (checked with `visudo -cf` first); later requests need no password.
    """
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", str(user)):
        raise ValueError(f"Not a safe user name: {user}")
    if not re.fullmatch(r"[0-9a-f]{64}", str(digest)):
        raise ValueError("The pin must be a SHA-256 hex digest")
    exe = str(python or sys.executable)
    if re.search(r"[\s,:=\\!*?]", exe):
        raise ValueError(f"Not a plain python path for sudoers: {exe}")
    return f"{user} ALL=(root) NOPASSWD: {exe} -I -m fieldkit ownership run-queue --pin {digest}\n"


def trigger(run=fkproc.run):
    if sys.platform != "win32":                 # no helper task off Windows: the request stays queued
        return False
    return run(["schtasks", "/run", "/tn", TASK], capture_output=True).returncode == 0


def request(path, *, drive=False, recover=False, folder=None, can_prompt=None, installed=None,
            entries=None, fire=trigger):
    """The choice a caller makes. Returns (route, text): 'helper' | 'prompt' | 'queued'."""
    can_prompt = interactive() if can_prompt is None else can_prompt
    installed = helper_installed() if installed is None else installed
    if installed:
        try:
            entries = entries if entries is not None else load_allow()
        except (OSError, ValueError, KeyError):
            entries = []
        if allowed(path, entries, drive=drive):
            queue_request(path, drive=drive, recover=recover, folder=folder)
            fire()
            return "helper", f"Ownership of {path} handed to the approved helper; no prompt."
    if can_prompt:
        return "prompt", ""
    _, first = queue_request(path, drive=drive, recover=recover, folder=folder)
    note = (f"Nobody can answer the UAC prompt, so {path} was queued. It runs after `fk ownership-install-helper` is set up, "
            "or the next time a person is at the computer.")
    return "queued", note if first else f"Queued: {path}."
