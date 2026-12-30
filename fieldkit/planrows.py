"""One file per plan row (plan G11.44, GitHub fast path G4, 2026-12-11).

    fieldkit plan row ID --state "DONE (PR #12)"        write or change one row (fk row ID --state S)
    fieldkit plan row ID --text "what" --state OPEN     a new row
    fieldkit plan row ID                                read one row and what already happened to it (rowhistory.py)
    fieldkit plan rows                                  every row file
    fieldkit plan rows --check BASE                     does this branch still edit rows inside the plan tables?
    fieldkit plan rows --move BASE                      move those edits into row files and restore the tables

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

from fieldkit.core.rulesroot import rules_root

ROOT = rules_root(Path(__file__).resolve().parents[1])    # G19.506: from a wheel the plan is in the checkout, not in site-packages
FOLDER = "docs/plan/rows"              # the OPEN plan: unfinished rows only (G19.166)
DONE_FOLDER = "docs/plan/done"         # finished and dropped rows of the open plan; nothing is deleted (G19.166)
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


def folder_for(state):
    """-> the folder a row with this state lives in: finished and dropped rows in docs/plan/done (G19.166)."""
    return DONE_FOLDER if kind(state) in ("done", "dropped") else FOLDER


def path_of(ident, root=None):
    """-> the row's file: in docs/plan/rows, else in docs/plan/done, else where a new row goes (docs/plan/rows)."""
    if not ID.match(ident):
        raise RowError(f"{ident!r} is not a row id (G11.44, P59, A4.3)")
    root = Path(root or ROOT)
    here = root / FOLDER / f"{ident}.md"
    if here.is_file():
        return here
    done = root / DONE_FOLDER / f"{ident}.md"
    return done if done.is_file() else here


PRIVATE_FOLDER = "local/plan/rows"    # P77: rows with private content; git-ignored, read the same way as the public ones


def private_dir(root=None):
    """local/plan/rows of the main checkout: every worktree of this computer reads the same private rows."""
    from .core.settings import state_root
    return state_root(Path(root or ROOT)) / PRIVATE_FOLDER


def files(root=None, private=True, done=True):
    """-> [(path, id, private, size, changed)] of the row files, private ones first, then the finished ones
    (docs/plan/done), then the open ones: a row file in docs/plan/rows wins over one of the same id in done.
    `done=False` names the open plan only. Asks the folder, opens no file."""
    out, root = [], Path(root or ROOT)
    folders = ([(private_dir(root), True)] if private else []) + ([(root / DONE_FOLDER, False)] if done else []) \
        + [(root / FOLDER, False)]
    for folder, mine in folders:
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


def load(root=None, private=True, done=True):
    """-> {id: row}. A file that does not parse is left out: one bad row never hides the plan.
    Rows in local/plan/rows (never published) are read too; a public row file of the same id wins.
    A file is read again in the same process only when its size or its time changed."""
    return _rows(files(root, private, done))


def private_rows(root=None):
    """-> {id: row} of the rows that live only on this computer. No public file is opened for them."""
    found = files(root)
    public = {ident for _, ident, mine, _, _ in found if not mine}
    return _rows(f for f in found if f[2] and f[1] not in public)


def _rows(found):
    out = {}
    for path, ident, mine, size, changed in found:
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
    both = twice(root)
    if both:
        out.append(TWICE.format(ids=" ".join(both)))
    return (3, out) if out else (0, ["plan rows: no duplicate row ids"])


TWICE = ("plan rows: {ids} lie in both docs/plan/rows and docs/plan/done: two branches took one number. "
         "Give the newer row the next free number (git mv docs/plan/rows/OLD.md docs/plan/rows/NEW.md), then commit")


def twice(root=None):
    """-> sorted row ids that lie in the open folder AND in docs/plan/done: two branches took one number, and every
    reader would show one row and hide the other (G19.187). Asks the two folders, opens no file."""
    seen, both = set(), set()
    for _path, ident, *_ in files(root, private=False, done=True):
        (both if ident in seen else seen).add(ident)
    return sorted(both, key=natural)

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
    """The plan file with its row files laid over it ('' when the file is not there). Once a plan was closed, a table
    line with no row file in the open plan is history and is left out: its old OPEN would open a finished row again."""
    root = Path(root or ROOT)
    try:
        text = (root / rel).read_text(encoding="utf-8")
    except OSError:
        return ""
    rel = str(rel).replace("\\", "/")
    if rel not in PLANS:
        return text
    found = load(root)
    from . import planclose
    if planclose.page(root)["closed"]:
        text = "\n".join(ln for ln in text.splitlines() if not (m := TABLE_ROW.match(ln)) or m.group(1) in found)
    return overlay(text, rel, found)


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


def _kept_back(path, ident, text, root):
    """The park switch (P171): True when this would ADD a row and it was parked as an idea instead."""
    if path.is_file() or text is None:
        return False
    from . import masterplan, parkswitch
    if not parkswitch.is_on(root) or ident in masterplan.entries(root):
        return False
    print(parkswitch.hold(f"{ident}: {text}", text, root))
    return True


def _cli_write(ident, a, root):
    p, row = put(ident, a.state, a.text, a.plan, root)
    if p is not None:
        print(f"wrote {p.relative_to(root).as_posix()}: {row['state']}\nNEXT: commit it")
    return 0


def put(ident, state=None, text=None, plan=None, root=None):
    """Write one row file. -> (path, row). A row already in a table needs only --state.
    A finished or dropped row moves to docs/plan/done in the same change, an open one back to docs/plan/rows
    (G19.166); the last row finished closes the plan when docs/plan/OPEN.md is there (G19.167)."""
    p = path_of(ident, root)
    old = parse(p.read_text(encoding="utf-8")) if p.is_file() else {"state": "", "plan": plan or DEFAULT, "text": "", "alias": ""}
    row = {"state": " ".join((state or old["state"] or "OPEN").split()), "plan": plan or old["plan"],
           "text": old["text"] if text is None else text, "alias": old.get("alias", ""), "was": old.get("was", "")}
    if _kept_back(p, ident, text, root):
        return None, row
    return _place(Path(root or ROOT), ident, row, p), row


def _place(root, ident, row, old):
    """Write the row in the folder its state names; the old file goes (moved, not deleted: the new one holds the whole
    row). A finished row may be the last one: the plan closes in the same step (G19.167). -> the path written."""
    target = root / folder_for(row["state"]) / f"{ident}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    heldfile.write_text(target, render(row), newline="\n")
    if target != old and old.is_file():
        old.unlink()
    if kind(row["state"]) in ("done", "dropped"):
        from . import planclose
        planclose.close_when_empty(root)
    return target


def misplaced(rels, root=None):
    """-> [(rel, folder it belongs in)] of the given row files (repository paths) that lie in the wrong folder."""
    root, out = Path(root or ROOT), []
    for rel in rels:
        rel = str(rel).replace("\\", "/")
        folder, _, name = rel.rpartition("/")
        if folder not in (FOLDER, DONE_FOLDER) or not ID.match(name[:-3]) or not name.endswith(".md"):
            continue
        try:
            want = folder_for(parse((root / rel).read_text(encoding="utf-8"))["state"])
        except (OSError, RowError, UnicodeError):
            continue
        if want != folder:
            out.append((rel, want))
    return out


def tidy(root=None):
    """Move every row to the folder its state names, in this one process. -> [(from, to)]. Nothing is deleted:
    a file whose id already lies in the other folder is left and named (two copies of one row)."""
    root, moved = Path(root or ROOT), []
    rels = [f"{folder}/{Path(path).name}" for folder in (FOLDER, DONE_FOLDER)
            for path, *_ in files(root, private=False, done=True) if Path(path).parent == root / folder]
    for rel, want in misplaced(rels, root):
        dest = root / want / Path(rel).name
        if dest.exists():
            moved.append((rel, f"NOT MOVED: {want}/{dest.name} is there too"))
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        how = heldfile.replace_quiet(root / rel, dest)
        moved.append((rel, f"{want}/{dest.name}" if how == "replaced" else f"NOT MOVED: {how} (held open by a program)"))
    return moved


def _own_branch(root, run=fkproc.run):
    """-> the branch this checkout is on ('' when it is on none or git cannot say)."""
    rc, out = _git(Path(root), "branch", "--show-current", run=run)
    return "" if rc else out.strip()


PR_LIMIT = 5000   # one `gh pr list` asks for this many; a full answer may be cut, so it is never trusted (G19.222)


def open_pr_rows(root, run=fkproc.run, but=""):
    """-> {row id: [open pull request numbers]} for the row files open pull requests add (one `gh pr list`), or None
    when GitHub cannot be read (G19.219: two branches took one number and only the second merge showed it). `but` = the
    branch that asks: its own pull request is left out (G19.221: the gate refused the second push of every such branch)."""
    import json
    try:
        r = run(["gh", "pr", "list", "--state", "open", "--limit", str(PR_LIMIT), "--json", "number,files,headRefName"], cwd=str(root),
                capture_output=True, text=True, encoding="utf-8", timeout=60, moving=True)
        prs = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, ValueError, fkproc.subprocess.SubprocessError):
        prs = None
    if prs is None or len(prs) >= PR_LIMIT:   # a full list may hold only the first PR_LIMIT: NOT CHECKED, never "free"
        return None
    prs = [pr for pr in prs if not str(pr.get("headRefName") or "").startswith("night/batch-")]   # G19.463: a batch holds its members' rows
    return _rows_added([pr for pr in prs if pr.get("headRefName") != but])


def _rows_added(prs):
    """-> {row id: [pull request numbers]} for the row files these pull requests add."""
    found = {}
    for pr in prs:
        for f in pr.get("files") or []:
            m = re.fullmatch(rf"(?:{FOLDER}|{DONE_FOLDER})/(.+)\.md", f.get("path", ""))
            if m and f.get("additions", 1):
                found.setdefault(m.group(1), []).append(pr["number"])
    return found


def next_free(root, taken=()):
    """-> the next free id after the highest G<n>.<m> id in every folder and in `taken`."""
    ids = [i for _p, i, *_ in files(root, private=False, done=True)] + list(taken)
    top = max((natural(i) for i in ids if re.fullmatch(r"G\d+\.\d+", i)), default=None)
    return f"G{top[1]}.{top[3] + 1}" if top else "G19.1"


def same_writer(root, rel, number, base="main", run=fkproc.run):
    """-> True when open pull request `number` holds this row file with content this branch itself committed (the merge
    train took an earlier commit of the branch, or the branch stands on that request: G19.289). Unreadable -> False."""
    root = Path(root)
    rc, _ = _git(root, "fetch", "-q", "origin", f"pull/{number}/head", run=run)
    if rc:
        return False
    rc, theirs = _git(root, "rev-parse", f"FETCH_HEAD:{rel}", run=run)
    rc2, commits = _git(root, "log", "--format=%H", f"origin/{base}..HEAD", "--", rel, run=run)
    if rc or rc2:
        return False
    return any(_git(root, "rev-parse", f"{c}:{rel}", run=run) == (0, theirs) for c in commits.split())


def _clashes(mine, prs, own, same):
    """-> {row id: [other request numbers]} for new ids of this branch that another request adds with other content."""
    mine_new = {Path(f).stem: f for f in mine}
    same = same or (lambda rel, n: False)
    out = {i: [n for n in nums if n != own and not same(mine_new[i], n)] for i, nums in (prs or {}).items() if i in mine_new}
    return {i: n for i, n in out.items() if n}


def clash_gate(root, mine, prs, own=None, same=None):
    """-> a refusal when a NEW row id of this branch is also added by another open pull request with other content, else
    None. `same(rel, number)` says that request holds this branch's own content (G19.289)."""
    clash = _clashes(mine, prs, own, same)
    if not clash:
        return None
    free = next_free(root, taken=(prs or {}))
    return ("plan rows: " + "; ".join(f"{i} is also added by open pull request {', '.join('#%d' % n for n in ns)}"
                                      for i, ns in sorted(clash.items()))
            + f". Give your row the next free id ({free}): git mv the file, change nothing else, then commit")


def place_gate(root, base="main", run=fkproc.run):
    """Preflight gate plan-rows-place: a row file this branch writes lies in the folder its state names (G19.166)."""
    rc, out = _git(Path(root), "diff", "--name-only", "--no-renames", "--diff-filter=AM", f"origin/{base}...HEAD", "--",
                   FOLDER, DONE_FOLDER, run=run)
    if rc:
        return f"plan rows: git diff against origin/{base} failed: NOT CHECKED (is origin/{base} fetched?)"
    both = twice(root)
    if both:
        return TWICE.format(ids=" ".join(both))
    rc, added = _git(Path(root), "diff", "--name-only", "--no-renames", "--diff-filter=A", f"origin/{base}...HEAD", "--",
                     FOLDER, DONE_FOLDER, run=run)
    if not rc and added.split():
        refusal = clash_gate(root, added.split(), open_pr_rows(root, run, but=_own_branch(root, run)),
                             same=lambda rel, n: same_writer(root, rel, n, base, run))
        if refusal:
            return refusal
    bad = misplaced(out.split(), root)
    if not bad:
        return None
    return ("a finished row lies in the open plan, or an open row in docs/plan/done: "
            + "; ".join(f"{r} belongs in {w}" for r, w in bad[:5])
            + ". Run `python -m fieldkit plan rows --tidy`, then commit")


def mark_gate(root, base="main", run=fkproc.run):
    """Preflight gate row-marked-in-its-pr: a commit that names a row (G19.458 step 4) also changes that row's file."""
    rc, log = _git(Path(root), "log", "--no-merges", "--format=%H%x09%s", f"origin/{base}..HEAD")
    if rc:
        return None
    rc, files = _git(Path(root), "diff", "--name-only", "--no-renames", f"origin/{base}...HEAD", "--", FOLDER, DONE_FOLDER)
    if rc:
        return None
    touched = {Path(f).name.split(".md")[0].split("-")[0] for f in files.split()}
    named = {m for line in log.splitlines() for m in re.findall(r"\bG\d+\.\d+\b", line.partition("\t")[2])}
    left = sorted(named - touched)
    if not left:
        return None
    return ("NOTE: " + " ".join(left) + " named in a commit subject, but this branch changes no row file for it: the row stays "
            "open until a later pass marks it (63 % of row commits, 2026-12-28). Write its state line in docs/plan/rows/ID.md")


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
            if row not in seen and has_row(row) and not {f"{FOLDER}/{row}.md", f"{DONE_FOLDER}/{row}.md"} & changed:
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


def _read_row(ident, root):
    """`fk row ID`: the row file (open or finished), else the row of a closed plan, else its table line (G19.167)."""
    p = path_of(ident, root)
    if p.is_file():
        _print_row(p.read_text(encoding="utf-8"))
        _print_history(ident, root)
        return 0
    from . import planclose
    kept = planclose.find(ident, root)           # read, never changed; before the tables a closed plan holds
    if kept:
        print(f"closed plan {kept[0]} (read only; verify: fieldkit plan master verify)")
        _print_row(kept[1])
        return 0
    for rel in planclose.table_texts(root):      # only while no plan was closed
        line = table_rows(plan_text(rel, root)).get(ident)
        if line:
            print(f"{rel}: {line}")
            _print_history(ident, root)
            return 0
    raise RowError(f"no row {ident}")


def _say_tidy(root):
    moved = tidy(root)
    print("\n".join(f"{f} -> {t}" for f, t in moved) + f"\nmoved {len(moved)} row(s)\nNEXT: git add -A {FOLDER} {DONE_FOLDER}"
          if moved else "plan rows: every row lies in the folder its state names")
    return 0


def _dups_with_open_prs(root):
    """-> (exit code, lines) of `plan rows --dups`: the plan tables plus ids two open pull requests both add."""
    rc, lines = check_plans(root)
    for i, nums in sorted((open_pr_rows(root) or {}).items()):
        if len(nums) > 1:
            lines.append(f"plan rows: {i} is added by open pull requests {', '.join('#%d' % n for n in nums)}")
            rc = 3
    return rc, lines


def cli(verb, rest, a):
    """`fieldkit plan row|rows` (called by fieldkit.plan.main)."""
    root = Path(a.repo or ROOT)
    try:
        if verb == "row":
            if not rest:
                raise RowError("give the row id: fieldkit plan row G11.44 [--state S] [--text T]")
            if a.state or a.text:
                return _cli_write(rest, a, root)
            return _read_row(rest, root)
        if getattr(a, "dups", False):
            rc, lines = _dups_with_open_prs(root)
            print("\n".join(lines))
            return rc
        if a.check:
            rc, lines = check(a.check, root)
            print("\n".join(lines))
            return rc
        if getattr(a, "tidy", False):
            return _say_tidy(root)
        if a.move:
            written = move(a.move, root)
            print("\n".join(written) + f"\nmoved {len(written)} row(s)\nNEXT: commit" if written else "nothing to move")
            return 0
        for i, r in sorted(load(root).items(), key=lambda kv: natural(kv[0])):
            print(f"{i:<8} {r['state'][:80]}")
        return 0
    except RowError as e:
        print(f"plan rows: {e}")
        return 1
