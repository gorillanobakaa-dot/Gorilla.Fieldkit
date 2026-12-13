"""The PACE ladder (G11.2): how a net entry reaches another computer when the usual way is down.

PACE is Primary, Alternate, Contingency, Emergency: four ways agreed in advance, tried in that order.
    P  cable   the signed link over the direct cable
    A  ssh     a file dropped over SSH, for household devices reached that way (only from the computer with the key)
    C  pull    the signed net log keeps the entry; the other side reads it at its next check-in
    E  inbox   one item for the owner's daily review (filed by the comms check when an ack deadline passes)
Only P and A send anything, and only to devices household.yaml names. Nothing leaves the household.
"""
from . import channels as ch


def ssh_devices(rows=None, tag=None):
    """-> the ids of household devices reached by SSH from this computer."""
    try:
        if rows is None:
            from ..peers import household
            rows = household.load()
        if tag is None:
            from ..peers import machine
            tag = machine.current()
    except Exception:  # noqa: BLE001 - no household is no alternate rung, never a crash
        return []
    return [r["id"] for r in rows if r.get("path") == "ssh" and (not r.get("from") or tag in r["from"])]


def ladder(cable=None, rows=None, tag=None):
    """-> [(letter, name, [targets])] in the order they are tried; an empty list means the rung is not available."""
    cable = cable or ch.Cable()
    return [("P", "cable", list(cable.devices())), ("A", "ssh", ssh_devices(rows, tag)),
            ("C", "pull", ["the net log"]), ("E", "inbox", ["the owner"])]


def lines(found=None):
    found = ladder() if found is None else found
    return [f"  PACE {letter} {name:<6} {', '.join(t) if t else 'not available here'}" for letter, name, t in found]


def push(entry, net, cable=None, ssh_send=None, rows=None, tag=None):
    """-> (letter of the first rung that took it, the results). "C" when neither sending rung did: the log holds it."""
    cable = cable or ch.Cable()
    out = list(cable.push(entry, net))
    if any(r.get("ok") for r in out):
        return "P", out
    for device in ssh_devices(rows, tag):
        try:
            if ssh_send is None:
                from ..peers import link_ssh
                ssh_send = link_ssh.send
            r = ssh_send(device, ch.envelope(entry))
        except Exception as e:  # noqa: BLE001 - the next rung takes it
            r = {"ok": False, "error": str(e)}
        out.append({"channel": "ssh", "target": device, "ok": bool(r.get("ok")),
                    "detail": "dropped there" if r.get("ok") else str(r.get("error"))})
    return ("A" if any(r.get("ok") and r.get("channel") == "ssh" for r in out) else "C"), out
