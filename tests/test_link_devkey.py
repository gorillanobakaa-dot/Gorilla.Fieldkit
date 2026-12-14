"""G14.33 stage 2: a per-device key signs only read-only probes, only as itself, and can be revoked alone."""
import hashlib
import hmac
import time

from fieldkit.peers import link, link_devkey

HK = b"h" * 32


def _signed(k, **req):
    req = dict(req, v=1, ts=int(time.time()), nonce=str(time.time_ns()))
    req["mac"] = hmac.new(k, link._canon(req), hashlib.sha256).hexdigest()
    return req


def test_device_key_differs_per_device():
    assert link_devkey.device_key(HK, "vaio") != link_devkey.device_key(HK, "l15")


def test_device_key_reads_but_cannot_write(tmp_path, monkeypatch):
    monkeypatch.setattr(link, "home", lambda: tmp_path)
    v = link.Verifier(HK)
    dk = link_devkey.device_key(HK, "vaio")
    assert v.check(_signed(dk, verb="probe", name="git-status", device="vaio")) is None
    assert "read-only" in v.check(_signed(dk, verb="job", device="vaio"))
    assert v.check(_signed(dk, verb="probe", name="git-status", device="l15")) == "bad signature"


def test_revoked_device_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(link, "home", lambda: tmp_path)
    (tmp_path / link_devkey.REVOKED_FILE).write_text('["VAIO"]', encoding="utf-8")
    dk = link_devkey.device_key(HK, "vaio")
    assert "revoked" in link.Verifier(HK).check(_signed(dk, verb="probe", name="git-status", device="vaio"))


def test_enroll_file_holds_device_key_not_household(tmp_path):
    p = link_devkey.enroll(HK, "vaio", tmp_path / "e.json")
    t = p.read_text(encoding="utf-8")
    assert HK.hex() not in t and link_devkey.device_key(HK, "vaio").hex() in t
