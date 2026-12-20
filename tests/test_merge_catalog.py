"""Merge group 16 (catalog): tools list and tools find hide tb-* and prog-* cards by default; --all shows them."""
import json

from fieldkit import cli
from fieldkit.desk import discover, finder, registry

SAMPLE_CARDS = [
    {"id": "doctor", "title": "Core doctor check", "harness": "fieldkit", "platforms": ["windows", "linux"]},
    {"id": "tb-sample-widget", "title": "Toolbox sample widget", "harness": "toolbox", "platforms": ["windows"]},
    {"id": "prog-sample-widget", "title": "Program sample widget", "harness": "fieldkit", "platforms": ["windows"]},
]


def test_tools_list_hides_tb_and_prog_by_default_and_shows_with_all(monkeypatch, capsys):
    monkeypatch.setattr(registry, "load", lambda *a, **kw: list(SAMPLE_CARDS))
    monkeypatch.setattr(discover, "discover", lambda *a, **kw: [])

    assert cli.main(["tools", "list", "--json"]) == 0
    default_ids = [t["id"] for t in json.loads(capsys.readouterr().out)]
    assert "doctor" in default_ids
    assert "tb-sample-widget" not in default_ids
    assert "prog-sample-widget" not in default_ids

    assert cli.main(["tools", "list", "--all", "--json"]) == 0
    all_ids = [t["id"] for t in json.loads(capsys.readouterr().out)]
    assert {"doctor", "tb-sample-widget", "prog-sample-widget"} <= set(all_ids)


def test_tools_find_hides_tb_and_prog_by_default_and_shows_with_all(monkeypatch, capsys):
    monkeypatch.setattr(registry, "load", lambda *a, **kw: list(SAMPLE_CARDS))
    monkeypatch.setattr(finder, "search", lambda *a, **kw: [])

    assert cli.main(["tools", "find", "sample", "widget", "--json"]) == 3
    capsys.readouterr()

    assert cli.main(["tools", "find", "sample", "widget", "--all", "--json"]) == 0
    found_ids = [t["id"] for t in json.loads(capsys.readouterr().out)]
    assert {"tb-sample-widget", "prog-sample-widget"} <= set(found_ids)
