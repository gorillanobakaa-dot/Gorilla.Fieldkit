"""One file per plan row (plan G11.44, GitHub fast path G4, 2026-12-11).

    fieldkit plan row ID --state "DONE (PR #12)"        write or change one row (fk row ID --state S)
    fieldkit plan row ID --text "what" --state OPEN     a new row
    fieldkit plan row ID                                read one row and what already happened to it (rowhistory.py)
    fieldkit plan rows                                  every row file
    fieldkit plan rows --check BASE                     does this branch still edit rows inside the plan tables?
    fieldkit plan rows --move BASE                      move those edits into row files and restore the tables
    fieldkit plan rows --tidy                           move finished and dropped rows to docs/plan/done (G19.166)

Why: every pull request edited docs/P53-ACTION-PLAN.md (125 commits in 3 days). GitHub never runs our merge drivers,
so those pull requests conflicted with each other and waited. A row is now docs/plan/rows/<ID>.md; two pull requests
never write the same file. The old tables are not migrated: a row file wins over the table row with the same id, and a
row file with a new id is added to the plan every reader sees (fk progress, fk next, fieldkit plan next).

    ---
    state: OPEN
    plan: docs/P53-ACTION-PLAN.md
    ---
    What the row asks for.
"""
import os
import re
import sys
import time
from pathlib import Path

from fieldkit import proc as fkproc
from .core import heldfile

ROOT = Path(__file__).resolve().parents[1]
FOLDER = "docs/plan/rows"
OPEN = FOLDER                          # G19.166: the unfinished rows of the open plan, and nothing else
DONE = "docs/plan/done"                # G19.166: the finished and dropped rows of the open plan
CLOSED = "docs/plan/closed"            # G19.169: one folder per closed plan, kept unchanged (fieldkit plan closed check)
WHERE = {"open": (OPEN,), "done": (DONE,), "both": (DONE, OPEN)}   # a reader names which folder it needs
MARK = f"{FOLDER}/README.md"          # a branch started from a main that has this file must use row files
DEFAULT = "docs/P53-ACTION-PLAN.md"
PLANS = (DEFAULT, "docs/HARNESS-PLAN.md")
ID = re.compile(r"^[A-Z]{1,2}\d+(?:\.\d+)*[a-z]?(?:-[a-z0-9]+)*$")     # G11.45-rules-agents-md-95528f: a row `fk gaps` wrote
TABLE_ROW = re.compile(r"^\|\s*[*`]*([A-Z]{1,2}\d+(?:\.\d+)*[a-z]?)[*`]*\s*\|")


class RowError(Exception):
    pass


def _unquoted(value):
    """A state written between quotation marks says the same: `"DONE: ..."` was counted as a row still open (G17.59)."""
    if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1].replace('\\"', '"') if value[0] == '"' else value[1:-1].replace("''", "'")
    return value


def parse(blob):
    """-> {state, plan, text} of one row file; RowError when it has no state."""
    head, text = {}, blob.replace("\r\n", "\n")
    if text.startswith("---\n"):
        end = text.find("\n---\n", 3)
        if end > 0:
            for line in text[4:end].split("\n"):
                key, sep, value = line.partition(":")
                if sep:
                    head[key.strip()] = _unquoted(value.strip())
            text = text[end + 5:]
    if not head.get("state"):
        raise RowError("no `state:` line between the --- marks")
    return {"state": head["state"], "plan": head.get("plan") or DEFAULT, "text": text.strip(),
            "alias": head.get("alias", ""), "was": head.get("was", "")}


def render(row):
    alias = f"alias: {row['alias']}\n" if row.get("alias") else ""      # P77: the other id(s) this one row is also known by
    was = f"was: {row['was']}\n" if row.get("was") else ""              # the id this row had in a plan that clashed with another
    return f"---\nstate: {row['state']}\nplan: {row['plan']}\n{alias}{was}---\n{row['text'].strip()}\n"


def kind(state):
    """done, dropped, parked or open. A parked row is one the owner set aside: it is not left and it is on no list the
    owner reads (owner 2026-12-24: "The 13 I already put aside. They should not appear on the list anymore")."""
    u = state.lstrip("*` ").upper()
    return next((k for k in ("done", "dropped", "parked") if u.startswith(k.upper())), "open")


def path_of(ident, root=None):
    """-> the row's file in the open plan: docs/plan/rows, else docs/plan/done (G19.166); a new row goes to rows."""
    if not ID.match(ident):
        raise RowError(f"{ident!r} is not a row id (G11.44, P59, A4.3)")
    base = Path(root or ROOT)
    done = base / DONE / f"{ident}.md"
    return done if done.is_file() and not (base / OPEN / f"{ident}.md").is_file() else base / OPEN / f"{ident}.md"

def home_of(state):
    """-> the folder a row with this state belongs in: finished and dropped rows in DONE, the rest in OPEN."""
    return DONE if kind(state) in ("done", "dropped") else OPEN


PRIVATE_FOLDER = "local/plan/rows"    # P77: rows with private content; git-ignored, read the same way as the public ones


def private_dir(root=None):
    """local/plan/rows of the main checkout: every worktree of this computer reads the same private rows."""
    from .core.settings import state_root
    return state_root(Path(root or ROOT)) / PRIVATE_FOLDER


def files(root=None, private=True, which="both"):
    """-> [(path, id, private, size, changed)] of the row files, private ones first, then docs/plan/done, then
    docs/plan/rows (a row in rows wins over a copy in done). `which` names the folder: open, done or both (G19.166).
    Asks the folder, opens no file."""
    out, base = [], Path(root or ROOT)
    public = [(base / rel, False) for rel in WHERE[which]]
    for folder, mine in ([(private_dir(root), True)] if private else []) + public:
        try:
            with os.scandir(folder) as found:
                rows = sorted((e.name, e.path, e.stat()) for e in found if e.name.endswith(".md") and ID.match(e.name[:-3]))
        except OSError:
            continue
        out += [(path, name[:-3], mine, st.st_size, st.st_mtime_ns) for name, path, st in rows]
    return out


def settled(changed, now=None):
    """True when a file changed at `changed` can be told from its next version by size and time: two writes inside one
    tick of the clock (Windows, about 16 ms) cannot."""
    return (now or time.time_ns()) - changed > 100_000_000


_READ = {}        # path -> (size, changed, row): one keeper round read the same 850 files four times (2026-12-24)


def load(root=None, private=True, which="both"):
    """-> {id: row}. A file that does not parse is left out: one bad row never hides the plan.
    Rows in local/plan/rows (never published) are read too; a public row file of the same id wins.
    A file is read again in the same process only when its size or its time changed."""
    out = {}
    for path, ident, mine, size, changed in files(root, private, which):
        kept = _READ.get(path)
        if not kept or kept[:2] != (size, changed):
            try:
                kept = (size, changed, parse(Path(path).read_text(encoding="utf-8")))
            except (OSError, RowError, UnicodeError):
                continue
            if settled(changed):
                _READ[path] = kept
        out[ident] = dict(kept[2], private=mine)
    return out


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def duplicates(text):
    """-> sorted ids that head more than one table row. Readers keep one row per id and drop the rest silently, so a
    hand-numbered clash (G11.39 twice, G13.13) hides work; `check_plans` and tests/test_planrows_duplicates.py fail on it."""
    seen, dup = set(), set()
    for line in text.splitlines():
        m = TABLE_ROW.match(line)
        if m:
            (dup if m.group(1) in seen else seen).add(m.group(1))
    return sorted(dup, key=natural)

def check_plans(root=None):
    """-> (exit code, lines): 3 when a plan table holds the same row id twice."""
    root, out = Path(root or ROOT), []
    for rel in PLANS:
        try:
            dup = duplicates((root / rel).read_text(encoding="utf-8"))
        except OSError:
            continue
        if dup:
            out.append(f"plan rows: {rel} has duplicate row ids: {' '.join(dup)}; give each row its own number")
    return (3, out) if out else (0, ["plan rows: no duplicate row ids"])

def natural(ident):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", ident)]


def overlay(text, plan, found):
    """-> the plan text every reader sees: a row file's state replaces the table cell; new ids follow in one table."""
    lines, seen = text.splitlines(), set()
    for k, line in enumerate(lines):
        m = TABLE_ROW.match(line)
        if m and m.group(1) in found:
            cells = _cells(line)
            cells[-1] = found[m.group(1)]["state"].replace("|", "/")
            lines[k] = "| " + " | ".join(cells) + " |"
            seen.add(m.group(1))
    new = sorted((i for i, r in found.items() if i not in seen and r["plan"] == plan), key=natural)
    if new:
        lines += ["", "| Step | What | State |", "|---|---|---|"]
        for i in new:
            what = " ".join(found[i]["text"].split()).replace("|", "/")
            lines.append(f"| {i} | {what} | {found[i]['state'].replace('|', '/')} |")
    return "\n".join(lines) + "\n"


def plan_text(rel, root=None):
    """The plan file with its row files laid over it ('' when the file is not there)."""
    root = Path(root or ROOT)
    try:
        text = (root / rel).read_text(encoding="utf-8")
    except OSError:
        return ""
    rel = str(rel).replace("\\", "/")
    return overlay(text, rel, load(root)) if rel in PLANS else text


def standing_in(cwd=None):
    """-> the Fieldkit checkout the caller stands in (the nearest folder above with docs/plan/rows and .git), or None.
    Why (2026-12-23 17:19): a job in its own work folder typed `fieldkit plan row G17.104 --state ...` with no --repo.
    The row was written into the folder of the running code, the installed copy; when the job's pull request merged and
    changed the same row, the copy refused its update ("uncommitted changes in the installed tree") and the keeper
    and the merge train would have kept running old code."""
    here = Path(cwd or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        if (folder / FOLDER).is_dir() and (folder / ".git").exists():
            return folder
    return None


def put(ident, state=None, text=None, plan=None, root=None):
    """Write one row file. -> (path, row). A row already in a table needs only --state."""
    p = path_of(ident, root)
    old = parse(p.read_text(encoding="utf-8")) if p.is_file() else {"state": "", "plan": plan or DEFAULT, "text": "", "alias": ""}
    row = {"state": " ".join((state or old["state"] or "OPEN").split()), "plan": plan or old["plan"],
           "text": old["text"] if text is None else text, "alias": old.get("alias", ""), "was": old.get("was", "")}
    return _write_home(Path(root or ROOT), ident, p, row), row


def _write_home(root, ident, was, row):
    """Write the row into the folder its state belongs in; the old file goes (git sees a rename). The plan closes when
    this was its last unfinished row (G19.169 point 9: the step that finishes rows, no new loop). -> the path."""
    home = root / home_of(row["state"]) / f"{ident}.md"
    home.parent.mkdir(parents=True, exist_ok=True)
    heldfile.write_text(home, render(row), newline="\n")
    if home != was and was.is_file():
        was.unlink()
    from . import planclose
    planclose.close_when_finished(root)
    return home

def stray(root=None, paths=None):
    """-> [(path, state)] of rows in docs/plan/rows whose state says done or dropped (G19.166 point 5). `paths` limits
    the look to those files (the push gate); None reads the whole folder."""
    base = Path(root or ROOT)
    names = [Path(x).name for x in paths] if paths is not None else \
        [Path(f[0]).name for f in files(base, private=False, which="open")]
    found = ((name, _state_of(base / OPEN / name)) for name in names if name.endswith(".md") and ID.match(name[:-3]))
    return [(f"{OPEN}/{name}", state) for name, state in found if state and home_of(state) == DONE]


def _state_of(path):
    """-> the state line of a row file, '' when it is missing or does not parse."""
    try:
        return parse(Path(path).read_text(encoding="utf-8"))["state"]
    except (OSError, RowError, UnicodeError):
        return ""


# -- a branch that still edits the tables ------------------------------------------------------------------------------
def _git(root, *args, run=fkproc.run):
    r = run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", timeout=60)
    return r.returncode, r.stdout


def table_rows(text):
    out = {}
    for line in text.splitlines():
        m = TABLE_ROW.match(line)
        if m:
            out[m.group(1)] = line
    return out


def edits(base, root=None, run=fkproc.run):
    """-> (merge base, [(plan, id, new table line)]) the branch added or changed inside the plan tables."""
    root = Path(root or ROOT)
    rc, mb = _git(root, "merge-base", base, "HEAD", run=run)
    if rc:
        raise RowError(f"git merge-base {base} HEAD failed (is the base fetched?)")
    mb, out = mb.strip(), []
    for rel in PLANS:
        before = table_rows(_git(root, "show", f"{mb}:{rel}", run=run)[1])
        try:
            now = table_rows((root / rel).read_text(encoding="utf-8"))
        except OSError:
            continue
        out += [(rel, i, line) for i, line in now.items() if before.get(i) != line]
    return mb, out


def must_use_files(mb, root=None, run=fkproc.run):
    """True when the branch's first own commit was made on a main that already had the row folder. A branch that began
    before it is let through: this check never turns an older pull request red (long-horizon: nothing may stall)."""
    root = Path(root or ROOT)
    rc, own = _git(root, "rev-list", "--reverse", "--topo-order", "--no-merges", f"{mb}..HEAD", run=run)
    if rc or not own.split():
        return False
    return _git(root, "cat-file", "-e", f"{own.split()[0]}^:{MARK}", run=run)[0] == 0


#: a subject line that begins with row ids: "G17.96: ...", "G17.94, G17.95: ...", "G15.38 slice 5: ..."
_SUBJECT_ID = r"[A-Z]{1,3}\d+(?:\.\d+[a-z]?)*(?:-[a-z0-9]+)*"   # a gap row id keeps its suffix: G11.45-skill-trash-9a96cb
SUBJECT_IDS = re.compile(rf"^((?:{_SUBJECT_ID})(?:(?:\s*,\s*|\s+and\s+|\s*\+\s*){_SUBJECT_ID})*)\b[^:]{{0,24}}:")
#: the rule's own row: a branch that began before main had it is let through (nothing older may turn red)
NAMED_MARK = f"{FOLDER}/G17.98.md"


def named_rows(subject):
    """Pure: the row ids a commit subject begins with."""
    m = SUBJECT_IDS.match(subject or "")
    return re.findall(_SUBJECT_ID, m.group(1)) if m else []


def named_unchanged(subjects, changed, has_row):
    """Pure: -> [(row, subject)] for every row a subject names whose file exists and is not among the changed files.
    2026-12-23: PR 2570 ("G17.84: ...") merged and left its row PARTLY; ten minutes later the keeper gave the row a job
    for work that was already on main, and another for G17.93 while its change was in CI. The change that does a row's
    work says so in the row (DONE, or PARTLY and what is left); the row then needs no model job to be read again."""
    out, seen = [], set()
    for s in subjects:
        for row in named_rows(s):
            if row not in seen and has_row(row) and not {f"{OPEN}/{row}.md", f"{DONE}/{row}.md"} & set(changed):
                seen.add(row)
                out.append((row, s))
    return out


def check_named(mb, root=None, run=fkproc.run):
    """-> (exit code, lines) for the rows this branch's commits name."""
    root = Path(root or ROOT)
    rc, own = _git(root, "rev-list", "--reverse", "--topo-order", "--no-merges", f"{mb}..HEAD", run=run)
    if rc or not own.split() or _git(root, "cat-file", "-e", f"{own.split()[0]}^:{NAMED_MARK}", run=run)[0]:
        return 0, []
    subjects = _git(root, "log", "--no-merges", "--format=%s", f"{mb}..HEAD", run=run)[1].splitlines()
    changed = set(_git(root, "diff", "--name-only", f"{mb}...HEAD", run=run)[1].splitlines())
    bad = named_unchanged(subjects, changed, lambda row: path_of(row, root).is_file())
    if not bad:
        return 0, []
    row, s = bad[0]
    more = f" (and {len(bad) - 1} more)" if len(bad) > 1 else ""
    return 3, [f"plan rows: the commit \"{s[:80]}\" names row {row}{more} and this branch does not change {FOLDER}/{row}.md",
               f"NEXT: python -m fieldkit plan row {row} --state \"DONE: what is on main once this merges\"   "
               "(or \"PARTLY: what is left\"; then commit)"]


def check(base, root=None, run=fkproc.run):
    """-> (exit code, lines). 3 = this branch must move its table edits into row files, or say in a row it names what
    is now true."""
    mb, found = edits(base, root, run)
    named = check_named(mb, root, run)
    if named[0]:
        return named
    if not found:
        return 0, ["plan rows: no row edited inside a plan table"]
    names = " ".join(sorted({i for _, i, _ in found}, key=natural))
    if not must_use_files(mb, root, run):
        return 0, [f"plan rows: {names} edited in a table by a branch older than the row folder: allowed this once"]
    return 3, [f"plan rows: {names} edited inside a plan table; a row is one file now ({FOLDER}/<ID>.md)",
               f"NEXT: python -m fieldkit plan rows --move {base}   (then commit)"]


def move(base, root=None, run=fkproc.run):
    """Write a row file for every table edit, then put those table lines back as the base had them."""
    root = Path(root or ROOT)
    mb, found = edits(base, root, run)
    for rel in {r for r, _, _ in found}:
        before = table_rows(_git(root, "show", f"{mb}:{rel}", run=run)[1])
        mine = {i: line for r, i, line in found if r == rel}
        out = []
        for line in (root / rel).read_text(encoding="utf-8").splitlines():
            m = TABLE_ROW.match(line)
            if not m or m.group(1) not in mine:
                out.append(line)
            elif m.group(1) in before:
                out.append(before[m.group(1)])
        for ident, line in mine.items():
            cells = _cells(line)
            put(ident, state=cells[-1], text=None if ident in before else " | ".join(cells[1:-1]), plan=rel, root=root)
        heldfile.write_text((root / rel), "\n".join(out) + "\n", newline="\n")
    return [f"{FOLDER}/{i}.md" for _, i, _ in found]


def _print_row(text):
    from .ui import layout
    layout.say(text.splitlines())


def _print_history(ident, root):
    """An old row is never picked up blind (2026-12-24: paid work on a row the owner had called working 13 days before)."""
    from . import rowhistory
    from .ui import layout
    layout.say(rowhistory.history(ident, root))


def _closed_row(ident, root):
    """G19.169 point 11: print a row of a closed plan (no network). -> 0, or RowError when no plan has it."""
    from . import planclose
    hit = planclose.find(ident, root)
    if not hit:
        raise RowError(f"no row {ident}")
    print(f"{hit.relative_to(root).as_posix()} (a closed plan, kept unchanged)")
    _print_row(hit.read_text(encoding="utf-8"))
    return 0


def _tidy(root):
    """G19.166: every finished row leaves the open folder, in one batch. -> (0, lines)."""
    from . import planclose
    moved = planclose.tidy(root)
    planclose._git(root, "add", "-A", "--", OPEN, DONE)
    return 0, [f"moved {len(moved)} finished or dropped row(s) to {DONE}", "NEXT: commit" if moved else "NEXT: nothing to commit"]


def _moved(base, root):
    written = move(base, root)
    return 0, written + [f"moved {len(written)} row(s)\nNEXT: commit" if written else "nothing to move"]


def cli(verb, rest, a):
    """`fieldkit plan row|rows` (called by fieldkit.plan.main)."""
    root = Path(a.repo or ROOT)
    try:
        if verb == "row":
            if not rest:
                raise RowError("give the row id: fieldkit plan row G11.44 [--state S] [--text T]")
            if a.state or a.text:
                p, row = put(rest, a.state, a.text, a.plan, root)
                print(f"wrote {p.relative_to(root).as_posix()}: {row['state']}\nNEXT: commit it")
                return 0
            p = path_of(rest, root)
            if p.is_file():
                _print_row(p.read_text(encoding="utf-8"))
                _print_history(rest, root)
                return 0
            for rel in PLANS:
                line = table_rows(plan_text(rel, root)).get(rest)
                if line:
                    print(f"{rel}: {line}")
                    _print_history(rest, root)
                    return 0
            return _closed_row(rest, root)
        for flag, run in (("tidy", lambda: _tidy(root)), ("dups", lambda: check_plans(root)),
                          ("check", lambda: check(a.check, root)), ("move", lambda: _moved(a.move, root))):
            if getattr(a, flag, None):
                rc, lines = run()
                print("\n".join(lines))
                return rc
        for i, r in sorted(load(root).items(), key=lambda kv: natural(kv[0])):
            print(f"{i:<8} {r['state'][:80]}")
        return 0
    except RowError as e:
        print(f"plan rows: {e}")
        return 1
