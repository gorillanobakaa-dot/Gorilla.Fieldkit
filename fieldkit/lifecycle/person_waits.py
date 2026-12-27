"""G19.254: the waits that only a person ends, as ONE short list (at most four lines, the rest counted)."""
from pathlib import Path

from fieldkit.core.settings import load_yaml

SHOWN = 4


def waits():
    return list(load_yaml((Path(__file__).with_name("person_waits.yaml")).read_text(encoding="utf-8")).get("waits") or [])


def lines(rows=None, shown=SHOWN):
    """-> at most `shown` lines; when more exist the last line counts the rest and names the command that lists all."""
    rows = waits() if rows is None else list(rows)
    out = [f"{w['what']} -> {w['ends']}" for w in rows[:shown]]
    if len(rows) > shown:
        out[-1] = f"+{len(rows) - shown + 1} more waits for a person (all in fieldkit/lifecycle/person_waits.yaml)"
    return out
