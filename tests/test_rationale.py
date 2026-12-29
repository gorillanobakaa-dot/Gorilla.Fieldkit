"""The plain-language rationale check (fieldkit/desk/rationalecheck.py): the real cards pass, and each rule can fail."""
from fieldkit.desk import rationalecheck as rc

GOOD = {
    "problem": "A plain problem that a reader who is not a developer can follow.",
    "without_it": "Without it the work is lost and nobody notices until much later.",
    "analogy": "Like a guard at the gate who checks every visitor's papers.",
    "it_term": "access control",
    "protects_against": "Strangers walking in without anyone checking who they are.",
    "how_it_works": "It reads the list. It checks each name. It refuses the rest.",
    "limits": "It cannot stop someone who already holds a valid pass.",
}
CARD = {"id": "demo", "entry": ["python", "-m", "fieldkit", "demo"], "inputs": [{"name": "x"}]}
SEED_CAP = 540


def test_the_real_cards_hold():
    r = rc.check()
    assert r["problems"] == [], r["problems"]


def test_the_backlog_never_grows_past_its_seed():
    _, cap = rc.baseline()
    assert cap is not None and cap <= SEED_CAP


def test_a_new_card_without_rationale_fails(tmp_path):
    r = rc.check([CARD], frozen={}, rat_dir=tmp_path)
    assert any("demo: no rationale" in p for p in r["problems"])


def test_a_backlog_card_waits_until_its_command_changes(tmp_path):
    frozen = {"demo": rc.fingerprint(CARD)}
    assert rc.check([CARD], frozen=frozen, rat_dir=tmp_path)["backlog"] == ["demo"]
    changed = {**CARD, "inputs": [{"name": "x"}, {"name": "y"}]}
    r = rc.check([changed], frozen=frozen, rat_dir=tmp_path)
    assert any("command changed" in p for p in r["problems"])
    reworded = {**CARD, "title": "new words", "recipe": "r"}
    assert rc.check([reworded], frozen=frozen, rat_dir=tmp_path)["problems"] == []


def test_a_complete_rationale_passes_and_its_backlog_line_must_go(tmp_path):
    card = {**CARD, "rationale": GOOD}
    assert rc.check([card], frozen={}, rat_dir=tmp_path)["problems"] == []
    r = rc.check([card], frozen={"demo": rc.fingerprint(CARD)}, rat_dir=tmp_path)
    assert any("delete its line" in p for p in r["problems"])


def test_the_cap_and_stale_lines_fail(tmp_path):
    r = rc.check([CARD], frozen={"demo": rc.fingerprint(CARD), "gone": "x"}, cap=1, rat_dir=tmp_path)
    assert any("gone: in rationale_baseline.txt but no such card" in p for p in r["problems"])
    assert any("more than its cap" in p for p in r["problems"])


def test_each_field_rule_can_fail():
    assert rc.field_problems(GOOD) == []
    assert any("limits is missing" in p for p in rc.field_problems({**GOOD, "limits": ""}))
    assert any("too short" in p for p in rc.field_problems({**GOOD, "problem": "bad"}))
    assert any("names a model" in p for p in rc.field_problems({**GOOD, "analogy": "Like Sonnet at a gate ok"}))
    assert any("one coding agent only" in p for p in rc.field_problems({**GOOD, "analogy": "Like Claude at a gate ok"}))
    every = "It works the same for Claude Code, Codex, Gemini CLI, Antigravity and Gorilla OpenCode."
    assert rc.field_problems({**GOOD, "limits": every}) == []
    assert rc.field_problems({**GOOD, "limits": "Gorilla OpenCode has no hook that can add this text."}) == []
    assert any("one coding agent only" in p for p in rc.field_problems({**GOOD, "problem": "Gorilla OpenCode sessions lose it."}))
    assert any("home path" in p for p in rc.field_problems({**GOOD, "limits": "It reads the ~/notes files here"}))
    four = "One thing. Two things. Three things. Four things."
    assert any("4 sentences" in p for p in rc.field_problems({**GOOD, "how_it_works": four}))
    assert any("list of quotes" in p for p in rc.field_problems({**GOOD, "owner_words": "not a list"}))
    assert any("unknown field" in p for p in rc.field_problems({**GOOD, "extra": "x"}))


def test_a_rationale_file_for_no_card_fails(tmp_path):
    (tmp_path / "nobody.yaml").write_text("problem: x\n", encoding="utf-8")
    r = rc.check([], frozen={}, rat_dir=tmp_path)
    assert any("nobody.yaml: a rationale for no card" in p for p in r["problems"])


def test_prune_only_removes(tmp_path):
    b = tmp_path / "b.txt"
    b.write_text("# cap: 2\ndemo abc\nother def\n", encoding="utf-8")
    cards = [{**CARD, "rationale": GOOD}, {"id": "other"}]
    assert rc.prune(b, cards, rat_dir=tmp_path) == 1
    assert b.read_text(encoding="utf-8") == "# cap: 1\nother def\n"   # the cap follows the backlog down


def test_card_lookup_and_lines():
    card = {**CARD, "rationale": {**GOOD, "owner_words": ["say why"]}}
    assert rc.card("demo", [card]) is card
    assert rc.card("demo x", [card]) is card
    out = rc.lines(card["rationale"])
    assert out[0].startswith("The problem: ") and '  "say why"' in out


def test_explain_answers_why_a_tool_exists():
    from fieldkit import explain
    d = explain.explain("rationale-check")
    assert d.get("card") == "rationale-check" and "The problem:" in d["text"] and explain.exit_code(d) == 0
    assert "error" in explain.explain("no-such-tool-or-topic-xyz")


def test_fk_man_shows_the_why_section():
    from fieldkit import man
    lines = man.why_section("privacy scan")
    assert lines[:2] == ["", "WHY"] and any("The problem:" in x for x in lines)
    assert man.why_section("no-such-command-xyz") == []


def test_the_release_page_lists_why_each_explained_tool_exists(tmp_path):
    from fieldkit.gdocs import releasepage as RP
    cards = tmp_path / "fieldkit" / "desk" / "tools.yaml"
    (tmp_path / "fieldkit" / "desk" / "rationale").mkdir(parents=True)
    cards.write_text("tools:\n- {id: demo, title: Demo, entry: [python, -m, fieldkit, demo], platforms: [linux]}\n"
                     "- {id: other, title: Other, entry: [python, -m, fieldkit, other], platforms: [linux]}\n",
                     encoding="utf-8")
    import yaml
    (tmp_path / "fieldkit" / "desk" / "rationale" / "demo.yaml").write_text(yaml.safe_dump(GOOD), encoding="utf-8")
    table = RP.tool_table(tmp_path)
    assert "## Why these tools exist (1 of 2 explained so far)" in table
    assert "- **`fieldkit demo`**: A plain problem" in table
    assert sum(1 for line in table.splitlines() if line.startswith("| `")) == 2


def test_pre_commit_checks_the_rationale_rules_before_ci_does():
    """G12.1: a 4-sentence how_it_works turned every shard red on 2026-12-13; the hook runs the same check at commit."""
    import re
    from pathlib import Path
    from fieldkit.method import hookrun
    hook = (Path(__file__).resolve().parents[1] / "hooks" / "pre-commit").read_text(encoding="utf-8")
    assert "-m fieldkit.method.hookrun head" in hook          # the pre-commit hook runs the gate through hookrun head
    gate = next(g for g in hookrun.GROUPS["head"] if g["name"] == "cards rationale")
    assert re.search(gate["staged"], "fieldkit/desk/rationale/x.yaml") and re.search(gate["staged"], "fieldkit/desk/tools.yaml")
    src = (Path(__file__).resolve().parents[1] / "fieldkit" / "method" / "hookrun.py").read_text(encoding="utf-8")
    assert '_cli("cards", "rationale")' in src and gate["refuse"]
