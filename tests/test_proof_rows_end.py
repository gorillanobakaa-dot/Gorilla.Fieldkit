"""A proof row changes what the code does; it never takes the end out of a wait. A row that waits for ever holds the one
heavy place of the computer (2026-12-23: 22 and 12 minutes, six proofs behind it)."""
import re
from pathlib import Path

import yaml

TESTS = Path(__file__).resolve().parent
CLOCK = re.compile(r"\b(?:if|while) time\.monotonic\(\) >=? \w+:")      # the give-up line of a wait loop
SPIN = re.compile(r"\bwhile (?:True|1):")


def endless(row):
    """-> True when the swap turns a time limit into `if False:`, or a loop with a condition into `while True:`."""
    swap = row.get("swap") or ["", ""]
    old, new = str(swap[0]), str(swap[1])
    off = bool(CLOCK.search(old)) and "if False:" in new and "if False:" not in old
    return off or (bool(SPIN.search(new)) and not SPIN.search(old))


def test_no_proof_row_takes_the_end_out_of_a_wait():
    bad = [f"{f.name}: {r.get('why')}" for f in sorted(TESTS.glob("*_mutations.yaml"))
           for r in yaml.load(f.read_text(encoding="utf-8"), Loader=yaml.CSafeLoader) or [] if endless(r)]
    assert not bad, "change what the code does when it gives up instead (raise -> break), or give up some seconds later:\n" + "\n".join(bad)


def test_the_check_knows_an_endless_row_from_a_fair_one():
    assert endless({"swap": ["    if time.monotonic() > end:", "    if False:"]})
    assert endless({"swap": ["    while left > 0:", "    while True:"]})
    assert not endless({"swap": ["raise TimeoutError(path)", "break"]})
    assert not endless({"swap": ["if stale:", "if False:"]})
