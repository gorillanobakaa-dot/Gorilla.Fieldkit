"""G19.551 step 2 (first stage): which lessons of the other harnesses each harness has taken.
A mistake record names `every_project` (a list, or `all`). A project has taken the lesson when its cookbook
(projects/NAME/cookbook.yaml) names the record's id; Fieldkit, where the checks live, has also taken it when the
record's test and its proof list stand in the tree. No model, no network: a few files read, one table printed."""
import json
import re
import time
from pathlib import Path

ALIAS = {"opencode": "gorilla-opencode", "web": "gorilla-web", "browser": "gorilla-web", "fieldkit": "fieldkit",
         "kernel": "debian-kernel"}


def projects(root):
    """-> the harness names: the folders of projects/ that hold a cookbook."""
    return sorted(p.parent.name for p in (Path(root) / "projects").glob("*/cookbook.yaml"))


def wanted(entry, names):
    """-> the harnesses a mistake record is offered to (`all` = every one)."""
    each = [str(x).strip().lower() for x in entry.get("every_project") or []]
    if "all" in each:
        return list(names)
    return sorted({ALIAS.get(x, x) for x in each} & set(names))


HOME = "fieldkit"                                        # the harness whose own tests the records name
_TEST = re.compile(r"\btests/[\w./-]+?\.(?:py|ya?ml)\b")


def enforced(entry, root):
    """-> True when the record names a test AND a proof list and every file it names is in this tree. Words such as
    "pending: a job builds it" name no file: not enforced."""
    b = entry.get("barriers") or {}
    test, proof = (_TEST.findall(str(b.get(k) or "")) for k in ("ci_test", "mutation"))
    return bool(test and proof) and all((Path(root) / f).is_file() for f in test + proof)


def table(entries, root):
    """-> {harness: {"taken": [ids], "not_taken": [ids]}} for every lesson offered to it."""
    names = projects(root)
    texts = {n: (Path(root) / "projects" / n / "cookbook.yaml").read_text(encoding="utf-8", errors="replace") for n in names}
    out = {n: {"taken": [], "not_taken": []} for n in names}
    for e in entries:
        for n in wanted(e, names):
            took = str(e.get("id")) in texts[n] or (n == HOME and enforced(e, root))
            out[n]["taken" if took else "not_taken"].append(str(e.get("id")))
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


def captured_path():
    from ..core.settings import state_root
    return Path(state_root()) / "state" / "capture" / "lessons.jsonl"


def offer_captured(lesson, project, every_project=False, path=None, now=None):
    """G19.551 step 14: a lesson distilled from a capture becomes a record in the mistake records' own shape and is offered
    through the same table (`table`, `offers`) to its project and, when marked every_project, to every harness. One line
    in state/capture/lessons.jsonl per lesson (the same id is kept once). -> the entry."""
    p = Path(path) if path else captured_path()
    e = {"id": "capture." + re.sub(r"[^a-z0-9]+", "-", str(lesson).lower()).strip("-")[:48],
         "what_happened": " ".join(str(lesson).split()),
         "seen": [time.strftime("%Y-%m-%d", time.localtime(now or time.time())) + " taught by a person and distilled by capture"],
         "every_project": ["all"] if every_project else ([project] if project else []), "status": "open"}
    if all(x.get("id") != e["id"] for x in captured_entries(p)):
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    return e


def captured_entries(path=None):
    p = Path(path) if path else captured_path()
    try:
        rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []
    return [r for r in rows if isinstance(r, dict) and r.get("id")]


def all_entries(path=None):
    """-> the mistake records and the captured lessons: the one list `table` and `offers` read."""
    from . import mistakes
    return list(mistakes.load().get("entries") or []) + captured_entries(path)
