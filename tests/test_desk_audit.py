from fieldkit.desk import audit


def test_missing_binary_says_how_to_build(monkeypatch, capsys):
    monkeypatch.setattr(audit, "find_binary", lambda: None)
    assert audit.main(["deps"]) == 1
    assert "emerge run gorilla-audit" in capsys.readouterr().err


def test_arguments_pass_through(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(audit, "find_binary", lambda: tmp_path / "ga")
    monkeypatch.setattr(audit.fkproc, "call", lambda cmd, **kw: seen.setdefault("cmd", cmd) and 0)
    audit.main(["md", "x.pdf"])
    assert seen["cmd"][1:] == ["md", "x.pdf"]


def test_guard_runs_the_audit_under_the_fieldkit_guard(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(audit, "find_binary", lambda: tmp_path / "ga")
    monkeypatch.setattr(audit.fkproc, "call", lambda cmd, **kw: seen.setdefault("cmd", cmd) and 0)
    audit.main(["audit", "x", "--guard"])
    assert seen["cmd"][1:] == ["-m", "fieldkit", "guard", "--", str(tmp_path / "ga"), "audit", "x"]
