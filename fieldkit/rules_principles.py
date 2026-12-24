"""fieldkit rules show|profile: the principles behind the rules, from ONE data file (G15.38).

rules/principles.yaml is the source. Generated from it, never hand-edited (`fieldkit rules lint` reports drift):
  docs/PRINCIPLES.md                                   the full list in plain words
  the block between the principles markers in docs/VISION.md   "Improve it, and push back"
`fieldkit rules show [TOPIC]` prints one entry (or the topic list) from the local file: offline, no model.
`fieldkit rules profile` writes an EMPTY template of the user's own values (language, devices, budget) to
~/.fieldkit/profile.yaml; the owner's values are personal and never ship.
"""
import sys
from pathlib import Path

import yaml

from .core.rulesroot import rules_root
from fieldkit.core.settings import load_yaml

ROOT = rules_root(Path(__file__).resolve().parents[1])
DATA = "rules/principles.yaml"
DOC = "docs/PRINCIPLES.md"
VISION = "docs/VISION.md"
VB, VE = "<!-- principles: begin (generated from rules/principles.yaml; edit the YAML) -->", "<!-- principles: end -->"
HEAD = ("<!-- generated from rules/principles.yaml by `fieldkit rules build`; edit the YAML, not this file -->\n"
        "# Principles\n\nOne short screen each. Read one offline: `fieldkit rules show TOPIC` (alias `fk rules show TOPIC`).\n")
PROFILE = """# Your own values (G15.38). Personal: stays on this computer, is never published or uploaded.
# Fill in what you want your agents to know; leave the rest empty.
language: ""        # the language replies are written in, for example "Romanian"
devices: []         # your computers, one line each: name, system, RAM, notes
budget:
  money_per_month: ""
  models: ""        # which agent, provider and model to start by default
notes: ""
"""


def load(root=None):
    p = Path(root or ROOT) / DATA
    if not p.is_file():
        return []                                   # a tree without Fieldkit's principles (another project)
    return (load_yaml(p.read_text(encoding="utf-8")) or {}).get("principles", [])


def _entry(p):
    return (f"## {p['id']}: {p['title']}\n\n{p['text'].rstrip()}\n\n"
            f"> Owner, {p['date']}: \"{p['owner_words']}\"\n\n"
            f"For {p['audience']}; scope: {p['scope']}; enforced by: {', '.join(p['enforced_by'])}.\n")


def render_doc(items):
    return HEAD + "\n" + "\n".join(_entry(p) for p in items)


def render_vision_block(items):
    p = next(x for x in items if x["id"] == "improve")
    return (f"{VB}\n### Improve it, and push back (owner, {p['date']})\n\n{p['text'].rstrip()}\n\n"
            f"> \"{p['owner_words']}\"\n\nAll principles: [PRINCIPLES.md](PRINCIPLES.md).\n{VE}")


def _vision_with(text, items):
    block = render_vision_block(items)
    if VB in text and VE in text:
        return text.split(VB, 1)[0] + block + text.split(VE, 1)[1]
    return text


def build(root=None):
    """Write docs/PRINCIPLES.md and the VISION block. -> "same" | "written"."""
    root, items, out = Path(root or ROOT), load(root), "same"
    if not (root / VISION).is_file():
        return out                              # a tree without Fieldkit's docs (another project, a rules/ copy)
    doc = root / DOC
    if not doc.is_file() or doc.read_text(encoding="utf-8").replace("\r\n", "\n") != render_doc(items):
        doc.write_bytes(render_doc(items).encode("utf-8"))
        out = "written"
    v = root / VISION
    cur = v.read_text(encoding="utf-8").replace("\r\n", "\n")
    new = _vision_with(cur, items)
    if new != cur:
        v.write_bytes(new.encode("utf-8"))
        out = "written"
    return out


def install_copy(home=None, root=None):
    """Write ~/.fieldkit/PRINCIPLES.md so an install (or an agent with no repo) reads the principles offline. -> "same"|"written"|"none"."""
    items = load(root)
    if not items:
        return "none"
    dst = Path(home or Path.home()) / ".fieldkit" / "PRINCIPLES.md"
    text = render_doc(items)
    if dst.is_file() and dst.read_text(encoding="utf-8").replace("\r\n", "\n") == text:
        return "same"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(text.encode("utf-8"))
    return "written"


def installed_drift(home=None, root=None, agent_files=()):
    """-> [problem]: an install whose principles are not the ones the YAML generates (G15.38: every agent file and
    every install comes from ONE source). Only checked where an agent rules file exists (the install ran here)."""
    items = load(root)
    if not items or not any(Path(f).is_file() for f in agent_files):
        return []
    dst = Path(home or Path.home()) / ".fieldkit" / "PRINCIPLES.md"
    if not dst.is_file():
        return [f"{dst} is missing (fieldkit rules install writes it)"]
    if dst.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n") != render_doc(items):
        return [f"{dst} is not what {DATA} generates (fieldkit rules install rewrites it)"]
    return []


def drift(root=None):
    """-> [problem]: a generated part that is not what the YAML gives, or a malformed entry."""
    root, items, bad = Path(root or ROOT), load(root), []
    need = ("id", "title", "text", "owner_words", "date", "audience", "scope", "enforced_by")
    for p in items:
        for k in need:
            if not p.get(k):
                bad.append(f"principle {p.get('id', '?')}: no `{k}`")
    ids = [p.get("id") for p in items]
    if len(ids) != len(set(ids)):
        bad.append("two principles share an id")
    if bad:
        return bad                              # a malformed entry cannot be rendered; say what is wrong first
    if not (root / VISION).is_file():
        return bad + ([f"{VISION} is missing"] if root.resolve() == ROOT.resolve() else [])
    doc = root / DOC
    if not doc.is_file() or doc.read_text(encoding="utf-8").replace("\r\n", "\n") != render_doc(items):
        bad.append(f"{DOC} is not what {DATA} generates (fieldkit rules build writes it)")
    v = (root / VISION).read_text(encoding="utf-8").replace("\r\n", "\n")
    if VB not in v or _vision_with(v, items) != v:
        bad.append(f"the principles block of {VISION} is missing or not what {DATA} generates (fieldkit rules build)")
    return bad + profile_leaks(root)


def profile_values(home=None):
    """-> the personal strings (4+ characters) in ~/.fieldkit/profile.yaml: language, devices, budget, notes."""
    p = Path(home or Path.home()) / ".fieldkit" / "profile.yaml"
    if not p.is_file():
        return []
    try:
        data = load_yaml(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return []
    out = []

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)
        elif isinstance(x, str) and len(x.strip()) >= 4:
            out.append(x.strip())
    walk(data)
    return out


def profile_leaks(root=None, home=None):
    """-> [problem]: a personal profile value found in a shared file (the principles data, its docs, the core)."""
    root, bad = Path(root or ROOT), []
    vals = profile_values(home)
    for rel in (DATA, DOC, VISION, "rules/CORE.md"):
        f = root / rel
        if f.is_file():
            t = f.read_text(encoding="utf-8", errors="replace")
            bad += [f"{rel} holds a personal profile value ({v[:20]!r}); personal values stay in ~/.fieldkit/profile.yaml"
                    for v in vals if v in t]
    return bad


def main(argv):
    if argv[:2] == ["profile", "--check"]:
        bad = profile_leaks()
        print("\n".join(bad) if bad else "profile: no personal value in a shared file")
        print("NEXT: " + ("move the value out of the shared file" if bad else "nothing"))
        return 3 if bad else 0
    if argv[:1] == ["profile"]:
        p = Path.home() / ".fieldkit" / "profile.yaml"
        if p.is_file():
            print(f"{p}: already there, left as it is\nNEXT: edit it")
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(PROFILE, encoding="utf-8")
            print(f"{p}: empty template written (personal, never published)\nNEXT: fill in what you want")
        return 0
    items, topic = load(), (argv[1] if len(argv) > 1 else "")
    if not topic:
        print("\n".join(f"{p['id']:<14} {p['title']}" for p in items) + "\nNEXT: fieldkit rules show TOPIC")
        return 0
    hit = [p for p in items if p["id"] == topic.lower()] or [p for p in items if topic.lower() in p["id"] + p["title"].lower()]
    if not hit:
        print(f"no topic {topic!r}\nNEXT: fieldkit rules show")
        return 1
    print(_entry(hit[0]) + "NEXT: nothing")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
