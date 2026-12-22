"""The list `fieldkit find` searches: one line per public tool, command, procedure, pipeline, build recipe and skill.

Reads Fieldkit's own declared metadata. Never runs an entry, never loads a local overlay, never reads captured history.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import yaml

HEADER = "FIELDKIT-FIND\t2"


def source_root(here=None, prefix=None):
    """The folder the list is made from. A checkout is its own; a wheel has no skills/ beside its package, so the folder
    it was installed from (named in the stamp `fieldkit-wheel.json`) stands in (E10 test 1, 2026-12-11)."""
    here = Path(here or Path(__file__).resolve().parents[2])
    if (here / "skills").is_dir():
        return here
    try:
        src = Path(json.loads((Path(prefix or sys.prefix) / "fieldkit-wheel.json").read_text(encoding="utf-8"))["source"])
    except (OSError, ValueError, KeyError, TypeError):
        return here
    return src if (src / "skills").is_dir() else here


ROOT = source_root()


def clean(value):
    return " ".join(str(value or "").split())


def read_yaml(path):
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)      # libyaml where built in: the menu reads these on every page
    return yaml.load(path.read_text(encoding="utf-8-sig"), Loader=loader) or {}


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


def languages(root=ROOT):
    """{code: one file of find_languages}, the Romance languages, German and Russian that are written so far."""
    return {path.stem: read_yaml(path) for path in sorted((root / "fieldkit" / "desk" / "find_languages").glob("*.yaml"))}


def explain(records, code, said, strict=True):
    """The plain sentence about a thing: `does.CODE` in the seventh cell. strict (the CI test over the repo's full list):
    an unknown record, or a ; or | in a sentence, is an error. Not strict (a person's menu): such a sentence is skipped,
    so data drift never shows a traceback."""
    for record, text in said.items():
        if (record not in records or ";" in text or "|" in text) and not strict:
            continue
        if record not in records or ";" in text or "|" in text:
            raise ValueError(f"does, {code}: {record} is not in the list, or its sentence has a ; or a |")
        if len(records[record]) == 6:
            records[record].append({})
        records[record][6][f"does.{code}"] = [clean(text)]


def plain_lines(root=ROOT):
    """find_plain.txt as {code: {ID: sentence}}: the sentences for what nobody wrote one for elsewhere."""
    said, path = {"en": {}, "ro": {}}, root / "fieldkit" / "desk" / "find_plain.txt"
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else ():
        if line and not line.startswith("#"):
            record, en, ro = line.split("|")                  # more or fewer cells is an error
            if record in said["en"]:
                raise ValueError(f"find_plain.txt names {record} twice")
            said["en"][record], said["ro"][record] = en, ro
    return said


def speak(records, spoken):
    """Add what each language calls things: the seventh cell of a line, and a line for the language itself."""
    for code, doc in spoken.items():
        said = {records_id(name): phrases for name, phrases in (doc.get("goals") or {}).items()}
        labels = {row[2]: key for key, row in records.items() if row[1] == "topic"}
        gone = [name for name in said if name not in records] + [name for name in doc.get("topics") or {} if name not in labels]
        if gone:
            raise ValueError(f"find_languages/{code}.yaml names things that are not in the list: {', '.join(sorted(gone))}")
        said.update({labels[name]: [label] for name, label in (doc.get("topics") or {}).items()})
        said_does = {records_id(name): text for name, text in (doc.get("does") or {}).items()}
        explain(records, code, said_does)
        for record, phrases in said.items():
            if len(records[record]) == 6:
                records[record].append({})
            records[record][6][code] = [clean(p) for p in phrases]
    from fieldkit.core import uilang
    for code, doc in spoken.items():
        if code not in uilang.LANGUAGES:      # G17.50: the menu offers the five; the other tables stay, out of the choice
            continue
        add(records, "lang", code, shown_name(doc), doc.get("little"))
        records[f"lang:{code}"][4] = {f"{k}={v}" for k, v in doc["say"].items()}


def shown_name(doc: dict) -> str:
    """The language's name on the menu: English first, its own name in brackets (owner, qwen.4 trial 2026-12-09: an
    English menu listed Aragonés, Asturianu ... and the owner could not read which was which)."""
    english, own = doc.get("english_name") or "", doc["name"]
    return f"{english} ({own})" if english and english != own else own


def reads_only(card, how):
    """True when starting the tool from a screen can only read: its card says so, or goals.yaml `looks` does."""
    return bool((how or {}).get("looks") or (card or {}).get("safety") == "read-only")


def records_id(name):
    return name if ":" in name else f"tool:{name}"


def sources(root=ROOT):
    """Every file the list is made from: one newer than the list means the list is old."""
    package = root / "fieldkit"
    desk = package / "desk"
    return [*(desk / n for n in ("tools.yaml", "goals.yaml", "find_plain.txt", "aliases.yaml", "aliases_generated.yaml", "recipes.yaml")),
            package / "core" / "cmdtree.json", Path(__file__).resolve(), *sorted((desk / "find_languages").glob("*.yaml")),
            *sorted((package / "build" / "pipelines").glob("*.yaml")),
            *sorted((package / "emerge" / "recipes").glob("*.yaml")),
            *sorted((root / "skills").glob("*/SKILL.md"))]


def export(root=ROOT, strict=False):
    """Every record. strict=True is for CI and ship preflight over the repo's full list; a person's menu is not strict."""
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
    broad = dict(said.get("broad") or {})
    for number, (label, names) in enumerate((said.get("topics") or {}).items()):
        shelf = [f"tool:{name}" for name in names]
        gone = [record for record in shelf if record not in records]
        if gone:
            raise ValueError(f"goals.yaml, topic {label}: not in the list: {', '.join(gone)}")
        row = records[add(records, "topic", str(number), label, "", "|".join(shelf))]
        row[4] = set(str(broad.pop(label, "")).split())
    if broad:
        raise ValueError(f"goals.yaml, broad: no topic {', '.join(broad)}")
    explain(records, "en", {records_id(name): text for name, text in (said.get("does") or {}).items()})
    speak(records, languages(root))
    # "Do it now" is offered only where the tool runs: the Wi-Fi check of Linux was offered on Windows and then refused.
    from fieldkit.agent import platform_ok
    cards = {t["id"]: t for t in read_yaml(desk / "tools.yaml").get("tools") or []}
    systems = {name: card.get("platforms") for name, card in cards.items()}
    from fieldkit.desk.findstart import system
    for name, how in (said.get("start") or {}).items():
        if f"tool:{name}" not in records:
            raise ValueError(f"goals.yaml, start: {name} is not in the list")
        if not (platform_ok(systems.get(name)) or (how or {}).get(system())):
            continue
        row = records[f"tool:{name}"]
        if len(row) == 6:
            row.append({})
        row[6]["start"] = ["show" if reads_only(cards.get(name), how) else "1"]
    # A tool that only reads, and needs nothing typed first, is shown right from its page (E10 test 2, finding 5).
    for name, card in cards.items():
        row = records.get(f"tool:{name}")
        if row is None or name in (said.get("start") or {}) or not reads_only(card, {}) or not platform_ok(card.get("platforms")):
            continue
        if any(i.get("required") for i in card.get("inputs") or []) or not set(card.get("effects") or []) <= {"reads-files"}:
            continue                                              # asks for something, or touches the network or hardware
        if len(row) == 6:
            row.append({})
        row[6]["start"] = ["show"]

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
    for code, said in plain_lines(root).items():
        # Last, so every kind of thing is in the list; a sentence already written elsewhere stays.
        explain(records, code, {record: text for record, text in said.items()
                                if len(records.get(record, ())) < 7 or f"does.{code}" not in records[record][6]},
                strict=strict)
    return records


def text(records):
    rows = [HEADER]
    for _, row in sorted(records.items()):
        parts = list(row[:6])
        said = row[6] if len(row) > 6 else {}
        parts[4] = "|".join(sorted(clean(alias).replace("|", " ") for alias in parts[4]))
        parts.append("|".join(f"{code}={';'.join(phrases)}" for code, phrases in sorted(said.items())))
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
