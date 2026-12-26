# Version: 1.0.0 · updated 26-10-28-22-00
"""Lint a brief before a session or a headless run is started from it (HARNESS-PLAN O3: 58 of 75 sessions were
started by another session, $703). A brief names the plan item it serves and stays short: the reader starts with
nothing but the brief, and every token of it is re-sent on every call.

    no plan id      REFUSED by `fieldkit task start` (a job that serves no plan item is not started)
    no REAL QUESTION  a warning now (I-122 intent bridge); a refusal once the brief writers add the line
    over N tokens   a finding (MAX_TOKENS, estimated at 4 characters per token); the start records it as a warning
"""
import re
from pathlib import Path
from fieldkit.core.settings import load_yaml

MAX_TOKENS = 1500
CHARS_PER_TOKEN = 4
ROW_ID = re.compile(r"^\|\s*([A-Z][0-9]{1,3})\s*\|", re.M)   # P120: rows from 2026-12-13 have 3 digits


MASTER_ROW = re.compile(r"^\|\s*\**([A-Z][0-9]{1,3}(?:\.[0-9]{1,3}[a-z]?)?)\**\s*\|", re.M)   # G12.6 or F5 in a master plan
NAMED_ID = re.compile(r"\b[A-Z][0-9]{1,3}(?:\.[0-9]{1,3}[a-z]?)?\b")


def master_plans():
    """-> the master plan files the Zero anchor names (`fieldkit zero anchor show`), [] when there is no anchor."""
    try:
        from ..zero import anchor
        return [Path(p) for p in anchor.load().get("plan") or []]
    except Exception:  # noqa: BLE001 - no anchor on this computer: only docs/HARNESS-PLAN.md counts
        return []


def master_ids(root):
    out = set()
    for p in master_plans():
        try:
            out |= set(MASTER_ROW.findall((p if p.is_absolute() else Path(root) / p).read_text(encoding="utf-8", errors="replace")))
        except OSError:
            continue
    return out


def tokens(text):
    return -(-len(text) // CHARS_PER_TOKEN)


def upstream_rows(root):
    """-> row ids on origin/main that this checkout lacks. A checkout held behind (main red, sync refused) must not
    refuse a job for a row that was merged on GitHub (Zero 2026-12-15: G15.36/38/39 refused). Reads the last
    fetched origin/main, no network; none when git or the ref is missing."""
    import subprocess

    from fieldkit import proc
    try:
        out = proc.run(["git", "-C", str(root), "ls-tree", "--name-only", "origin/main", "docs/plan/rows/",
                        "docs/plan/done/"],                                            # open and finished rows (G19.166)
                             capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return set()
    return {Path(n).stem for n in out.split() if n.endswith(".md") and Path(n).stem != "README"}


def plan_ids(root):
    """-> (ids of the plan rows, where they came from). From docs/HARNESS-PLAN.md under root, the row files of
    docs/plan/rows, docs/plan/done and every closed plan, and the dotted rows of the master plans; none when none is
    there."""
    p = Path(root) / "docs" / "HARNESS-PLAN.md"
    # G4: a row is one file docs/plan/rows/<ID>.md, and a file wins over the table; its id is a row too
    rows = {f.stem for d in ("rows", "done") for f in (Path(root) / "docs" / "plan" / d).glob("*.md") if f.stem != "README"}
    rows |= upstream_rows(root)
    from .. import planclose      # a standing duty (keeper.yaml: main_red, wake) names a row a closed plan keeps
    rows |= planclose.closed_ids(root)
    live = master_ids(root) | rows
    if live:                    # G18.26: the retired plan is history; its ids no longer say a row is open
        return live, str(Path(root) / "docs" / "plan" / "rows")
    try:
        return set(ROW_ID.findall(p.read_text(encoding="utf-8", errors="replace"))), str(p)
    except OSError:
        return set(), ""


def plan_id_of(text, root="."):
    """-> the plan id the brief names, or ''. A row id of the plan file when the file is there, else any id-shaped word."""
    ids, _ = plan_ids(root)
    for m in NAMED_ID.findall(text):
        for candidate in (m, m.split(".")[0]):        # G12.6 is a master plan row; C4.4 is a part of row C4
            if not ids or candidate in ids:
                return candidate
    return ""


PORTS = re.compile(r"\b(port(?:s|ed|ing)?|parity)\b[^.\n]{0,80}\b(linux|windows|macos|mac os)\b|"
                   r"\b(linux|windows|macos)\b[^.\n]{0,40}\b(port|parity)\b", re.I)
E2E_LINE = re.compile(r"^\s*E2E\s*:\s*(\S.*)$", re.I | re.M)


def ports_to_os(text):
    """P37: the brief ports or makes a feature work on an OS (a 'port' or 'parity' next to Linux/Windows/macOS)."""
    return bool(PORTS.search(text))


def e2e_named(text):
    """-> the e2e job name the brief gives on an `E2E: JOB` line, or ''."""
    m = E2E_LINE.search(text)
    return m.group(1).strip().split()[0].strip("`,.") if m else ""


def e2e_jobs(root="."):
    """-> names (job ids and job names) of every end-to-end CI job (its id or name starts with `e2e`) in
    .github/workflows under root."""
    import yaml
    names = set()
    for f in sorted(Path(root).glob(".github/workflows/*.y*ml")):
        try:
            for jid, job in (load_yaml(f.read_text(encoding="utf-8")) or {}).get("jobs", {}).items():
                for n in (str(jid), str(job.get("name", "")) if isinstance(job, dict) else ""):
                    if n.startswith("e2e"):
                        names.add(n)
        except (OSError, yaml.YAMLError, AttributeError):
            continue
    return names


REAL_QUESTION = re.compile(r"^\s*(?:#+\s*|\*\*)?(?:THE\s+)?REAL\s+QUESTION\b\**\s*[:\n-]\s*\S", re.I | re.M)


def real_question(text):
    """I-122 intent bridge: -> the text under a `THE REAL QUESTION:` line (what the owner really asked), or ''."""
    m = REAL_QUESTION.search(text)
    return text[m.end() - 1:m.end() + 300].strip() if m else ""


NEW_TOOL = re.compile(r"\b(?:new|create|add|build|write)\b[^.\n]{0,30}\b(?:tool|verb|subcommand)\b", re.I)
OVERLAPS = re.compile(r"tools find|overlap", re.I)


def new_tool_without_overlaps(text):
    """G15.38 merge-the-parts: a brief that makes a new tool must show what `fieldkit tools find` already has."""
    return bool(NEW_TOOL.search(text)) and not OVERLAPS.search(text)


QUESTION = re.compile(r"^\W*(?:THE\s+)?REAL\s+QUESTION\b", re.I)
QUESTION_WITHIN = 12      # non-empty lines from the top: the question comes before the work

def has_real_question(text):
    """G15.26 intent bridge: the brief states THE REAL QUESTION the owner asked, near the top, with words after it."""
    lines = [l.strip() for l in text.splitlines() if l.strip()][:QUESTION_WITHIN]
    for i, l in enumerate(lines):
        m = QUESTION.match(l)
        if m and (len(l[m.end():].strip(" :*-_").split()) >= 2 or i + 1 < len(lines)):
            return True
    return False

def start_refusals(text, root=".", plan=None, title=None, accept=None, need_question=False, need_accept=False,
                   path="the brief"):
    """-> every reason `task start` refuses this brief, all at once (2026-12-22: a hand-over met four refusals in a row,
    each naming one missing line, so one start took five tries). [] when it can start."""
    from . import acceptline, jobcard, tasks
    out = [m for sev, m in lint(text, root, plan, need_question=need_question) if sev == "refuse"]
    ops = tasks.accept_shell_ops(accept)
    if ops:
        out.append(f"--accept uses {' '.join(ops)}, but the reviewer runs it as ONE program with no shell "
                   "(roles.run_acceptance), so it can never pass: give one command, for example "
                   "gh pr view N --json state --jq 'if .state==\"MERGED\" then 1 else error(\"open\") end'")
    plain, found = jobcard.plain_title(text, title)
    if not plain:
        out.append(jobcard.refusal(path, found))
    if need_accept and not (accept or acceptline.find(text)):
        out.append(acceptline.refusal())
    return out


def refusal_text(missing):
    """-> one message for the whole list: the reason itself when there is one, else a numbered list."""
    if len(missing) < 2:
        return "".join(missing)
    return (f"{len(missing)} things to repair, this is the whole list:\n"
            + "\n".join(f"  {i}. {m}" for i, m in enumerate(missing, 1)))


def lint(text, root=".", plan=None, need_question=False):
    """-> list of (severity, message); severity is 'refuse' or 'warn'. `plan` is an id given outside the text.
    `need_question`: the brief must open with THE REAL QUESTION (the `task start` / `task lint` commands ask for it;
    briefs the harness itself writes from a plan row start through the library without it)."""
    out = []
    if need_question and not has_real_question(text):
        out.append(("refuse", "the brief has no `THE REAL QUESTION:` line near the top: write, in one sentence, what the "
                              "owner actually asked, then the work (intent bridge, G15.26)"))
    from ..method import orderrows
    heads = orderrows.unrowed(text)               # G17.31: an owner order kept only in a brief is lost
    if heads:
        out.append(("refuse", orderrows.refusal(heads)))
    ids, src = plan_ids(root)
    if plan:
        if ids and plan not in ids:
            out.append(("refuse", f"plan id {plan} is not a row of the master plan (docs/plan/rows; "
                                  f"`fk master` lists them) nor of {src}"))
    elif not plan_id_of(text, root):
        out.append(("refuse", "the brief names no plan id (a row of the master plan, docs/plan/rows, e.g. G15.4; "
                              "`fk master` lists them); name the item it serves, or pass --plan ID"))
    if ports_to_os(text) and not e2e_named(text):
        out.append(("refuse", "the brief ports a feature to an OS but names no end-to-end CI job: add a line "
                              "`E2E: JOB` (a job of .github/workflows/e2e.yml that runs the real entry point on that "
                              "OS; docs/METHODS.md 'done means it ran there')"))
    elif e2e_named(text) and e2e_named(text) not in e2e_jobs(root) and (Path(root) / ".github" / "workflows").is_dir():
        out.append(("refuse", f"E2E job {e2e_named(text)!r} is in no .github/workflows file"))
    try:
        from ..core import cmdtree
        for f in cmdtree.check(text, skip_negated=True, flags=False):
            out.append(("refuse", "the brief gives a fieldkit command that does not exist (fieldkit cmd check): "
                        + cmdtree.describe(f)))
    except Exception:  # noqa: BLE001
        pass
    if new_tool_without_overlaps(text):
        out.append(("warn", "the brief creates a new tool but lists no `fieldkit tools find` overlaps: run it, name the "
                            "tools that already cover part of it, and merge them into ONE tool with the old names as "
                            "aliases (principle merge-the-parts: fieldkit rules show merge-the-parts)"))
    n = tokens(text)
    if n > MAX_TOKENS:
        out.append(("warn", f"the brief is about {n} tokens (over {MAX_TOKENS}): point at files and plan rows "
                            "instead of retyping them"))
    return out
