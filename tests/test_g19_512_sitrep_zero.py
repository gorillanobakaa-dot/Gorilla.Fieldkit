"""G19.512: a zero on the sitrep's merges line says why, and that it is one moment in time."""

from pathlib import Path

from fieldkit.sitrep import gather

GATHER = Path(gather.__file__)


def test_zero_merges_today_has_its_reason_sentence():
    text = gather.phrases()["en"]["kpi_zero"]
    assert "one moment in time" in text
    assert "nothing needs doing" in text


def test_build_text_appends_the_reason_only_for_a_zero():
    src = GATHER.read_text(encoding="utf-8")
    assert 'if res.get("merged_today") == 0:' in src
    assert 's("kpi_zero")' in src
