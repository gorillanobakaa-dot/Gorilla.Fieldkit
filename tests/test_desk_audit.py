import json

from fieldkit.desk import audit, auditdocs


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


def test_review_tools_names_the_toolkit_fieldkit_carries(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(audit, "find_binary", lambda: tmp_path / "ga")
    monkeypatch.setattr(audit.fkproc, "call", lambda cmd, **kw: seen.setdefault("cmd", cmd) and 0)
    audit.main(["audit", "x", "--review-tools"])
    assert seen["cmd"][1:4] == ["audit", "x", "--review-tool"] and seen["cmd"][4].endswith("code_review.py")


def test_the_documents_say_only_what_the_run_found(monkeypatch, tmp_path, capsys):
    run, out, tool = tmp_path / "run", tmp_path / "docs", tmp_path / "gen.py"
    run.mkdir()
    manifest = {"scope": {"path": "/x/plans", "first_day": "2026-01-01"},
                "stages": [{"name": "inventory", "status": "done", "reason": ""},
                           {"name": "remote-git", "status": "unavailable", "reason": "--offline"}]}
    found = {"id": "F-1", "rule": "stash", "priority": 2, "project": "work", "what": "work put aside", "evidence": "here"}
    (run / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (run / "findings.ndjson").write_text(json.dumps(found) + "\n", encoding="utf-8")
    both = auditdocs.documents(*auditdocs.evidence(run), run)
    assert both["developer"]["reference"]["open_items"][0]["item"] == "F-1 work: work put aside (here)"
    assert both["layman"]["what_is_still_missing"] == [{"item": "remote-git", "practical_impact": "unavailable: --offline"}]
    assert "1 findings (P0: 0, P1: 0, P2: 1, P3: 0)" in both["developer"]["concept"]["after_state"]

    # A stand-in generator: it writes the documents the real one writes, or fails.
    monkeypatch.setattr(auditdocs, "generator", lambda: tool)
    real = auditdocs.fkproc.run

    def run_it(cmd, **kw):
        if cmd[1] == "report":
            return type("Done", (), {"returncode": 3, "stderr": ""})()
        return real(cmd, **kw)

    monkeypatch.setattr(auditdocs.fkproc, "run", run_it)
    assert auditdocs.main([str(run), "--out", str(out)], tmp_path / "ga") == 3, "no generator"
    tool.write_text("import sys\nsys.exit(1)\n", encoding="utf-8")
    assert auditdocs.main([str(run), "--out", str(out)], tmp_path / "ga") == 3, "a generator that fails"
    tool.write_text("import pathlib, sys\nout = pathlib.Path(sys.argv[sys.argv.index('--output-dir') + 1])\n"
                    "[(out / f'audit_session_{t}.md').write_text('x') for t in ('layman', 'developer')]\n", encoding="utf-8")
    assert auditdocs.main([str(run), "--out", str(out)], tmp_path / "ga") == 0
    assert "audit_session_layman.md" in capsys.readouterr().out


def test_find_starts_the_audit_of_the_folder_a_person_names(monkeypatch, tmp_path):
    from fieldkit import agent
    from fieldkit.desk import findstart
    seen = {}

    def run(name, inputs, **kw):
        seen.update(name=name, inputs=inputs, card=kw["cards"][0])
        return {"ok": True, "output": "done"}

    monkeypatch.setattr(agent, "run", run)
    assert findstart.start("tool:gorilla-audit", ask=lambda *_: str(tmp_path), at_keyboard=lambda: True) == 0
    assert seen["card"]["entry"][1:] == ["-m", "fieldkit", "audit", "audit"] and seen["card"]["safety"] == "read-only"
    assert str(tmp_path) in str(seen["inputs"]["command"])
