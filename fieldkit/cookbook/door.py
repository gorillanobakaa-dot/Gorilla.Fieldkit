"""The one write door of a cookbook (plan P41b): `fieldkit cookbook add | update | deprecate | stale`.

A change is put into the text of projects/ID/cookbook.yaml at the exact place, so the comments and the layout of the
file stay. Nothing is written unless the whole result passes the schema, the enforcement audit and the privacy scan,
the step is not a copy of another one, and the evidence is named. It becomes true for everybody only through a pull
request on green CI: this command changes the file in your checkout, nothing else."""
import datetime
import re

import yaml

from ..core import heldfile, privacy
from . import audit, schema, shared, steps
from fieldkit.core.settings import load_yaml

EVIDENCE = re.compile(r"^https://\S+$|^[0-9a-f]{7,40}$")
STALE_DAYS = 90


class Refused(steps.CookbookError):
    """The change is not written; the message says why."""


def _dump(v):
    return yaml.safe_dump(v, default_flow_style=True, width=10**9, allow_unicode=True, sort_keys=False).strip().removesuffix("\n...")


def _get(node, key):
    return next((v for k, v in node.value if k.value == key), None)


def _end(node):
    """-> the place after the last character of a node (a block node's own end mark is past the comments below it)."""
    if isinstance(node, yaml.ScalarNode) or node.flow_style or not node.value:
        return node.end_mark.index
    last = node.value[-1]
    return _end(last[1] if isinstance(last, tuple) else last)


def _line_end(text, i):
    n = text.find("\n", i)
    return len(text) if n < 0 else n


def _splice(text, edits):
    for a, b, new in sorted(edits, reverse=True):
        text = text[:a] + new + text[b:]
    return text


def _proc(text, project, pid):
    root = yaml.compose(text)
    node = next((p for p in _get(root, "procedures").value if _get(p, "id").value == pid), None)
    if node is None:
        raise Refused(f"{project} has no procedure {pid} (`fieldkit cookbook show {project}`)")
    return root, node


def _step(proc, sid):
    s = next((s for s in _get(proc, "steps").value if _get(s, "id").value == sid), None)
    if s is None:
        raise Refused(f"no step {sid} (it has: {', '.join(_get(x, 'id').value for x in _get(proc, 'steps').value)})")
    return s


def _set(node, values, text):
    """-> the edits that give a mapping node these values: a known key is replaced, a new one goes to the end."""
    out, fresh = [], []
    for k, v in values.items():
        old = _get(node, k)
        if old is not None:
            out.append((old.start_mark.index, _end(old), _dump(v)))
        else:
            fresh.append((k, v))
    if fresh and node.flow_style:
        at = node.end_mark.index - 1
        out.append((at, at, "".join((", " if node.value else "") + f"{k}: {_dump(v)}" for k, v in fresh)))
    elif fresh:
        at = _line_end(text, _end(_get(node, "title") or node))      # a procedure's own words stay above its steps
        out.append((at, at, "".join(f"\n{' ' * node.start_mark.column}{k}: {_dump(v)}" for k, v in fresh)))
    return out


def _declare(text, key, values):
    """Add names to params or programs."""
    if not values:
        return text
    root = yaml.compose(text)
    node = _get(root, key)
    if node is None or not node.value:
        if node is not None:
            return _splice(text, _set(root, {key: values}, text))
        at = _line_end(text, _end(_get(root, "project")))
        return _splice(text, [(at, at, f"\n{key}: {_dump(values)}")])
    return _splice(text, _set(node, values, text))


def _drop_unused(text, before):
    """A value that only the old wording used goes with it."""
    doc = shared.expand(load_yaml(text))
    def used(d):
        return {n for p in d["procedures"] for s in p["steps"] for k in ("run", "check") for n in schema.PARAM.findall(s[k])}
    node = _get(yaml.compose(text), "params")
    gone = (used(before) - used(doc)) & set(doc.get("params") or {})
    if not gone or node is None or node.flow_style:
        return text
    return _splice(text, [(k.start_mark.index - k.start_mark.column, _line_end(text, _end(v)) + 1, "")
                          for k, v in node.value if k.value in gone])


def _evidence(e):
    if not EVIDENCE.match(e or ""):
        raise Refused("--evidence wants the proof that this works: an https address (pull request, CI run) or a commit")
    return e


def _today():
    return datetime.date.today().isoformat()


def _norm(cmd):
    return " ".join(str(cmd).split())


def twins(doc):
    """-> {(run, check): [where]} for each pair of commands that two steps share, whatever the procedure."""
    seen = {}
    for p in doc["procedures"]:
        for s in (x for x in p["steps"] if not x.get("shared")):      # a shared step stands in many places on purpose
            seen.setdefault((_norm(s["run"]), _norm(s["check"])), []).append(f"{p['id']}/{s['id']}")
    return {k: v for k, v in seen.items() if len(v) > 1}


def _write(project, root, make):
    """Run `make(text, doc)` -> new text, judge the whole result, write it in one move. -> the new cookbook dict."""
    before, f = steps.load(project, root), steps.path_of(project, root)
    raw = f.read_bytes().decode("utf-8")
    text = _drop_unused(make(raw.replace("\r\n", "\n"), before), before)
    try:
        doc = shared.expand(load_yaml(text))
    except yaml.YAMLError as e:
        raise Refused(f"the result is not YAML ({e}); the file was not changed") from e
    bad = schema.problems(doc, project, commands=True)
    bad += [p for p in audit.audit(books={project: doc})["problems"] if p.startswith(project + "/")]
    bad += [f"{' and '.join(v)} run and check the same: use the one that exists" for k, v in twins(doc).items()
            if k not in twins(before)]
    bad += [f"line {x['line']}: {x['kind']} (nothing personal goes into a public file)" for x in privacy.scan_text(text)]
    if bad:
        raise Refused("; ".join(bad))
    tmp = f.with_suffix(".new")
    tmp.write_bytes((text.replace("\n", "\r\n") if "\r\n" in raw else text).encode("utf-8"))
    heldfile.replace(tmp, f)
    return doc


def add(project, pid, step, evidence, title=None, after=None, params=None, programs=None, root=None):
    """A new step at the end of a procedure, or after the step `after`; with `title`, a new procedure that starts with
    it. A new step takes the systems of the one before it unless it names its own."""
    proven = {"date": _today(), "evidence": _evidence(evidence)}

    def make(text, doc):
        have = schema.procedure(doc, pid)
        if bool(title) == bool(have):
            raise Refused(f"{project} already has {pid}: leave --title out" if have else
                          f"{project} has no procedure {pid}: give --title \"...\" to start it")
        text = _declare(_declare(text, "params", params), "programs", programs)
        if not have:
            first = dict(step, systems=step.get("systems") or sorted(schema.SYSTEMS), next=None)
            procs = _get(yaml.compose(text), "procedures")
            pad = " " * (procs.value[0].start_mark.column - 2)
            block = [f"- id: {pid}", f"  title: {_dump(title)}", f"  proven: {_dump(proven)}", "  steps:", f"    - {_dump(first)}"]
            at = _line_end(text, _end(procs))
            return _splice(text, [(at, at, "\n" + "".join(f"\n{pad}{x}" for x in block))])
        _, proc = _proc(text, project, pid)
        prev = _step(proc, after or next(s["id"] for s in have["steps"] if s["next"] is None))
        old = schema.step(have, _get(prev, "id").value)
        new = dict(step, systems=step.get("systems") or old["systems"], next=old["next"])
        at = _line_end(text, _end(prev))
        pad = " " * (prev.start_mark.column - 2)
        return _splice(text, _set(prev, {"next": step["id"]}, text) + _set(proc, {"proven": proven}, text)
                       + [(at, at, f"\n{pad}- {_dump(new)}")])
    return _write(project, root, make)


def update(project, pid, evidence, sid=None, fields=None, title=None, params=None, programs=None, root=None):
    """Change a step's own words, or only record that the procedure was seen working today (evidence alone)."""
    proven = {"date": _today(), "evidence": _evidence(evidence)}
    if fields and not sid:
        raise Refused("--step says which step changes")

    def make(text, doc):
        text = _declare(_declare(text, "params", params), "programs", programs)
        _, proc = _proc(text, project, pid)
        edits = _set(proc, dict({"proven": proven}, **({"title": title} if title else {})), text)
        return _splice(text, edits + (_set(_step(proc, sid), fields, text) if fields else []))
    return _write(project, root, make)


def deprecate(project, pid, why, use=None, root=None):
    """Say that a procedure is not to be used any more. It stays readable; `cookbook next` refuses it by name."""
    if not (why or "").strip():
        raise Refused("--why says why nobody should use it any more")

    def make(text, doc):
        other = schema.procedure(doc, use) if use else None
        if use and (use == pid or not other or other.get("deprecated")):
            raise Refused(f"--use {use}: not another procedure of {project} that is in use")
        _, proc = _proc(text, project, pid)
        return _splice(text, _set(proc, {"deprecated": why.strip() + (f" (use {use})" if use else "")}, text))
    return _write(project, root, make)


def _proved(p, today):
    """-> (the date somebody last saw this procedure work, days since then); None and None when never."""
    on = (p.get("proven") or {}).get("date")
    return on, (today - datetime.date.fromisoformat(str(on))).days if on else None


def stale(docs, days=STALE_DAYS, today=None):
    """-> [{project, procedure, date, why}]: the procedures in use that nobody has proved within `days`, or ever."""
    today, out = today or datetime.date.today(), []
    for project, doc in docs.items():
        for p in doc.get("procedures") or []:
            on, age = _proved(p, today)
            if not p.get("deprecated") and (age is None or age > days):
                out.append({"project": project, "procedure": p["id"], "date": on and str(on),
                            "why": "no proof recorded" if age is None else f"last proved {age} days ago"})
    return out
