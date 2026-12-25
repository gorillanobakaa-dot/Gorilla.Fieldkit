"""G19.152-154: one card builds alone; dual-track passes every argument; the roadmap counts like the master plan."""
from unittest import mock

from fieldkit import cli, masterplan
from fieldkit.desk import cards
from fieldkit.gdocs import releasedocs
from fieldkit.roadmap import core


def test_show_builds_one_card_not_all():
    with mock.patch.object(cards, "_build_cards", side_effect=AssertionError("built all")), \
         mock.patch.object(cards, "curated_card", wraps=cards.curated_card) as one:
        c = cards.one_card("dual-track")
    assert c and c["id"] == "dual-track" and one.call_count == 1


def test_dual_track_passes_leading_option():
    seen = {}
    with mock.patch.object(cli, "cmd_dual_track", side_effect=lambda a: seen.update(a=a) or 0):
        assert cli._main(["dual-track", "release-prep", "--input", "F.md"]) == 0
    assert seen["a"].args == ["--input", "F.md"] and seen["a"].dt_action == "release-prep"


def test_failed_release_docs_name_the_page_check():
    r = {"ok": False, "sources": 1, "problems": ["x"], "documents": {}}
    assert any("release-page check" in x for x in releasedocs.lines(r))


def test_roadmap_count_is_the_master_plan_count(tmp_path):
    want = masterplan.counts(core.planrows.ROOT)["left"]
    got = core.plan_summary(core.planrows.ROOT, "folder", {})
    assert got["left"] == want
