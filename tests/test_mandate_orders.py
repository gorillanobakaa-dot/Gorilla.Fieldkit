"""G11.3: the owner's signing key is the authority for the Zero seat (sealed orders, epoch, expiry, nonce, recovery)."""
import json

import pytest

from fieldkit.mandate import mandate as M
from fieldkit.mandate import orders as O
from test_mandate import _guarded_store

PW = "correct horse battery"
T0 = 1_800_000_000.0


@pytest.fixture
def home(tmp_path, monkeypatch):
    _guarded_store(monkeypatch, tmp_path / "guarded")
    monkeypatch.setattr(M, "home", lambda: tmp_path / "home")
    pub, _ = M.keygen(PW)
    assert M.trust_raw(bytes.fromhex(pub.read_text().strip()))[0]
    return tmp_path


def test_seal_redeem_in_station_order(home):
    O.seal(["a@x", "b@y"], PW, now=T0)
    r = O.redeem(T0 + 5)
    assert r["ok"] and r["to"] == "a@x"
    assert O.status(T0 + 6)["epoch"] == 1


def test_replayed_copy_is_refused(home):
    (p,) = O.seal(["a@x"], PW, now=T0)
    o = json.loads(p.read_text())
    assert O.accept(o, T0 + 1)[0]
    ok, why = O.accept(o, T0 + 2)
    assert not ok and "already used" in why


def test_same_epoch_new_nonce_ok(home):
    assert O.accept(O.sign_order("a@x", PW, 1, T0), T0)[0]
    assert O.accept(O.sign_order("b@y", PW, 1, T0), T0)[0]


def test_old_epoch_refused(home):
    old = O.sign_order("a@x", PW, 1, T0)
    assert O.accept(O.sign_order("b@y", PW, 3, T0), T0)[0]
    ok, why = O.accept(old, T0)
    assert not ok and "stale epoch" in why


def test_expired_refused(home):
    o = O.sign_order("a@x", PW, 1, T0, days=1)
    ok, why = O.verify_order(o, T0 + 2 * 86400)
    assert not ok and why == "expired"


def test_tampered_target_refused(home):
    o = O.sign_order("a@x", PW, 1, T0)
    o["to"] = "evil@z"
    ok, why = O.verify_order(o, T0)
    assert not ok and "signature" in why


def test_unpinned_key_refused(home):
    o = O.sign_order("a@x", PW, 1, T0)
    o["key"] = "0000-0000-0000-0000"
    assert not O.verify_order(o, T0)[0]


def test_wrong_passphrase_signs_nothing(home):
    with pytest.raises(PermissionError):
        O.seal(["a@x"], "wrong wrong wrong", now=T0)
    assert not list(O._dir().glob("sealed-*"))


def test_recovery_key_signs_only_when_pinned_as_recovery(home):
    pub, _ = O.recovery_keygen("another long passphrase")
    o = O.sign_order("a@x", "another long passphrase", 1, T0, role="recovery")
    assert not O.verify_order(o, T0)[0]                       # not pinned yet
    assert M.trust_raw(bytes.fromhex(pub.read_text().strip()), "recovery")[0]
    assert O.verify_order(o, T0)[0]
    assert not O.verify_order(dict(o, role="owner"), T0)[0]   # never passes as the owner key


def test_witness_votes_never_decide(home):
    O.seal(["a@x"], PW, now=T0)
    r = O.redeem(T0 + 1, witnesses={"macbook-air": False})
    assert r["ok"] and r["witness_votes"] == {"macbook-air": False}


def test_nothing_sealed_is_a_plain_refusal(home):
    r = O.redeem(T0)
    assert not r["ok"] and "seal" in r["why"]


def test_seal_needs_a_terminal(home, monkeypatch):
    monkeypatch.setattr(O, "_tty", lambda: False)
    assert O.main(["seal", "a@x"]) == 3


def test_mandate_cli_routes_order(home, capsys):
    assert M.main(["order", "status"]) == 0
    assert '"epoch"' in capsys.readouterr().out
