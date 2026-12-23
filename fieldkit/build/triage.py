"""Build-log triage: pull the real error out of a huge log and name it.

Generalised from Gorilla.firefox's triage_build_failure.py (2026-09-09), with
the idea of Red Hat/Fedora's Log Detective (read the failed build log, match
known failures) done deterministically: regex signatures kept as data in
build/signatures/<set>.yaml, no model involved.

The point is not a harness that handles anything. It is one that never hits
the same thing twice: a known failure is named with cause and fix; an
unknown one is reported as UNRECOGNISED with the error lines and a signature
stub ready to paste into the YAML.

    fieldkit triage LOG --set firefox-windows [--json]
    fieldkit triage LOG --set auto
"""
import re
from pathlib import Path

from ..core import settings

SIG_DIR = Path(__file__).resolve().parent / "signatures"

# Lines that carry an error, per tool. Order matters only for display.
EXTRACTORS = [
    # Gorilla harness house style: [-] failure, [!!!] fatal. The banner line
    # "[!!!] FATAL HALT [!!!]" says nothing; the reason is on the other lines.
    ("harness", re.compile(r"^\[(?:-|!!!)\]\s+(?!FATAL HALT)(\S.*)$")),   # detail lines are indented
    ("mach", re.compile(r"^\s*\d+:\d+\.\d+ E (.*)$")),
    ("make", re.compile(r"^(make(\[\d+\])?: \*\*\* .*)$")),
    ("compiler", re.compile(r"^(.*?(?:\berror\b|fatal error)(?: [A-Z]+\d+)?: .*)$")),
    ("dpkg", re.compile(r"^((?:dpkg|dpkg-buildpackage|dpkg-checkbuilddeps|debuild|sbuild)[\w-]*: (?:error|warning): .*)$")),
    ("linker", re.compile(r"^(.*(?:undefined reference to|LNK\d{4}|ld(?:\.lld)?: error).*)$")),
    ("python", re.compile(r"^((?:\w+\.)*\w*(?:Error|Exception): .*)$")),
    ("pytest", re.compile(r"^((?:FAILED|ERROR) tests/\S+.*)$")),     # the short summary: one line per failed test
    ("actions", re.compile(r"^##\[error\](.*)$")),                    # a GitHub Actions error annotation
    ("generic", re.compile(r"^(.*(?:\bERROR\b|\bFATAL\b|No space left|Killed|Segmentation fault).*)$")),
]


NOT_LOG_SETS = {"conduct"}      # an agent's own mistakes (fieldkit lessons slip), not patterns in a CI log


def available_sets():
    return sorted(p.stem for p in SIG_DIR.glob("*.yaml") if p.stem not in NOT_LOG_SETS)


def load_success(name):
    """Patterns that prove a run SUCCEEDED (top-level `success:` list in each set)."""
    names = available_sets() if name == "auto" else [name]
    return [re.compile(p, re.I | re.M) for n in names
            for p in (settings.read_file(SIG_DIR / f"{n}.yaml") or {}).get("success", [])]


def load_signatures(name):
    """A set by name, or 'auto' = every set (each hit says which set it came from)."""
    names = available_sets() if name == "auto" else [name]
    sigs = []
    for n in names:
        p = SIG_DIR / f"{n}.yaml"
        if not p.is_file():
            raise FileNotFoundError(f"no signature set {n!r}; have {available_sets()}")
        data = settings.read_file(p) or {}
        for s in data.get("signatures", []):
            for key in ("id", "pattern", "cause", "fix"):
                if key not in s:
                    raise ValueError(f"{p.name}: signature {s.get('id')!r} lacks {key!r}")
            s = dict(s, set=n, _rx=re.compile(s["pattern"], re.I | re.M))
            sigs.append(s)
    return sigs


# Lines that look like errors but carry no information.
NOISE = re.compile(r"^\s*\[!!!\] FATAL HALT \[!!!\]\s*$")

# `gh run view --log-failed` starts every line with "JOB<TAB>STEP<TAB>2026-12-14T16:06:07.1355709Z " and a raw Actions
# log with the time alone. Every extractor is anchored at the line start, so on such a log none matched and triage said
# NO-ERROR-LINES for every red main run (G15.15, 2026-12-14). The prefix is taken off before anything is read.
GH_PREFIX = re.compile(r"(?m)^(?:[^\t\n]*\t[^\t\n]*\t)?\ufeff?\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z ?")
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def plain_log(text):
    """-> text without the GitHub log prefix (job, step, time) and colour codes on each line."""
    return GH_PREFIX.sub("", ANSI.sub("", (text or "").replace("\r", "")))


def extract_errors(text, limit=200):
    """Distinct error lines, in order of first appearance."""
    seen, out = set(), []
    for line in text.splitlines():
        if NOISE.match(line):
            continue
        for kind, rx in EXTRACTORS:
            m = rx.match(line)
            if m:
                msg = m.group(1).strip()
                key = re.sub(r"\s+", " ", msg)
                if key not in seen:
                    seen.add(key)
                    out.append({"kind": kind, "line": msg[:400]})
                break
        if len(out) >= limit:
            break
    return out


# A pytest log lists every test that PASSED or started. A whole-log signature must never match those lines: the name
# of a test that ran fine is no sign that it failed (2026-12-12: a git failure was named "ci-registry-drift" because
# the registry tests had passed in the same log).
PASSING_LINE = re.compile(r"\b(?:PASSED|SKIPPED|XFAIL|XPASS)\b|^(?!.*\b(?:FAILED|ERROR)\b)\S*\s*tests/[^\s:]+::\S+\s*$")
# A test id that STARTS a line is pytest saying it started that test ("[gw2] [ 50%] tests/a.py::t[...]"). Its own
# parameters may hold the words FAILED or ERROR (test_main_red_causes runs one per signature, named after a red log
# line), so only what follows the id says whether it failed (G15.15: such start lines matched six signatures at once).
STARTED_TEST = re.compile(r"^\s*(?:\[gw\d+\]\s*\[\s*\d+%\]\s*)?tests/[^\s:]+::[^\s\[]+(?:\[.*?\](?=\s|$))?(.*)$")
FAIL_WORD = re.compile(r"\b(?:FAILED|ERROR)\b")
# The echoed command (`python -m pytest ... tests/test_mandate_receive.py tests/test_refusal_say.py`) names test files,
# not failures: it matched "mandate.*refus" in every red shard that ran those two files.
PYTEST_COMMAND = re.compile(r"(?:^|\s)-m pytest\s")
# The summary job echoes the list of every job that was chosen (`L15_SELECTED: ["e2e-fieldkit-find-darwin", ...]`):
# what ran, not what failed. It named the lesson for a broken search in a red whose cause was a crashed test worker.
SELECTED_ECHO = re.compile(r"^\s*[A-Z0-9]+_SELECTED:\s")


def _passing(line):
    if PASSING_LINE.search(line) or PYTEST_COMMAND.search(line) or SELECTED_ECHO.match(line):
        return True
    m = STARTED_TEST.match(line)
    return bool(m) and not FAIL_WORD.search(m.group(1))


def without_passing_tests(text):
    return "\n".join(x for x in text.splitlines() if not _passing(x))


def triage_text(text, set_name="auto"):
    sigs = load_signatures(set_name)
    text = plain_log(text)
    errors = extract_errors(text)
    # Match against error lines first; fall back to the whole log for failures
    # that print no recognisable error line (e.g. suppressed output).
    blob = "\n".join(e["line"] for e in errors)
    failing = without_passing_tests(text)
    matches = []
    for s in sigs:
        where = "errors" if s["_rx"].search(blob) else ("log" if s.get("whole_log") and s["_rx"].search(failing) else None)
        if where:
            matches.append({k: s[k] for k in ("id", "set", "cause", "fix") if k in s}
                           | {"check": s.get("check"), "matched_in": where})
    succeeded = any(rx.search(text) for rx in load_success(set_name))
    if matches:
        verdict = "known"
    elif succeeded:
        verdict = "success"            # warnings may exist, but the tool said it finished
    else:
        verdict = "unrecognised" if errors else "no-error-lines"
    result = {"errors": errors[:40], "error_count": len(errors), "matches": matches, "verdict": verdict}
    if not matches and errors:
        first = re.escape(errors[0]["line"][:60])
        result["stub"] = (f"- id: CHANGEME\n  pattern: '{first}'\n  cause: >-\n    What actually failed.\n"
                          f"  fix: >-\n    The fix that worked.\n  check: null\n")
    if result["verdict"] == "no-error-lines":
        result["hint"] = ("No error lines found. If the build failed while printing nothing, suspect output "
                          "suppression (agent environment variables) or a killed process (out of memory).")
    return result


def triage_file(path, set_name="auto"):
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    return {"log": str(path), "set": set_name} | triage_text(text, set_name)
