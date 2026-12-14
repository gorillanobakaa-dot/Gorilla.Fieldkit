"""G14.33 stage 2: per-device keys. Each laptop of a fleet gets its OWN key, derived from the household key and the
device name, written into an enrollment file at imaging. A device key can sign only the fixed read-only probes
(READ_PROBES) and only as its own name; one lost laptop is cut off by name (revoked list) without re-pairing the rest.

Analogy: a hotel gives each guest a room card cut from the master key; a card opens one door and the desk can
cancel it alone. IT term: per-device key derivation (HMAC-based KDF) with a revocation list.
Later stage (plan row G14.33): hub-and-spoke relay for air-gapped fleets.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from pathlib import Path

READ_PROBES = frozenset({"update-status", "git-status", "file-read"})
NAME_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
REVOKED_FILE = "link-revoked.json"


def device_key(household_key: bytes, name: str) -> bytes:
    if not isinstance(name, str) or not NAME_OK.match(name):
        raise ValueError("device name: letters, digits, . _ - (max 64)")
    return hmac.new(household_key, b"fk-device-v1:" + name.lower().encode("ascii"), hashlib.sha256).digest()


def enroll(household_key: bytes, name: str, out) -> Path:
    """Write the enrollment file a laptop is imaged with: its own key, never the household key."""
    k = device_key(household_key, name)
    p = Path(out)
    p.write_text(json.dumps({"device": name, "device_key": k.hex(),
                             "fingerprint": hashlib.sha256(k).hexdigest()[:16]}, indent=1), encoding="utf-8")
    return p


def revoked(home) -> set:
    try:
        return {str(x).lower() for x in json.loads((Path(home) / REVOKED_FILE).read_text(encoding="utf-8"))}
    except (OSError, ValueError, TypeError):
        return set()


def check(req, household_key: bytes, mac_of, revoked_names=frozenset()):
    """-> None when REQ is validly signed by its device key and asks a read-only probe, else the refusal."""
    name = req.get("device")
    try:
        k = device_key(household_key, name)
    except ValueError as e:
        return f"bad device: {e}"
    if not hmac.compare_digest(mac_of(k), str(req.get("mac"))):
        return "bad signature"
    if str(name).lower() in revoked_names:
        return f"device {name} is revoked"
    if req.get("verb") != "probe" or req.get("name") not in READ_PROBES:
        return f"a device key may only run the read-only probes {sorted(READ_PROBES)}"
    return None
