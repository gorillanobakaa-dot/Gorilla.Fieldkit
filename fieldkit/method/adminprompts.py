"""One check over every place that can raise a Windows administrator prompt (G19.202).

`fieldkit/method/admin_prompts.yaml` lists the files; a new file with a ShellExecute runas call or a RunAs verb, or a listed
file that lost it, is a finding. Run: python -m fieldkit.method.adminprompts
"""
import re
import sys
from pathlib import Path

from fieldkit.core.settings import load_yaml

PATTERN = re.compile(r"""["']runas["']|-Verb\s+RunAs""")


def found(root):
    """Package files (as forward-slash paths) that hold an administrator-prompt call."""
    base = Path(root)
    hits = set()
    for p in sorted((base / "fieldkit").rglob("*.py")):
        try:
            if PATTERN.search(p.read_text(encoding="utf-8", errors="replace")):
                hits.add(p.relative_to(base).as_posix())
        except OSError:
            continue
    return hits


def _text(root, name):
    try:
        return (Path(root) / name).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def gate(root="."):
    """None when the list and the code agree, else the finding."""
    table = Path(root) / "fieldkit" / "method" / "admin_prompts.yaml"
    try:
        places = (load_yaml(table.read_text(encoding="utf-8")) or {}).get("places") or {}
        listed = set(places)
    except OSError:
        return "fieldkit/method/admin_prompts.yaml cannot be read: the list of admin-prompt places is missing"
    hits = found(root)
    new, stale = sorted(hits - listed), sorted(listed - hits)
    lines = ["%s can raise an administrator prompt and is not in fieldkit/method/admin_prompts.yaml" % f for f in new]
    lines += ["%s is listed in admin_prompts.yaml but has no administrator-prompt call: remove the line" % f for f in stale]
    for f, row in sorted(places.items()):
        door = str((row or {}).get("door", "none"))
        text = _text(root, f)
        if door == "none":
            lines.append("%s can raise an administrator prompt and has no door: call may_ask_admin() first, or say door: text if it only holds text" % f)
        elif door != "text" and text is not None and "may_ask_admin" not in text:
            lines.append("%s lists door %r but the file never calls may_ask_admin" % (f, door))
    if lines:
        lines.append("fix: put the file behind a person-at-a-terminal door (fieldkit.core.adminask.may_ask_admin), then list it with its door")
    return "\n".join(lines) or None


if __name__ == "__main__":
    out = gate(sys.argv[1] if len(sys.argv) > 1 else ".")
    print(out or "ok: every administrator-prompt place is listed")
    sys.exit(3 if out else 0)
