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


def test_a_changing_card_has_an_inverse_or_a_cannot_be_undone_mark():
    m = _marks()
    free = set(m["baseline"]) | set(m["cannot_undo"])
    bad = sorted(i for i, c in _changing().items() if not (c.get("modes") or {}).get("undo") and i not in free)
    assert not bad, ("these cards change things but have no `modes: undo` and no mark in fieldkit/desk/undo_marks.yaml "
                     f"(add the inverse, or a plain reason under cannot_undo): {bad}")


def test_the_baseline_only_shrinks():
    m = _marks()
    ch = _changing()
    stale = sorted(i for i in m["baseline"] if i not in ch or (ch[i].get("modes") or {}).get("undo") or i in m["cannot_undo"])
    assert not stale, f"remove from the baseline in undo_marks.yaml (fixed, marked or gone): {stale}"


def test_a_cannot_be_undone_mark_gives_a_reason():
    assert all(str(v).strip() for v in _marks()["cannot_undo"].values())
