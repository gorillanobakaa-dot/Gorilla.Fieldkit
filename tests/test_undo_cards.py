"""Every card that changes something has a registered way back or a "cannot be undone" mark (owner order 2026-12-11).
The baseline is a ratchet: it may only shrink."""
import yaml
from pathlib import Path

from fieldkit.desk import cardcheck

MARKS = Path(__file__).resolve().parents[1] / "fieldkit" / "desk" / "undo_marks.yaml"


def _changing():
    cm = cardcheck.cardmod
    return {c["id"]: c for c in cm.all_cards() if not c.get("retired") and set(c.get("effects") or []) & cm.CHANGING
            and c.get("safety") != "read-only"}


def _marks():
    return yaml.safe_load(MARKS.read_text(encoding="utf-8"))


def _marked(m):
    return set(m.get("cannot_undo") or {}) | set(m.get("own_undo") or {}) | set(m.get("nothing_to_undo") or {}) | set(m.get("writes_new_only") or {})


def test_a_changing_card_has_an_inverse_or_a_cannot_be_undone_mark():
    m = _marks()
    free = set(m.get("baseline") or []) | _marked(m)
    bad = sorted(i for i, c in _changing().items() if not (c.get("modes") or {}).get("undo") and i not in free)
    assert not bad, ("these cards change things but have no `modes: undo` and no mark in fieldkit/desk/undo_marks.yaml "
                     f"(add the inverse, or a plain reason under cannot_undo): {bad}")


def test_the_baseline_only_shrinks():
    m = _marks()
    ch = _changing()
    stale = sorted(i for i in (m.get("baseline") or []) if i not in ch or (ch[i].get("modes") or {}).get("undo") or i in _marked(m))
    assert not stale, f"remove from the baseline in undo_marks.yaml (fixed, marked or gone): {stale}"


def test_a_cannot_be_undone_mark_gives_a_reason():
    m = _marks()
    assert all(str(v).strip() for k in ("cannot_undo", "own_undo", "nothing_to_undo", "writes_new_only") for v in (m.get(k) or {}).values())


def test_a_card_is_in_one_list_only():
    m = _marks()
    lists = [set(m.get(k) or {}) for k in ("baseline", "cannot_undo", "own_undo", "nothing_to_undo", "writes_new_only")]
    assert sum(map(len, lists)) == len(set().union(*lists))
