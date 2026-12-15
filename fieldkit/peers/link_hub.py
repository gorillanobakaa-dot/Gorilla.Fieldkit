"""G14.33 stage 3: hub-and-spoke for a fleet. One hub asks every laptop the same read-only probe and keeps one
answer per laptop; a laptop with no network (air-gapped) seals its own answer into a file signed with its device
key, the file is carried over (USB stick), and the hub checks the seal before trusting it.

Analogy: a school register. The teacher (hub) calls each name once; a pupil who is away sends a signed note.
IT term: fan-out of fixed read-only probes; offline results authenticated with an HMAC per device key.

    fieldkit peers link fleet sweep update-status [--devices vaio,l15]
    fieldkit peers link fleet enroll NAME --out NAME.enroll.json                            (on the hub, at imaging)
    fieldkit peers link fleet seal update-status --enroll ENROLL.json --out ANSWER.json     (on the air-gapped laptop)
    fieldkit peers link fleet open ANSWER.json                                              (on the hub)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from pathlib import Path

from .link_devkey import READ_PROBES, device_key, revoked

MAX_AGE = 30 * 24 * 3600     # a sealed answer older than this is refused as stale, never shown as current


def _canon(d) -> bytes:
    return json.dumps({k: v for k, v in d.items() if k != "mac"}, sort_keys=True, ensure_ascii=False).encode("utf-8")


def sweep(probe, devices, call, arg=None):
    """-> {device: result}. Only READ_PROBES; one laptop failing never stops the others."""
    if probe not in READ_PROBES:
        raise ValueError(f"the hub only fans out the read-only probes {sorted(READ_PROBES)}")
    out = {}
    for d in devices:
        try:
            out[d] = call({"verb": "probe", "name": probe, "arg": arg}, timeout=45, device=d)
        except Exception as e:  # noqa: BLE001 - one dead spoke is a row in the answer, not a crash of the sweep
            out[d] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return out


def seal(device, dkey: bytes, probe, result, now=time.time):
    """The air-gapped laptop's answer, signed with its own device key (never the household key)."""
    if probe not in READ_PROBES:
        raise ValueError(f"only the read-only probes {sorted(READ_PROBES)} can be sealed")
    doc = {"v": 1, "device": device, "probe": probe, "at": int(now()), "result": result}
    doc["mac"] = hmac.new(dkey, _canon(doc), hashlib.sha256).hexdigest()
    return doc


def open_sealed(doc, household_key: bytes, revoked_names=frozenset(), now=time.time):
    """-> (result, None) when the seal is good, else (None, refusal). Stale answers are refused, not trusted."""
    if not isinstance(doc, dict) or "mac" not in doc:
        return None, "unsigned"
    try:
        k = device_key(household_key, doc.get("device"))
    except ValueError as e:
        return None, f"bad device: {e}"
    if not hmac.compare_digest(hmac.new(k, _canon(doc), hashlib.sha256).hexdigest(), str(doc["mac"])):
        return None, "bad signature"
    if str(doc["device"]).lower() in revoked_names:
        return None, f"device {doc['device']} is revoked"
    if doc.get("probe") not in READ_PROBES:
        return None, "not a read-only probe"
    if now() - int(doc.get("at", 0)) > MAX_AGE:
        return None, "stale (older than 30 days)"
    return doc.get("result"), None


def main(argv):
    import argparse
    from . import link
    ap = argparse.ArgumentParser(prog="fieldkit peers link fleet", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["sweep", "seal", "open", "enroll"])
    ap.add_argument("what", nargs="?", help="sweep/seal: the probe; open: the sealed file; enroll: the device name")
    ap.add_argument("--devices", help="sweep: comma list (default: every other device of the household)")
    ap.add_argument("--enroll", help="seal: this laptop's enrollment file")
    ap.add_argument("--out", help="seal/enroll: where to write")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not a.what:
        ap.print_usage()
        return 2
    try:
        if a.action == "sweep":
            names = [x for x in (a.devices or "").split(",") if x] or \
                    [d.get("name") for d in link.others(link.household() or {})]
            r = sweep(a.what, names, link.call)
            bad = [n for n, x in r.items() if not x.get("ok")]
            print(json.dumps(r, indent=1, ensure_ascii=False) if a.json else
                  "\n".join(f"{'OK  ' if x.get('ok') else 'FAIL'} {n}: {x.get('text') or x.get('error', '')}"[:300]
                            for n, x in r.items()) or "no devices")
            if bad:
                print("NEXT: on each failed laptop run fieldkit peers link fleet seal, carry the file, then fleet open")
            return 3 if bad else 0
        if a.action == "enroll":
            from .link_devkey import enroll
            p = enroll(link.key(), a.what, a.out or f"{a.what}.enroll.json")
            print(f"ENROLLED {a.what}: {p} (copy onto that laptop at imaging; it holds only its own key)")
            return 0
        if a.action == "seal":
            from . import link_probe
            e = json.loads(Path(a.enroll).read_text(encoding="utf-8"))
            doc = seal(e["device"], bytes.fromhex(e["device_key"]), a.what, link_probe.run(a.what))
            out = Path(a.out or f"{e['device']}.{a.what}.sealed.json")
            out.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
            print(f"SEALED {out}\nNEXT: carry it to the hub: fieldkit peers link fleet open {out.name}")
            return 0
        doc = json.loads(Path(a.what).read_text(encoding="utf-8"))
        res, bad = open_sealed(doc, link.key(), revoked(link.home()))
        if bad:
            print(f"REFUSED {a.what}: {bad}")
            return 3
        print(json.dumps(res, indent=1, ensure_ascii=False) if a.json else
              f"OK {doc['device']} {doc['probe']}: {(res or {}).get('text', res)}")
        return 0
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"ERROR: {e}")
        return 1
