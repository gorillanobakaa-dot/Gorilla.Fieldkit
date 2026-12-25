"""`fieldkit harvest` (fk harvest): one pipeline from the stores agents leave on disk to tools.

Stages (docs: each module): discover (A), vault (B), readers (C), intent (D), then the capture distiller (E to G).
`build`, `find` and `to_markdown` are the older script index (`fieldkit harvest --find`), in index.py.
"""
from .index import LANG, build, files, find, index_file, to_markdown  # noqa: F401 - the older script index keeps its import path
