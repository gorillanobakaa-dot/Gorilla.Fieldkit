"""Every typed number that stops or delays work (a brake), with its file, line and the reason written beside it.

A brake is a module-level `NAME = <number>` whose name says wait, limit, count or age. It has a reason when a comment on
its line, or on the comment lines right above it, holds a measurement word, an owner order, a date or a plan row.
Old brakes with no reason are listed in brakes_baseline.txt (one `path:NAME` per line); a new one is refused (exit 3).
No model, no network: reads the files line by line.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASELINE = Path(__file__).with_name("brakes_baseline.txt")
NAME = re.compile(r"^([A-Z][A-Z0-9_]*)\s*=\s*(\d[\d_]*(?:\.\d+)?)\s*(#.*)?$")
KIND = re.compile(r"(_S|_SEC|_MIN|_H|_DAYS|_TRIES|_PER_\w+|_AFTER\w*|_WAIT\w*|_EVERY\w*|_LIMIT|_TIMEOUT|_GAP|_MAX)$"
                  r"|^(MAX_|LIMIT_|WAIT_|TIMEOUT_)")
REASON = re.compile(r"measured|owner|not measured|stated|G\d+\.\d+|\b20\d\d-\d\d-\d\d\b|because|row ", re.I)


def _reason(lines, i, tail):
    """True when the comment on the line, or the comment block right above it, gives a reason."""
    text = [tail or ""]
    j = i - 1
    while j >= 0 and lines[j].lstrip().startswith("#"):
        text.append(lines[j])
        j -= 1
    return bool(REASON.search(" ".join(text)))


def scan(root=ROOT):
    """[{file, line, name, value, reason}] for every brake under fieldkit/, in file order."""
    out = []
    base = Path(root)
    for p in sorted((base / "fieldkit").rglob("*.py")):
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for i, ln in enumerate(lines):
            m = NAME.match(ln)
            if m and KIND.search(m.group(1)):
                out.append({"file": p.relative_to(base).as_posix(), "line": i + 1, "name": m.group(1),
                            "value": m.group(2), "reason": _reason(lines, i, m.group(3))})
    return out


def baseline(path=BASELINE):
    try:
        return {x.strip() for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()}
    except OSError:
        return set()


def bare(rows):
    return [r for r in rows if not r["reason"]]


def new_bare(rows, known):
    """Bare brakes that the baseline does not hold: the ones a change must give a reason."""
    return [r for r in bare(rows) if f"{r['file']}:{r['name']}" not in known]


def lines(rows, known):
    nb = bare(rows)
    fresh = new_bare(rows, known)
    out = [f"{len(rows)} brakes, {len(nb)} without a reason line ({len(nb) - len(fresh)} named in brakes_baseline.txt "
           f"for a plan row), {len(fresh)} new"]
    for r in fresh:
        out.append(f"NEW {r['file']}:{r['line']} {r['name']} = {r['value']}: write beside it how the number was "
                   "measured, the owner order, a date or a plan row, or write 'not measured'")
    out.append("NEXT: fieldkit lessons brakes --json" if not fresh
               else "NEXT: add the reason comment, then fieldkit lessons brakes")
    return out


def gate(root):
    """The push check: one line naming each new brake with no reason, or None. 2026-12-30: one such number passed its own
    change's tests, which did not pick this scan, and turned the bundle red it was merged with."""
    fresh = new_bare(scan(root), baseline(Path(root) / "fieldkit" / "method" / BASELINE.name))
    return "; ".join(f"{r['file']}:{r['line']} {r['name']} = {r['value']} has no reason beside it" for r in fresh) or None
