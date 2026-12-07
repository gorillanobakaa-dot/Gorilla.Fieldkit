"""The list `fieldkit find` searches: one line per public tool, command, procedure, pipeline, build recipe and skill.

Reads Fieldkit's own declared metadata. Never runs an entry, never loads a local overlay, never reads captured history.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import yaml

HEADER = "FIELDKIT-FIND\t1"
ROOT = Path(__file__).resolve().parents[2]


def clean(value):
    return " ".join(str(value or "").split())


def read_yaml(path):
    return yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}


def command_words(argv):
    if argv[:3] == ["python", "-m", "fieldkit"]:
        return command_words(argv[2:])
    if not argv or argv[0] != "fieldkit":
        return ()
    words = []
    for word in argv[1:]:
        if word.startswith(("-", "{")):
            break
        words.append(word)
    return tuple(words)


def add(records, kind, name, label, summary, reference="", aliases=()):
    record_id = f"{kind}:{name}"
    if record_id in records:
        raise ValueError(f"Duplicate capability {record_id}")
    records[record_id] = [record_id, kind, label or name, summary, set(aliases) | {name}, reference]
    return record_id


def commands(tree, path=()):
    for name, child in (tree.get("v") or {}).items():
        words = (*path, name)
        yield words
        yield from commands(child, words)
    for name in tree.get("c") or []:
        if name not in (tree.get("v") or {}):
            yield (*path, name)


def sources(root=ROOT):
    """Every file the list is made from: one newer than the list means the list is old."""
    package = root / "fieldkit"
    desk = package / "desk"
    return [*(desk / n for n in ("tools.yaml", "goals.yaml", "aliases.yaml", "aliases_generated.yaml", "recipes.yaml")),
            package / "core" / "cmdtree.json", Path(__file__).resolve(),
            *sorted((package / "build" / "pipelines").glob("*.yaml")),
            *sorted((package / "emerge" / "recipes").glob("*.yaml")),
            *sorted((root / "skills").glob("*/SKILL.md"))]


def export(root=ROOT):
    package = root / "fieldkit"
    desk = package / "desk"
    records = {}
    targets = {}
    said = read_yaml(desk / "goals.yaml")
    goals = said.get("goals") or {}
    for tool in read_yaml(desk / "tools.yaml").get("tools") or []:
        if tool.get("retired") or tool.get("public") is False:
            continue
        name = tool["id"]
        phrases = goals.pop(name, ())
        record = add(records, "tool", name, phrases[0][:1].upper() + phrases[0][1:] if phrases else name,
                     tool.get("title"), f"fieldkit cards show {name}", phrases)
        entry = tool.get("entry") or []
        words = command_words(entry)
        # `ship push --tag` is one way to use `ship push`, not the command itself.
        if words and not any(str(part).startswith("--") and part != "--json" for part in entry):
            targets.setdefault(words, set()).add(record)
            records[record][4].add(" ".join(words))          # the command typed as it is finds its tool
    tree = json.loads((package / "core" / "cmdtree.json").read_text(encoding="utf-8-sig"))
    for words in commands(tree):
        command = " ".join(words)
        if words not in targets:
            record = add(records, "command", command, command, "",
                         f"fieldkit {command} --help", goals.pop(f"command:{command}", ()))
            targets[words] = {record}
    if goals:
        raise ValueError(f"goals.yaml names things that are not in the list: {', '.join(sorted(goals))}")
    for number, (label, names) in enumerate((said.get("topics") or {}).items()):
        shelf = [f"tool:{name}" for name in names]
        gone = [record for record in shelf if record not in records]
        if gone:
            raise ValueError(f"goals.yaml, topic {label}: not in the list: {', '.join(gone)}")
        add(records, "topic", str(number), label, "", "|".join(shelf))

    aliases = {}
    for filename in ("aliases_generated.yaml", "aliases.yaml"):
        aliases.update(read_yaml(desk / filename).get("aliases") or {})
    for name, alias in sorted(aliases.items()):
        words = command_words(["fieldkit", *alias["run"].split()])
        candidates = targets.get(words, set())
        if len(candidates) == 1:
            row = records[next(iter(candidates))]
            row[4].add(name)
            if not row[3]:
                row[3] = alias.get("does")
        else:
            add(records, "alias", name, name, alias.get("does"), f"fk man {name}")

    for recipe in read_yaml(desk / "recipes.yaml").get("recipes") or []:
        if recipe.get("retired") or recipe.get("public") is False:
            continue
        name = recipe["id"]
        add(records, "procedure", name, recipe.get("title"), recipe.get("problem"),
            f"fieldkit recipes show {name}", recipe.get("tags") or ())

    variants = (
        ("pipeline", package / "build" / "pipelines", "fieldkit pipeline plan"),
        ("build-recipe", package / "emerge" / "recipes", "fieldkit emerge plan"),
    )
    for kind, directory, verb in variants:
        for path in sorted(directory.glob("*.yaml")):
            doc = read_yaml(path)
            name = doc.get("name") or path.stem
            label = f"Build plan for {name}" if kind == "pipeline" else f"Build recipe for {name}"
            add(records, kind, name, label, doc.get("description"), f"{verb} {name}")

    for path in sorted((root / "skills").glob("*/SKILL.md")):
        lines = path.read_text(encoding="utf-8-sig").splitlines()
        if not lines or lines[0] != "---":
            continue
        try:
            end = lines.index("---", 1)
        except ValueError:
            continue
        meta = yaml.safe_load("\n".join(lines[1:end])) or {}
        name = meta.get("name") or path.parent.name
        add(records, "skill", name, name, meta.get("description"), f"fieldkit skills load {name}")
    return records


def text(records):
    rows = [HEADER]
    for _, row in sorted(records.items()):
        parts = list(row)
        parts[4] = "|".join(sorted(clean(alias).replace("|", " ") for alias in parts[4]))
        rows.append("\t".join(clean(value) for value in parts))
    return "\n".join(rows) + "\n"


def fresh(out, root=ROOT):
    """The list at `out`, written again when one of its sources is newer. When it cannot be written again, the old one
    is used: an old list still finds things."""
    out = Path(out)
    newest = max((p.stat().st_mtime for p in sources(root) if p.is_file()), default=0)
    if out.is_file() and out.stat().st_mtime >= newest:
        return out
    try:
        body = text(export(root))
        out.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=out.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(body)
        os.replace(temp, out)
    except (OSError, ValueError, yaml.YAMLError):
        if not out.is_file():
            raise
    return out
