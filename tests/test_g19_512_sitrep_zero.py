"""G19.512: a zero on the sitrep's merges line says why, and that it is one moment in time."""

from fieldkit.sitrep import gather


def _filler(lang="en"):
    ph = gather.phrases()
    return lambda key, **kw: ph[lang][key].format(**kw)


def test_zero_merges_today_has_its_reason_sentence():
    text = gather.phrases()["en"]["kpi_zero"]
    assert "one moment in time" in text
    assert "nothing needs doing" in text


def test_zero_gets_the_reason_and_a_count_does_not():
    s = _filler()
    zero = gather.zero_reason({"merged_today": 0}, s)
    assert zero == [gather.phrases()["en"]["kpi_zero"]]
    assert gather.zero_reason({"merged_today": 5}, s) == []
    assert gather.zero_reason({"merged_today": None}, s) == []
