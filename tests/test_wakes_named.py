"""G19.253: every wake kind the keeper says is named in wakes.yaml with what ends it."""
import re
from pathlib import Path

import yaml

LC = Path(__file__).resolve().parent.parent / "fieldkit" / "lifecycle"
ENDS = {"program", "job", "person"}


def _kinds():
    return yaml.safe_load((LC / "wakes.yaml").read_text(encoding="utf-8"))["kinds"]


def test_every_wake_kind_says_what_ends_it():
    named = _kinds()
    sent = set()
    for f in LC.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        if 'ctx["wake"]' not in text:
            continue
        sent |= {a or b for a, b in re.findall(r'insert\(0, \{"key": "([\w-]+)"|"key": f?"([\w-]+)[:"]', text)}
    assert {"batchred", "hung", "slots-empty"} <= sent, "the scan must find the known kinds"
    missing = sorted(k for k in sent if k not in named)
    assert not missing, f"wake kinds with no entry in wakes.yaml: {missing}"
    for k, v in named.items():
        assert v["ends_by"] in ENDS and v.get("how"), k
        # the text is read by a person: a plan code alone says nothing (owner: no internal codes)
        assert not re.search(r"\bG\d+\.\d+\b", v["how"]), f"{k}: how names a plan code, not what ends it"


def test_a_repeated_wake_names_the_next_step():
    """G19.246: a note said again must say what happens when it finds the same state; saying it is not a repair."""
    named = _kinds()
    assert named["slots-empty"].get("repeat_min"), "the case must be there: slots-empty repeats"
    bad = sorted(k for k, v in named.items() if v.get("repeat_min") and not v.get("after_repeat"))
    assert not bad, f"wake kinds that repeat with no after_repeat: {bad}"
