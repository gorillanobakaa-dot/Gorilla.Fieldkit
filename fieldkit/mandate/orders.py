# Version: 1.0.0 · updated 26-12-19
"""fieldkit mandate order (fk order): the owner's signing key is the authority for the Zero seat (G11.3).

In plain words: the owner signs a few "if Zero dies, this station takes over" notes ahead of time, with the SAME key
that signs the mandate (`fieldkit mandate keygen`). A machine only holds the public half, so it can check a note but
never write one. Each note has an epoch, an expiry and a one-time nonce, so a copy replayed later is refused. An
offline recovery key (kept off the computer) can sign a note too if the main key is lost. Witness computers (for
example the MacBook Air) may add a vote; a vote is shown, never needed.

    fieldkit mandate order seal TO [TO ...] [--days N]   sign a succession note per station (passphrase, at a terminal)
    fieldkit mandate order redeem                        take the first valid note: prints the station that takes the seat
    fieldkit mandate order status                        epoch, notes left, notes spent
    fieldkit mandate order recovery-keygen               the offline recovery key (passphrase, at a terminal)

Reuses fieldkit.mandate.mandate (keys, fingerprint, trusted store): there is no second key or signing path for the owner.
Exit codes: 0 fine, 1 refused, 2 bad usage, 3 needs a terminal."""
import getpass
import json
import os
import secrets
import sys
import time
from pathlib import Path

from . import mandate as M

MIN_PASS = 12


def _dir():
    d = M.home() / "orders"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _ledger_path():
    return _dir() / "ledger.json"


def _ledger():
    try:
        d = json.loads(_ledger_path().read_text(encoding="utf-8"))
        return {"epoch": int(d.get("epoch", 0)), "nonces": dict(d.get("nonces") or {})}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"epoch": 0, "nonces": {}}


def _save_ledger(led):
    p = _ledger_path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(led, indent=1, sort_keys=True), encoding="utf-8")
    tmp.replace(p)


def _payload(o):
    body = {k: o[k] for k in ("kind", "to", "epoch", "expires", "nonce", "key", "role")}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def _recovery_paths():
    h = M.home()
    return h / "owner_recovery.pem", h / "owner_recovery.pub"   # *.pem: hard line 5 keeps every model off it


def recovery_keygen(passphrase):
    """-> (pub_path, fingerprint). The private half is meant to be moved OFFLINE (a stick in a drawer) after this."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    priv_p, pub_p = _recovery_paths()
    if priv_p.exists():
        raise FileExistsError(f"{priv_p} exists: a second recovery key would void the first; remove it by hand if meant")
    if len(passphrase) < MIN_PASS:
        raise ValueError(f"the passphrase needs at least {MIN_PASS} characters")
    k = Ed25519PrivateKey.generate()
    priv_p.parent.mkdir(parents=True, exist_ok=True)
    priv_p.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.BestAvailableEncryption(passphrase.encode())))
    os.chmod(priv_p, 0o600)
    raw = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    pub_p.write_text(raw.hex() + "\n", encoding="utf-8")
    return pub_p, M.fingerprint(raw)


def _unlock(role, passphrase):
    from cryptography.hazmat.primitives import serialization
    priv_p = (M._key_paths() if role == "owner" else _recovery_paths())[0]
    if not priv_p.exists():
        raise FileNotFoundError(f"no {role} key here" + (": fieldkit mandate keygen" if role == "owner" else ""))
    try:
        k = serialization.load_pem_private_key(priv_p.read_bytes(), password=passphrase.encode())
    except (ValueError, TypeError):
        raise PermissionError("wrong passphrase: nothing signed") from None
    raw = k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return k, M.fingerprint(raw)


def sign_order(to, passphrase, epoch, now=None, days=30, role="owner", kind="succession"):
    """One signed note. The passphrase unlocks the key for this call only."""
    now = time.time() if now is None else now
    k, fp = _unlock(role, passphrase)
    o = {"kind": kind, "to": to, "epoch": int(epoch), "expires": int(now + days * 86400),
         "nonce": secrets.token_hex(16), "key": fp, "role": role}
    o["sig"] = k.sign(_payload(o)).hex()
    return o


def seal(tos, passphrase, now=None, days=30, role="owner"):
    """Pre-sign one succession note per station, in order. All carry the next epoch. -> the files written."""
    if not tos:
        raise ValueError("name at least one station")
    epoch = _ledger()["epoch"] + 1
    out = []
    for i, to in enumerate(tos):
        o = sign_order(to, passphrase, epoch, now, days, role)
        p = _dir() / f"sealed-{epoch}-{i}-{o['nonce'][:8]}.json"
        p.write_text(json.dumps(o, indent=1), encoding="utf-8")
        out.append(p)
    return out


def verify_order(o, now=None, led=None):
    """-> (ok, why). Fail closed on every doubt. Does not spend the note."""
    now = time.time() if now is None else now
    led = led or _ledger()
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        return False, "the cryptography package is not installed here, so no order can be checked"
    try:
        sig = bytes.fromhex(o["sig"])
        pinned = M._pinned("recovery" if o["role"] == "recovery" else "trusted")
        raw = pinned.get(o["key"])
        if raw is None:
            return False, f"key {o['key']} is not pinned here as the owner's {o['role']} key"
        try:
            Ed25519PublicKey.from_public_bytes(raw).verify(sig, _payload(o))
        except InvalidSignature:
            return False, "the signature does not match: not the owner's word"
        if now >= float(o["expires"]):
            return False, "expired"
        if int(o["epoch"]) < led["epoch"]:
            return False, f"stale epoch {o['epoch']} (this computer is at {led['epoch']}): replay refused"
        if o["nonce"] in led["nonces"]:
            return False, "this order was already used: replay refused"
    except (KeyError, ValueError, TypeError):
        return False, "unreadable order"
    return True, "ok"


def accept(o, now=None):
    """Verify and spend one order: record its nonce, raise the epoch. -> (ok, why)."""
    now = time.time() if now is None else now
    led = _ledger()
    ok, why = verify_order(o, now, led)
    if not ok:
        return False, why
    led["epoch"] = max(led["epoch"], int(o["epoch"]))
    led["nonces"][o["nonce"]] = o["expires"]
    _save_ledger(led)
    return True, "ok"


def sealed(now=None):
    """The notes on disk, soonest epoch and station order first; unreadable files are skipped."""
    out = []
    for p in sorted(_dir().glob("sealed-*.json")):
        try:
            out.append((p, json.loads(p.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            continue
    return out


def redeem(now=None, witnesses=None):
    """Spend the first valid sealed note -> {"ok", "to", "why", "witness_votes"}. Witness votes are shown and never
    decide: an empty or all-no vote still redeems (the owner's key is the authority)."""
    now = time.time() if now is None else now
    votes = {k: v for k, v in (witnesses or {}).items()}
    last = "no sealed order here: fieldkit mandate order seal STATION (the owner, at a terminal)"
    for p, o in sealed(now):
        ok, why = accept(o, now)
        if ok:
            p.unlink(missing_ok=True)
            return {"ok": True, "to": o["to"], "why": f"owner order, epoch {o['epoch']}, key {o['key']}",
                    "witness_votes": votes}
        last = why
        if "expired" in why or "replay" in why:
            p.unlink(missing_ok=True)     # a dead note is no use again; the owner seals new ones
    return {"ok": False, "to": None, "why": last, "witness_votes": votes}


def status(now=None):
    now = time.time() if now is None else now
    led = _ledger()
    live = [o for _p, o in sealed() if verify_order(o, now, led)[0]]
    return {"epoch": led["epoch"], "notes_left": len(live), "spent": len(led["nonces"]),
            "next_expiry": min((o["expires"] for o in live), default=None)}


def _tty():
    return sys.stdin.isatty()


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    verb = a[0] if a else "status"
    rest = a[1:]
    if verb == "status":
        print(json.dumps(status(), indent=1))
        return 0
    if verb == "redeem":
        r = redeem()
        print(("TAKES THE SEAT: " + r["to"] + " - " if r["ok"] else "REFUSED: ") + r["why"])
        return 0 if r["ok"] else 1
    if verb in ("seal", "recovery-keygen"):
        if not _tty():
            print("REFUSED: the owner types the passphrase at a real terminal; no agent sees it")
            return 3
        days = 30
        if "--days" in rest:
            i = rest.index("--days")
            try:
                days = int(rest[i + 1])
            except (IndexError, ValueError):
                print("--days needs a number")
                return 2
            rest = rest[:i] + rest[i + 2:]
        try:
            if verb == "recovery-keygen":
                pw = getpass.getpass("Passphrase for the offline recovery key: ")
                if pw != getpass.getpass("Again: "):
                    print("the two passphrases differ: nothing made")
                    return 1
                pub, fp = recovery_keygen(pw)
                print(f"RECOVERY KEY MADE: {pub}  fingerprint {fp}")
                print("Pinning it as recovery (your password, once); then move owner_recovery.pem OFFLINE:")
                ok, msg = M.trust_raw(bytes.fromhex(pub.read_text(encoding="utf-8").strip()), "recovery")
                print(("PINNED " if ok else "NOT PINNED YET ") + msg)
                return 0 if ok else 3
            if not rest:
                print("usage: fieldkit mandate order seal STATION [STATION ...] [--days N]")
                return 2
            files = seal(rest, getpass.getpass("Owner key passphrase: "), days=days)
        except (FileExistsError, FileNotFoundError, PermissionError, ValueError) as e:
            print(f"REFUSED: {e}")
            return 1
        print(f"SEALED {len(files)} order(s), epoch {_ledger()['epoch'] + 1}, valid {days} days")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
