"""G16.7: the front page names exactly the languages fieldkit/sitrep speaks (LANGS); a drift fails here."""
import re
from pathlib import Path

from fieldkit.sitrep import LANGS

NAMES = {"en": "English", "de": "German", "fr": "French", "es": "Spanish", "pt": "Portuguese",
         "it": "Italian", "ro": "Romanian"}
README = Path(__file__).resolve().parent.parent / "README.md"

def page_languages():
    text = " ".join(README.read_text(encoding="utf-8").split())
    m = re.search(r"(?:Status reports|Reports) and (?:the )?review screens also speak ([A-Za-z, ]+?) \(`--lang", text)
    assert m, "the front page lost the sentence that lists the languages of the status reports"
    return {"English"} | set(re.split(r", | and ", m.group(1)))

def test_every_sitrep_language_has_a_name():
    assert set(LANGS) == set(NAMES)

def test_front_page_lists_exactly_the_sitrep_languages():
    assert page_languages() == {NAMES[l] for l in LANGS}
