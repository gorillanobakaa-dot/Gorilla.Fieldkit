"""A master plan ends, is kept unchanged and readable, and a blank plan starts (plan G19.169, with G19.166).

    fieldkit plan close                          review each unfinished row (carry, finished, dropped; A carries all), then close
    fieldkit plan close --answers FILE           the same review, answers from a file (`G19.3: carry`, `*: carry`)
    fieldkit plan closed [list]                  one line per closed plan (start, end, counts), no network
    fieldkit plan closed check                   exit 3 and the file when a closed plan was changed

Why (owner, 2026-12-26 00:23): "the master plan never ends". A person or a model with no Fieldkit opens docs/plan and
reads the whole history; only reading it costs. Now:

    docs/plan/rows/                  the unfinished rows of the open plan (G19.166)
    docs/plan/done/                  its finished and dropped rows
    docs/plan/OPEN.md                the open plan's start day and the fingerprint of every closed plan before it
    docs/plan/closed/FIRST_LAST/     one closed plan: rows/, CLOSED.md (start, end, counts, where each row went), SHA256SUMS

A closed plan is never changed: `fieldkit plan closed check` compares every file with SHA256SUMS and SHA256SUMS with the
fingerprint the next plan wrote down; the push gate `closed-plans` refuses a change that adds, edits or removes a file in
a closed plan. A plan with no unfinished row is closed by the next `fieldkit plan row ID --state S` (no new loop).
Memory: one row's top block and one 1 MiB hash block at a time; the lists compared are walked in order, never held twice.
"""
import argparse
import hashlib
import os
import shutil
import sys
from datetime import date
from pathlib import Path

from fieldkit import proc as fkproc
from . import planrows
from .core import heldfile

ROOT = planrows.ROOT
OPEN_PAGE = "docs/plan/OPEN.md"
SUMS = "SHA256SUMS"
PAGE = "CLOSED.md"
BLOCK = 1 << 20                    # bytes hashed at a time
ANSWERS = {"c": "carry", "carry": "carry", "f": "done", "finished": "done", "done": "done",
           "d": "dropped", "dropped": "dropped", "drop": "dropped"}


# -- reading: top blocks only ------------------------------------------------------------------------------------------
def head(path, most=60):
    """-> {key: value} of the --- block of a file, plus `_first`: the first line of text after it. Reads no further."""
    out = {}
    with open(path, encoding="utf-8", errors="replace") as f:
        if f.readline().strip() != "---":
            return out
        for _ in range(most):
            line = f.readline()
            if not line or line.strip() == "---":
                break
            key, sep, value = line.partition(":")
            if sep:
                out[key.strip()] = planrows._unquoted(value.strip())
        for line in f:
            if line.strip():
                out["_first"] = line.strip()
                break
    return out


def plain(h):
    """The row's plain line: its `plan:` words, unless they name a plan file; else its first line of text."""
    words = h.get("plan", "")
    return (words if words and not words.endswith(".md") else h.get("_first", ""))[:110]


def unfinished(root):
    """-> [(id, head)] of the open plan's rows that are not done or dropped (parked rows are unfinished too)."""
    out = []
    for path, ident, _, _, _ in planrows.files(root, private=False, which="open"):
        h = head(path)
        if h.get("state") and planrows.home_of(h["state"]) == planrows.OPEN:
            out.append((ident, h))
    return out


def _git(root, *args):
    if not (Path(root) / ".git").exists():
        return 1, ""
    try:
        r = fkproc.run(["git", "-C", str(root), "-c", "color.ui=never", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120, moving=True)
    except (OSError, fkproc.subprocess.TimeoutExpired):
        return 1, ""
    return r.returncode, r.stdout


def written_days(root, ids):
    """-> {id: YYYY-MM-DD} the day each row file was added: ONE git log; the file's time when git cannot say."""
    want, out = set(ids), {}
    rc, text = _git(root, "log", "--diff-filter=A", "--name-only", "--format=@%as", "--",
                    planrows.OPEN, planrows.DONE)
    day = ""
    for line in text.splitlines() if rc == 0 else ():
        if line.startswith("@"):
            day = line[1:]
        elif line.endswith(".md") and Path(line).stem in want:
            out[Path(line).stem] = day                    # newest first: the last one seen is the oldest
    for i in want - set(out):
        p = planrows.path_of(i, root)
        out[i] = date.fromtimestamp(p.stat().st_mtime).isoformat() if p.is_file() else "?"
    return out


def proofs(root, ids, most=3, depth=5000):
    """-> {id: [commit lines]} the commits whose subject names the row: ONE git log of the newest `depth` commits."""
    want, out = set(ids), {}
    rc, text = _git(root, "log", f"-{depth}", "--format=%h %as %s")
    for line in text.splitlines() if rc == 0 else ():
        sha, _, rest = line.partition(" ")
        for i in planrows.named_rows(rest.partition(" ")[2]):
            if i in want and len(out.setdefault(i, [])) < most:
                out[i].append(line[:100])
    return out


# -- the review --------------------------------------------------------------------------------------------------------
def read_answers(path):
    """-> {id or '*': carry|done|dropped} from lines `ID: answer` (or `ID answer`); RowError on a word it does not know."""
    out = {}
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        ident, _, word = line.replace(":", " ", 1).partition(" ")
        if word.strip().lower() not in ANSWERS:
            raise planrows.RowError(f"{path} line {n}: `{word.strip()}` is not carry, finished or dropped")
        out[ident.strip()] = ANSWERS[word.strip().lower()]
    return out


def review_lines(root, rows):
    """-> the lines the review shows: one row per entry, with its plain line, the day written and the proof found."""
    days, found = written_days(root, [i for i, _ in rows]), proofs(root, [i for i, _ in rows])
    out = []
    for i, h in rows:
        out.append(f"{i}  written {days.get(i, '?')}  {plain(h)}")
        out.append(f"    state: {h.get('state', '')[:100]}")
        out += [f"    proof: {c}" for c in found.get(i, [])] or ["    proof: no commit names this row"]
    return out


def ask_each(rows, lines, ask=None, say=print):
    """The person answers per row; `A` carries every row not yet answered. -> {id: answer}, or None when they left."""
    from . import asking
    out = {}
    for k, (i, h) in enumerate(rows):
        said = asking.question(f"{i}: c carry, f finished, d dropped, A carry all the rest, q stop > ",
                               screen=[f"{i}  {plain(h)}", f"    state: {h.get('state', '')[:100]}"],
                               full=lines, ask=ask, say=say)
        if said == "A":
            out.update({j: "carry" for j, _ in rows[k:]})
            return out
        if said.lower() not in ANSWERS:
            return None
        out[i] = ANSWERS[said.lower()]
    return out


def settle(rows, given):
    """-> ({id: answer}, [ids with no answer]). `*` in the answers carries every row it does not name."""
    out, missing = {}, []
    for i, _ in rows:
        word = given.get(i) or given.get("*")
        (missing.append(i) if not word else out.__setitem__(i, word))
    return out, missing


# -- the close ---------------------------------------------------------------------------------------------------------
def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(BLOCK), b""):
            h.update(block)
    return h.hexdigest()


def walk(folder):
    """Yield the files of a closed plan (relative, forward slashes) in sorted order, SHA256SUMS left out."""
    def inner(d, rel):
        with os.scandir(d) as found:
            names = sorted((e.name, e.is_dir()) for e in found)
        for name, is_dir in names:
            sub = f"{rel}{name}"
            if is_dir:
                yield from inner(Path(d) / name, sub + "/")
            elif sub != SUMS:
                yield sub
    yield from inner(folder, "")


def write_sums(folder):
    lines = (f"{file_sha(Path(folder) / rel)}  {rel}\n" for rel in walk(folder))
    with open(Path(folder) / SUMS, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(lines)
    return file_sha(Path(folder) / SUMS)


def page_head(root):
    """-> (start day, [follows lines]) of docs/plan/OPEN.md."""
    p = Path(root) / OPEN_PAGE
    if not p.is_file():
        return "", []
    h = head(p)
    follows = [x for x in p.read_text(encoding="utf-8").splitlines() if x.startswith("- closed/")]
    return h.get("start", ""), follows


def write_open_page(root, start, follows):
    body = ["---", f"start: {start}", "---", "# The open plan",
            "",
            "Unfinished rows: docs/plan/rows. Finished and dropped rows: docs/plan/done. Closed plans: docs/plan/closed.",
            "Each line below is a closed plan and the SHA-256 of its SHA256SUMS; `fieldkit plan closed check` compares.",
            "", *follows]
    heldfile.write_text(Path(root) / OPEN_PAGE, "\n".join(body) + "\n", newline="\n")


def _moved(root, dest, answers, who, end):
    """Move the done folder and the answered rows into dest/rows; copy the carried ones. -> counts and record lines."""
    base, rows = Path(root), Path(dest) / "rows"
    Path(dest).mkdir(parents=True)
    if (base / planrows.DONE).is_dir():
        os.replace(base / planrows.DONE, rows)          # one rename for the whole folder: 5 ms a file on Windows
    rows.mkdir(exist_ok=True)
    (base / planrows.DONE).mkdir()
    c = {"done": 0, "dropped": 0, "carried": 0}
    with os.scandir(rows) as found:
        moved = [e.path for e in found if e.name.endswith(".md")]
    for path in moved:
        c["dropped" if planrows.kind(head(path).get("state", "")) == "dropped" else "done"] += 1
    c["whole"] = c["done"] + c["dropped"]
    record = []
    for ident, word in answers.items():
        src = base / planrows.OPEN / f"{ident}.md"
        if word == "carry":
            shutil.copyfile(src, rows / f"{ident}.md")
            c["carried"] += 1
            record.append(f"| {ident} | carried to the open plan, same name | {who} |")
            continue
        row = planrows.parse(src.read_text(encoding="utf-8"))
        row["state"] = f"{word.upper()}: answered at the close of the plan on {end} by {who}; was: {row['state']}"
        heldfile.write_text(rows / f"{ident}.md", planrows.render(row), newline="\n")
        src.unlink()
        c[word] += 1
        record.append(f"| {ident} | {word}, kept in this plan | {who} |")
    return c, record


def close(root, answers, who, today=None):
    """Close the open plan. `answers` holds every unfinished row (settle() first). -> the closed folder."""
    base, end = Path(root), (today or date.today().isoformat())
    start, follows = page_head(base)
    start = start or end
    name, n = f"{start}_{end}", 2
    while (base / planrows.CLOSED / name).exists():
        name, n = f"{start}_{end}-{n}", n + 1
    dest = base / planrows.CLOSED / name
    c, record = _moved(base, dest, answers, who, end)
    total = c["done"] + c["dropped"] + c["carried"]
    page = ["---", f"start: {start}", f"end: {end}", f"rows: {total}", f"done: {c['done']}",
            f"dropped: {c['dropped']}", f"carried: {c['carried']}", f"answered_by: {who}", "---",
            f"# Closed plan {name}", "",
            "Kept unchanged: `fieldkit plan closed check` compares every file here with SHA256SUMS.",
            f"{c['whole']} finished or dropped rows moved here whole from {planrows.DONE}.",
            "Plans closed before this one (the SHA-256 of their SHA256SUMS):", *(follows or ["- none"]), "",
            "| Row | Went to | Answered by |", "|---|---|---|", *record]
    heldfile.write_text(dest / PAGE, "\n".join(page) + "\n", newline="\n")
    fp = write_sums(dest)
    write_open_page(base, end, [*follows, f"- closed/{name} {fp}"])
    _git(base, "add", "-A", "--", "docs/plan")              # one program moves every row with git
    return dest


def tidy(root):
    """Move every finished or dropped row that stands in docs/plan/rows to docs/plan/done (an older branch can land
    one: G19.166 point 2). -> the ids moved."""
    base, moved = Path(root), []
    for rel, _ in planrows.stray(base):
        src = base / rel
        (base / planrows.DONE).mkdir(parents=True, exist_ok=True)
        os.replace(src, base / planrows.DONE / src.name)
        moved.append(src.stem)
    return moved


def close_when_finished(root):
    """G19.169 point 9: called by planrows.put, the step that finishes rows. Only a plan that has its page
    (docs/plan/OPEN.md) closes; it closes when no row is left unfinished. -> the closed folder or None."""
    base = Path(root)
    tidy(base)
    if not (base / OPEN_PAGE).is_file() or unfinished(base) \
            or not planrows.files(base, private=False, which="done"):
        return None
    return close(base, {}, "auto: the last unfinished row was finished (fieldkit plan row)")


# -- closed plans: list, find, check -----------------------------------------------------------------------------------
def closed_plans(root):
    """-> [(folder, head of CLOSED.md)], oldest first. Reads only the top block of each page."""
    d = Path(root) / planrows.CLOSED
    if not d.is_dir():
        return []
    return [(p, head(p / PAGE) if (p / PAGE).is_file() else {}) for p in sorted(d.iterdir()) if p.is_dir()]


def find(ident, root):
    """-> the row's file in the newest closed plan that has it, or None. One stat per closed plan."""
    for p, _ in reversed(closed_plans(root)):
        f = p / "rows" / f"{ident}.md"
        if f.is_file():
            return f
    return None


def lifetime(root):
    """-> {done, dropped, rows, plans} summed from the stored counts of the closed plans; no closed row is read."""
    out = {"done": 0, "dropped": 0, "rows": 0, "plans": 0}
    for _, h in closed_plans(root):
        out["plans"] += 1
        for k in ("done", "dropped", "rows"):
            out[k] += int(h.get(k, "0") or 0) if str(h.get(k, "0")).isdigit() else 0
    return out


def recorded(root):
    """-> {closed/NAME: fingerprint} from the follows lines of OPEN.md."""
    out = {}
    for line in page_head(root)[1]:
        parts = line[2:].split()
        if len(parts) == 2:
            out[parts[0]] = parts[1]
    return out


def _compare(folder):
    """-> [finding] for one closed plan: files changed, added or missing against its SHA256SUMS, in one sorted walk."""
    found, listed = [], []
    with open(folder / SUMS, encoding="utf-8") as f:
        for line in f:
            sha, _, rel = line.rstrip("\n").partition("  ")
            listed.append((rel, sha))
    listed.sort()
    have = iter(walk(folder))
    rel = next(have, None)
    for want, sha in listed:
        while rel is not None and rel < want:
            found.append(f"added: {rel}")
            rel = next(have, None)
        if rel != want:
            found.append(f"removed: {want}")
            continue
        if file_sha(folder / rel) != sha:
            found.append(f"changed: {rel}")
        rel = next(have, None)
    found += [f"added: {r}" for r in ([rel] if rel is not None else []) + list(have)]
    return found


def check(root):
    """-> (exit code, lines): 3 and the file when a closed plan changed or its fingerprint differs from the next plan."""
    base, out = Path(root), []
    marks = recorded(base)
    for p, _ in closed_plans(base):
        rel = f"{planrows.CLOSED}/{p.name}"
        if not (p / SUMS).is_file():
            out.append(f"{rel}/{SUMS}: missing; the closed plan cannot be checked")
            continue
        out += [f"{rel}/{x.split(': ', 1)[1]}: {x.split(':', 1)[0]} since the plan closed" for x in _compare(p)]
        mark = marks.get(f"closed/{p.name}")
        if mark and mark != file_sha(p / SUMS):
            out.append(f"{rel}/{SUMS}: its SHA-256 differs from the one {OPEN_PAGE} wrote down")
    n = len(closed_plans(base))
    return (3, out + ["NEXT: git checkout origin/main -- docs/plan/closed   (a closed plan is never changed)"]) if out \
        else (0, [f"closed plans: {n} checked, unchanged"])


# -- the push gates (fieldkit/method/preflight.yaml) -------------------------------------------------------------------
def _branch_changes(root, *paths, base="origin/main"):
    rc, mb = _git(root, "merge-base", base, "HEAD")
    if rc:
        return None, None
    rc, text = _git(root, "diff", "--name-status", "--no-renames", f"{mb.strip()}...HEAD", "--", *paths)
    return (mb.strip(), [line.split("\t")[-1] for line in text.splitlines() if line]) if rc == 0 else (None, None)


def closed_gate(root):
    """None when the branch changes no file of a plan that was closed before it; a new closed folder may be added."""
    mb, changed = _branch_changes(root, planrows.CLOSED)
    if changed is None:
        return "NOT CHECKED: git could not compare this branch with origin/main (git fetch origin main, then push again)"
    bad = [c for c in changed if len(c.split("/")) > 4 and
           _git(root, "cat-file", "-e", f"{mb}:{'/'.join(c.split('/')[:4])}/{SUMS}")[0] == 0]
    if not bad:
        return None
    return (f"{len(bad)} file(s) of a closed plan changed, first {bad[0]}; a closed plan is never changed. "
            f"FIX: git checkout {mb[:12]} -- {bad[0]}")


def stray_gate(root):
    """None when no row file this branch adds or edits in docs/plan/rows says done or dropped (G19.166 point 5)."""
    _, changed = _branch_changes(root, planrows.OPEN)
    if changed is None:
        return "NOT CHECKED: git could not compare this branch with origin/main (git fetch origin main, then push again)"
    bad = planrows.stray(root, [c for c in changed if (Path(root) / c).is_file()])
    if not bad:
        return None
    return (f"{bad[0][0]} says {bad[0][1][:40]!r} and stands in {planrows.OPEN}; finished rows live in {planrows.DONE}. "
            f"FIX: python -m fieldkit plan row {Path(bad[0][0]).stem} --state \"{bad[0][1][:40]}\"  (moves it), commit")


# -- the command -------------------------------------------------------------------------------------------------------
def _close_cmd(a, root):
    rows = unfinished(root)
    lines = review_lines(root, rows)
    if a.answers:
        given, who = read_answers(a.answers), a.who or f"answers file {Path(a.answers).name}"
    elif sys.stdin.isatty():
        given, who = ask_each(rows, lines), a.who or "the person at the terminal"
        if given is None:
            print("plan close: stopped; nothing was moved")
            return 1
    else:
        print("\n".join(lines[:40]) + "\nplan close: no answers; nothing was moved. Give them in a file, one line per row "
              "(`G19.3: carry`, `*: carry`):\nNEXT: python -m fieldkit plan close --answers FILE")
        return 2
    answers, missing = settle(rows, given)
    if missing:
        print(f"plan close: no answer for {len(missing)} row(s), first {missing[0]}; nothing was moved\n"
              f"NEXT: add `{missing[0]}: carry` (or finished, dropped) to the answers file")
        return 2
    dest = close(root, answers, who)
    print(f"closed: {dest.relative_to(root).as_posix()} ({sum(1 for w in answers.values() if w == 'carry')} rows carried)\n"
          "NEXT: python -m fieldkit plan closed check; commit docs/plan")
    return 0


def main(argv=None):
    """`fieldkit plan close ...` or `fieldkit plan closed [list|check]` (argv starts with close or closed)."""
    argv = list(sys.argv[1:] if argv is None else argv)
    action = argv.pop(0) if argv[:1] in (["close"], ["closed"]) else "closed"
    ap = argparse.ArgumentParser(prog=f"fieldkit plan {action}", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    if action == "closed":
        ap.add_argument("verb", nargs="?", default="list", choices=["list", "check"], help="list or check")
    ap.add_argument("--answers", help="close: a file with one answer per row (`ID: carry|finished|dropped`, `*: carry`)")
    ap.add_argument("--who", help="close: the name recorded as the one who answered (default: the terminal or the file)")
    ap.add_argument("--repo", help="the Fieldkit checkout (default: the one you stand in)")
    a = ap.parse_args(argv)
    root = Path(a.repo or planrows.standing_in() or ROOT)
    try:
        if action == "close":
            return _close_cmd(a, root)
        if a.verb == "check":
            rc, lines = check(root)
            print("\n".join(lines))
            return rc
        plans = closed_plans(root)
        for p, h in plans:
            print(f"{p.name}: {h.get('rows', '?')} rows, {h.get('done', '?')} done, {h.get('dropped', '?')} dropped, "
                  f"{h.get('carried', '?')} carried")
        print(f"{len(plans)} closed plan(s) in {planrows.CLOSED}\nNEXT: fk row ID (finds a row in a closed plan too)")
        return 0
    except (planrows.RowError, OSError) as e:
        print(f"plan close: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
