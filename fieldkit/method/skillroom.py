"""Preflight gate: a changed skill page that is nearly at the token limit is said before a pull request goes red (G19.213)."""
from pathlib import Path

from fieldkit.method.shippreflight import changed_files
from fieldkit.skills.spec import MAX_TOKENS

LEFT_MIN = 200


def room(text):
    """Tokens left in a skill page body, counted as the spec counts them (body length // 4)."""
    body = text.split("---", 2)[2] if text.startswith("---") and text.count("---") >= 2 else text
    return MAX_TOKENS - len(body) // 4


def gate(root, base="main", files=None):
    files = changed_files(root, base) if files is None else files
    tight = []
    for rel in files:
        if rel.startswith("skills/") and rel.endswith("/SKILL.md") and (Path(root) / rel).is_file():
            left = room((Path(root) / rel).read_text(encoding="utf-8", errors="replace"))
            if left < LEFT_MIN:
                tight.append(f"{rel}: {left} tokens left of {MAX_TOKENS}")
    if not tight:
        return None
    return ("a skill page is nearly full (" + "; ".join(tight) + "). The next added line turns a pull request red. "
            "Move long lists into the page's references/ folder and leave the command names in the page")
