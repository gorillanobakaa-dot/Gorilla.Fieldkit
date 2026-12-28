from fieldkit.method import ownerfiles


class R:
    def __init__(self, out):
        self.returncode, self.stdout, self.stderr = 0, out, ""


def test_g19_528_gate_says_the_guarded_change_has_its_yes(monkeypatch, capsys):
    f = "fieldkit/autopilot/breaker.py"
    monkeypatch.setattr(ownerfiles, "approved_text", lambda numbers: f)
    monkeypatch.setattr(ownerfiles, "finding", lambda files, messages, text_of=None: ownerfiles.finding.__wrapped__(files, messages, lambda n: f) if False else None)
    outs = iter([f + "\n", "x\n\nOwner-approved: inbox 657\n"])
    assert ownerfiles.gate(".", run=lambda *a, **k: R(next(outs))) is None
    assert "has the owner's yes (inbox 657)" in capsys.readouterr().out
