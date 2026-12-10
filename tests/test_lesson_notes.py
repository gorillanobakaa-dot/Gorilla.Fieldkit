"""G11.32: a session in a linked worktree writes its lessons into the MAIN checkout's shared folder with a shell command
(`fieldkit lessons add`), and `fieldkit lessons collect` reads that folder plus the agents' notes folders."""
import json
import os
from pathlib import Path

from fieldkit.core import settings
from fieldkit.method import lessons


def _linked_worktree(tmp_path):
    """A main checkout (with a fieldkit/ folder) and a linked worktree pointing at it, made of plain files (no git)."""
    main = tmp_path / "main"
    (main / "fieldkit").mkdir(parents=True)
    gitdir = main / ".git" / "worktrees" / "wt"
    gitdir.mkdir(parents=True)
    (gitdir / "commondir").write_text("../..", encoding="utf-8")
    wt = tmp_path / "wt"
    wt.mkdir()
    (wt / ".git").write_text(f"gitdir: {gitdir}", encoding="utf-8")
    return main, wt


def test_a_worktree_lesson_lands_in_the_main_checkout(tmp_path, monkeypatch):
    main, wt = _linked_worktree(tmp_path)
    monkeypatch.delenv(lessons.NOTES_ENV, raising=False)
    monkeypatch.setattr(settings, "ROOT", wt)
    assert lessons.notes_dir() == main / "state" / "coordination" / "lessons"
    p = lessons.add("ship push refused  - ran privacy scan first", session="s 1/x", now=lambda: 0)
    assert p.parent == main / "state" / "coordination" / "lessons"
    assert p.name == "s-1-x.md"
    assert not (wt / "state").exists()
    lessons.add("second", session="s 1/x", now=lambda: 0)
    text = p.read_text(encoding="utf-8").splitlines()
    assert text[0] == "# Lessons: s-1-x"
    assert [ln.split(" ", 3)[3] for ln in text if ln.startswith("- ")] == [
        "ship push refused - ran privacy scan first", "second"]


def test_the_session_name_comes_from_the_agent_then_the_folder(tmp_path):
    assert lessons.session_name(cwd=tmp_path / "plan-progress-197f4d", env={}) == "plan-progress-197f4d"
    assert lessons.session_name(cwd=tmp_path / "x", env={"CODEX_SESSION_ID": "abc:1"}) == "abc-1"


def test_an_empty_lesson_is_refused(tmp_path):
    try:
        lessons.add("   ", folder=tmp_path)
    except ValueError:
        return
    raise AssertionError("an empty lesson was written")


def test_collect_reads_the_shared_folder_and_the_notes_globs(tmp_path):
    shared = tmp_path / "shared"
    lessons.add("one", session="a", folder=shared, now=lambda: 0)
    notes = tmp_path / "notes" / "group1"
    notes.mkdir(parents=True)
    (notes / "plan-progress-lessons.md").write_text(
        "# L\n\n1. first\n2. second\n\n| What | Fix |\n|---|---|\n| a | b |\n", encoding="utf-8")
    (notes / "other.md").write_text("- not a lesson file\n", encoding="utf-8")
    rows = lessons.collect(folder=shared, globs=[str(tmp_path / "notes" / "*" / "*lessons*.md")])
    got = {(Path(r["file"]).name, r["source"], r["lessons"]) for r in rows}
    assert got == {("a.md", "shared", 1), ("plan-progress-lessons.md", "notes", 3)}


def test_note_globs_skip_an_unset_variable_and_read_local_and_env(tmp_path):
    data = tmp_path / "lessons.yaml"
    data.write_text('notes_globs:\n  - "${NOPE_NOT_SET}/x/*.md"\n  - "${HERE}/y/*.md"\n', encoding="utf-8")
    env = {"HERE": str(tmp_path), lessons.GLOBS_ENV: os.pathsep.join(["/e1/*.md", "/e2/*.md"])}
    got = lessons.note_globs(path=data, env=env, local={"lessons": {"notes_globs": ["/l/*.md"]}})
    assert got == [f"{tmp_path}/y/*.md", "/l/*.md", "/e1/*.md", "/e2/*.md"]


def test_the_shipped_globs_include_the_side_session_notes():
    from fieldkit.core.settings import read_file
    globs = read_file(lessons.NOTES_DATA)["notes_globs"]
    assert any("side-session-notes" in g and "lessons" in g for g in globs)


def test_the_cli_adds_and_collects(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(lessons.NOTES_ENV, str(tmp_path))
    monkeypatch.setenv(lessons.GLOBS_ENV, str(tmp_path / "none" / "*.md"))
    monkeypatch.setattr(lessons, "NOTES_DATA", tmp_path / "no-data.yaml")      # this computer's notes stay out
    monkeypatch.setattr(settings, "local_settings", lambda: {})
    assert lessons.main(["add", "CI", "red", "on", "cmdtree", "--session", "w1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["file"].endswith("w1.md")
    assert lessons.main(["collect", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["lessons"] == 1 and out["files"][0]["source"] == "shared"
