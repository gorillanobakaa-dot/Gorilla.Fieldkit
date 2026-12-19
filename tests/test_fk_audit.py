"""fk audit (I-43): one command for every audit; `requests` judges owner messages against git and PRs with no model."""
import datetime as dt
import json

from fieldkit import audit_requests as R, auditall, cli

NOW = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)


def test_the_old_audits_are_subcommands(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "main", lambda args: seen.append(args) or 0)
    for sub in auditall.ROUTES:
        assert auditall.main([sub, "--json"]) == 0
    assert seen == [route + ["--json"] for route in auditall.ROUTES.values()]


def test_loss_audit_is_a_subcommand(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "main", lambda args: seen.append(args) or 0)
    assert auditall.main(["loss", "t1"]) == 0
    assert seen == [["build-harness", "loss-audit", "t1"]]
    assert "fk audit loss" in auditall.__doc__


def test_one_man_page_names_every_audit_subcommand():
    import pathlib
    import yaml
    man = yaml.safe_load((pathlib.Path(auditall.__file__).parent / "desk" / "man.yaml").read_text(encoding="utf-8"))
    see = " ".join(man["pages"]["audit"]["see"])
    for sub in auditall.ROUTES:
        assert f"fk audit {sub}" in see, sub


def rec(text, **more):
    return dict({"type": "user", "timestamp": "2026-11-30T10:00:00Z", "message": {"content": text}}, **more)


def test_only_what_the_owner_typed_counts():
    assert R.message_of(rec("add a converter for markdown documents"))[1].startswith("add a converter")
    for no in (rec("yes go on"), rec("<system-reminder>x y z w</system-reminder>"),
               rec("a b c d e", isSidechain=True), {"type": "assistant"},
               rec([{"type": "tool_result", "content": "one two three four"}])):
        assert R.message_of(no) is None, no


def test_status_comes_from_the_evidence():
    items = [{"kind": "PR", "name": "r #12", "number": 12, "text": "markdown converter for office documents", "merged": True},
             {"kind": "local commit", "name": "r abc", "text": "sidebar placement of sessions", "merged": False}]
    assert R.judge("please add a markdown converter for office documents", items)[0] == "DONE"
    assert R.judge("check sidebar placement now", items)[0] == "PARTIAL"
    assert R.judge("repair the printer driver", items)[0] == "MISSING"
    assert R.judge("what happened to #12 anyway", items)[0] == "DONE"


def test_the_report_has_the_audit_shape_and_says_what_was_not_read(tmp_path, capsys):
    log = tmp_path / "t" / "s.jsonl"
    log.parent.mkdir()
    log.write_text(json.dumps(rec("repair the printer driver today")) + chr(10), encoding="utf-8")
    code = R.main(["--days", "7", "--offline", "--repo", str(tmp_path), "--transcripts", str(log.parent)], today=NOW)
    out = capsys.readouterr().out
    assert code == 3 and "| 1 | MISSING |" in out and "pull requests not read (--offline)" in out
    for part in ("## A.", "## B.", "## C.", "## D.", "## F."):
        assert part in out


def test_every_old_audit_card_points_at_its_fk_audit_subcommand():
    """G14.43: one audit tool. Each old card says which `fk audit` subcommand it is, so a search leads to one command."""
    from pathlib import Path
    import yaml
    cards = yaml.safe_load((Path(auditall.__file__).parent / "desk" / "tools.yaml").read_text(encoding="utf-8"))["tools"]
    for sub, route in auditall.ROUTES.items():
        full = ["python", "-m", "fieldkit", *route]
        hits = [c for c in cards if c.get("entry") == full]
        for card in hits:
            assert card["title"].startswith(f"fk audit {sub}: "), card["id"]
        # a tool merged into one card (modes) is still found by its `fk audit` name
        merged = [c for c in cards if full in (c.get("modes") or {}).values()]
        for card in merged:
            assert f"fk audit {sub}" in card["title"], card["id"]
        # a tool folded into a big tool (phase 2) is a subcommand mode of the parent card
        parent = [] if (hits or merged) else [c for c in cards if c.get("entry") == full[:-1]]
        for card in parent:
            assert any(str(d).startswith(f"fk audit {sub}: ") for d in (card.get("modes") or {}).values()), card["id"]
        assert hits or merged or parent, sub
