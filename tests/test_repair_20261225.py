"""G19.152, G19.153, G19.154: one card shows alone, dual-track passes every argument, the roadmap agrees with the plan."""
from unittest import mock

from fieldkit import cli, planrows
from fieldkit.desk import cards
from fieldkit.gdocs import releasedocs
from fieldkit.roadmap import cli as rcli, core as rcore


def test_show_one_curated_card_builds_no_other_card(tmp_path, monkeypatch):
    monkeypatch.setattr(cards, "CACHE", tmp_path / "none.json")
    with mock.patch.object(cards, "_build_cards", side_effect=AssertionError("built all")) as every, \
            mock.patch.object(cards, "curated_card", side_effect=lambda t: {"id": t["id"]}) as one:
        from fieldkit.desk import registry
        first = registry.load()[0]["id"]
        assert cards.one_card(first) == {"id": first}
        assert one.call_count == 1 and not every.called


def test_dual_track_hands_a_leading_option_to_the_script():
    seen = {}
    with mock.patch.object(cli, "cmd_dual_track", side_effect=lambda a: seen.update(a=a) or 0):
        assert cli.main(["dual-track", "release-prep", "--input", "F.md"]) == 0
    assert seen["a"].args == ["--input", "F.md"] and seen["a"].dt_action == "release-prep"


def test_a_failed_release_check_names_the_release_page_check():
    bad = {"ok": False, "sources": 1, "problems": [], "documents": {}}
    assert "fieldkit release-page check" in "\n".join(releasedocs.lines(bad))
    assert "release-page" not in "\n".join(releasedocs.lines(dict(bad, ok=True)))


def test_roadmap_counts_with_the_master_plan_reader():
    states = ["DONE: x", "OPEN: y", "PARKED: z", "DROPPED: w", "*DONE* v", "\"OPEN: u\""]
    assert [rcore.row_class(s) for s in states] == [planrows.kind(s) for s in states]
    s = rcore.plan_summary(".", "folder", dict(enumerate(states)))
    assert (s["left"], s["done"], s["parked"]) == (2, 2, 1)


def test_roadmap_stage_shows_the_plain_line_not_the_bare_id(tmp_path):
    (tmp_path / "docs/plan/rows").mkdir(parents=True)
    (tmp_path / "docs/plan/rows/E8.md").write_text("---\nstate: OPEN\nplan: plain words of eight\n---\nbody\n", encoding="utf-8")
    stages, _ = rcli.guess_stages(tmp_path)
    assert stages[0]["title"] == "plain words of eight"
