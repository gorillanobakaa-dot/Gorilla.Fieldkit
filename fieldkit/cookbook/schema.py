"""One cookbook form for every project (plan P53 Stage C, row C1; owner 2026-12-08: "all cookbooks become YAML files
in Fieldkit, and every future project uses the same form").

A cookbook is `projects/<id>/cookbook.yaml`: procedures made of steps. The step is the Firefox step
(`fieldkit/firefox/cookbook.yaml`: id, does, run) with the check of `fieldkit/method/workflows/` made a command, so
`fieldkit cookbook done` can run it. Nothing else is a step:

    schema: 1
    project: gorilla-opencode            # equals the folder name
    params: {v: "the new upstream version, e.g. 0.1.40"}     # every {name} a run or check uses
    programs: {go: "the Go toolchain (go.dev)"}              # every first word of a command that is not fieldkit
    procedures:
      - id: release
        title: "Release a new version"
        steps:
          - id: R1
            does: "One sentence: what this step does."
            run: "fieldkit emerge run gorilla-opencode --mode release"
            check: "fieldkit emerge status gorilla-opencode"   # exit 0 = the step is done
            systems: [linux, windows, macos]
            next: R2                     # the id of the next step, or null after the last one
            enforced_by: [gate:release-gate]   # what makes it happen: hook:NAME, loop:NAME, gate:NAME, ci:TEST,
                                         # gap:ROW (plan row that builds it) or [{none: "a person at a screen"}]

A step that every product does the same way is called, not copied (shared.yaml, shared.py):

          - {id: R2, uses: github/publish, with: {tag: "v{v}"}, next: null}

A procedure may also carry what the write door records (fieldkit/cookbook/door.py):

        proven: {date: "2026-12-23", evidence: "https://..."}   # the last time somebody saw it work, and where
        deprecated: "why nobody should use it"                # still readable; `cookbook next` refuses it

problems(doc) -> the list of what is wrong ([] = sound). A step with no command or no check is refused, and so is a
step that cannot be reached from the first, a loop, a {name} with no param, or a program nobody declared. With
`commands=True` every fieldkit command must exist in the live command tree (fieldkit/core/cmdtree.json)."""
import datetime
import re
import shlex
from pathlib import Path

import yaml
from fieldkit.core.settings import load_yaml

SYSTEMS = {"linux", "windows", "macos"}
STEP_KEYS = ("id", "does", "run", "check", "systems", "next", "enforced_by")   # enforced_by: what enforces the step (G15.4)
OPTIONAL_STEP_KEYS = ("offline", "say", "shared")   # offline: {device, probe, note, brief} - the step may be skipped ONLY when probe fails (G8.8)
SAY_LANGS = ("es", "it", "pt", "ro")   # say: {es:, it:, pt:, ro:} = the step's `does` in the person's language (G17.50): all four or none
WORDS = Path(__file__).with_name("cookbook_words.yaml")
OFFLINE_KEYS = ("device", "probe", "note", "brief")
KINDS = ("hook", "loop", "gate", "ci", "gap")      # gap:ROW = not enforced yet; the plan row that builds it (G15.4)
PARAM = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


_LOADED = {}          # path -> (size, mtime_ns, parsed): a cookbook is parsed once until it changes


def duplicate_keys(text):
    """-> ["line N: KEY"] for every key written twice in one mapping: YAML keeps the last one and says nothing."""
    out, todo = [], [yaml.compose(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))]
    while todo:
        n = todo.pop()
        if isinstance(n, yaml.MappingNode):
            seen = set()
            for k, v in n.value:
                if k.value in seen and isinstance(k, yaml.ScalarNode):
                    out.append(f"line {k.start_mark.line + 1}: {k.value}")
                seen.add(k.value if isinstance(k, yaml.ScalarNode) else id(k))
                todo.append(v)
        elif isinstance(n, yaml.SequenceNode):
            todo += n.value
    return sorted(out)


def load(path):
    """-> the cookbook dict with its shared steps in full (shared.py), or {"_error": why} when the file is not YAML."""
    from . import shared
    return shared.expand(read(path))


def read(path):
    """-> the file as it is written, parsed once until it changes."""
    import copy
    try:
        p = Path(path)
        st = p.stat()
        from .. import filesig
        key = filesig.sig(p)                          # G18.27
        hit = _LOADED.get(str(p))
        if hit and hit[0] == key:
            d = copy.deepcopy(hit[1])
        else:
            d = load_yaml(p.read_text(encoding="utf-8")) or {}
            from ..core import filecache
            if filecache.settled(st):
                _LOADED[str(p)] = (key, copy.deepcopy(d))
    except (OSError, yaml.YAMLError) as e:
        return {"_error": f"not readable YAML: {e}"}
    return d if isinstance(d, dict) else {"_error": "the top level must be a mapping"}


def program(cmd):
    """-> the program a command starts: 'fieldkit' for fieldkit/python -m fieldkit, else its first word. A cookbook
    writes the long form (an `fk` short name is for people; models read the full command)."""
    try:
        words = shlex.split(cmd)
    except ValueError:
        words = cmd.split()
    if not words:
        return ""
    if words[0] in ("fieldkit", "fieldkit.exe"):
        return "fieldkit"
    if len(words) > 2 and words[0] in ("python", "python3", "py") and words[1:3] == ["-m", "fieldkit"]:
        return "fieldkit"
    return words[0]


def _one_line(v):
    return isinstance(v, str) and v.strip() and "\n" not in v.strip()


BARE = re.compile(r"^[A-Z][A-Z0-9]*(?:[_-][A-Z0-9]+)*$")


def bare_placeholders(cmd):
    """-> the all-capital words of a command (PR, VERSION) that stand where a value goes: --set cannot fill them."""
    try:
        words = shlex.split(PARAM.sub("X", cmd), posix=False)
    except ValueError:
        return []
    return [w for w in words[1:] if len(w) > 1 and BARE.match(w)]


def enforcement_problems(where, eb):
    """-> the shape problems of one enforced_by (names are checked against the repo by the cookbook audit)."""
    if not isinstance(eb, list) or not eb:
        return [f"{where}: enforced_by must be a non-empty list (hook:NAME, loop:NAME, gate:NAME, ci:TEST, gap:ROW, "
                f"or [{{none: REASON}}]): a step nothing enforces may not exist"]
    out = []
    for e in eb:
        if isinstance(e, dict):
            if list(e) != ["none"] or not _one_line(e["none"]):
                out.append(f"{where}: enforced_by {e!r}: write {{none: REASON}} with one line of why a person does it")
        elif not isinstance(e, str) or e.split(":", 1)[0] not in KINDS or not e.partition(":")[2].strip():
            out.append(f"{where}: enforced_by {e!r} must be KIND:NAME with KIND one of {', '.join(KINDS)}")
    if len(eb) > 1 and any(isinstance(e, dict) for e in eb):
        out.append(f"{where}: enforced_by none: stands alone; a step is either done by a person at a screen or enforced")
    return out


def _proven(v):
    try:
        datetime.date.fromisoformat(str(v["date"]))
        return bool(_one_line(v["evidence"]))
    except (KeyError, TypeError, ValueError):
        return False


def _recorded_problems(pid, p):
    """What the write door records about a procedure, when it is there at all."""
    out = []
    if "deprecated" in p and not _one_line(p["deprecated"]):
        out.append(f"procedure {pid}: deprecated needs one line saying why")
    if "proven" in p and not _proven(p["proven"]):
        out.append(f"procedure {pid}: proven wants date (2026-12-31) and evidence (one line)")
    return out


def _optional_problems(where, s):
    o, y = s.get("offline"), s.get("say")
    bad_offline = "offline" in s and (not isinstance(o, dict) or any(not _one_line(o.get(k)) for k in OFFLINE_KEYS) or set(o) - set(OFFLINE_KEYS))
    return ([f"{where}: offline must give {', '.join(OFFLINE_KEYS)}, each one line"] * bool(bad_offline)
            + [f"{where}: say must give {', '.join(SAY_LANGS)} (all four), each one line"] * bool(_bad_say(s)))


def _bad_say(s):
    y = s.get("say")
    return "say" in s and (not isinstance(y, dict) or set(y) != set(SAY_LANGS) or any(not _one_line(y[k]) for k in y))


def _no_step(where, s):
    if not isinstance(s, dict):
        return [f"{where}: a step must be a mapping"]
    if "uses" in s:                                  # a sound call was replaced by its full step when the file was read
        from . import shared
        return shared.problems(where, s)
    return []


def _step_problems(where, s, params, programs):
    out = []
    if wrong := _no_step(where, s):
        return wrong
    for k in STEP_KEYS:
        if k not in s:
            out.append(f"{where}: missing {k}" + (" (a step names the ONE command that does it)" if k == "run" else
                                                  " (a step names the ONE command that proves it)" if k == "check"
                                                  else " (null after the last step)" if k == "next" else ""))
    for k in s:
        if k not in STEP_KEYS and k not in OPTIONAL_STEP_KEYS:
            out.append(f"{where}: unknown field {k} (a step has only {', '.join(STEP_KEYS + OPTIONAL_STEP_KEYS)})")
    if "enforced_by" in s:
        out += enforcement_problems(where, s["enforced_by"])
    out += _optional_problems(where, s)
    for k in ("run", "check"):
        if k in s and not _one_line(s[k]):
            out.append(f"{where}: {k} must be one command on one line")
    if "does" in s:
        d = s["does"]
        if not _one_line(d) or re.search(r"[.!?]\s+\S", d.strip().rstrip(".")):
            out.append(f"{where}: does must be one sentence on one line")
    if "systems" in s:
        sy = s["systems"]
        if not isinstance(sy, list) or not sy:
            out.append(f"{where}: systems must be a non-empty list")
        else:
            out += [f"{where}: unknown system {x} (one of {', '.join(sorted(SYSTEMS))})" for x in sy if x not in SYSTEMS]
    for k in ("run", "check"):
        if not _one_line(s.get(k)):
            continue
        for name in PARAM.findall(s[k]):
            if name not in params:
                out.append(f"{where}: {k} uses {{{name}}}, which params does not declare")
        for w in bare_placeholders(s[k]):
            out.append(f"{where}: {k} has the bare word {w!r} where a value goes; write {{name}}, declare it in params, "
                       f"and give it with --set name=...")
        prog = program(s[k])
        if prog != "fieldkit" and prog not in programs:
            out.append(f"{where}: {k} starts {prog!r}, which programs does not declare (say where it comes from)")
    return out


def problems(doc, project=None, commands=False, tree=None):
    """-> every problem of one cookbook dict. project: the folder name it must carry."""
    if "_error" in doc:
        return [doc["_error"]]
    out = []
    if doc.get("schema") != 1:
        out.append("schema must be 1")
    if project is not None and doc.get("project") != project:
        out.append(f"project {doc.get('project')!r} must equal its folder name {project!r}")
    params = doc.get("params") or {}
    programs = doc.get("programs") or {}
    if not isinstance(params, dict) or not isinstance(programs, dict):
        return out + ["params and programs must be mappings (name: what it is)"]
    for name, why in programs.items():
        if not _one_line(why):
            out.append(f"programs: {name} needs one line saying where it comes from")
    procs = doc.get("procedures")
    if not isinstance(procs, list) or not procs:
        return out + ["procedures must be a non-empty list"]
    seen = set()
    used = set()
    for i, p in enumerate(procs):
        if not isinstance(p, dict):
            out.append(f"procedure #{i + 1}: must be a mapping")
            continue
        pid = p.get("id") or f"#{i + 1}"
        if not p.get("id"):
            out.append(f"procedure {pid}: missing id")
        if pid in seen:
            out.append(f"procedure {pid}: duplicate id")
        seen.add(pid)
        if not _one_line(p.get("title")):
            out.append(f"procedure {pid}: missing title")
        out += _recorded_problems(pid, p)
        steps = p.get("steps")
        if not isinstance(steps, list) or not steps:
            out.append(f"procedure {pid}: steps must be a non-empty list")
            continue
        ids = []
        for j, s in enumerate(steps):
            sid = s.get("id") if isinstance(s, dict) else None
            out += _step_problems(f"{pid}/{sid or '#' + str(j + 1)}", s, params, programs)
            if sid in ids:
                out.append(f"{pid}/{sid}: duplicate step id")
            ids.append(sid)
            for k in ("run", "check"):
                if isinstance(s, dict) and _one_line(s.get(k)):
                    used.update(PARAM.findall(s[k]))
        by = {s.get("id"): s for s in steps if isinstance(s, dict)}
        for sid, s in by.items():
            nxt = s.get("next")
            if nxt is not None and nxt not in by:
                out.append(f"{pid}/{sid}: next {nxt!r} is not a step of this procedure")
        # one chain from the first step: every step reached once, the last one ends it (no loop, no orphan)
        chain, cur = [], steps[0].get("id") if isinstance(steps[0], dict) else None
        while cur in by and cur not in chain:
            chain.append(cur)
            cur = by[cur].get("next")
        if cur is not None and cur in chain:
            out.append(f"{pid}: the steps loop back to {cur}")
        for sid in by:
            if sid not in chain:
                out.append(f"{pid}/{sid}: not reached from the first step")
    for name in params:
        if name not in used:
            out.append(f"params: {name} is declared but no step uses it")
    if commands:
        out += command_problems(doc, tree)
    return out


def command_problems(doc, tree=None):
    """-> every fieldkit command in a run or check that the live command tree does not know."""
    from ..core import cmdtree
    t = tree or cmdtree.tree()
    out = []
    for p in doc.get("procedures") or []:
        for s in (p.get("steps") or []) if isinstance(p, dict) else []:
            for k in ("run", "check"):
                cmd = s.get(k) if isinstance(s, dict) else None
                if not _one_line(cmd) or program(cmd) != "fieldkit":
                    continue
                words = shlex.split(PARAM.sub("X", cmd))
                argv = words[3:] if words[0].startswith("python") else words[1:]
                f = cmdtree.check_argv(argv, t, True)
                if not f:
                    for prob in cmdtree.args_check(argv):
                        if "takes at most" in prob:
                            out.append(f"{p.get('id')}/{s.get('id')}: {k} `{cmd}`: {prob}")
                if f:
                    near = ", ".join(f.get("suggest") or []) or "-"
                    out.append(f"{p.get('id')}/{s.get('id')}: {k} `{cmd}`: unknown {f['kind']} {f['word']!r} after "
                               f"`{f['at']}` (closest: {near})")
    return out


def fill(cmd, values):
    """-> cmd with every {name} replaced from values; raises KeyError naming the first one missing."""
    def one(m):
        if m.group(1) not in values:
            raise KeyError(m.group(1))
        return str(values[m.group(1)])
    return PARAM.sub(one, cmd)


def procedure(doc, pid):
    for p in doc.get("procedures") or []:
        if isinstance(p, dict) and p.get("id") == pid:
            return p
    return None


def step(proc, sid):
    for s in proc.get("steps") or []:
        if s.get("id") == sid:
            return s
    return None


def w(lang, key, en, **kw):
    """One fixed sentence in the person's language. English is the literal `en` and reads no table."""
    if lang == "en":
        return en.format(**kw)
    from fieldkit.core import uilang
    return uilang.say(WORDS, key, lang, **kw)


def said(s, lang):
    """The step's `does` in the person's language (its `say` block), else the English."""
    return (s.get("say") or {}).get(lang) or s.get("does")


def _start(doc, p, lang="en"):
    if p.get("deprecated"):
        return w(lang, "deprecated", "Do not use it any more: {why}", why=p["deprecated"])
    return w(lang, "start", "Start: `fieldkit cookbook next {project} {pid}`", project=doc.get("project"), pid=p.get("id"))


def text(doc, name=None, lang="en"):
    """-> the cookbook in words for people (Markdown), generated from the YAML: never typed by hand."""
    project = doc.get("project")
    L = ["# " + w(lang, "title", "{name}: cookbook", name=name or project), "",
         w(lang, "generated", "Generated by `fieldkit cookbook text {project}` from `projects/{project}/cookbook.yaml`."
           " Change the YAML, not this text.", project=project), ""]
    if doc.get("params"):
        L += [w(lang, "values", "Values you give with `--set NAME=VALUE`:"), ""] + [f"- `{k}`: {v}" for k, v in doc["params"].items()] + [""]
    run, done = w(lang, "run", "Run"), w(lang, "done_when", "Done when this exits 0")
    nxt, enf = w(lang, "next", "Next"), w(lang, "enforced", "Enforced by")
    over = w(lang, "finished_proc", "the procedure is finished")
    for p in doc.get("procedures") or []:
        L += [f"## {p.get('title')} (`{p.get('id')}`)", "", _start(doc, p, lang), ""]
        for n, s in enumerate(p.get("steps") or [], 1):
            who = [e if isinstance(e, str) else w(lang, "person", "a person ({why})", why=e["none"]) for e in s.get("enforced_by") or []]
            L += [f"{n}. **{s.get('id')}** ({', '.join(s.get('systems') or [])}): {said(s, lang)}",
                  f"   - {run}: `{s.get('run')}`", f"   - {done}: `{s.get('check')}`",
                  f"   - {nxt}: {s.get('next') or over}", f"   - {enf}: " + ", ".join(who)]
        L.append("")
    if doc.get("programs"):
        L += ["## " + w(lang, "programs", "Programs that are not Fieldkit"), ""] + [f"- `{k}`: {v}" for k, v in doc["programs"].items()] + [""]
    return "\n".join(L)


def look_problems(look) -> list:
    """The optional `look:` block of a project.yaml (G17.32): icon_description (path to a markdown file), colours, must,
    palettes (product: colours), icon_fallback (path to an offline picture script). -> problems; [] = sound."""
    if look in (None, {}):
        return []
    if not isinstance(look, dict):
        return ["look must be a mapping (icon_description, colours, must)"]
    out = [f"look: unknown key {k}" for k in look if k not in ("icon_description", "colours", "must", "palettes", "icon_fallback")]
    for k in ("icon_description", "icon_fallback"):
        if look.get(k) is not None and not isinstance(look[k], str):
            out.append(f"look.{k} must be a path")
    for k in ("colours", "must"):
        if look.get(k) is not None and not isinstance(look[k], list):
            out.append(f"look.{k} must be a list")
    pals = look.get("palettes")
    if pals is not None and not isinstance(pals, dict):
        out.append("look.palettes must be a mapping (product: colours)")
    elif pals:
        for name, flames in pals.items():
            if not isinstance(name, str) or not name.strip() or name.strip().lower() in ("flames", "colours", "palette"):
                out.append(f"look.palettes key {name!r} must be a product name (for example Gorilla OpenCode)")
            if not isinstance(flames, list) or not flames:
                out.append(f"look.palettes {name!r} must be a list of colours")
    return out
