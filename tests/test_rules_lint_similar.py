"""G14.9: two rules saying the same thing in other words are found by `fieldkit rules lint`."""
import copy
from pathlib import Path

from fieldkit import rules, rules_lint as L

ROOT = Path(rules.__file__).resolve().parents[1]


def test_two_rules_saying_the_same_in_other_words_are_found():
    data = copy.deepcopy(L.load(ROOT))
    assert not [f for f in L.lint(data, ROOT) if f["kind"] == "similar"]
    first = data["core"][0]
    twin = copy.deepcopy(first)
    twin["id"] = "TWIN"
    twin["subject"] = "another subject"
    twin["text"] = first["text"] + " Also, soon."
    data["core"].append(twin)
    assert any(f["kind"] == "similar" and f["rule"] == "TWIN" for f in L.lint(data, ROOT))
    assert L.similar_rules([("a", "alpha bravo charlie delta echo foxtrot golf hotel"),
                            ("b", "alpha bravo charlie delta echo foxtrot golf hotel india")])
    assert not L.similar_rules([("a", "alpha bravo charlie delta echo foxtrot golf hotel"),
                                ("b", "unrelated sentence about entirely different matters here today")])
