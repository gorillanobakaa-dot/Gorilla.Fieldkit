"""G19.551 step 2 (first stage): which lessons of the other harnesses each harness has taken.
A mistake record names `every_project` (a list, or `all`). A project has taken the lesson when its cookbook
(projects/NAME/cookbook.yaml) names the record's id. No model, no network: two files read, one table printed."""
from pathlib import Path

ALIAS = {"opencode": "gorilla-opencode", "web": "gorilla-web", "browser": "gorilla-web", "fieldkit": "fieldkit"}


def projects(root):
    """-> the harness names: the folders of projects/ that hold a cookbook."""
    return sorted(p.parent.name for p in (Path(root) / "projects").glob("*/cookbook.yaml"))


def wanted(entry, names):
    """-> the harnesses a mistake record is offered to (`all` = every one)."""
    each = [str(x).strip().lower() for x in entry.get("every_project") or []]
    if "all" in each:
        return list(names)
    return sorted({ALIAS.get(x, x) for x in each} & set(names))


def table(entries, root):
    """-> {harness: {"taken": [ids], "not_taken": [ids]}} for every lesson offered to it."""
    names = projects(root)
    texts = {n: (Path(root) / "projects" / n / "cookbook.yaml").read_text(encoding="utf-8", errors="replace") for n in names}
    out = {n: {"taken": [], "not_taken": []} for n in names}
    for e in entries:
        for n in wanted(e, names):
            out[n]["taken" if str(e.get("id")) in texts[n] else "not_taken"].append(str(e.get("id")))
    return out


def offers(entries, root):
    """-> {harness: [{"id", "check", "why"}]}: each lesson a harness has not taken, offered as a check to add to
    its cookbook. Made from the records alone: no hand step. G19.560."""
    by_id = {str(e.get("id")): e for e in entries}
    out = {}
    for n, v in table(entries, root).items():
        out[n] = [{"id": i, "check": " ".join(str(by_id[i].get("what_happened") or "").split()),
                   "why": f"recorded for {', '.join(map(str, by_id[i].get('every_project') or []))}; projects/{n}/cookbook.yaml names no step with this id"}
                  for i in v["not_taken"]]
    return out


def lines(tab):
    """-> the printed table, one line per harness, and the NEXT line."""
    rows = [f"{n}: {len(v['taken'])} taken, {len(v['not_taken'])} not taken" +
            (f" (first: {v['not_taken'][0]}: its cookbook does not name the record)" if v["not_taken"] else "")
            for n, v in tab.items()]
    return rows + ["NEXT: add a cookbook step that names the record id, then run `fieldkit lessons wire` again"]
