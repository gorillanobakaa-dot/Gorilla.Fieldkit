"""P132: every third-party GitHub Action is pinned to a full commit SHA (a moving tag is the vendor's to change)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / ".github"
USES = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)", re.M)


def unpinned(text):
    out = []
    for ref in USES.findall(text):
        if ref.startswith("./"):
            continue                                  # a file of this repository
        if not re.search(r"@[0-9a-f]{40}$", ref):
            out.append(ref)
    return out


def test_every_action_is_pinned_to_a_sha():
    bad = {}
    for f in list(ROOT.rglob("*.yml")) + list(ROOT.rglob("*.yaml")):
        found = unpinned(f.read_text(encoding="utf-8"))
        if found:
            bad[str(f.relative_to(ROOT))] = found
    assert not bad, bad


def test_the_check_fails_on_a_moving_tag():
    assert unpinned("      - uses: actions/checkout@v4\n") == ["actions/checkout@v4"]
    assert unpinned("      - uses: actions/checkout@" + "a" * 40 + " # v4\n") == []
