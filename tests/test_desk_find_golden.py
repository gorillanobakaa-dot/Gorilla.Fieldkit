"""/find works in every language it offers (owner, 2026-12-09): the golden queries of fieldkit/desk/find_golden.yaml put
the right tool first, every language explains every tool it names, and the list of known misses only shrinks."""
from fieldkit.desk import finder, findlist

# Misses measured 2026-12-09 were 8, all fixed by the tie-break on the screen name (rust/fieldkit-find/src/lib.rs
# on_screen) and the file search labels. A miss that cannot be fixed at once is written here with its reason.
KNOWN_MISSES: set = set()


def test_golden_queries_find_the_right_tool_in_every_language():
    assert finder.find_binary() is not None, "the search program is missing: python -m fieldkit emerge run fieldkit-find"
    missed = {(code, query) for code, rows in finder.golden().items() for query, _, _ in rows}
    assert not missed - KNOWN_MISSES, f"new misses: {sorted(missed - KNOWN_MISSES)}"


def test_every_offered_language_has_golden_queries():
    golden = findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "find_golden.yaml")
    assert set(findlist.languages()) | {"en"} == set(golden)


def test_every_language_explains_every_tool_and_names_every_goal():
    said = findlist.languages()
    does = set().union(*(set(doc.get("does") or {}) for doc in said.values()))
    goals = set().union(*(set(doc.get("goals") or {}) for doc in said.values()))
    gaps = {code: sorted((does - set(doc.get("does") or {})) | (goals - set(doc.get("goals") or {})))
            for code, doc in said.items()}
    assert not {code: gap for code, gap in gaps.items() if gap}
