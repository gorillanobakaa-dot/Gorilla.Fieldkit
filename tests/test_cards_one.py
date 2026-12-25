"""G19.152-154: one card builds alone; dual-track passes every argument; the roadmap counts like the master plan."""
from unittest import mock

from fieldkit import cli, masterplan, planrows
from fieldkit.desk import cards
from fieldkit.gdocs import releasedocs
from fieldkit.roadmap import core


def test_show_builds_one_card_not_all():
    with mock.patch.object(cards, "_build_cards", side_effect=AssertionError("built all")), \
         mock.patch.object(cards, "curated_card", wraps=cards.curated_card) as one:
        c = cards.one_card("dual-track")
    assert c and c["id"] == "dual-track" and one.call_count == 1


def test_dual_track_passes_leading_option(tmp_path):
    from fieldkit import proc
    tool = tmp_path / "toolbox" / "dual-track-doc-generator" / "dual_track.py"
    tool.parent.mkdir(parents=True)
    tool.write_text("")
    with mock.patch.object(proc, "run") as run, mock.patch("fieldkit.core.settings.expand", return_value=str(tmp_path)):
        run.return_value.returncode = 0
        assert cli._main(["dual-track", "release-prep", "--input", "F.md"]) == 0
    sent = run.call_args[0][0]
    assert sent[-2:] == ["--input", "F.md"] and "--" not in sent


def test_failed_release_docs_name_the_page_check():
    r = {"ok": False, "sources": 1, "problems": ["x"], "documents": {}}
    assert any("release-page check" in x for x in releasedocs.lines(r))


def test_roadmap_count_is_the_master_plan_count(tmp_path):
    want = masterplan.counts(planrows.ROOT)["left"]
    got = core.plan_summary(planrows.ROOT, "folder", {})
    assert got["left"] == want


def test_all_cards_saves_what_it_built_when_the_waiter_gives_up(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(cards, "CACHE", tmp_path / "cards.json")
    monkeypatch.setattr(cards, "_signature", lambda: "s")

    def slow(built=None, known=None):
        built.append({"id": "a"})
        raise KeyboardInterrupt
    monkeypatch.setattr(cards, "_build_cards", slow)
    try:
        cards.all_cards()
    except KeyboardInterrupt:
        pass
    saved = json.loads((tmp_path / "cards.json").read_text())
    assert saved["partial"] and [c["id"] for c in saved["cards"]] == ["a"]
    seen = {}
    monkeypatch.setattr(cards, "_build_cards", lambda built=None, known=None: seen.update(known) or [{"id": "a"}, {"id": "b"}])
    assert len(cards.all_cards()) == 2 and "a" in seen          # the next call carries on, then saves it whole
    assert not json.loads((tmp_path / "cards.json").read_text())["partial"]
