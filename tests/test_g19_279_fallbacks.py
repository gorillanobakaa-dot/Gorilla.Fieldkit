"""G19.279: every silent CI fallback writes a visible warning line."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _text(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_g19_279_every_fallback_in_ci_writes_a_warning_line():
    e2e = _text(".github/workflows/e2e-l15.yml")
    assert "steps.snap.outcome == 'failure'" in e2e
    assert e2e.count("steps.snapdl.outcome == 'failure'") == 4
    assert e2e.count("::warning title=fallback::") >= 5
    assert "::warning title=fallback::" in _text(".github/ci_file_proof.py")
    assert "::warning title=fallback::" in _text(".github/desktop-file-utils.sh")
    tests = _text(".github/workflows/tests.yml")
    assert "durations.json || true" not in tests
    assert "::warning title=fallback::ci-durations" in tests
