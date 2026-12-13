"""The one line every archive refusal ends with (owner 2026-12-12: "we can't be held hostage by a hook").
A model that just compacted forgets the override; the refusal text it reads must carry it. The override passes the
workflow gates of the `archive-gate` group (fieldkit/autopilot/gates.yaml), never a hard line."""

LINE = 'Broken gate? fk override archive-gate --why "..."'


def tail(text):
    """-> `text` with LINE on its own last line (once)."""
    return text if LINE in text else f"{text}\n{LINE}"
