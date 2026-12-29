"""G19.550 step 3: an inbox item the owner approved that no plan row names. A Zero note alone was never enough
(2026-12-29: ten approved items stood unworked for days); a row names the item, so a job can pick it up."""
import re

NAMED = re.compile(r"\binbox(?:\s+items?)?\s*\[?(\d+(?:\s*(?:,|and|/)\s*\d+)*)", re.I)


def named_numbers(row_texts):
    """-> the set of inbox numbers any plan row text names ("inbox 724", "inbox items 707, 709 and 723")."""
    out = set()
    for txt in row_texts:
        for m in NAMED.finditer(txt or ""):
            out.update(int(n) for n in re.findall(r"\d+", m.group(1)))
    return out


def unnamed(items, row_texts, now, after_s=86400, since=None):
    """-> numbers of approved items older than `after_s` that no row names. `since(item)` gives the approval time."""
    named = named_numbers(row_texts)
    return sorted(int(it["n"]) for it in items
                  if int(it["n"]) not in named and (since(it) or now) and now - (since(it) or now) >= after_s)


def line(numbers):
    """-> the status line, or "" when every approved item has its row."""
    if not numbers:
        return ""
    return (f"APPROVED, NO PLAN ROW names them ({len(numbers)}): {', '.join(map(str, numbers))}\n"
            "NEXT: write a plan row that names each one (docs/plan/rows) or close it: fieldkit inbox done N NOTE\n")


def row_texts(root):
    """-> the text of every open plan row file under `root`/docs/plan/rows."""
    from pathlib import Path
    out = []
    for f in sorted((Path(root) / "docs" / "plan" / "rows").glob("*.md")):
        try:
            out.append(f.read_text(encoding="utf-8"))
        except OSError:
            continue
    return out
