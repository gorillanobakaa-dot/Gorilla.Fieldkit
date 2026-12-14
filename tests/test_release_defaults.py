"""G15.16: every default chosen for the release is explained, plain language first, with a rationale card."""
from pathlib import Path

import pytest

from fieldkit.gdocs import releasepage as RP

ROOT = Path(__file__).resolve().parents[1]


def test_shipped_defaults_render_lay_first():
    s = RP.defaults_section(ROOT)
    assert "Jobs start on the cheaper model" in s
    assert "fk models menu" in s
    assert s.index("**How to change it:**") < s.index("# Defaults: for developers") < s.index("- `fk scorecard`:")


def _write(tmp, body, card=True):
    d = tmp / "docs" / "release" / "defaults"
    d.mkdir(parents=True)
    (d / "x.yaml").write_text(body, encoding="utf-8")
    r = tmp / "fieldkit" / "desk" / "rationale"
    r.mkdir(parents=True)
    if card:
        (r / "c.yaml").write_text("problem: p\n", encoding="utf-8")


def test_default_without_how_to_change_is_refused(tmp_path):
    _write(tmp_path, "card: c\nlayman: {what: a, why: b}\ndeveloper: d\n")
    with pytest.raises(ValueError, match="how_to_change"):
        RP.defaults_section(tmp_path)


def test_default_without_card_is_refused(tmp_path):
    _write(tmp_path, "card: c\nlayman: {what: a, why: b, how_to_change: c}\ndeveloper: d\n", card=False)
    with pytest.raises(ValueError, match="card"):
        RP.defaults_section(tmp_path)


def test_no_defaults_folder_gives_nothing(tmp_path):
    assert RP.defaults_section(tmp_path) == ""
