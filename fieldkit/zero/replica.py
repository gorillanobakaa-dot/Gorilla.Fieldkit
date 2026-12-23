"""Replicated Zero state (G11.2): orders must not be lost with the computer that held Zero.

The net log and the seat mirror already travel. This adds Zero's ledger (plan, standing orders, pending decisions,
succession) and its open jobs: Zero's computer sends a snapshot whenever it changes, the other computers keep it, and
the one that takes the seat merges it into its own ledger. It goes as a signed net entry over the PACE ladder.
"""
import base64
import hashlib
import json
import os
import re
import zlib

from . import anchor, net as N, pace
from ..core import heldfile

KIND = "state"
MAX_B = 40 * 1024                 # a link request holds 64 KB; a bigger ledger is said, never cut


def snapshot():
    data = anchor.load()
    return dict(data, job=anchor.open_jobs(anchor.jobs(data, anchor.net_facts())))


def _dir():
    return anchor.folder() / "replica"


def publish(net, cable=None, now=None):
    """Zero's side: -> a line when something was said, else "". Sent only when another computer is reachable and the
    state changed since the last copy that arrived."""
    cable = cable or N.ch.Cable()
    if not (cable.devices() or pace.ssh_devices()):
        return ""
    raw = json.dumps(snapshot(), sort_keys=True, ensure_ascii=False).encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    mark = _dir() / "sent.sha"
    if mark.is_file() and mark.read_text(encoding="ascii") == sha:
        return ""
    packed = base64.b64encode(zlib.compress(raw, 9)).decode("ascii")
    if len(packed) > MAX_B:
        return f"state not replicated: {len(packed)} bytes packed is over {MAX_B}; close finished jobs in the anchor"
    e = N.append(KIND, N.zero_of(net), data={"z": packed, "sha": sha}, now=now)
    if pace.push(e, net, cable=cable)[0] == "C":
        return "state not replicated: no computer took it; tried again at the next check"
    _dir().mkdir(parents=True, exist_ok=True)
    mark.write_text(sha, encoding="ascii")
    return ""


def store(e):
    """The receiver's side: keep the newest snapshot of each computer. A damaged one raises."""
    data = e.get("data") or {}
    raw = zlib.decompress(base64.b64decode(data["z"]))
    if hashlib.sha256(raw).hexdigest() != data["sha"]:
        raise ValueError("the snapshot does not match its hash")
    name = re.sub(r"[^A-Za-z0-9_-]", "_", str(e.get("from_host") or N.machine_of(str(e.get("from") or ""))) or "peer")
    _dir().mkdir(parents=True, exist_ok=True)
    tmp = _dir() / f"{name}.part"
    tmp.write_bytes(raw)
    heldfile.replace_quiet(tmp, _dir() / f"{name}.json")


def adopt():
    """When this computer holds the seat: merge the snapshots it kept, once each. Its own entries win. -> count."""
    found = sorted(_dir().glob("*.json")) if _dir().is_dir() else []
    for p in found:
        far = json.loads(p.read_text(encoding="utf-8"))
        with anchor.Lock():
            data = anchor.load()
            for kind in anchor.KINDS:
                data[kind] += [v for v in far.get(kind) or [] if v not in data[kind]]
            for session, job in (far.get("job") or {}).items():
                data["job"].setdefault(session, job)
            anchor.save(data)
        os.replace(p, p.with_suffix(".adopted"))
    return len(found)


def sync(net, cable=None, now=None):
    """One step of the comms check. Only the computer that hosts Zero sends or merges. -> a line to report, or ""."""
    if N.machine_of(N.zero_of(net)) != N.machine():
        return ""
    n = adopt()
    said = publish(net, cable, now)
    return said or (f"state of the previous Zero merged into the anchor ({n})" if n else "")
