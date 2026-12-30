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
    when the row has MIN_OPEN or more of them; the row keeps a CUT line that names the new row, so no step is built twice.
    A step the filler starts no job for (slotfill.open_steps: a count only time can fill) is never cut and never counted:
    2026-12-30 05:26 the records row G19.567 became sixteen rows no worker could build."""
    from . import slotfill
    cuttable = [(n, b) for n, s, b in steps(text) if s == "OPEN" and slotfill.open_steps(b)
                and not any(w in b.lower() for w in release_words)]
    if len(cuttable) < MIN_OPEN:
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


def _wanted(p, repo, seen):
    """-> ({path: text}, [row ids]) of the rows on origin/main that are cut now. A row that waits for the release or a
    date is left whole, and so is one an open pull request or Zero already works on (2026-12-30: G19.482 was cut while
    its finished steps waited to merge, and that change then conflicted)."""
    from . import slotfill
    files, rows = {}, []
    free = [r for r in slotfill.main_file_rows(repo) or [] if not r.get("waits")]
    for row in slotfill.not_in_a_request(p, free, {}) if free else []:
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
    files, rows = _wanted(p, repo, st.setdefault("step_cut", {}))
    if not rows:
        return []
    ok, why = p.ship_flips(files, rows)
    return [keeper._act("step_cut", "cut:" + ",".join(rows), f"open steps of {', '.join(rows)} cut into rows of their own: {why}", bool(ok))]
