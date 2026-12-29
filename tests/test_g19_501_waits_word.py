"""G19.501: a job's blocked reason that names a release or a date becomes the `waits:` word of the row."""
import pytest

from fieldkit.lifecycle import slotfill


@pytest.mark.parametrize("said,word", [
    ("blocked: waits for the release", "release"),
    ("waits for the public release", "release"),
    ("waits for 2027-01-04", "2027-01-04"),
    ("blocked, waits until 2027-01-04 for the owner", "2027-01-04"),
    ("needs the owner; no word about a date", ""),
    ("", ""),
    (None, ""),
])
def test_g19_501_waits_word_reads_release_or_date_only(said, word):
    assert slotfill.waits_word(said) == word


def test_g19_501_written_word_is_read_back_by_waits_date():
    """The word the keeper writes keeps the row off the start before its day, the same reader the row file uses."""
    word = slotfill.waits_word("blocked: waits for 2027-01-04")
    assert slotfill.waits_date({"waits": word}, now=0) != ""
    assert slotfill.waits_date({"waits": word}, now=2_000_000_000) == ""
