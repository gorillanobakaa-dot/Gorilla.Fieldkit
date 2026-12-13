"""G9.20: brain search, rebuild, write and recall on a small fixture store (never the owner's real brain.db)."""
import sqlite3

import pytest

from fieldkit.brain import brain


@pytest.fixture()
def store(tmp_path, monkeypatch):
    root = tmp_path / "SECOND.BRAIN"
    b = root / "Chroma.DB.and.Brain.xml" / "Brain"
    b.mkdir(parents=True)
    (b / "Audio_Underrun.xml").write_text("<concept><title>t</title><human_rationale>PROBLEM: the audio crackles under load"
                                          "</human_rationale><execution_logic>SOLUTION: raise the pipewire quantum"
                                          "</execution_logic></concept>", encoding="utf-8")
    (b / "Broken.xml").write_text("<concept><oops>video stutters on wayland", encoding="utf-8")
    monkeypatch.setenv("FIELDKIT_BRAIN_DIR", str(root))
    return root / "Chroma.DB.and.Brain.xml"


def test_rebuild_then_search_finds_exact_and_partial_words(store):
    r = brain.rebuild()
    assert r["ok"] and r["xml"] == 2 and r["concepts"] == 2 and "warning" in r
    h = brain.search(["pipewire", "quantum"])
    assert [x["name"] for x in h] == ["Audio_Underrun"] and h[0]["match"] == "all"
    h = brain.search(["pipewire", "zzzzqq"])          # no concept has both: any word is the second try
    assert h and h[0]["match"] == "any"
    assert [x["name"] for x in brain.search(["wayland"])] == ["Broken"]          # an unparseable file is kept whole
    assert brain.search(["nothing", "here"]) == []


def test_search_survives_fts_syntax_in_the_words(store):
    brain.rebuild()
    assert brain.search(['quantum"', "NEAR(", "*"]) is not None


def test_rebuild_keeps_the_old_database_and_refuses_an_empty_store(store, tmp_path):
    brain.rebuild()
    r = brain.rebuild()
    assert r["backup"] and (store / "brain.db").is_file() and not (store / "brain.db.new").exists()
    assert brain.rebuild(store=tmp_path / "nowhere", root=tmp_path)["ok"] is False
    assert not (tmp_path / "nowhere" / "brain.db").exists()


def test_dry_run_changes_nothing(store):
    r = brain.rebuild(dry_run=True)
    assert r["ok"] and not (store / "brain.db").exists()


def test_write_lesson_is_xml_first_then_sqlite_and_never_overwrites(store):
    brain.rebuild()
    r = brain.write_lesson("VA-API fails closed", "init error", "fall back to software")
    assert r["ok"] and r["sqlite"] == "updated" and (store / "Brain" / "VA_API_fails_closed.xml").is_file()
    assert [x["name"] for x in brain.search(["fall", "software"])] == ["VA_API_fails_closed"]
    assert brain.write_lesson("VA-API fails closed", "x", "y")["ok"] is False
    # the XML is the truth: a rebuild keeps the lesson
    brain.rebuild()
    assert brain.search(["software"])
    c = sqlite3.connect(store / "brain.db")
    assert c.execute("select count(*) from concepts_fts").fetchone()[0] == c.execute("select count(*) from concepts").fetchone()[0]


def test_recall_without_chromadb_says_so_and_never_installs(store, monkeypatch, capsys):
    import builtins
    real = builtins.__import__

    def no_chroma(name, *a, **k):
        if name.startswith("chromadb"):
            raise ImportError(name)
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", no_chroma)
    assert brain.recall(["audio"]) is None
    assert brain.main(["recall", "audio"]) == 3
    err = capsys.readouterr().err
    assert "never installs" in err and "brain search" in err


def test_missing_store_is_reported_not_created(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FIELDKIT_BRAIN_DIR", str(tmp_path / "gone"))
    assert brain.main(["search", "x"]) == 3
    assert "FIELDKIT_BRAIN_DIR" in capsys.readouterr().err
    assert not (tmp_path / "gone").exists()
