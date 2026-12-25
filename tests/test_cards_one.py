"""G19.152-154: one card builds alone; dual-track passes every argument; the roadmap counts like the master plan."""
import json
from types import SimpleNamespace
from unittest import mock

import pytest

from fieldkit import cli, gather, masterplan, planrows
from fieldkit.desk import cards, registry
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


@pytest.fixture
def workshop(tmp_path, monkeypatch):
    """The real build loop over three curated tools and three gathered scripts; it counts each card built and stops,
    like a waiter that gives up, at the card named in `stop`."""
    box = tmp_path / "toolbox"
    box.mkdir()
    for n in "xyz":
        (box / f"{n}.py").write_text("print(1)\n", encoding="utf-8")
    monkeypatch.setattr(gather, "TOOLBOX", box)
    monkeypatch.setattr(registry, "load", lambda strict=False: [{"id": i} for i in "abc"])
    monkeypatch.setattr(cards, "CACHE", tmp_path / "state" / "cards.json")
    monkeypatch.setattr(cards, "_signature", lambda: "s")
    w = SimpleNamespace(built=[], stop=None, before=lambda: None)

    def make(draft):
        def build(entry):
            if entry["id"] == w.stop:
                w.before()
                raise KeyboardInterrupt
            w.built.append(entry["id"])
            return {"id": entry["id"], "path": None, "entry": ["python"], "draft": draft}
        return build
    monkeypatch.setattr(cards, "curated_card", make(False))
    monkeypatch.setattr(cards, "draft_card", make(True))
    w.saved = lambda: json.loads(cards.CACHE.read_text(encoding="utf-8"))
    return w


ALL = ["a", "b", "c", "x.py", "y.py", "z.py"]


@pytest.mark.parametrize("stop", ["c", "y.py"])            # partway through the curated cards, and through the drafts
def test_a_build_cut_short_never_builds_a_finished_card_again(workshop, stop):
    workshop.stop = stop
    with pytest.raises(KeyboardInterrupt):
        cards.all_cards()
    done = ALL[:ALL.index(stop)]
    assert workshop.saved()["partial"] and [c["id"] for c in workshop.saved()["cards"]] == done
    workshop.stop = None
    assert [c["id"] for c in cards.all_cards()] == ALL
    assert workshop.built == ALL and not workshop.saved()["partial"]       # each card once, over both calls


def test_a_second_stop_keeps_the_cards_of_the_first_build(workshop, monkeypatch):
    workshop.stop = "y.py"
    with pytest.raises(KeyboardInterrupt):
        cards.all_cards()

    def stopped(keep, known):
        keep(known["a"])
        raise KeyboardInterrupt
    with monkeypatch.context() as m:
        m.setattr(cards, "_build_cards", stopped)
        with pytest.raises(KeyboardInterrupt):
            cards.all_cards()
    assert [c["id"] for c in workshop.saved()["cards"]] == ["a", "b", "c", "x.py"]


def test_a_killed_build_has_already_saved_its_cards(workshop, monkeypatch):
    """A killed program runs no except: what counts is on the disk before anything is raised."""
    monkeypatch.setattr(cards, "SAVE_EVERY_S", 0)
    seen = []
    workshop.stop, workshop.before = "c", lambda: seen.append(workshop.saved())
    with pytest.raises(KeyboardInterrupt):
        cards.all_cards()
    assert seen[0]["partial"] and [c["id"] for c in seen[0]["cards"]] == ["a", "b"]


def test_a_stop_while_saving_leaves_the_old_cache_whole(workshop, monkeypatch):
    cards._save("s", [{"id": "old"}])

    def stopped(tmp, target):
        raise KeyboardInterrupt
    monkeypatch.setattr(cards.heldfile, "replace_quiet", stopped)
    with pytest.raises(KeyboardInterrupt):
        cards._save("s", [{"id": "new"}])
    assert workshop.saved()["cards"] == [{"id": "old"}]
