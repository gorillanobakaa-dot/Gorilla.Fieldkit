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
    names = sorted(d.name for d in base.iterdir() if d.is_dir()) if base.is_dir() else []
    for name in names:
        if name not in recorded:
            out.append(f"{name}: no fingerprint line in {OPEN_PAGE}")
        out += check_folder(base / name, recorded.get(name))
    out += [f"{name}: listed in {OPEN_PAGE} but the folder is missing" for name in recorded if name not in names]
    if out:
        return 3, [f"closed plans: CHANGED: {line}" for line in out] + [
            "NEXT: git restore --source origin/main docs/plan/closed docs/plan/OPEN.md (a closed plan is never edited)"]
    return 0, [f"closed plans: {len(names)} checked, every file unchanged"]


# -- reading closed plans ----------------------------------------------------------------------------------------------
def find(ident, root):
    """-> (plan name, row text) of the newest closed plan that holds the row, or None. Asks the disk, no network."""
    base = Path(root) / CLOSED
    if not base.is_dir() or not planrows.ID.match(ident):
        return None
    for d in sorted((d for d in base.iterdir() if d.is_dir()), key=lambda d: d.name, reverse=True):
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
def unfinished(root):
    """-> {id: row} of the open plan that is not done or dropped (parked rows too: they are reviewed)."""
    rows = planrows.load(root, private=False)
    return {i: r for i, r in rows.items() if planrows.kind(r["state"]) in ("open", "parked")}


def _git(root, *args):
    from . import proc
    try:
        r = proc.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                     errors="replace", timeout=120, moving=True)
    except (OSError, ValueError):
        return ""
    return r.stdout if r.returncode == 0 else ""


def written_days(root, ids):
    """-> {id: YYYY-MM-DD} of the commit that added each row file: ONE git program for every row."""
    out, day = {}, ""
    for line in _git(root, "log", "--diff-filter=A", "--name-only", "--format=@%ad", "--date=short", "--",
                     planrows.FOLDER, planrows.DONE_FOLDER).splitlines():
        if line.startswith("@"):
            day = line[1:]
            continue
        ident = Path(line.strip()).stem
        if ident in ids:
            out[ident] = day                     # newest first: the last seen is the oldest add
    return out


def proofs(root, ids, most=5000):
    """-> {id: (count, newest subject)} of the last `most` commits whose subject names the row: ONE git program."""
    out = {}
    for subject in _git(root, "log", f"-{most}", "--format=%s").splitlines():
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
        n, subject = found.get(i, (0, ""))
        proof = f"{n} commit(s) name it, newest: {subject[:90]}" if n else "no commit names it"
        out[i] = [f"{i}: {plain[:120]}", f"  written {days.get(i, 'unknown')}; state: {rows[i]['state'][:80]}",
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
def first_day(root):
    started = page(root)["started"]
    if started:
        return started
    days = _git(root, "log", "--reverse", "--format=%ad", "--date=short", "--", planrows.FOLDER).split()
    return days[0] if days else today()


def _settle(root, answers, by):
    """Finished and dropped answers become the row's state, in docs/plan/done."""
    for i, word in answers.items():
        if word == "carry":
            continue
        p = planrows.path_of(i, root)
        row = planrows.parse(p.read_text(encoding="utf-8"))
        row["state"] = f"{'DONE' if word == 'finished' else 'DROPPED'}: answered at the plan close by {by}"
        target = Path(root) / planrows.DONE_FOLDER / p.name
        target.parent.mkdir(parents=True, exist_ok=True)
        heldfile.write_text(target, planrows.render(row), newline="\n")
        if target != p:
            p.unlink()


def _write_plan_page(folder, name, start, end, went, answers, by):
    k = [w for w in went.values()]
    lines = [f"# Closed plan {name}", "", f"start: {start}", f"end: {end}", f"rows: {len(went)}",
             f"done: {k.count('done')}", f"dropped: {k.count('dropped')}", f"carried: {k.count('carried')}", "",
             "Read only: `fieldkit plan master verify` proves every file here unchanged (SHA256SUMS).", "",
             "| Row | Went | Answered by |", "|---|---|---|"]
    lines += [f"| {i} | {went[i]} | {by if i in answers else 'finished inside the plan'} |"
              for i in sorted(went, key=planrows.natural)]
    (folder / PAGE).write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    return {"rows": len(went), "done": k.count("done"), "dropped": k.count("dropped"), "carried": k.count("carried")}


def close(root, answers, by, end=None):
    """Close the open plan with every unfinished row answered. -> {name, sha, counts...}. CloseError when a row has no
    answer: no row is carried without the review."""
    root = Path(root)
    left = unfinished(root)
    missing = sorted(set(left) - set(answers), key=planrows.natural)
    if missing:
        raise CloseError(f"{len(missing)} unfinished row(s) have no answer: {' '.join(missing[:12])}; nothing was closed")
    _settle(root, {i: w for i, w in answers.items() if i in left}, by)
    start, end = first_day(root), end or today()
    name, n = f"{start}--{end}", 2
    while (root / CLOSED / name).exists():
        name, n = f"{start}--{end}-{n}", n + 1
    folder = root / CLOSED / name
    (folder / "rows").mkdir(parents=True)
    went = {}
    for path, ident, *_ in planrows.files(root, private=False, done=True):     # each row file is read once
        data = Path(path).read_bytes()
        try:
            k = planrows.kind(planrows.parse(data.decode("utf-8"))["state"])
        except (planrows.RowError, UnicodeError):
            k = "open"
        dest = folder / "rows" / f"{ident}.md"
        if k in ("done", "dropped"):
            if heldfile.replace_quiet(path, dest) != "replaced":     # a finished row leaves the open plan
                raise CloseError(f"{path} is held open by another program; close it, then close the plan again")
        else:
            dest.write_bytes(data)          # a carried row keeps its name and its file in the new plan
            k = "carried"
        went[ident] = k
    counts = _write_plan_page(folder, name, start, end, went, {i: w for i, w in answers.items() if i in left}, by)
    sha = write_sums(folder)
    p = page(root)
    write_page(root, end, p["closed"] + [{"name": name, "sha": sha, **counts}])
    return {"name": name, "sha": sha, **counts}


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
def _touched(root, ref):
    """-> [finding] for files of closed plans the branch changed: one of a plan main has, or a new plan that is not whole."""
    kept = {Path(p).name for p in _git(root, "ls-tree", "--name-only", f"{ref}:{CLOSED}").split()}
    parts = [p.split("/") for p in _git(root, "diff", "--name-only", "--no-renames", f"{ref}...HEAD", "--", CLOSED).split()]
    out = [f"{'/'.join(x)} belongs to a closed plan" for x in parts if len(x) > 4 and x[3] in kept][:5]
    recorded = {c["name"]: c["sha"] for c in page(root)["closed"]}
    for name in sorted({x[3] for x in parts if len(x) > 4} - kept):
        out += check_folder(root / CLOSED / name, recorded.get(name, "0" * 64))
    return out


def _lines_taken_back(root, ref):
    """-> [finding] for a fingerprint line of docs/plan/OPEN.md that main has and the branch changed or removed."""
    before = {line for line in _git(root, "show", f"{ref}:{OPEN_PAGE}").splitlines() if LINE.match(line)}
    try:
        now = set((root / OPEN_PAGE).read_text(encoding="utf-8").splitlines())
    except OSError:
        now = set()
    return [f"{OPEN_PAGE}: the line `{line[:60]}...` was changed or removed" for line in sorted(before - now)]


def closed_gate(root, base="main"):
    """Preflight gate plan-closed: the branch adds, edits or removes no file of a plan that was closed on main.
    A new closed folder is let in only whole and with matching sums; a line of OPEN.md may not go."""
    root, ref = Path(root), f"origin/{base}"
    if not _git(root, "rev-parse", "--verify", "--quiet", ref).strip():
        return f"closed plans: {ref} cannot be read: NOT CHECKED (fetch it)"
    out = _touched(root, ref) + _lines_taken_back(root, ref)
    if not out:
        return None
    return ("a closed plan is never changed: " + "; ".join(out[:6]) +
            ". Put it back: git restore --source origin/main docs/plan/closed docs/plan/OPEN.md, commit")


# -- command line ------------------------------------------------------------------------------------------------------
def run_close(root, answers_file=None, apply=False, ask=None, say=print):
    """`fieldkit plan master close`: the review first; --apply closes. -> exit code."""
    root = Path(root)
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
    r = close(root, answers, by)
    say(f"closed plan {r['name']}: {r['rows']} rows ({r['done']} done, {r['dropped']} dropped, {r['carried']} carried); "
        f"fingerprint {r['sha'][:16]} in {OPEN_PAGE}")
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
