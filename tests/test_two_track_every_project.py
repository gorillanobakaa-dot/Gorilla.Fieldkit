"""G19.203: the two-track documentation is a named step of every project, at the start and in the brief."""
import json
from pathlib import Path

import yaml

from fieldkit.cookbook import cli
from fieldkit.project import starter

ROOT = Path(__file__).resolve().parent.parent


def test_every_project_cookbook_has_the_procedure_with_its_four_steps():
    books = sorted((ROOT / "projects").glob("*/cookbook.yaml"))
    assert len(books) >= 6
    for b in books:
        procs = {p["id"]: p for p in yaml.safe_load(b.read_text(encoding="utf-8"))["procedures"]}
        assert "document-two-tracks" in procs, b.parent.name
        assert [s["id"] for s in procs["document-two-tracks"]["steps"]] == ["D1", "D2", "D3", "D4"], b.parent.name


def test_a_new_project_gets_both_starting_documents(tmp_path):
    r = starter.new("demo", tmp_path, goal="Sort photos by date")
    assert {"docs/FOR-EVERYONE.md", "docs/FOR-DEVELOPERS.md"} <= set(r["wrote"])
    for name in ("FOR-EVERYONE.md", "FOR-DEVELOPERS.md"):
        text = (tmp_path / "demo" / "docs" / name).read_text(encoding="utf-8")
        assert "Sort photos by date" in text and "document-two-tracks" in text


def test_the_session_brief_names_the_procedure(capsys, monkeypatch):
    monkeypatch.setattr(cli.registry, "by_cwd", lambda cwd: {"id": "gorilla-web"})
    monkeypatch.setattr(cli, "build", lambda proj: {})
    monkeypatch.setattr(cli, "render", lambda p, n: "BRIEF")
    cli.hook(json.dumps({"cwd": "x"}))
    assert "fieldkit cookbook next gorilla-web document-two-tracks" in capsys.readouterr().out
