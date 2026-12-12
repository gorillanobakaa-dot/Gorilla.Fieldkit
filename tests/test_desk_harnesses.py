"""One harness per card (G9.2, owner 2026-12-09): every card's `harness` names the job it does, written from one data
file (fieldkit/desk/domains.yaml). The CI gate is test_every_public_card_names_its_domain_harness."""
import yaml

from fieldkit.desk import cards, finder, harnesses, registry


def _public():
    return yaml.safe_load(registry.REGISTRY.read_text(encoding="utf-8"))["tools"]


def test_every_public_card_names_its_domain_harness():
    bad = harnesses.problems(_public())
    assert not bad, ("a card's harness is not its domain; add a rule to fieldkit/desk/domains.yaml, then run "
                     f"python -m fieldkit.desk.harnesses --write: {bad[:10]}")


def test_the_gate_can_fail():
    """The proof the check bites: a gathered `toolbox` card, a stale code harness and a card no rule places."""
    bad = harnesses.problems([
        {"id": "tb-windows-tweaks-a", "harness": "toolbox", "path": "/toolbox/windows-tweaks/a.ps1"},
        {"id": "ship", "harness": "core"},
        {"id": "no-such-thing", "harness": "other"},
        {"id": "wifi-status", "harness": "network"},
        {"id": "gone", "harness": "toolbox", "retired": True}])
    assert [(b["id"], b["domain"]) for b in bad] == [("tb-windows-tweaks-a", "windows"), ("ship", "github"),
                                                     ("no-such-thing", "other")]


def test_the_toolbox_folders_get_their_job():
    """Owner, 2026-12-09: the gathered folders still marked toolbox get a real domain."""
    for folder, want in (("windows-tweaks", "windows"), ("firefox-working-scripts", "firefox"),
                         ("debian-kernel", "kernel"), ("hdmi-harness", "network"), ("gpnh-bench", "network"),
                         ("tpfanctrl2", "thermal")):
        card = {"id": f"tb-x-{want}", "harness": "toolbox", "path": f"${{FIELDKIT}}/toolbox/{folder}/a.ps1"}
        assert cards.domain(card) == want, folder


def test_a_written_harness_gives_the_same_domain_again():
    for t in _public():
        d = cards.domain(t)
        assert cards.domain(dict(t, harness=d)) == d, t["id"]


def test_rewrite_changes_only_the_harness_value(tmp_path):
    f = tmp_path / "tools.yaml"
    f.write_text("tools:\n"
                 "# a comment stays\n"
                 "- id: tb-windows-tweaks-a\n  title: A\n  harness: toolbox   # gathered\n"
                 "  path: ${FIELDKIT}/toolbox/windows-tweaks/a.ps1\n"
                 "- id: ship\n  title: Ship\n"
                 "- id: no-such-thing\n  harness: toolbox\n", encoding="utf-8")
    dry = harnesses.rewrite(f)
    assert dry["ok"] and not dry["written"] and dry["changed"] == {"toolbox -> windows": 1, "None -> github": 1}
    rep = harnesses.rewrite(f, write=True)
    assert rep["written"]
    text = f.read_text(encoding="utf-8")
    assert "  harness: windows   # gathered\n" in text and "# a comment stays\n" in text
    assert "- id: ship\n  harness: github\n  title: Ship\n" in text
    assert "- id: no-such-thing\n  harness: toolbox\n" in text        # no rule places it: left for a person
    assert harnesses.rewrite(f, write=True)["written"] is False      # a second run changes nothing


def test_rewrite_refuses_a_file_it_cannot_line_up(tmp_path):
    f = tmp_path / "tools.yaml"
    f.write_text("tools: [{id: a, harness: toolbox}]\n", encoding="utf-8")
    assert harnesses.rewrite(f, write=True)["ok"] is False
    assert f.read_text(encoding="utf-8") == "tools: [{id: a, harness: toolbox}]\n"


def test_find_lists_the_cards_by_harness(capsys):
    assert finder.main(["--harness"]) == 0
    out = capsys.readouterr().out
    assert "windows" in out and "github" in out and "NEXT: fieldkit find --harness NAME" in out
    assert finder.main(["--harness", "github"]) == 0
    assert "ship" in capsys.readouterr().out
    assert finder.main(["--harness", "no-such-harness"]) == 3


def test_the_check_command_exits_3_on_a_bad_card(tmp_path):
    f = tmp_path / "tools.yaml"
    f.write_text("tools:\n- id: ship\n  harness: core\n", encoding="utf-8")
    assert harnesses.main(["--check", "--file", str(f)]) == 3
    harnesses.main(["--write", "--file", str(f)])
    assert harnesses.main(["--check", "--file", str(f)]) == 0
