"""G19.265: a job that cannot make a GitHub read writes `need: ...` lines into needs.txt in its job folder; each keeper
pass makes the read with its own login and writes the answer into needs-answers.txt beside it. No job waits for Zero."""
import json
import re
from pathlib import Path

_LINE = re.compile(r"^need:\s*(run|pull request)\s+#?(\d+)\s*$", re.I)
_ART = re.compile(r"^need:\s*artifact\s+([\w.-]{1,100})\s+of\s+run\s+#?(\d+)\s*$", re.I)


def wanted(text):
    """The reads asked for, in order, once each: [("run"|"pull request", number)]. Other lines are ignored."""
    out = []
    for line in (text or "").splitlines():
        m = _LINE.match(line.strip())
        a = _ART.match(line.strip())
        item = (m.group(1).lower(), m.group(2)) if m else (("artifact", f"{a.group(1)} of run {a.group(2)}") if a else None)
        if item and item not in out:
            out.append(item)
    return out


def fetch_artifact(folder, want, run):
    """G19.509 step 5: `need: artifact NAME of run N`. run(args) -> (exit code, text) is the keeper's own gh call. The
    artifact lands in FOLDER/artifacts/NAME; the answer is a dict naming the folder, or None when the download failed."""
    name, _, rid = want.partition(" of run ")
    dest = Path(folder) / "artifacts" / name
    code, text = run(["run", "download", rid, "-n", name, "-D", str(dest)])
    return {"artifact": name, "run": rid, "folder": str(dest)} if code == 0 else None


def answer_folder(folder, ask):
    """Answer each new need of one job folder. ask(kind, number) -> dict or None (the read could not be made).
    Returns the count of answers written; a failed read is written as `unreadable` so the job is not left waiting."""
    folder = Path(folder)
    src = folder / "needs.txt"
    if not src.is_file():
        return 0
    dst = folder / "needs-answers.txt"
    done = set()
    if dst.is_file():
        for line in dst.read_text(encoding="utf-8", errors="replace").splitlines():
            done.add(line.split(" = ", 1)[0].strip())
    new = []
    for kind, n in wanted(src.read_text(encoding="utf-8", errors="replace")):
        key = f"{kind} {n}"
        if key in done:
            continue
        got = ask(kind, n)
        new.append(f"{key} = " + (json.dumps(got, sort_keys=True) if got else "unreadable: the keeper could not read it either"))
    if new:
        with dst.open("a", encoding="utf-8") as f:
            f.write("\n".join(new) + "\n")
    return len(new)


_PROOFS = re.compile(r"proofs?\s+run|green\s+proofs", re.I)


def proofs_line(row_text, gh=None):
    """G19.509 step 1: for a row whose text names a proofs run, one line with the newest proofs run on main (number,
    verdict, time), read with the keeper's own reader so the job needs no sign-in. "" when the row names none; a failed
    read says so (never a silent empty)."""
    if not _PROOFS.search(row_text or ""):
        return ""
    if gh is None:
        from fieldkit.github import ghcore
        gh = ghcore.reader()
    rows, why = gh.json("run", "list", "--workflow", "proofs.yml", "--branch", "main", "--limit", "1",
                        "--json", "databaseId,status,conclusion,createdAt")
    if not rows:
        return f"\nLast proofs run on main: NOT READ by the keeper ({why or 'no run listed'}); write `need: run N`.\n"
    r = rows[0]
    verdict = r.get("conclusion") or r.get("status") or "unknown"
    return f"\nLast proofs run on main (read by the keeper): run {r.get('databaseId')}, {verdict}, started {r.get('createdAt')}.\n"
