"""G19.265: a job that cannot make a GitHub read writes `need: ...` lines into needs.txt in its job folder; each keeper
pass makes the read with its own login and writes the answer into needs-answers.txt beside it. No job waits for Zero."""
import json
import re
from pathlib import Path

_LINE = re.compile(r"^need:\s*(run|pull request)\s+#?(\d+)\s*$", re.I)


def wanted(text):
    """The reads asked for, in order, once each: [("run"|"pull request", number)]. Other lines are ignored."""
    out = []
    for line in (text or "").splitlines():
        m = _LINE.match(line.strip())
        if m and (m.group(1).lower(), m.group(2)) not in out:
            out.append((m.group(1).lower(), m.group(2)))
    return out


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
