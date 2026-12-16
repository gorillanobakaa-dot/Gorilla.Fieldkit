"""G14.33 stage 3: the hub fans out read-only probes only, and trusts a carried answer only with a good seal."""
import pytest

from fieldkit.peers import link_hub
from fieldkit.peers.link_devkey import device_key

HK = b"h" * 32


def test_sweep_asks_each_device_and_survives_a_dead_one():
    def call(req, timeout, device):
        if device == "dead":
            raise OSError("no route")
        return {"ok": True, "text": device + ":" + req["name"]}
    r = link_hub.sweep("git-status", ["vaio", "dead", "l15"], call)
    assert r["vaio"]["text"] == "vaio:git-status" and r["l15"]["ok"]
    assert r["dead"]["ok"] is False and "no route" in r["dead"]["error"]


def test_sweep_refuses_a_write_probe():
    with pytest.raises(ValueError):
        link_hub.sweep("claude-settings-set", ["vaio"], lambda *a, **k: {"ok": True})


def test_sealed_answer_round_trip_and_tamper():
    doc = link_hub.seal("vaio", device_key(HK, "vaio"), "update-status", {"ok": True, "text": "behind 3"})
    assert link_hub.open_sealed(doc, HK) == ({"ok": True, "text": "behind 3"}, None)
    forged = dict(doc, result={"ok": True, "text": "current"})
    assert link_hub.open_sealed(forged, HK) == (None, "bad signature")
    assert link_hub.open_sealed(dict(doc, device="l15"), HK)[1] == "bad signature"


def test_sealed_answer_revoked_or_stale_is_refused():
    doc = link_hub.seal("vaio", device_key(HK, "vaio"), "git-status", {"ok": True}, now=lambda: 1000)
    assert "revoked" in link_hub.open_sealed(doc, HK, {"vaio"}, now=lambda: 1000)[1]
    assert "stale" in link_hub.open_sealed(doc, HK, now=lambda: 1000 + link_hub.MAX_AGE + 1)[1]
