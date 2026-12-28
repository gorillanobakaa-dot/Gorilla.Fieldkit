from fieldkit.method import ownerfiles


class R:
    def __init__(self, out):
        self.returncode, self.stdout, self.stderr = 0, out, ""


def test_g19_528_gate_says_the_guarded_change_has_its_yes(monkeypatch, capsys):
    f = "fieldkit/autopilot/breaker.py"
    monkeypatch.setattr(ownerfiles.inbox, "items", lambda _: [{"n": 657, "approved": True, "text": f}])
    outs = iter([f + "\n", "x\n\nOwner-approved: inbox 657\n"])
    assert ownerfiles.gate(".", run=lambda *a, **k: R(next(outs))) is None
    assert "has the owner's yes (inbox 657)" in capsys.readouterr().out
