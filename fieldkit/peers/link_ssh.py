# Version: 1.0.0 · updated 26-12-09-19-30
"""Notes and files to a computer reached over SSH, with the same words as the cable (plan G9.16).

    fieldkit peers link send --device air "text" [--to NAME]     a note, read by address on the Mac like on the cable
    fieldkit peers link put FILE --device air                    a file, landing in ~/Documents/Fieldkit-inbox/<me>/<date>/

ONE peer list: fieldkit/peers/household.yaml says per device `path: cable` or `path: ssh` (`mac:` names the entry in
local/macs.json). `route` picks the way from that row; the person never chooses. SSH is already an authenticated
channel (a key, no password), so nothing is signed here; the receiving end treats the text as data like every note.

The far end needs no Fieldkit: the note is one JSON file written into ~/.fieldkit/link/ssh-drop/ with `cat`, and the
receiving Fieldkit (the hook, `inbox`, `inbox status`) turns each drop into a numbered note (`ingest_drops`). A file is
streamed into the durable inbox, renamed when whole, and its sha256 is computed THERE and compared with ours.
"""
import hashlib
import json
import shlex
import time
from pathlib import Path

from fieldkit import proc as fkproc

from . import household, link, link_inbox


def route(name):
    """-> ("cable", None) or ("ssh", (row, mac)). Raises ValueError for an unknown device (household.resolve)."""
    row = household.resolve(name)
    if row.get("path") != "ssh":
        return "cable", None
    from ..mac import macssh
    macs = macssh.load()
    return "ssh", (row, macssh.get(macs, row["mac"]))


def is_ssh(name):
    try:
        return bool(name) and route(name)[0] == "ssh"
    except (ValueError, SystemExit):
        return False


def _address(mac, finder=None):
    from ..mac import macssh
    addr, how = (finder or macssh.find)(mac)
    if not addr:
        raise OSError(f"the computer was not found ({how})")
    return addr


def _run(mac, address, command, data=b"", timeout=600, run=fkproc.run):
    from ..mac import macssh
    r = run(macssh.ssh_argv(mac, address, command), input=data, capture_output=True, timeout=timeout)
    out = (r.stdout or b"").decode("utf-8", "replace") + (r.stderr or b"").decode("utf-8", "replace")
    return r.returncode, out.strip()


def _me():
    try:
        from . import machine
        return machine.current().strip("[]") or link.socket.gethostname()
    except Exception:  # noqa: BLE001
        return link.socket.gethostname()


def drop(name, payload, run=_run, finder=None):
    """One JSON file into the far end's ssh-drop folder. -> {"ok", "device", "via": "ssh", ...}."""
    _, (row, mac) = route(name)
    addr = _address(mac, finder)
    fname = f"{int(time.time() * 1000)}-{link.secrets.token_hex(3)}.json"
    cmd = ("umask 077; d=\"$HOME/.fieldkit/link/ssh-drop\"; mkdir -p \"$d\" && cat > \"$d/" + fname + ".part\" && "
           "mv \"$d/" + fname + ".part\" \"$d/" + fname + "\"")
    rc, out = run(mac, addr, cmd, json.dumps(payload, ensure_ascii=False).encode("utf-8"), 60)
    return {"ok": rc == 0, "device": row["id"], "via": "ssh", "address": addr, "drop": fname,
            **({} if rc == 0 else {"error": out[-300:] or f"ssh exit {rc}"})}


def send(name, text, to=None, done=False, needs_you=False, evidence="", run=_run, finder=None):
    seq = link.last_sent({"name": name}) + 1
    payload = {"kind": "message", "from_host": _me(), "to": to or "", "text": link.stamp(text, seq, link.os_tag(),
                                                                                         needs_you, done, evidence),
               "os": link.os_tag(), "seq": seq, "evidence": evidence}
    r = drop(name, payload, run=run, finder=finder)
    if r["ok"]:
        link.home().mkdir(parents=True, exist_ok=True)
        link._save_sent({"name": name}, seq)
    r["heard"] = None                       # the far end has no listener to tell: its hook reads the drop by address
    if r["ok"]:
        r["heard_why"] = "written on the far end; its sessions read it by address at their next prompt"
    return r


def put(name, path, run=_run, finder=None):
    """A file over SSH into Documents/Fieldkit-inbox/<me>/<date>/ there; the sha256 is compared on both ends."""
    _, (row, mac) = route(name)
    addr = _address(mac, finder)
    p = Path(path)
    if not p.is_file():
        return {"ok": False, "error": f"{path}: only a file goes over SSH here (zip a folder first)"}
    data = p.read_bytes()
    want = hashlib.sha256(data).hexdigest()
    day, who, fname = time.strftime("%Y-%m-%d"), link_inbox.key(_me()), link.safe_name(p.name)
    d = f"$HOME/Documents/Fieldkit-inbox/{who}/{day}"
    cmd = (f"umask 077; mkdir -p \"{d}\" && cat > \"{d}/{fname}.part\" && mv \"{d}/{fname}.part\" \"{d}/{fname}\" && "
           f"(sha256sum \"{d}/{fname}\" 2>/dev/null || shasum -a 256 \"{d}/{fname}\")")
    rc, out = run(mac, addr, cmd, data, max(120, len(data) // 2_000_000))
    got = (out.split() or [""])[0].lower() if rc == 0 else ""
    if rc != 0 or got != want:
        return {"ok": False, "device": row["id"], "error": out[-300:] if rc else f"sha256 differs there ({got[:12]} "
                f"!= {want[:12]}): the file is not trusted", "sha256": want}
    note = drop(name, {"kind": "file", "from_host": _me(), "to": "", "text": f"file {fname} ({len(data)} bytes, "
                f"sha256 {want[:12]} checked on both ends) saved in Documents/Fieldkit-inbox/{who}/{day}/",
                "manifest": {"dir": f"{who}/{day}", "name": fname, "bytes": len(data), "sha256": want}},
                run=run, finder=finder)
    return {"ok": True, "device": row["id"], "via": "ssh", "saved": [f"{d}/{fname}"], "sha256": want,
            "bytes": len(data), "notified": note["ok"]}


def ingest_drops(now=None):
    """On the receiving end: each file in ssh-drop/ becomes a numbered note (and a manifest line); -> how many."""
    d = link.home() / "ssh-drop"
    if not d.is_dir():
        return 0
    n = 0
    for p in sorted(d.glob("*.json")):
        try:
            req = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(req, dict) or req.get("kind") not in ("message", "file"):
                raise ValueError("not a note")
            item = link.store(req["kind"], req)
            man = req.get("manifest")
            root = link_inbox.durable_root()
            if man and root is not None:
                link_inbox.manifest_add(root / str(man.get("dir", "")), {**man, "from": req.get("from_host")})
            if req["kind"] == "message":
                link_inbox.deliver(item)
            n += 1
        except (OSError, ValueError) as e:
            link._log(f"ssh-drop {p.name} refused: {e}")
            p.replace(p.with_suffix(".bad"))
            continue
        p.unlink()
    if n:
        link._log(f"ssh-drop: {n} note(s) taken in")
    return n
