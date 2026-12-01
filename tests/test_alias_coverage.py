# Version: 1.0.0 · updated 26-12-01-00-00
"""Every fieldkit command has a short plain-English name, a manual page and Tab completion (owner order, 2026-12-01)."""
import json

from fieldkit import aliases as A
from fieldkit import completion, man


def _tree():
    return json.loads(A.TREE.read_text(encoding="utf-8"))


def test_every_command_has_a_short_name():
    missing = A.uncovered(_tree(), A.load_all(local="/nonexistent")[0])
    assert not missing, "no short name (run: fk --generate): " + ", ".join(" ".join(c) for c in missing[:20])


def test_the_check_can_fail():
    """A command with no name must be reported: this is the proof the CI check bites."""
    tree = {"v": {"newcmd": {"c": ["thing"], "v": {}}}}
    assert A.uncovered(tree, {}) == [("newcmd",), ("newcmd", "thing")]
    names = {"x": {"run": "newcmd --flag"}, "y": {"run": "newcmd thing {slot}"}}
    assert A.uncovered(tree, names) == []


def test_the_generated_names_are_current():
    assert A.GENERATED.read_text(encoding="utf-8") == A.generated_text(), "stale: run  fk --generate"


def test_generated_names_never_shadow_a_hand_written_name_or_the_manual_words():
    gen = A.generate(_tree(), A.load(local="/nonexistent")[0], A._verb_helps())
    hand = A.load(local="/nonexistent")[0]
    assert not set(gen) & set(hand)
    assert not set(gen) & set(A.MANUAL)
    assert all(e["does"] and e["run"] for e in gen.values())


def test_every_name_has_a_manual_page():
    aliases = A.load_all(local="/nonexistent")[0]
    data = man.load()
    for name in aliases:
        assert man.page(name, data=data, aliases=aliases), name


def test_every_name_completes_after_fk():
    aliases = A.load_all(local="/nonexistent")[0]
    got = set(completion.candidates(["fk", ""], tree=_tree(), aliases=aliases))
    assert set(aliases) <= got
