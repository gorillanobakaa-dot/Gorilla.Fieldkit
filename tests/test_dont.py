"""The DON'T / DO list (owner 2026-12-22): the experience of the audit reaches every harness, and stays checked."""
from pathlib import Path

from fieldkit.cookbook import skeleton
from fieldkit.method import lessons, mistakes

ROOT = Path(__file__).resolve().parent.parent
GOOD = {"id": "guard.x", "dont": "a", "cost": "b", "do": "c", "proof": "AGENTS.md"}


def why(*rules):
    return " | ".join(f["why"] for f in mistakes.dont_check(list(rules), root=ROOT, projects=[]))


def test_the_list_in_the_repository_is_sound_and_every_project_links_it():
    assert mistakes.dont_check() == []
    assert len(mistakes.dont_load()) >= 30
    assert len(sorted((ROOT / "projects").glob("*/project.yaml"))) >= 6
    assert "`fk dont`" in (ROOT / "AGENTS.md").read_text(encoding="utf-8")


def test_a_rule_with_a_gap_is_a_finding():
    assert why(GOOD) == ""
    assert "proof tests/not_there.py is not a file" in why(dict(GOOD, proof="tests/not_there.py"))
    assert why(dict(GOOD, proof="open: the gate is not built")) == ""
    assert "cost is blank" in why(dict(GOOD, cost=" "))
    assert "do is blank" in why(dict(GOOD, do=""))
    assert "AREA.short-name" in why(dict(GOOD, id="nowhere.x"))
    assert "duplicate id" in why(GOOD, GOOD)


def test_a_project_that_does_not_link_the_list_is_a_finding(tmp_path):
    (tmp_path / "projects" / "newone").mkdir(parents=True)
    f = tmp_path / "projects" / "newone" / "project.yaml"
    f.write_text("id: newone\ncookbook:\n  - {repo: fieldkit, path: projects/newone/cookbook.yaml}\n", encoding="utf-8")
    found = mistakes.dont_check([], root=tmp_path, projects=[f])
    assert [x["id"] for x in found] == ["newone"] and "does not link fieldkit/method/dont.yaml" in found[0]["why"]
    f.write_text(f.read_text(encoding="utf-8") + "  - {repo: fieldkit, path: fieldkit/method/dont.yaml}\n", encoding="utf-8")
    assert mistakes.dont_check([], root=tmp_path, projects=[f]) == []


def test_a_harness_front_page_without_the_link_is_a_finding(tmp_path):
    found = {x["id"] for x in mistakes.dont_check([], root=tmp_path)}       # an empty tree: no page names it
    assert found == set(mistakes.DONT_LINKED)
    for d in mistakes.DONT_LINKED:
        (tmp_path / d).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / d).write_text("see `fk dont`\n", encoding="utf-8")
    assert mistakes.dont_check([], root=tmp_path) == []


def test_a_new_project_is_born_with_the_link():
    made = skeleton.files("newone", "New One", "a purpose", "acme/NewOne", "newone")
    assert any(mistakes.DONT_REF in text for name, text in made.items() if name.endswith("project.yaml"))


def test_fk_dont_shows_one_line_each_and_whole_rules_for_words(capsys):
    assert lessons.main(["dont"]) == 0
    out = capsys.readouterr().out
    assert "guard.judge-the-action" in out and "NEXT: fk dont AREA" in out and "COST" not in out
    assert lessons.main(["dont", "port"]) == 0
    out = capsys.readouterr().out
    assert "port.measure-first" in out and "  DON'T  " in out and "  DO     " in out and "  PROOF  " in out
    assert lessons.main(["dont", "zzz-no-such-word"]) == 0
    assert "no rule holds" in capsys.readouterr().out


def test_the_lessons_check_reads_the_list(monkeypatch, capsys):
    monkeypatch.setattr(mistakes, "dont_load", lambda path=None: [dict(GOOD, do="")])
    monkeypatch.setattr(lessons, "check", lambda *a, **k: [])
    monkeypatch.setattr(lessons, "conduct_check", lambda *a, **k: [])
    monkeypatch.setattr(mistakes, "check", lambda *a, **k: [])
    assert lessons.main(["check"]) == 3
    assert "do is blank" in capsys.readouterr().out
