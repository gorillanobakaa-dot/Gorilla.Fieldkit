"""A finished master plan closes, is kept unchanged and readable, and a blank plan starts (plan G19.167, G19.166).

    fieldkit plan master close [--answers FILE] [--apply]   review the unfinished rows, then close the open plan
    fieldkit plan master closed                             list the closed plans (fk plans-closed)
    fieldkit plan master verify                             prove every closed plan is unchanged (fk plan-verify)

Why (owner 2026-12-26 00:23): the plan never ended, so a person or a model without Fieldkit read the whole history.
The open plan is docs/plan/rows (unfinished) and docs/plan/done (finished, dropped). A close moves both to
docs/plan/closed/FIRST--LAST/ with SHA256SUMS (one SHA-256 line per file) and PLAN.md (start, end, counts, where each
row went, who answered). The fingerprint of SHA256SUMS goes into docs/plan/OPEN.md, the page of the next plan, with the
stored counts: the lifetime count never opens a closed row. Nothing is deleted; rows move as files.
"""
import hashlib
import os
import re
import sys
import time
from pathlib import Path

from . import planrows
from .core import heldfile

CLOSED = "docs/plan/closed"
OPEN_PAGE = "docs/plan/OPEN.md"
SUMS = "SHA256SUMS"
PAGE = "PLAN.md"
ANSWERS = {"c": "carry", "carry": "carry", "f": "finished", "finished": "finished", "done": "finished",
           "d": "dropped", "dropped": "dropped", "drop": "dropped"}
LINE = re.compile(r"^closed: (\S+) sha256=([0-9a-f]{64}) rows=(\d+) done=(\d+) dropped=(\d+) carried=(\d+)\s*$")
BLOCK = 1 << 16


class CloseError(Exception):
    pass


def today():
    return time.strftime("%Y-%m-%d")


# -- the page of the open plan -----------------------------------------------------------------------------------------
def page(root):
    """-> {started, closed: [{name, sha, rows, done, dropped, carried}]} from docs/plan/OPEN.md (empty when absent)."""
    out = {"started": "", "closed": []}
    try:
        text = (Path(root) / OPEN_PAGE).read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        m = LINE.match(line)
        if m:
            out["closed"].append({"name": m[1], "sha": m[2], "rows": int(m[3]), "done": int(m[4]),
                                  "dropped": int(m[5]), "carried": int(m[6])})
        elif line.startswith("started: "):
            out["started"] = line[9:].strip()
    return out


def write_page(root, started, closed):
    lines = ["# The open plan", "", f"started: {started}", "",
             "Unfinished rows: docs/plan/rows. Finished and dropped: docs/plan/done. Closed plans: docs/plan/closed.",
             "Each line below is a closed plan and the SHA-256 of its SHA256SUMS (written by `fieldkit plan master close`;",
             "`fieldkit plan master verify` proves the plan unchanged). Never edit a line by hand.", ""]
    lines += [f"closed: {c['name']} sha256={c['sha']} rows={c['rows']} done={c['done']} dropped={c['dropped']} "
              f"carried={c['carried']}" for c in closed]
    heldfile.write_text(Path(root) / OPEN_PAGE, "\n".join(lines) + "\n", newline="\n")


def lifetime(root):
    """-> {plans, rows, done, dropped, carried} of the closed plans, from the stored counts only."""
    closed = page(root)["closed"]
    return {"plans": len(closed), **{k: sum(c[k] for c in closed) for k in ("rows", "done", "dropped", "carried")}}


# -- hashing -----------------------------------------------------------------------------------------------------------
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(BLOCK), b""):
            h.update(block)
    return h.hexdigest()


def _plan_files(folder):
    """-> sorted relative paths (forward slashes) of every file in a closed plan except SHA256SUMS."""
    out, cut = [], len(str(folder)) + 1
    for here, _, names in os.walk(folder):
        sub = here[cut:].replace("\\", "/")
        out += [f"{sub}/{n}" if sub else n for n in names]
    return sorted(r for r in out if r != SUMS)


def write_sums(folder):
    """-> the fingerprint (SHA-256 of the SHA256SUMS bytes)."""
    body = "".join(f"{sha256_file(Path(folder) / rel)}  {rel}\n" for rel in _plan_files(folder))
    (Path(folder) / SUMS).write_bytes(body.encode("utf-8"))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def check_folder(folder, sha=None):
    """-> [finding] of one closed plan: a file changed, missing or added, or SHA256SUMS not the recorded one."""
    folder, out = Path(folder), []
    try:
        body = (folder / SUMS).read_bytes()
    except OSError:
        return [f"{folder.name}/{SUMS}: missing"]
    if sha and hashlib.sha256(body).hexdigest() != sha:
        out.append(f"{folder.name}/{SUMS}: changed (its SHA-256 is not the one in {OPEN_PAGE})")
    listed = {}
    for line in body.decode("utf-8", "replace").splitlines():
        digest, _, rel = line.partition("  ")
        listed[rel] = digest
    for rel in _plan_files(folder):
        if rel not in listed:
            out.append(f"{folder.name}/{rel}: added after the close")
        elif sha256_file(folder / rel) != listed.pop(rel):
            out.append(f"{folder.name}/{rel}: changed")
    out += [f"{folder.name}/{rel}: removed" for rel in listed]
    return out


def verify(root):
    """-> (exit code, lines): 3 when a closed plan changed, a folder has no line in OPEN.md, or a line no folder."""
    root, out = Path(root), []
    recorded = {c["name"]: c["sha"] for c in page(root)["closed"]}
    base = root / CLOSED
    names = [d.name for d in _plans(root)]
    for name in names:
        if name not in recorded:
            out.append(f"{name}: no fingerprint line in {OPEN_PAGE}")
        out += check_folder(base / name, recorded.get(name))
    out += [f"{name}: listed in {OPEN_PAGE} but the folder is missing" for name in recorded if name not in names]
    if out:
        nxt = "NEXT: fieldkit plan master close --apply (an interrupted close goes on)" if interrupted(root) else \
            "NEXT: git restore --source origin/main docs/plan/closed docs/plan/OPEN.md (a closed plan is never edited)"
        return 3, [f"closed plans: CHANGED: {line}" for line in out] + [nxt]
    return 0, [f"closed plans: {len(names)} checked, every file unchanged"]


# -- reading closed plans ----------------------------------------------------------------------------------------------
def find(ident, root):
    """-> (plan name, row text) of the newest closed plan that holds the row, or None. Asks the disk, no network."""
    if not planrows.ID.match(ident):
        return None
    for d in reversed(_plans(root)):
        p = d / "rows" / f"{ident}.md"
        if p.is_file():
            return d.name, p.read_text(encoding="utf-8")
    return None


def listing(root):
    closed = page(root)["closed"]
    if not closed:
        return ["closed plans: none yet (the open plan is the first)"]
    return [f"{c['name']}: {c['rows']} rows, {c['done']} done, {c['dropped']} dropped, {c['carried']} carried"
            f" (docs/plan/closed/{c['name']}/PLAN.md)" for c in closed]


# -- the review --------------------------------------------------------------------------------------------------------
def tables_closed(page_text):
    """A plan was closed: the old plan tables (docs/P53-ACTION-PLAN.md, docs/HARNESS-PLAN.md) are kept in it and are
    history; their state lines never count as open again (review of PR 3362, mistake 1)."""
    return any(LINE.match(line) for line in (page_text or "").splitlines())


def open_tables(blobs):
    """-> {plan file: text} of the old tables in `blobs` (files read at one commit), {} when its OPEN.md names a closed plan."""
    from .masterplan import PLAN_FILES
    return {} if tables_closed(blobs.get(OPEN_PAGE)) else {rel: blobs[rel] for rel in PLAN_FILES if blobs.get(rel)}


def _page_text(root):
    try:
        return (Path(root) / OPEN_PAGE).read_text(encoding="utf-8")
    except OSError:
        return ""


def table_texts(root):
    """-> {plan file: text} of the old plan tables while no plan was closed; {} after the first close."""
    from .masterplan import PLAN_FILES
    if tables_closed(_page_text(root)):
        return {}
    out = {}
    for rel in PLAN_FILES:
        try:
            out[rel] = (Path(root) / rel).read_text(encoding="utf-8")
        except OSError:
            continue
    return out


def _named(root):
    """-> {id: row} of the public plan as `fk master` counts it: row files over table lines, minus alias ids."""
    from .masterplan import merged
    return merged(table_texts(root), planrows.load(root, private=False))


def unfinished(root):
    """-> {id: row} of the open plan that is not done or dropped (parked rows too: they are reviewed), table rows too."""
    return {i: r for i, r in _named(root).items() if planrows.kind(r["state"]) in ("open", "parked")}


def _git(root, *args):
    """-> (exit code, output). A git that could not run answers 127: a failed read is never an empty answer."""
    from . import proc
    try:
        r = proc.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                     errors="replace", timeout=120, moving=True)
    except (OSError, ValueError) as e:
        return 127, str(e)
    return r.returncode, (r.stdout if r.returncode == 0 else (r.stderr or r.stdout or "").strip()[:200])


def written_days(root, ids):
    """-> {id: YYYY-MM-DD} of the commit that added each row file: ONE git program for every row. None: git failed."""
    rc, text = _git(root, "log", "--diff-filter=A", "--name-only", "--format=@%ad", "--date=short", "--",
                    planrows.FOLDER, planrows.DONE_FOLDER)
    if rc:
        return None
    out, day = {}, ""
    for line in text.splitlines():
        if line.startswith("@"):
            day = line[1:]
            continue
        ident = Path(line.strip()).stem
        if ident in ids:
            out[ident] = day                     # newest first: the last seen is the oldest add
    return out


def proofs(root, ids, most=5000):
    """-> {id: (count, newest subject)} of the last `most` commits whose subject names the row: ONE git program.
    None: git failed (NOT CHECKED, never "no commit names it")."""
    rc, text = _git(root, "log", f"-{most}", "--format=%s")
    if rc:
        return None
    out = {}
    for subject in text.splitlines():
        for ident in planrows.named_rows(subject):
            if ident in ids:
                n, first = out.get(ident, (0, subject))
                out[ident] = (n + 1, first)
    return out


def read_answers(text):
    """-> {id: carry|finished|dropped} from `ID: word` lines (# starts a note). CloseError on a word it does not know."""
    out = {}
    for n, line in enumerate(text.splitlines(), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        ident, sep, word = line.partition(":")
        word = ANSWERS.get(word.strip().lower()) if sep else None
        if not word:
            raise CloseError(f"answers line {n}: write `ID: carry`, `ID: finished` or `ID: dropped`")
        out[ident.strip()] = word
    return out


def review_lines(root, rows):
    """-> one block of lines per unfinished row: id, plain line, day written, proof found."""
    days, found = written_days(root, set(rows)), proofs(root, set(rows))
    out = {}
    for i in sorted(rows, key=planrows.natural):
        plain = " ".join(rows[i]["plan"].split()) if rows[i]["plan"] != planrows.DEFAULT else \
            " ".join(rows[i]["text"].split())[:110]
        n, subject = (0, "") if found is None else found.get(i, (0, ""))
        proof = "NOT CHECKED (git log failed)" if found is None else \
            f"{n} commit(s) name it, newest: {subject[:90]}" if n else "no commit names it"
        day = "NOT CHECKED (git log failed)" if days is None else days.get(i, "unknown")
        out[i] = [f"{i}: {plain[:120]}", f"  written {day}; state: {rows[i]['state'][:80]}",
                  f"  proof: {proof}"]
    return out


def ask_each(blocks, ask=None, say=print):
    """At the keyboard: c carry, f finished, d dropped, A carries every row left. -> {id: word}."""
    from . import asking
    out, ids = {}, list(blocks)
    for k, i in enumerate(ids):
        said = asking.question(f"[{k + 1}/{len(ids)}] c carry, f finished, d dropped, A carry all the rest: ",
                               screen=blocks[i], ask=ask, say=say)
        if said == "A":
            out.update({j: "carry" for j in ids[k:]})
            break
        word = ANSWERS.get(said.lower())
        if not word:
            raise CloseError(f"no answer for {i}: nothing was closed")
        out[i] = word
    return out


# -- the close ---------------------------------------------------------------------------------------------------------
STAGE = ".closing"          # .closing.PID.N: the plan is built here, renamed into place only when whole (git-ignored)
READ = "READ.sha256"        # the open-plan files the close read, with their SHA-256 (part of the closed plan)


def first_day(root):
    started = page(root)["started"]
    if started:
        return started
    rc, text = _git(root, "log", "--reverse", "--format=%ad", "--date=short", "--", planrows.FOLDER)
    if rc:
        raise CloseError(f"git log could not say when the plan began: NOT CHECKED ({text}); nothing was closed")
    days = text.split()
    return days[0] if days else today()


def _refusals(root, answers):
    """-> [why] the plan cannot close, found before any file changes: two files of one id, an unreadable row file,
    an unfinished row with no answer."""
    seen, out = {}, []
    for path, ident, *_ in planrows.files(root, private=False, done=True):
        if ident in seen:
            out.append(f"two files hold row {ident}: {seen[ident]} and {path}; keep one, then close again")
        seen[ident] = path
    readable = planrows.load(root, private=False)
    out += [f"{seen[i]} cannot be read (no `state:` line?); repair it, then close again"
            for i in sorted(set(seen) - set(readable), key=planrows.natural)]
    missing = sorted(set(unfinished(root)) - set(answers), key=planrows.natural)
    if missing:
        out.append(f"{len(missing)} unfinished row(s) have no answer: {' '.join(missing[:12])}")
    return out


def _went(row, answer, by):
    """-> done|dropped|carried; an answer finished or dropped becomes the row's state."""
    if answer in ("finished", "dropped"):
        row["state"] = f"{'DONE' if answer == 'finished' else 'DROPPED'}: answered at the plan close by {by}"
    k = planrows.kind(row["state"])
    return k if k in ("done", "dropped") else "carried"


def _build(root, stage, answers, by):
    """Write the whole closed plan into `stage`, one row at a time; the open plan is not touched. -> {id: went}.
    READ.sha256 names each open-plan file read and its SHA-256: the open plan follows only files still unchanged."""
    from .masterplan import merged
    (stage / "rows").mkdir(parents=True)
    went, files, read = {}, planrows.files(root, private=False, done=True), []
    table = merged(table_texts(root), {})
    for path, ident, *_ in files:                            # each row file is read once
        data = Path(path).read_bytes()
        read.append(f"{hashlib.sha256(data).hexdigest()}  {Path(path).relative_to(root).as_posix()}\n")
        row = planrows.parse(data.decode("utf-8"))
        went[ident] = _went(row, answers.get(ident), by)
        if ident in answers or (not row["text"] and table.get(ident, {}).get("text")):
            row["text"] = row["text"] or table.get(ident, {}).get("text", "")      # a state-only file keeps its words
            data = planrows.render(row).encode("utf-8")
        (stage / "rows" / f"{ident}.md").write_bytes(data)
    _build_tables(root, stage, table, {i for _, i, *_ in files}, answers, by, went)
    named = _named(root)                                     # an alias id is kept as a file, counted once (as its row)
    went.update({i: "alias" for i in went if i not in named})
    (stage / READ).write_bytes("".join(read).encode("utf-8"))
    return went


def _build_tables(root, stage, table, have, answers, by, went):
    """The table rows with no row file close too (review mistake 1); the old tables are kept whole, as history."""
    for ident, r in table.items():                           # table rows close too (review mistake 1)
        if ident not in have:
            row = {"state": r["state"], "plan": r["plan"], "text": r["text"], "alias": "", "was": ""}
            went[ident] = _went(row, answers.get(ident), by)
            (stage / "rows" / f"{ident}.md").write_bytes(planrows.render(row).encode("utf-8"))
    for rel in table_texts(root):
        (stage / "tables").mkdir(exist_ok=True)
        (stage / "tables" / Path(rel).name).write_bytes((root / rel).read_bytes())


def _record(folder):
    """-> {id: went} from the table of a closed plan's PLAN.md."""
    out = {}
    for line in (folder / PAGE).read_text(encoding="utf-8").splitlines():
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) == 3 and c[1] in ("done", "dropped", "carried", "alias") and planrows.ID.match(c[0]):
            out[c[0]] = c[1]
    return out


def _read_at_build(folder):
    """-> {repository path: SHA-256} of the open-plan files the close read."""
    out = {}
    for line in (folder / READ).read_text(encoding="utf-8").splitlines():
        digest, _, rel = line.partition("  ")
        out[rel] = digest
    return out


def _unchanged(root, rel, read, kept):
    """The file is the one the close read, or already the closed plan's copy (a resumed close wrote it)."""
    digest = sha256_file(root / rel)
    return digest == read.get(rel) or digest == sha256_file(kept)


def _follow(root, folder, ident, k, read):
    """One row of the open plan follows the closed plan. A file changed since the close read it stays as it is.
    -> the path left because it changed, or None."""
    rels = [f"{planrows.FOLDER}/{ident}.md", f"{planrows.DONE_FOLDER}/{ident}.md"]
    copy = folder / "rows" / f"{ident}.md"
    changed = [r for r in rels if (root / r).is_file() and not _unchanged(root, r, read, copy)]
    if changed:
        return changed[0]                                    # finished, reopened or edited in between: never undone
    if k == "carried":                                       # the closed copy: same state, a table's words kept
        target = root / rels[0]
        target.parent.mkdir(parents=True, exist_ok=True)
        heldfile.write_text(target, copy.read_text(encoding="utf-8"), newline="\n")
        rels = rels[1:]
    for r in rels:
        try:
            (root / r).unlink(missing_ok=True)               # the closed plan holds the whole row
        except OSError as e:
            raise CloseError(f"{r} cannot be moved ({e}); close it, then run the close again: it goes on") from e
    return None


def _finish(root, folder):
    """The open plan follows a closed plan that is whole on disk, then the fingerprint line. Safe to run again after
    any interruption. -> the close, with `kept`: open-plan files left because they changed after the close read them."""
    went, read = _record(folder), _read_at_build(folder)
    kept = [r for r in (_follow(root, folder, i, k, read) for i, k in sorted(went.items())) if r]
    k = list(went.values())
    counts = {"rows": len(k) - k.count("alias"), "done": k.count("done"), "dropped": k.count("dropped"), "carried": k.count("carried")}
    repointed = repoint(root, folder, went)
    sha = hashlib.sha256((folder / SUMS).read_bytes()).hexdigest()
    end = folder.name.split("--")[-1][:10]                  # YYYY-MM-DD, without a -2 of a second close that day
    write_page(root, end, page(root)["closed"] + [{"name": folder.name, "sha": sha, **counts}])
    return {"name": folder.name, "sha": sha, **counts, "kept": kept, "repointed": repointed}


def _tracked(root):
    """-> the files a re-point may rewrite: tracked (or, with no repository, found) outside the plan's own folders."""
    rc, out = _git(root, "ls-files", "-z")
    if rc:                                                   # no repository (a plain folder): walk the folder itself
        out = "\0".join(os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/")
                        for d, ds, fs in os.walk(root) if ".git" not in Path(d).parts for f in fs)
    skip = (CLOSED + "/", "docs/plan/rows/", "docs/plan/done/")
    return [r for r in out.split("\0") if r and not r.startswith(skip)]


def repoint(root, folder, went):
    """Every tracked file outside the closed plans that names a row which moved (docs/plan/rows|done/ID.md) now names
    the closed copy (G19.179). Carried rows stay where they are. -> the files rewritten."""
    root = Path(root)
    moved = [i for i, k in went.items() if k != "carried"]
    if not moved:
        return []
    names = _tracked(root)
    pat = re.compile(r"docs/plan/(?:rows|done)/(" + "|".join(re.escape(i) for i in sorted(moved, key=len, reverse=True)) + r")\.md")
    new = f"{CLOSED}/{folder.name}/rows/"
    done = []
    for rel in names:
        path = root / rel
        try:
            text = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        fixed = pat.sub(lambda m: new + m.group(1) + ".md", text)
        if fixed != text:
            heldfile.write_text(path, fixed, newline="")
            done.append(rel)
    return done


def _plans(root):
    """-> the folders of closed plans (a .closing.PID.N build is none)."""
    base = Path(root) / CLOSED
    return sorted(d for d in base.iterdir() if d.is_dir() and not d.name.startswith(".")) if base.is_dir() else []


def closed_ids(root):
    """-> every row id a closed plan holds (a new row never takes one of these numbers)."""
    out = set()
    for d in _plans(root):
        with os.scandir(d / "rows") as found:
            out |= {e.name[:-3] for e in found if e.name.endswith(".md")}
    return out


def interrupted(root):
    """-> the closed folder an interrupted close left: whole (its sums hold) but not yet in docs/plan/OPEN.md."""
    recorded = {c["name"] for c in page(root)["closed"]}
    return next((d for d in _plans(root) if d.name not in recorded and not check_folder(d)), None)


def _write_plan_page(folder, name, start, end, went, answers, by):
    k = [w for w in went.values()]
    rows = len(k) - k.count("alias")                         # an alias id is one more name of a row, not a row
    lines = [f"# Closed plan {name}", "", f"start: {start}", f"end: {end}", f"rows: {rows}",
             f"done: {k.count('done')}", f"dropped: {k.count('dropped')}", f"carried: {k.count('carried')}", "",
             "Read only: `fieldkit plan master verify` proves every file here unchanged (SHA256SUMS).", "",
             "| Row | Went | Answered by |", "|---|---|---|"]
    lines += [f"| {i} | {went[i]} | {by if i in answers else 'finished inside the plan'} |"
              for i in sorted(went, key=planrows.natural)]
    (folder / PAGE).write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return {"rows": rows, "done": k.count("done"), "dropped": k.count("dropped"), "carried": k.count("carried")}


def close(root, answers, by, end=None):
    """Close the open plan with every unfinished row answered. -> {name, sha, counts...}. CloseError before any change
    when a row has no answer, cannot be read or has two files. An interrupted close is finished, never begun twice:
    the plan is built in .closing.PID and renamed into place whole; only then does the open plan follow."""
    root = Path(root)
    left = interrupted(root)
    if left:
        return _finish(root, left)
    why = _refusals(root, answers)
    if why:
        raise CloseError("; ".join(why[:5]) + "; nothing was closed")
    open_ids = set(unfinished(root))
    answers = {i: w for i, w in answers.items() if i in open_ids}
    start, end = first_day(root), end or today()
    name, n = f"{start}--{end}", 2
    while (root / CLOSED / name).exists():
        name, n = f"{start}--{end}-{n}", n + 1
    stage, n = root / CLOSED / f"{STAGE}.{os.getpid()}.1", 1
    while stage.exists():                                    # a try cut short in this process left its own copy
        n += 1
        stage = root / CLOSED / f"{STAGE}.{os.getpid()}.{n}"
    went = _build(root, stage, answers, by)
    _write_plan_page(stage, name, start, end, went, answers, by)
    write_sums(stage)
    stage.rename(root / CLOSED / name)                      # a folder, to a name that is free: one step
    return _finish(root, root / CLOSED / name)


def close_when_empty(root):
    """The step that finishes a row closes the plan when nothing is left (G19.167, point 9). Only where
    docs/plan/OPEN.md exists: a fixture or another project never closes by surprise. -> the close, or None."""
    root = Path(root)
    if not (root / OPEN_PAGE).is_file() or unfinished(root):
        return None
    if not any(Path(p).parent == root / planrows.DONE_FOLDER for p, *_ in planrows.files(root, private=False)):
        return None
    return close(root, {}, "script: the last row of the plan was finished")


# -- push gate ---------------------------------------------------------------------------------------------------------
class NotChecked(Exception):
    """git could not answer: the gate says NOT CHECKED, never a pass (rule gate.a-failed-read-is-not-an-empty-answer)."""


def _read(root, *args):
    rc, out = _git(root, *args)
    if rc:
        raise NotChecked(f"git {args[0]} failed ({out or rc})")
    return out


def _touched(root, ref):
    """-> [finding] for files of closed plans the branch changed: one of a plan main has, or a new plan that is not whole."""
    kept = {Path(p).name for p in _read(root, "ls-tree", "--name-only", ref, "--", CLOSED + "/").split()}
    parts = [p.split("/") for p in _read(root, "diff", "--name-only", "--no-renames", f"{ref}...HEAD", "--", CLOSED).split()]
    out = [f"{'/'.join(x)} belongs to a closed plan" for x in parts if len(x) > 4 and x[3] in kept][:5]
    recorded = {c["name"]: c["sha"] for c in page(root)["closed"]}
    for name in sorted({x[3] for x in parts if len(x) > 4} - kept):
        out += check_folder(root / CLOSED / name, recorded.get(name, "0" * 64))
    return out


def _lines_taken_back(root, ref):
    """-> [finding] for a fingerprint line of docs/plan/OPEN.md that main has and the branch changed or removed."""
    if not _read(root, "ls-tree", "--name-only", ref, "--", OPEN_PAGE).strip():
        return []                                            # main has no page yet: no line can be taken back
    before = {line for line in _read(root, "show", f"{ref}:{OPEN_PAGE}").splitlines() if LINE.match(line)}
    try:
        now = set((root / OPEN_PAGE).read_text(encoding="utf-8").splitlines())
    except OSError:
        now = set()
    return [f"{OPEN_PAGE}: the line `{line[:60]}...` was changed or removed" for line in sorted(before - now)]


def closed_gate(root, base="main"):
    """Preflight gate plan-closed: the branch adds, edits or removes no file of a plan that was closed on main.
    A new closed folder is let in only whole and with matching sums; a line of OPEN.md may not go."""
    root, ref = Path(root), f"origin/{base}"
    try:
        _read(root, "rev-parse", "--verify", "--quiet", ref)
        out = _touched(root, ref) + _lines_taken_back(root, ref)
    except NotChecked as e:
        return f"closed plans: {e}: NOT CHECKED (is {ref} fetched?)"
    if not out:
        return None
    return ("a closed plan is never changed: " + "; ".join(out[:6]) +
            ". Put it back: git restore --source origin/main docs/plan/closed docs/plan/OPEN.md, commit")


# -- command line ------------------------------------------------------------------------------------------------------
def run_close(root, answers_file=None, apply=False, ask=None, say=print):
    """`fieldkit plan master close`: the review first; --apply closes. -> exit code."""
    root = Path(root)
    if interrupted(root):                                    # the answers are in its PLAN.md already
        if not apply:
            say(f"an interrupted close waits: {interrupted(root).name}. NEXT: fieldkit plan master close --apply")
            return 0
        return _said({**close(root, {}, "the interrupted close"), "root": root}, say)
    rows = unfinished(root)
    blocks = review_lines(root, rows)
    if answers_file:
        answers = read_answers(Path(answers_file).read_text(encoding="utf-8"))
        by = f"answers file {Path(answers_file).name}"
        for i in blocks:
            say("\n".join(blocks[i] + [f"  answer: {answers.get(i, 'NONE')}"]))
    elif not apply:
        for i in blocks:
            say("\n".join(blocks[i]))
        say(f"{len(rows)} unfinished row(s). NEXT: fieldkit plan master close --apply (asks per row) "
            f"or --answers FILE --apply (lines `ID: carry|finished|dropped`)")
        return 0
    else:
        answers, by = ask_each(blocks, ask=ask, say=say), "the person at the keyboard"
    if not apply:
        say("review only: nothing was closed. NEXT: add --apply")
        return 0
    return _said({**close(root, answers, by), "root": root}, say)


def _gates(root):
    """Run the push gates on the result before saying closed. -> '' when they pass, else their words."""
    if root is None:
        return ""
    from . import proc
    try:
        r = proc.run([sys.executable, "-m", "fieldkit", "ship", "preflight", "--repo", str(root), "--base", "main"],
                     capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, moving=True)
    except (OSError, ValueError) as e:
        return f"NOT CHECKED ({e})"
    return "" if r.returncode == 0 else ((r.stdout or "") + (r.stderr or "")).strip()[-600:]


def _said(r, say):
    say(f"closed plan {r['name']}: {r['rows']} rows ({r['done']} done, {r['dropped']} dropped, {r['carried']} carried); "
        f"fingerprint {r['sha'][:16]} in {OPEN_PAGE}")
    if r.get("kept"):
        say(f"left as they are (changed after the close read them): {' '.join(r['kept'][:12])}")
    if r.get("repointed"):
        say(f"re-pointed to the closed copy: {len(r['repointed'])} file(s): {' '.join(r['repointed'][:8])}")
    bad = _gates(r.get("root"))
    if bad:
        say(f"NOT CLOSED CLEAN: the push gates refuse the result: {bad}")
        return 3
    say(f"NEXT: git add -A docs/plan && git commit -m \"G19.167: close plan {r['name']}\"")
    return 0


def main(verb, a):
    root = Path(a.repo)
    try:
        if verb == "close":
            return run_close(root, getattr(a, "answers", None), getattr(a, "apply", False))
        if verb == "verify":
            rc, lines = verify(root)
            print("\n".join(lines))
            return rc
        print("\n".join(listing(root)))
        print("NEXT: fk row ID (reads a row of a closed plan too); fieldkit plan master verify")
        return 0
    except (CloseError, planrows.RowError, OSError) as e:
        print(f"plan close: {e}")
        return 2 if isinstance(e, CloseError) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "closed", type("A", (), {"repo": "."})()))
