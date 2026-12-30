"""G19.565 step 4: the open steps of a big plan row become rows of their own, so each gets a worker."""
import re
from pathlib import Path

STEP = re.compile(r"^(\d+)\. (OPEN|DONE|CUT):", re.M)
MIN_OPEN = 3  # a row with fewer open steps is built by one job in one pull request


def steps(text):
    """-> [(number, state, block text)]: a step line and the indented lines under it."""
    lines, out = text.split("\n"), []
    for ln in lines:
        m = STEP.match(ln)
        if m:
            out.append([int(m.group(1)), m.group(2), [ln]])
        elif out and ln.startswith((" ", "\t")):
            out[-1][2].append(ln)
    return [(n, s, "\n".join(b)) for n, s, b in out]


def cut(row_id, text, release_words=("public release", "a night or a week", "owner")):
    """-> (row text, {file name: new row text}). Open steps that name no wait for a release or an owner are cut out
    when the row has MIN_OPEN or more of them; the row keeps a CUT line that names the new row, so no step is built twice."""
    found = steps(text)
    cuttable = [(n, b) for n, s, b in found if s == "OPEN" and not any(w in b.lower() for w in release_words)]
    if len([1 for _, s, _ in found if s == "OPEN"]) < MIN_OPEN or not cuttable:
        return text, {}
    head = text.split("\n", 1)[0]
    state = "PARTLY" if head == "---" else "OPEN"
    new = {}
    for n, block in cuttable:
        name = f"{row_id}-step{n}"
        body = re.sub(r"^\d+\. OPEN:", "1. OPEN:", block)
        new[f"{name}.md"] = f"---\nstate: {state}\nplan: {row_id.split('.')[0]}\n---\n# {name} step {n} of row {row_id}\n\n{body}\n"
        text = text.replace(block, f"{n}. CUT: its own row {name} (a worker of its own builds it).", 1)
    return text, new


def _one(repo, row, seen):
    """-> {path: text} for one row of origin/main when it is cut now, else {}; a text already sent is skipped."""
    import hashlib
    from . import slotfill
    rid, rel = row["row"], f"{slotfill.ROWS_REL}/{row['row']}.md"
    if row.get("state") not in ("OPEN", "PARTLY") or len(row.get("open") or []) < MIN_OPEN:
        return {}
    text = slotfill.git_main_text(repo, Path(repo) / rel)
    digest = hashlib.sha256((text or "").encode()).hexdigest()[:16]
    if text is None or seen.get(rid) == digest:
        return {}
    seen[rid] = digest
    new_text, new = cut(rid, text)
    return {rel: new_text, **{f"{slotfill.ROWS_REL}/{n}": t for n, t in new.items()}} if new else {}


def _wanted(repo, seen):
    """-> ({path: text}, [row ids]) of the rows on origin/main that are cut now."""
    from . import slotfill
    files, rows = {}, []
    for row in slotfill.main_file_rows(repo) or []:
        got = _one(repo, row, seen)
        if got:
            files.update(got)
            rows.append(row["row"])
    return files, rows


def rule(p, cfg, st, ctx):
    """The keeper rule step_cut: a row on origin/main with MIN_OPEN or more open steps is cut (cut()) and the changed row
    plus its new step rows go out as ONE plan pull request through flipship. Never while a shipment is still moving; each
    row once per text (st step_cut keeps the row's text hash), so a pull request waiting to merge is not sent twice."""
    from . import flipship, keeper
    repo = getattr(p, "repo", "")
    if not repo or any(flipship.folder(repo).glob("*.json")):
        return []
    files, rows = _wanted(repo, st.setdefault("step_cut", {}))
    if not rows:
        return []
    ok, why = p.ship_flips(files, rows)
    return [keeper._act("step_cut", "cut:" + ",".join(rows), f"open steps of {', '.join(rows)} cut into rows of their own: {why}", bool(ok))]
