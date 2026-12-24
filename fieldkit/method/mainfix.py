"""A fix of a red main must leave its lesson in the mistakes library (P23, owner order 2026-12-13).

    fieldkit ship preflight        gate `main-fix-lesson` calls gate(root)
    fk lessons-gate                the same check on its own

Main was red for hours on 2026-12-13 from five causes; each fix had a test but only one had a signature, so the same
failure would have been diagnosed again. A branch is a main-red fix when it is named fix/main-* (ciwatch.FIX_PREFIXES)
or the SUBJECT LINE of one of its commits says main was red or is green again (the subject is what a commit declares
itself to be; its body explains, and is not judged). Such a branch must change a file under
fieldkit/build/signatures/ (a new signature, or the source / gate / fix line of an existing one). The finding says what
to add; nothing is skipped silently and nothing here weakens another gate.
"""
import re
import sys
from pathlib import Path

from .. import proc as fkproc

SIGNATURES = "fieldkit/build/signatures/"
_RED = r"(?:\bmain\s+(?:was\s+|is\s+|went\s+)?(?:red|green|broke|broken)\b|\bred\s+main\b|\bmain-red\b)"
# A report ABOUT a red main ("Red main lasted 11.5 h", "main was red for 3 h", "main-red minutes") is not a fix of one.
_ABOUT = r"(?!\s*(?:minutes?|hours?|lasted|last\b|stayed|duration|took|cost|for\s+\d|\d+(?:\.\d+)?\s*(?:h|min|m)\b|time\b|count|kpi|metric))"
MARK = re.compile(_RED + _ABOUT, re.I)
# "fix main: ..." at the start of a subject line declares the same thing without the word red
_DECLARED = re.compile(r"^\s*(?:hot)?fix(?:es|ed)?\s+main\b", re.I)


def declares(message):
    """True when the commit's subject line says it repairs a red main. The body is never read: an explanation that
    mentions one ("a mistake would have turned main red", "every fix of a red main appends here") refused pushes that
    repaired none. Measured 2026-12-22 on 1,500 commits: 68 marks in the subject line, 5 only in the body; 2 of those 5
    and the refused push of PR 2486 were plain prose."""
    subject = (message.strip().splitlines() or [""])[0]
    return bool(MARK.search(subject) or _DECLARED.search(subject))


def _git(root, *args, run=fkproc.run):
    r = run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"git {args[0]} gave no answer, so this branch was not checked: {(r.stderr or '').strip()[:200]}")
    return (r.stdout or "").strip()


def is_main_fix(branch, messages):
    """-> why this branch counts as a fix of a red main, or '' when it does not."""
    from . import ciwatch
    prefix = next((x for x in ciwatch.FIX_PREFIXES if branch.startswith(x)), "")
    if prefix:
        return (f"branch {branch} starts with {prefix}, the prefix of a fix of a red main; if the work is something "
                f"else, rename the branch to start with the thing changed")
    hit = next((m for m in messages if declares(m)), "")
    return f"a commit's subject line says main was red: {hit.strip().splitlines()[0][:80]}" if hit else ""


def touches_library(files):
    return any(str(f).replace("\\", "/").startswith(SIGNATURES) for f in files)


def finding(branch, messages, files):
    """-> None (fine) or the finding text."""
    why = is_main_fix(branch, messages)
    if not why or touches_library(files):
        return None
    return (f"this is a fix of a red main ({why}) and it adds no lesson: add a signature for the failure to "
            f"{SIGNATURES}ci-gates.yaml (id, pattern from the red log line, gate = the test that now fails on it, "
            f"source = the run or PR, cause, fix). `fk triage LOGFILE` must then name it. If this change repairs no red "
            f"main, its subject line must not say it does.")


def gate(root, base="main", run=fkproc.run):
    """Preflight gate: module:function(root) -> None (pass) or the finding."""
    branch = _git(root, "branch", "--show-current", run=run)
    ref = f"origin/{base}"
    # a merge commit's subject is git's own and names the branch: "... into fix/x-main-red-gate" repairs nothing
    msgs = _git(root, "log", "--no-merges", f"{ref}..HEAD", "--format=%B%x00", run=run).split("\x00")
    files = _git(root, "diff", "--name-only", f"{ref}...HEAD", run=run).splitlines()
    return finding(branch, [m.strip() for m in msgs if m.strip()], files)


def main(argv=None):
    f = gate(Path(argv[0]) if argv else Path("."))
    print(f"FAIL: {f}\nNEXT: add the signature, commit, push" if f else "PASS: not a main-red fix, or it carries its lesson\nNEXT: none")
    return 3 if f else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
