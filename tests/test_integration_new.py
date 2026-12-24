"""`fk integrate new FILE`: one filled template writes every piece a new command needs (P59, owner 2026-12-13)."""
import copy

import yaml

from fieldkit.integration import cli, core, scaffold, selftest

FILLED = {
    "command": "widget", "title": "Counts the widgets in a folder and prints the total", "module": "fieldkit/widget.py",
    "test": "tests/test_widget.py", "effects": ["writes-files"],
    "undo": {"how": "fieldkit widget --undo", "cannot": "", "nothing": "", "new_only": ""},
    "cost": "slow", "platforms": ["windows", "linux"], "platforms_why": "",
    "plain_en": "Counts the widgets in a folder.", "plain_ro": "Numără widgeturile dintr-un folder.",
    "person": {"holds": ["which folder is counted"], "twice": "it counts again and prints the same total"},
    "rationale": {"problem": "Nobody knows how many widgets are in the folder.",
                  "without_it": "A shipment goes out one widget short and nobody notices.",
                  "analogy": "A shopkeeper counting stock at closing time.", "it_term": "inventory",
                  "protects_against": "Silent shortages in a folder.",
                  "how_it_works": "It walks the folder once and prints the total.",
                  "limits": "It does not check that a widget works."},
    "ci_signature": {"pattern": "widget count mismatch", "cause": "the count drifted", "fix": "run fieldkit widget",
                     "gate": "", "source": "PR test"},
}


def _repo(tmp_path):
    selftest.build(tmp_path, "fieldkit")
    for rel, text in {"fieldkit/widget.py": "", "tests/test_widget.py": "", "fieldkit/cli.py": "CARD_COMMANDS = {\n}\n",
                      "fieldkit/desk/find_plain.txt": "command:old|One.|Unu.\n",
                      "fieldkit/build/signatures/ci-gates.yaml": "signatures:\n",
                      "skills/fieldkit-tools/SKILL.md": "# Tools\n"}.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    (tmp_path / "fieldkit/desk/undo_marks.yaml").write_text("cannot_undo:\n  old: \"sent\"\nbaseline:\n", encoding="utf-8")
    return tmp_path


def _gaps(root):
    return [g["surface"] for g in core.run_check(root)["gaps"] if g["capability"] == "widget"]


def test_a_filled_template_yields_a_tree_where_the_check_agrees(tmp_path):
    root = _repo(tmp_path)
    r = scaffold.run(root, copy.deepcopy(FILLED), regen=lambda x: "")
    assert not r["refused"], r
    assert "2-rationale" not in _gaps(root) and "3-undo" not in _gaps(root)
    card = core.load_cards(core.Repo(root), "fieldkit/desk/tools.yaml")["widget"]
    assert card["person"]["holds"] == ["which folder is counted"] and "8-person" not in _gaps(root)
    assert card["cost"] == "slow" and card["modes"]["undo"] == ["fieldkit", "widget", "--undo"]
    assert yaml.safe_load((root / "fieldkit/desk/rationale/widget.yaml").read_text(encoding="utf-8"))["it_term"] == "inventory"
    assert "command:widget|Counts the widgets in a folder.|" in (root / "fieldkit/desk/find_plain.txt").read_text(encoding="utf-8")
    sig = yaml.safe_load((root / "fieldkit/build/signatures/ci-gates.yaml").read_text(encoding="utf-8"))["signatures"][0]
    assert sig["id"] == "ci-widget" and sig["pattern"] == "widget count mismatch"
    assert '"widget"' in (root / "fieldkit/cli.py").read_text(encoding="utf-8")


def test_the_undo_mark_is_written_when_there_is_no_way_back(tmp_path):
    root = _repo(tmp_path)
    tpl = copy.deepcopy(FILLED)
    tpl["undo"] = {"how": "", "cannot": "it sends a message that cannot be called back", "nothing": "", "new_only": ""}
    tpl["ci_signature"] = {}
    assert not scaffold.run(root, tpl, regen=lambda x: "")["refused"]
    marks = yaml.safe_load((root / "fieldkit/desk/undo_marks.yaml").read_text(encoding="utf-8"))
    assert "widget" in marks["cannot_undo"] and "3-undo" not in _gaps(root)


def test_a_missing_field_is_refused_with_a_plain_line_and_nothing_is_written(tmp_path):
    root = _repo(tmp_path)
    before = (root / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8")
    for path, bad in (("rationale.limits", ""), ("undo", {}), ("cost", "enormous"), ("title", "x"),
                      ("module", "fieldkit/none.py"), ("plain_ro", ""), ("person.holds", []), ("person.holds", list("abcde")),
                      ("person.twice", "same")):
        tpl = copy.deepcopy(FILLED)
        node = tpl
        keys = path.split(".")
        for k in keys[:-1]:
            node = node[k]
        node[keys[-1]] = bad
        r = scaffold.run(root, tpl, regen=lambda x: "")
        assert r["refused"] and r["wrote"] == [], path
        assert path.split(".")[-1] in r["refused"][0] or path in r["refused"][0], (path, r["refused"])
    assert (root / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8") == before
    assert not (root / "fieldkit/desk/rationale/widget.yaml").exists()


def test_a_changing_command_cannot_claim_there_is_nothing_to_undo(tmp_path):
    tpl = copy.deepcopy(FILLED)
    tpl["undo"] = {"how": "", "cannot": "", "nothing": "it only reads", "new_only": ""}
    assert any("undo.nothing" in x for x in scaffold.problems(tpl, _repo(tmp_path)))


def test_an_existing_card_is_never_overwritten(tmp_path):
    root = _repo(tmp_path)
    tpl = copy.deepcopy(FILLED)
    tpl["command"] = "alpha"
    assert any("already exists" in x for x in scaffold.problems(tpl, root))


def test_the_gate_names_a_card_without_rationale_or_undo(tmp_path):
    root = _repo(tmp_path)
    cards = yaml.safe_load((root / "fieldkit/desk/tools.yaml").read_text(encoding="utf-8"))
    cards["tools"][0]["id"] = "bare"
    cards["tools"][0]["entry"] = ["python", "-m", "fieldkit", "bare"]
    (root / "fieldkit/desk/tools.yaml").write_text(yaml.safe_dump(cards), encoding="utf-8")
    got = {g["surface"] for g in core.run_check(root)["gaps"] if g["capability"] == "bare"}
    assert {"2-rationale", "3-undo"} <= got


def test_the_blank_template_is_valid_yaml_and_refused_as_it_is(tmp_path, capsys):
    tpl = yaml.safe_load(scaffold.blank())
    assert set(FILLED) == set(tpl)
    assert len(scaffold.problems(tpl, _repo(tmp_path))) >= 8
    assert cli.main(["new", "--template"]) == 0
    assert "command:" in capsys.readouterr().out
