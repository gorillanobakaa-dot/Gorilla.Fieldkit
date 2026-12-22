"""The one reader of a JSONL session transcript line by line (G17.57, B023-23): roundup and sitrepgate each had their
own open-and-parse loop for the same format. Plain code, no model, stdlib only (it runs inside hooks)."""
import json


def lines(path):
    """-> (line number from 1, the record or None) for every line of the file; None for a line that is not a JSON object.
    A missing file gives nothing. The caller picks the facts it needs."""
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return
    with fh:
        for n, line in enumerate(fh, 1):
            try:
                d = json.loads(line)
            except ValueError:
                d = None
            yield n, (d if isinstance(d, dict) else None)
