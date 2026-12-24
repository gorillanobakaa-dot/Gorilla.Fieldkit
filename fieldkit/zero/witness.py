"""The third vote (G11.2): a small signed file on a third device, so two computers that cannot see each other do not
both take the seat.

The witness runs nothing. Zero's computer writes its heartbeat there over SSH at each comms check; a would-be
successor reads it. A heartbeat from that Zero older than one lease plus the grace is a vote "gone". Anything else
(no device, no file, another Zero, a bad signature, an unreachable device) is no vote: the quorum fails closed.
"""
import hashlib
import hmac
import json
import time

from . import net as N, pace

REMOTE = "$HOME/.fieldkit/link/witness.json"
GRACE_S = 5 * 60
ADDRESS_KEEP_S = 5 * 60
_found = {}        # device id -> (address, found_at): one lookup serves beat and vote for a few minutes (G19.35)


def _ssh(command, data=b"", clock=time.monotonic):
    """-> (returncode, output) on the first household device this computer reaches by SSH."""
    from ..mac import macssh
    from ..peers import household, link_ssh
    ids = pace.ssh_devices()
    if not ids:
        raise OSError("no witness device is reached from this computer")
    mac = macssh.get(macssh.load(), household.resolve(ids[0])["mac"])
    hit = _found.get(ids[0])
    if hit and clock() - hit[1] < ADDRESS_KEEP_S:
        address = hit[0]
    else:
        address, how = macssh.find(mac)
        if not address:
            _found.pop(ids[0], None)
            raise OSError(f"the witness was not found ({how})")
        _found[ids[0]] = (address, clock())
    rc, out = link_ssh._run(mac, address, command, data, 30)
    if rc != 0:
        _found.pop(ids[0], None)          # the kept address may be stale: look it up again next time
    return rc, out


def _sign(body, key):
    return hmac.new(key, json.dumps(body, sort_keys=True).encode("utf-8"), hashlib.sha256).hexdigest()


def beat(net, now, ssh=_ssh, key=None):
    """Zero's side. -> a line when the witness could not be written, else ""."""
    key = key or N._key()
    if not key or (ssh is _ssh and not pace.ssh_devices()):
        return ""
    body = {"zero": N.zero_of(net), "epoch": int(net.get("epoch") or 0), "at": now}
    payload = json.dumps(dict(body, mac=_sign(body, key))).encode("utf-8")
    try:
        rc, out = ssh(f'mkdir -p "$HOME/.fieldkit/link" && cat > "{REMOTE}.part" && mv "{REMOTE}.part" "{REMOTE}"',
                      payload)
    except Exception as e:  # noqa: BLE001 - a witness that is off is said, never fatal
        rc, out = 1, str(e)
    return "" if rc == 0 else f"witness not written: {out[-200:]}"


def vote(net, now, ssh=_ssh, key=None):
    """The successor's side: True (Zero gone), False (Zero was just here) or None (no vote)."""
    key = key or N._key()
    if not key:
        return None
    try:
        rc, out = ssh(f'cat "{REMOTE}"')
        seen = json.loads(out) if rc == 0 else None
        mac = seen.pop("mac")
        if not hmac.compare_digest(_sign(seen, key), mac):
            return None
        if seen["zero"] != N.zero_of(net) or int(seen["epoch"]) != int(net.get("epoch") or 0):
            return None
        return now - float(seen["at"]) > N.ttl_s(net) + GRACE_S
    except Exception:  # noqa: BLE001 - unreadable is no vote, never a yes
        return None
