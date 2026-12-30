"""G19.565 step 4: the open steps of a big plan row become rows of their own, so each gets a worker."""
import re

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
