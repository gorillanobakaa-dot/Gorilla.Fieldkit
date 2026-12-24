# Version: 1.0.0 · updated 26-12-24
"""The words of the blocks other modules write into `fk review` (G17.50): one table, review_blocks_words.yaml.

Each block function keeps its English in the code and takes `lang="en"`: a journal, state/REVIEW.md, state/INBOX.md and
`--json` never open the table. tests/test_uilang_tables.py holds the English here equal to the table's `en`."""
from pathlib import Path

from .core import uilang

TABLE = Path(__file__).with_name("review_blocks_words.yaml")


def tell(key, english, lang, /, **blanks):
    return uilang.tell(TABLE, key, english, lang, **blanks)
