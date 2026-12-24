"""The static gate against a fixed time limit that gives up on working code (rules/CORE.md LONG HORIZON).

    python -m fieldkit.limit_gate --base REF     every NEW line since REF with a fixed number of seconds (exit 3)
    python -m fieldkit.limit_gate --text FILE    check one file's lines (tests, a person checking by hand)

Owner, 2026-12-21: "what happens on a 15-year-old laptop with 4 GB, or a slow connection in Africa?" A number of
seconds picked at a desk (30, then 180) silently turned CI test reuse off on a slow runner. Fieldkit runs on a 2010
laptop, 2 cores, a 5400 rpm disk, any network. So a new `timeout=NUMBER` is refused unless the same line says why it
is only the WAITER that gives up (the work goes on, or its fallback is said out loud):

    proc.wait(timeout=1)   # waiter: one poll tick of a loop that watches progress

What to write instead: stop on NO PROGRESS (CPU time or bytes moved), never on a clock; see
`.github/ci_file_proof.py` command() and `fieldkit/method/cistall.py`. Only lines added by the change are read, so
code written before this gate is untouched until someone edits that line.
"""
import re
import sys
from pathlib import Path

from fieldkit import proc as fkproc

ROOT = Path(__file__).resolve().parent.parent
FIXED = re.compile(r"\b(timeout|timeout_s|deadline|wall)\s*=\s*\d+(\.\d+)?\b")
WAITER = re.compile(r"#\s*waiter\s*:\s*\w", re.I)         # the reason has to stand there
MOVING = re.compile(r"\bmoving=True\b")     # fieldkit.proc.run: the number is seconds without any progress, not a clock
SCOPE = re.compile(r"^(fieldkit/.*|\.github/[^/]+)\.py$")
SKIP = {"fieldkit/limit_gate.py"}


def split_comment(text):
    """-> (code, comment). A # inside a text starts no comment."""
    quote, i = None, 0
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c == "#":
            return text[:i], text[i:]
        i += 1
    return text, ""


def scan_lines(lines):
    """-> [(line number, text)] of every fixed time limit without a waiter reason. `lines`: [(number, text)]."""
    found = []
    for number, text in lines:
        code, comment = split_comment(text)
        if FIXED.search(code) and not WAITER.search(comment) and not MOVING.search(code):
            found.append((number, text.strip()))
    return found


def added_lines(base, root=ROOT):
    """-> {path: [(number, text)]} of the lines the change adds since `base`, in the gate's scope."""
    diff = fkproc.run(["git", "diff", "-U0", "--no-color", f"{base}...HEAD", "--", "*.py"], cwd=root,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout
    out, path, number = {}, None, 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            name = line[6:] if line.startswith("+++ b/") else None
            path = name if name and SCOPE.match(name) and name not in SKIP else None
        elif line.startswith("@@"):
            m = re.search(r"\+(\d+)", line)
            number = int(m.group(1)) if m else 0
        elif path and line.startswith("+") and not line.startswith("+++"):
            out.setdefault(path, []).append((number, line[1:]))
            number += 1
    return out


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--text" in argv:
        f = Path(argv[argv.index("--text") + 1])
        found = {str(f): scan_lines(enumerate(f.read_text(encoding="utf-8").splitlines(), 1))}
    elif "--base" in argv:
        found = {p: scan_lines(lines) for p, lines in added_lines(argv[argv.index("--base") + 1]).items()}
    else:
        print("usage: python -m fieldkit.limit_gate --base REF | --text FILE")
        return 2
    bad = [(p, n, t) for p, hits in found.items() for n, t in hits]
    for p, n, t in bad:
        print(f"{p}:{n}: a fixed time limit gives up on working code: {t}")
    if bad:
        print("WHY: Fieldkit runs on a 2010 laptop with 4 GB and a slow network; a number of seconds picked at a desk "
              "stops work that is slow, not dead (rules/CORE.md LONG HORIZON).")
        print("NEXT: stop on no progress (CPU or bytes moved): fieldkit.proc.run(..., timeout=N, moving=True); or, if only "
              "the waiter gives up and the work goes on, say so on the line: `# waiter: REASON`.")
        return 3
    print("limit gate: no new fixed time limit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
