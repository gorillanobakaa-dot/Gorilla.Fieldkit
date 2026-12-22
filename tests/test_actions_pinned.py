"""P132 (owner, 2026-12-18): every GitHub Action Fieldkit's CI runs is pinned to a full commit SHA, never a moving tag
(THREAT MODEL: the vendor is the adversary; a retagged action would run new code in every job)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
USES = re.compile(r"^\s*-?\s*uses:\s*['\"]?([^\s'\"#]+)", re.M)
SHA = re.compile(r"@[0-9a-f]{40}$")


def unpinned(text):
    """-> every remote action reference in a workflow text that is not pinned to a 40-hex commit SHA."""
    return [u for u in USES.findall(text) if not u.startswith("./") and "@" in u and not SHA.search(u)]


def test_the_check_catches_a_moving_tag():
    assert unpinned("    - uses: actions/checkout@v4\n") == ["actions/checkout@v4"]
    assert unpinned("      uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4\n") == []
    assert unpinned("    - uses: ./.github/actions/pip-cache\n") == []


def test_every_action_in_ci_is_pinned_to_a_commit_sha():
    files = list((ROOT / ".github").rglob("*.yml")) + list((ROOT / ".github").rglob("*.yaml"))
    assert files
    bad = [f"{f.relative_to(ROOT)}: {u}" for f in files for u in unpinned(f.read_text(encoding="utf-8"))]
    assert not bad, "pin these to a full commit SHA (keep the tag as a # comment):\n" + "\n".join(bad)
