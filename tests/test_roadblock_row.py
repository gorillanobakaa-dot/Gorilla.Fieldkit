"""G19.149: a roadblock said in a note gets a plan row, whether Zero reads the note or not."""
import pytest

from fieldkit import gaps, planrows
from fieldkit.core import settings
from fieldkit.gaps import roadblock
from fieldkit.lifecycle import slotfill
from fieldkit.zero import net

ME, NOW = "claude:me@L15", 1_800_000_000


@pytest.fixture(autouse=True)
def place(tmp_path, monkeypatch):
    monkeypatch.setenv("FIELDKIT_LINK_HOME", str(tmp_path / "link"))
    monkeypatch.setenv("FIELDKIT_COORDINATION_DIR", str(tmp_path / "coord"))
    (tmp_path / "coord").mkdir()
    monkeypatch.setattr(settings, "state_root", lambda root=None: tmp_path / "main")
    monkeypatch.setattr(gaps, "ROWS", tmp_path / "tracked")
    monkeypatch.setattr(net, "is_open", lambda n: True)
    monkeypatch.setattr(net, "resolve_to", lambda *a, **k: ("claude:zero@L15", "", ""))
    return tmp_path


def _send(text, **kw):
    return net.send_note(ME, text, "zero", channels=[], now=NOW, wake=lambda *a: None, **kw)["plan_row"]


def _rows(place):
    return slotfill.file_rows(place / "main" / "state" / "gaps" / "rows")


def test_a_roadblock_sent_to_zero_is_an_open_row_the_keeper_reads(place):
    assert _send("the queue is fine") == "" and not roadblock.folder().exists()
    said = _send("ROADBLOCK: the merge queue crashes on an empty label")
    assert _send("Roadblock: the merge queue crashes on an  empty label").endswith("on the plan already")
    assert " written" in _send("two runs start at once", roadblock=True)
    rows = _rows(place)
    assert len(rows) == 2 and any(r["row"] in said for r in rows) and all(slotfill._open(r["state"]) for r in rows)
    assert all(planrows.ID.match(r["row"]) for r in rows)
    assert any("merge queue crashes" in r["what"] for r in rows)


def test_the_command_itself_says_the_row(monkeypatch, capsys):
    monkeypatch.setattr(net, "send", lambda me, text, to, flash, ack: {"entry": {"id": "M1", "to": to}, "pushed": []})
    for said in (["a runner hangs", "--roadblock"], ["ROADBLOCK a runner is gone"]):
        assert net.main(["send", *said, "--as", "codex:x"]) == 0
        assert "PLAN ROW G11.45-roadblock-" in capsys.readouterr().out


def test_a_row_that_cannot_be_written_is_said_and_the_note_still_goes(monkeypatch):
    def full(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(roadblock, "write", full)
    r = net.send_note(ME, "roadblock: x", "zero", channels=[], now=NOW, wake=lambda *a: None)
    assert r["entry"]["id"] and r["plan_row"].startswith("NO PLAN ROW") and "disk full" in r["plan_row"]


def test_the_daily_look_leaves_a_roadblock_until_main_tracks_its_row(place, monkeypatch):
    monkeypatch.setattr(gaps, "scan", lambda *a, **k: [])
    ident, new = roadblock.write("roadblock: a mandate ends", ME)
    d = place / "main" / "state" / "gaps"
    assert new and gaps.daily(d, now=NOW) == [] and [r["row"] for r in _rows(place)] == [ident]
    wt = place / "wt" / "fieldkit" / "gaps"                          # the job that takes the row makes it a tracked one
    wt.mkdir(parents=True)
    (wt / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.chdir(wt)
    assert gaps.main(["rows", "--write"]) == 0
    copy = place / "wt" / "docs" / "plan" / "rows" / f"{ident}.md"
    text = copy.read_text(encoding="utf-8")
    assert "a mandate ends" in planrows.parse(text)["text"]
    gaps.ROWS.mkdir()
    (gaps.ROWS / copy.name).write_text(text.replace("state: OPEN", "state: DONE"), encoding="utf-8")
    gaps.daily(d, now=NOW + 90000)
    assert _rows(place) == [] and (d / "closed" / copy.name).is_file()
    again, new = roadblock.write("roadblock: a mandate ends", ME)      # it came back after the repair: a new row
    assert new and again != ident
