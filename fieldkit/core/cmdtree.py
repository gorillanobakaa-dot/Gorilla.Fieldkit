"""The command tree of the live argparse parsers, and `fieldkit cmd check`: no command reaches a person, a file or a
shell unless it exists (plan P9, owner 2026-11-12).

Incident: a sudoers line for `python -m fieldkit leakgate *` was handed to the owner; the verb does not exist (the real
one is `fieldkit build-harness leakgate TASK`), the owner ran it, the job stopped. The source of truth is the LIVE
argparse tree, never a hand list:

  generate()        walk cli.build_parser() and every sub-main's own parser -> a JSON tree (fieldkit/core/cmdtree.json)
  tree()            the committed JSON (loaded in a few ms; no argparse, no imports of the verbs)
  find(text)        every fieldkit invocation in a text: `fieldkit X`, `python -m fieldkit X`, `.venv/bin/python -m
                    fieldkit X`, `fieldkit.exe X`, inside sudoers / bash -c / PowerShell / heredoc / markdown lines
  check(text)       -> findings, each unknown verb, sub-verb or flag with the closest real command
  python -m fieldkit.core.cmdtree write   regenerate the JSON (the test `test_cmdtree` fails when it is stale)
  fieldkit cmd check TEXT | --file F        exit 3 on any unknown

Node shape: {"v": {verb: node}, "f": {flag: takes_value 0|1}, "c": [choices of the first positional], "open": true
when the parser takes a free-form rest (REMAINDER) or has no argparse parser we can read: nothing under it is judged}.
"""
import contextlib
import difflib
import io
import json
import os
import re
import sys
from pathlib import Path

TREE_FILE = Path(__file__).with_name("cmdtree.json")
_CACHE = {}


# -- generation (needs argparse and imports every verb's module; run by the test and by --write only) -----------------

class _Captured(Exception):
    def __init__(self, parser):
        super().__init__("captured")
        self.parser = parser


def _walk(p):
    import argparse
    node = {"v": {}, "f": {}, "c": [], "open": False}
    first = True
    for a in p._actions:
        if isinstance(a, argparse._SubParsersAction):
            for name, sp in a.choices.items():
                node["v"][name] = _walk(sp)
            first = False
            continue
        if a.option_strings:
            takes = 0 if a.nargs == 0 else 1
            for o in a.option_strings:
                node["f"][o] = takes
            continue
        if a.nargs in (argparse.REMAINDER, argparse.PARSER):
            node["open"] = True
        elif first and a.choices:
            node["c"] = sorted(str(c) for c in a.choices)
        first = False
    return node


def _capture(argv):
    """The first parser a sub-main builds and parses with `argv`, or None. Nothing is run past the parse, and a command
    that reads its words by hand stops at the first program it would start (`onestart` started nine, 7.7 s a build)."""
    import argparse
    import subprocess
    import threading
    from .. import cli
    from . import crossos
    real = {n: getattr(argparse.ArgumentParser, n) for n in ("parse_args", "parse_known_args")}

    def grab(self, *a, **k):
        raise _Captured(self)

    argparse.ArgumentParser.parse_args = grab
    argparse.ArgumentParser.parse_known_args = grab
    real_start, mine = subprocess.Popen.__init__, threading.get_ident()

    def refuse(self, *a, **k):
        if threading.get_ident() != mine:                       # the gates of a push run side by side in one process
            return real_start(self, *a, **k)
        raise _Captured(None)

    subprocess.Popen.__init__ = refuse
    old_handle = crossos.handle
    crossos.handle = lambda args, main, say=None, err=None: None
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                cli.main(list(argv))
            except _Captured as c:
                return c.parser
            except BaseException:  # noqa: BLE001  SystemExit from a manual --help, any error: no parser to read
                return None
    finally:
        argparse.ArgumentParser.parse_args = real["parse_args"]
        argparse.ArgumentParser.parse_known_args = real["parse_known_args"]
        subprocess.Popen.__init__ = real_start
        crossos.handle = old_handle
    return None


def _merge(into, other):
    into["f"].update(other["f"])
    for k, v in other["v"].items():
        into["v"][k] = v
    if other["c"] and not into["c"]:
        into["c"] = other["c"]
    into["open"] = other["open"] and not other["v"]


@contextlib.contextmanager
def _fast_parser(cli):
    """Build the big top-level parser once, not once per verb (102 builds, ~35 s: gates timed out, 2026-12-16), and
    stop argparse asking the console its width 73,000 times (COLUMNS set: no system call)."""
    real, built = cli.build_parser, []
    old_cols = os.environ.get("COLUMNS")

    def once():
        if not built:
            built.append(real())
        return built[0]

    cli.build_parser = once
    os.environ.setdefault("COLUMNS", "200")
    try:
        yield once
    finally:
        cli.build_parser = real
        if old_cols is None:
            os.environ.pop("COLUMNS", None)

def generate():
    """-> the tree: every top-level verb of cli.build_parser(), deepened by the parser its own main builds."""
    from .. import cli
    from fieldkit.core.settings import load_yaml
    with _fast_parser(cli) as build:
        root = _generate(cli, build())
    for name in load_yaml(ARGS_FILE.read_text(encoding="utf-8")).get("free_words") or []:
        root["v"][name]["open"] = True
    return root

def _generate(cli, top):
    sub = next(a for a in top._actions if a.dest == "cmd")
    root = {"v": {}, "f": {"--json": 0, "--version": 0, "-h": 0, "--help": 0}, "c": [], "open": False}
    from fieldkit.core.settings import load_yaml
    routes = set((load_yaml(ARGS_FILE.read_text(encoding="utf-8")) or {}).get("routes") or [])
    for name, sp in sorted(sub.choices.items()):
        node = _walk(sp)
        node["f"].update({"-h": 0, "--help": 0})
        cap = None if sp.get_default("_external_parser") else _capture([name, "--help"])
        if cap is not None and cap.prog != top.prog:
            deep = _walk(cap)
            _merge(node, deep) if (deep["v"] or deep["f"] or deep["c"] or not deep["open"]) else None
            node["open"] = deep["open"] and not deep["v"] and not deep["c"]
        elif node["open"]:
            node["open"] = True
        if name in routes:
            _deepen(node, name, cap, top)
        root["v"][name] = node
    return root


def _deepen(node, name, cap, top):
    """A verb that hands a sub-verb to that sub-verb's own parser (`plan master`, cmdargs.yaml routes): the sub-verb
    becomes a node of its own, so its choices are judged (G18.7: `fk master lefft` passed). Only the listed verbs:
    deepening every choice doubled the generation time (716 more parses, 15 s)."""
    for ch in node["c"]:
        sub = _capture([name, ch, "--help"])
        if sub is not None and sub.prog not in (top.prog, getattr(cap, "prog", None)):
            node["v"][ch] = _walk(sub)
            node["v"][ch]["f"].update({"-h": 0, "--help": 0})


def render(t):
    return json.dumps(t, indent=1, sort_keys=True, ensure_ascii=True) + "\n"


def write():
    TREE_FILE.write_text(render(generate()), encoding="utf-8", newline="\n")
    return TREE_FILE


# -- the check (JSON only: no argparse, no verb imports) -----------------------------------------------------------------

def tree(path=None):
    p = Path(path) if path else TREE_FILE
    key = str(p)
    if key not in _CACHE:
        if not path and not p.is_file():              # built, not committed (G4)
            from . import generated
            generated.ensure()
        _CACHE[key] = json.loads(p.read_text(encoding="utf-8"))
    return _CACHE[key]


#  fieldkit as a program: optionally a path (either slash) and .exe, or `python -m fieldkit`
_PREFIX = r"(?:-m\s+fieldkit|(?:[\w.~$%{}:\\/-]*[\\/])?fieldkit(?:\.exe)?)"
_INV = re.compile(r"(?<![\w.\\/-])(?P<prog>" + _PREFIX + r")(?P<q>['\"]?)(?=\s|$|['\"`)])(?P<rest>[^\n]*)")
#  a bare `fieldkit` (no path, no python -m) is a command only at a command position: line start, `$ `, sudo, an
#  operator, `bash -c '`, a backtick or a NOPASSWD: list; never inside prose ("the fieldkit tools")
_BARE_OK = re.compile(r"(?:^|[;&|(`'\"]|\$\(|\bsudo(?:\s+-\S+)*|\bNOPASSWD:|\bNEXT:|\bdo|\bthen|\belse|[$#>]|&&|\|\|)\s*$",
                      re.I)
_BARE_STRICT = re.compile(r"(?:[;&|(`'\"]|\$\(|\bsudo(?:\s+-\S+)*|\bNOPASSWD:|\bNEXT:|\bdo|\bthen|\belse|[$#>]|&&|\|\|)\s*$",
                          re.I)
_STOP = re.compile(r"\s*(?:;|&&|\|\||\||&(?!>)|`|\)|\s[12]?>|\s<)")
_PLACEHOLDER = re.compile(r"^(?:[A-Z][A-Z0-9_./-]*|<.*>|\[.*\]|\*|\.\.\.|\$.*|%.*|\{.*\}|.*[*?].*|\d.*|[./~\\].*)$")


_WORD = re.compile(r"\"[^\"]*\"|'[^']*'|\S+")
#  the short launcher as a program: `fk NAME ...` at a command position
_FK = re.compile(r"(?<![\w.\\/-])fk(?:\.exe)?(?=\s|$)(?P<rest>[^\n]*)")


def fk_argv(words):
    """What `fk WORDS` runs, as the words after `fieldkit`: the launcher's own table and slot filling
    (fieldkit/aliases.py), so a check reads a short name the way the launcher does. `fk profile` is `fieldkit models
    profile`, never the verb `fieldkit profile` (2026-12-22: the inbox refused the real start command of a model mode
    by reading it as that other verb). None: the first word has no command behind it."""
    try:
        from .. import aliases
        table, defaults = aliases.load_all()
        name = words[0] if words[0] in table else words[0].lower()
        if name not in table:
            return None
        return aliases.expand(table[name], words[1:], defaults)[0]
    except Exception:  # noqa: BLE001  no table: nothing to say about the name
        return None


def fk_page(word):
    """True when `fk WORD` is the launcher's own page or option (help, man, what, --json): no command to judge."""
    try:
        from .. import aliases
        return word.startswith("-") or word in ("list",) or aliases.known(word) or bool(_PLACEHOLDER.match(word))
    except Exception:  # noqa: BLE001
        return True


def _split(rest):
    """-> (tokens, quoted): the words up to the first unquoted ; && || | & ` ) or redirect; `quoted` are the bodies of
    quoted words (a command inside `inbox add T W "fieldkit doctor"` is judged on its own)."""
    toks, quoted = [], []
    for m in _WORD.finditer(rest):
        w = m.group(0)
        if w[0] in "\"'" and len(w) > 1 and w[-1] == w[0]:
            quoted.append(w[1:-1])
            toks.append(w)
            continue
        cut = re.search(r";|&&|\|\||\||&(?!>)|`|\)|^[12]?[<>]", w)
        if cut:
            if cut.start():
                toks.append(w[:cut.start()])
            break
        toks.append(w)
    out = []
    for t in toks:
        t = t.strip("'\"")
        if t:
            out.append(t)
    return out, quoted


def find(text, strict=False, fk=False):
    """-> [{"line": n, "prog": str, "argv": [tokens after fieldkit]}] for every invocation in `text`. With `fk`, an
    `fk NAME ...` line counts too, as the command its short name runs; a name the launcher does not have is kept with
    "no_name" (the launcher would refuse it)."""
    found = []
    for n, line in enumerate((text or "").splitlines(), 1):
        for m in _FK.finditer(line) if fk else ():
            if not _BARE_OK.search(line[:m.start()]):
                continue
            words, _quoted = _split(m.group("rest"))
            if not words:
                continue
            full = fk_argv(words)
            if full is not None:
                found.append({"line": n, "prog": "fk", "argv": full, "typed": "fk " + " ".join(words)})
            elif not fk_page(words[0]):
                found.append({"line": n, "prog": "fk", "argv": words, "typed": "fk " + " ".join(words), "no_name": True})
        for m in _INV.finditer(line):
            prog = m.group("prog")
            bare = prog in ("fieldkit", "fieldkit.exe")
            if bare and (strict == "module" or not (_BARE_STRICT if strict else _BARE_OK).search(line[:m.start()])):
                continue
            argv, quoted = _split("" if m.group("q") and prog.startswith("-m") else m.group("rest"))
            # a quoted body that is itself a command: its words are not this command's arguments
            argv = [t for t in argv if not any(t == q for q in quoted if _INV.search(q))]
            found.append({"line": n, "prog": prog, "argv": argv})
            for q in quoted:
                for sub in find(q, strict, fk):
                    found.append(dict(sub, line=n))
    return found


def _no_short_name(inv):
    import difflib as _d
    try:
        from .. import aliases
        near = _d.get_close_matches(inv["argv"][0], list(aliases.load_all()[0]), n=3, cutoff=0.6)
    except Exception:  # noqa: BLE001
        near = []
    return {"kind": "short name", "at": "fk", "word": inv["argv"][0], "known": [], "path": [inv["argv"][0]],
            "suggest": ["fk " + x for x in near], "line": inv["line"], "command": inv["typed"]}


def _paths(node, prefix=()):
    for k, v in sorted(node["v"].items()):
        yield prefix + (k,)
        yield from _paths(v, prefix + (k,))
    for c in node.get("c", []):
        if c not in node["v"]:
            yield prefix + (c,)


def suggest(path, t=None):
    """The closest real commands for an unknown `path` (a list of words): the same last word under another verb first,
    then the nearest names. -> ["fieldkit build-harness leakgate", ...]"""
    t = t or tree()
    allp = list(_paths(t))
    word = path[-1]
    out = [" ".join(p) for p in allp if p[-1] == word and list(p) != list(path)]
    names = sorted({p[-1] for p in allp})
    for c in difflib.get_close_matches(word, names, n=3, cutoff=0.6):
        out += [" ".join(p) for p in allp if p[-1] == c and len(p) == len(path)][:2]
    seen, res = set(), []
    for s in out:
        if s not in seen and s != " ".join(path):
            seen.add(s)
            res.append("fieldkit " + s)
    return res[:4]


def _flag_known(node, flag):
    name = flag.split("=", 1)[0]
    if name in node["f"]:
        return True
    if name.startswith("--") and len(name) > 2:               # argparse accepts a unique prefix
        return any(f.startswith(name) for f in node["f"])
    return False


def check_argv(argv, t=None, flags=True):
    """-> None when `argv` (the words after `fieldkit`) names real commands, else a finding dict.
    Exactness: the top-level verbs are the complete list (cli.build_parser). Below them the tree is what each verb's
    own parser says, and several verbs also route a few sub-verbs by hand before argparse (`peers link`, `skills
    package`), so a word that is not in the tree is a finding only when a real command is close to it (a typo) or the
    same word is a real command elsewhere. Flags are judged only on a leaf parser (no sub-verbs, no choices)."""
    t = t or tree()
    node, path = t, []
    argv = [x.rstrip(",.:;)\\") if not x.startswith("-") else x.rstrip(",.:;)\\") for x in argv]
    for i, w in enumerate(argv):
        if w == "--":
            return None
        if not w:
            continue
        if node.get("open"):
            return None
        if w.startswith("-"):
            if flags and not node["v"] and not node["c"] and path and not _flag_known(node, w):
                return {"kind": "flag", "at": "fieldkit " + " ".join(path), "word": w,
                        "known": sorted(node["f"])[:12], "suggest": [], "path": path}
            continue
        if i and argv[i - 1].startswith("-") and node["f"].get(argv[i - 1].split("=")[0], 0) and "=" not in argv[i - 1]:
            continue                                                  # the value of the flag before it
        top = not path
        if not re.match(r"^[a-z][a-z0-9-]*$", w) and (top or not _PLACEHOLDER.match(w)):
            return None                                               # not a word of a command (prose, a version)
        if node["v"] and w in node["v"]:
            node = node["v"][w]
            path.append(w)
            continue
        if w in node["c"]:
            return None                                               # a choice with no parser of its own: free rest
        if _PLACEHOLDER.match(w) and (path or re.match(r"^(?:[A-Z]|<.*>|\[.*\]|\*|\.\.\.|\$.*)$", w)):
            return None
        if node["v"] or (node["c"] and w not in node["c"]):
            pool = sorted(node["v"]) or node["c"]
            near = difflib.get_close_matches(w, pool, n=2, cutoff=0.75)
            if top or near:
                return {"kind": "verb" if node["v"] else "choice", "at": "fieldkit " + " ".join(path), "word": w,
                        "known": pool[:12], "suggest": suggest(path + [w], t) if node["v"] or top else
                        ["fieldkit " + " ".join(path + [c]) for c in near], "path": path + [w]}
            return None                                               # probably a hand-routed sub-verb: not judged
        return None                                                   # the first positional of a leaf: free text
    return None


ARGS_FILE = Path(__file__).with_name("cmdargs.yaml")


def args_spec(path=None):
    """-> {"models allow": {...}, ...} from cmdargs.yaml: what each command needs (G10.5)."""
    p = Path(path) if path else ARGS_FILE
    key = "args:" + str(p)
    if key not in _CACHE:
        from fieldkit.core.settings import load_yaml
        _CACHE[key] = (load_yaml(p.read_text(encoding="utf-8")) or {}).get("commands") or {}
    return _CACHE[key]


def _value_problem(kind, value):
    if isinstance(kind, list):
        return None if value in kind else f"`{value}` is not one of {', '.join(map(str, kind))}"
    if kind == "number":
        return None if str(value).isdigit() or _PLACEHOLDER.match(str(value)) else f"`{value}` is not a number"
    if kind == "model":
        from ..lifecycle import modelnames
        if modelnames.resolve(value) is None:
            names = sorted({s for e in modelnames.entries() for s in (e["id"], e["short"], e["family"])})
            return f"`{value}` is not a known model (modelnames.yaml: {', '.join(names)})"
    return None


def args_check(argv, spec=None):
    """-> [problem text] for one command (the words after `fieldkit`): missing positional arguments, a missing required
    flag or flag value, an unknown value (a model no command knows, a word off the list). [] when the command is not in
    cmdargs.yaml or is complete. A placeholder (MODEL, <x>, TEXT) where a value is needed is a problem too: the owner
    would have to type it."""
    spec = args_spec() if spec is None else spec
    words = [str(w) for w in argv]
    best = None
    for key in spec:
        kw = key.split()
        if words[:len(kw)] == kw and (best is None or len(kw) > len(best.split())):
            best = key
    if best is None:
        return []
    s, rest = spec[best] or {}, words[len(best.split()):]
    if any(w in ("-h", "--help") for w in rest):
        return []
    vals = s.get("values") or {}
    takes = set(s.get("flags") or []) | set(s.get("takes") or []) | {k for k in vals if str(k).startswith("-")}
    given, pos, out, i = {}, [], [], 0
    while i < len(rest):
        w = rest[i]
        if w.startswith("-") and len(w) > 1:
            name, eq, v = w.partition("=")
            if eq:
                given[name] = v
            elif name in takes:
                nxt = rest[i + 1] if i + 1 < len(rest) else None
                if nxt is None or (nxt.startswith("-") and len(nxt) > 1):
                    out.append(f"`{name}` needs a value")
                    given[name] = None
                else:
                    given[name] = nxt
                    i += 1
            else:
                given[name] = ""
        else:
            pos.append(w)
        i += 1
    need = int(s.get("args") or 0)
    if len(pos) < need:
        out.append(f"`fieldkit {best}` needs {need} argument(s), got {len(pos)}")
    if "max_args" in s and len(pos) > int(s["max_args"]):
        out.append(f"`fieldkit {best}` takes at most {s['max_args']} argument(s), got {len(pos)}: {' '.join(pos)}")
    for f in s.get("flags") or []:
        if f not in given:
            out.append(f"`fieldkit {best}` needs `{f} VALUE`")
    if s.get("one_of") and not any(f in given for f in s["one_of"]):
        out.append(f"`fieldkit {best}` needs one of {', '.join(s['one_of'])}")
    for k, kind in vals.items():
        v = given.get(k) if str(k).startswith("-") else (pos[int(k)] if int(k) < len(pos) else None)
        if not v:
            continue
        if _PLACEHOLDER.match(v) and re.match(r"^(?:[A-Z][A-Z0-9_]*|<.*>|\[.*\])$", v):
            out.append(f"`{v}` is a placeholder: the owner would have to type the value")
            continue
        prob = _value_problem(kind, v)
        if prob:
            out.append(prob)
    return out


#  a line that says the command does NOT exist is quoting a wrong command on purpose (an incident, a test case)
_NEGATED = re.compile(r"does not exist|doesn't exist|\bnot a (?:real )?command|nonexistent|no such (?:verb|command)|"
                      r"unknown (?:verb|command)|\bwrong:|not registered|documented but|documents `|docstring", re.I)


def code_of(path, text):
    """-> (text, strict): the part of a file that can hold a command. Markdown: fenced blocks and `inline spans`
    (the prose around them says "fieldkit is a set of tools"); anything else: all of it, but a bare `fieldkit` must
    follow a quote, `$`, `NEXT:` or an operator (a docstring line starting "fieldkit does ..." is prose)."""
    if str(path).lower().endswith(".py"):
        return text, "module"                      # source: only `-m fieldkit X` (a generated unit or task line)
    if str(path).lower().endswith((".md", ".markdown")):
        out, fence = [], False
        for line in text.splitlines():
            if line.lstrip().startswith(("```", "~~~")):
                fence = not fence
                out.append("")
            elif fence:
                out.append(line)
            else:
                out.append(" ; ".join(re.findall(r"`([^`\n]+)`", line)))
        return "\n".join(out), False
    return text, True


def check(text, t=None, flags=True, skip_negated=False, strict=False, context=None, fk=False):
    """-> the findings for every fieldkit command in `text` ([] = every one exists). `fk`: short-name lines too."""
    t = t or tree()
    out = []
    lines = (context if context is not None else text or "").splitlines()
    for inv in find(text, strict, fk):
        if skip_negated and _NEGATED.search(lines[inv["line"] - 1]):
            continue
        if inv.get("no_name"):
            out.append(_no_short_name(inv))
            continue
        f = check_argv(inv["argv"], t, flags)
        if f:
            f.update(line=inv["line"], command=("fieldkit " + " ".join(inv["argv"])).strip())
            out.append(f)
    return out


def scan_file(path, flags=False, t=None):
    """-> the findings for one file (code_of decides which part is judged); lines that say a command does not exist
    are skipped."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    body, strict = code_of(path, text)
    return check(body, t, flags=flags, skip_negated=True, strict=strict, context=text)


def describe(f):
    s = f"line {f['line']}: `{f['command']}`: unknown {f['kind']} `{f['word']}` after `{f['at']}`"
    if f.get("suggest"):
        s += "; did you mean: " + " | ".join(f["suggest"])
    elif f.get("known"):
        s += "; known here: " + ", ".join(f["known"][:8])
    return s


_QUOTED = re.compile(r"(?<!-c )(?<!-lc )(?<!-Command )(?<!-command )(\"(?:\\.|[^\"\\])*\"|'[^']*')", re.S)


def _unquoted(command):
    """A shell command with its quoted strings blanked, except what follows `bash -c` / `-Command` (that is a command):
    a commit message or an echo that talks about `fieldkit nosuch` is text, not a call. A blank is a plain word, not
    a quote mark: `grep -rn "x" fieldkit tests` read as `grep -rn "" fieldkit tests` made the folder name look like
    a call after a quote (relapse audit 2026-12-21)."""
    return _QUOTED.sub("__", command)


def _live_verb(word):
    """True when the live argparse parser has this top-level verb (the generated tree can be older than the code after a
    pull; `fieldkit override` was refused as unknown that way, 2026-12-12). Only on the refusal path; fails closed."""
    try:
        from .. import cli
        sub = next(a for a in cli.build_parser()._actions if a.dest == "cmd")
        return word in sub.choices
    except Exception:  # noqa: BLE001
        return False


def _short_name(word):
    try:
        from .. import aliases
        return aliases.known(word)
    except Exception:  # noqa: BLE001
        return False


def verb_refusal(command):
    """The tool router's check (a Bash or PowerShell command): a unique message for the first unknown VERB, else ''.
    Verbs only (never flags), fail open on any error: the router teaches, the hard lines are the safety."""
    try:
        if "fieldkit" not in (command or "").lower():
            return ""
        for f in check(_unquoted(command), flags=False):
            if f["kind"] == "verb":
                if len(f.get("path") or []) == 1 and _live_verb(f["word"]):
                    continue                    # merged after this checkout built its tree: the code is the truth
                if len(f.get("path") or []) == 1 and _short_name(f["word"]):
                    continue                    # `fieldkit what` runs `fk what` (fieldkit/aliases.py fk_only)
                return describe(f)
    except Exception:  # noqa: BLE001
        return ""
    return ""


def tree_stale():
    """-> True when the committed JSON differs from the live parsers (the CI check)."""
    from . import generated
    generated.ensure()
    return TREE_FILE.read_text(encoding="utf-8") != render(generate())


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="fieldkit cmd", description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=["check", "tree", "write", "stale"], help="check TEXT | --file F; tree: print "
                    "the tree; write: regenerate cmdtree.json; stale: exit 3 when cmdtree.json is out of date")
    ap.add_argument("text", nargs="*", help="the text (a command line, a sudoers line, a document)")
    ap.add_argument("--file", "-f", help="read the text from a file ('-' for stdin)")
    ap.add_argument("--no-flags", action="store_true", help="judge verbs only")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    say = (lambda o: print(json.dumps(o, indent=1))) if a.json else None
    if a.action == "write":
        p = write()
        print(f"wrote {p}\nNEXT: commit it")
        return 0
    if a.action == "stale":
        s = tree_stale()
        print("STALE: fieldkit/core/cmdtree.json differs from the live parsers\nNEXT: python -m fieldkit.core.cmdtree "
              "write" if s else "FRESH: cmdtree.json matches the live parsers\nNEXT: none")
        return 3 if s else 0
    if a.action == "tree":
        print(render(tree()), end="")
        return 0
    if a.file:
        text = sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8", errors="replace")
    else:
        text = " ".join(a.text)
    inv = find(text, fk=True)
    fs = check(text, flags=not a.no_flags, fk=True)
    if say:
        say({"ok": not fs, "invocations": len(inv), "findings": fs})
    else:
        for f in fs:
            print("UNKNOWN " + describe(f))
        print(f"{'FAIL' if fs else 'PASS'}: {len(inv)} fieldkit command(s) found, {len(fs)} unknown"
              + ("" if inv else " (none found: nothing was judged)"))
        print("NEXT: " + ("use the real command (see did you mean), then check again" if fs else "none"))
    return 3 if fs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["tree"]))


# -- the commands printed by the code itself (G15.46, owner 2026-12-16: `fk ci main` in a warning was a usage error) ----

_PRINTED = re.compile(r"`((?:fk|fieldkit)\s+[^`\n]+)`|\bNEXT:\s*((?:fk|fieldkit)\s+[^\n\"';|&]+)")


def _py_strings(path):
    """-> [(line, text)] every string constant of a Python file (an f-string part is a {} placeholder)."""
    import ast
    try:
        tree_ = ast.parse(Path(path).read_text(encoding="utf-8", errors="replace"))
    except (SyntaxError, ValueError, OSError):
        return []
    out = []
    for node in ast.walk(tree_):
        if isinstance(node, ast.JoinedStr):
            out.append((node.lineno, "".join(v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "{}"
                                            for v in node.values)))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.append((node.lineno, node.value))
    return out


def printed_problem(command, t=None, aliases=None):
    """-> a problem text, or '' when `command` (what a NEXT:, hint or warning prints: `fk NAME ...` or `fieldkit ...`)
    names a real command that its arguments fit. An `fk NAME` is expanded through the alias table first."""
    words = command.split()
    if not words or words[0] not in ("fk", "fieldkit"):
        return ""
    argv = words[1:]
    if words[0] == "fk":
        if not argv or argv[0].startswith("-") or not re.match(r"^[a-z][a-z0-9-]*$", argv[0]):
            return ""
        if aliases is None:
            from .. import aliases as fkal
            aliases = fkal.load_all()[0]
        from .. import aliases as fkal
        if argv[0] in fkal.MANUAL + fkal.FRONT:
            return ""
        if argv[0] not in aliases:
            return f"`{command}`: no fk name `{argv[0]}` (fk lists every name)"
        argv, missing = fkal.expand(aliases[argv[0]], argv[1:], {})
        if missing:
            return ""
    argv = [a.strip(",.:;)") if not a.startswith("-") else a for a in argv]
    f = check_argv(argv, t, flags=False)
    if f:
        return f"`{command}`: " + describe(dict(f, line=0, command=command)).split(": ", 1)[1]
    bad = [b for b in args_check(argv) if "is not a number" in b]   # a printed hint may stop before its arguments
    return f"`{command}`: {bad[0]}" if bad else ""


def printed_findings(root, t=None):
    """-> ["file:line: problem"] for every command a string in the Python files under `root` prints."""
    t = t or tree()
    from .. import aliases as fkal
    names = fkal.load_all()[0]
    found = []
    for p in sorted(Path(root).rglob("*.py")):
        if "__pycache__" in p.parts or p.name == "cmdtree.py":
            continue
        for line, text in _py_strings(p):
            for m in _PRINTED.finditer(text):
                if _NEGATED.search(text):
                    break
                cmd = (m.group(1) or m.group(2)).strip()
                prob = printed_problem(cmd, t, names)
                if prob:
                    found.append(f"{p}:{line}: {prob}")
    return found


# -- the commands a lesson line tells a reader to run (G11.45; a push gate since 2026-12-22) ---------------------------

_SIG_CMD = re.compile(r"`?\b(?:fieldkit|fk) ([a-z][a-z0-9-]*)")
#: front-door names (`fk NAME`) and prose after the word, not top-level verbs
SIG_NAMES = {"ci-board", "keep", "step"}


def signature_findings(root=None, t=None):
    """-> [(file name, signature id, word)]: every `fieldkit WORD` or `fk WORD` in a signature's fix line whose WORD
    is no command. A fix line that names a command that does not exist sends a reader into a dead end at the moment
    they are already stuck. One reader for the test in CI and for the push gate."""
    from fieldkit.core.settings import load_yaml
    root = Path(root) if root else Path(__file__).resolve().parents[2]
    verbs = (t or tree())["v"]
    bad = []
    for f in sorted((root / "fieldkit" / "build" / "signatures").glob("*.yaml")):
        for s in (load_yaml(f.read_text(encoding="utf-8")) or {}).get("signatures", []):
            bad += [(f.name, s["id"], m.group(1)) for m in _SIG_CMD.finditer(s.get("fix", ""))
                    if m.group(1) not in verbs and m.group(1) not in SIG_NAMES]
    return bad


def signature_gate(root):
    """Preflight gate (2026-12-22: the words "a fieldkit module" in a fix line cost one red run in CI; the check
    reads two files and takes under a second). -> None (pass) or the finding."""
    bad = signature_findings(root)
    if not bad:
        return None
    f, sid, word = bad[0]
    more = f" (and {len(bad) - 1} more)" if len(bad) > 1 else ""
    return (f"{f}, signature {sid}: the fix line has the word `{word}` right after `fieldkit`, and `{word}` is no "
            f"command; a reader would type it{more}. Reword the line so a real command follows, or other words do")


NAMING = ("docs", "rules", "skills", "README.md", "INSTALL.md", "AGENTS.md", "fieldkit")
#: the closed plan table: the plan-rows gate refuses every edit in it, so a command removed later stays named there
FROZEN = "docs/P53-ACTION-PLAN.md"


def naming_files(root):
    """-> the paths a reader or a program takes a command from: the documents, the rules, the skills, the cards and the
    code (its `-m fieldkit X` lines, which start programs). Files not added to git yet count: they are read before the commit that adds them."""
    from .. import proc
    r = proc.run(["git", "ls-files", "-co", "--exclude-standard", *NAMING], cwd=str(root), capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise RuntimeError(f"the files of {root} cannot be listed: {(r.stderr or '').strip()[:200]}")
    return [f for f in r.stdout.splitlines() if f != FROZEN and (f == "fieldkit/desk/tools.yaml"
            or f.endswith(".py" if f.startswith("fieldkit/") else (".md", ".yaml", ".yml", ".py")))]


def named_command_findings(root=None, t=None):
    """-> ["FILE:LINE: what"]: every command those files name that does not exist. One reader for the test and for the
    push gate: 8 of 250 red runs of 2026-12-17..24 were this test, for a check that takes two seconds."""
    root = Path(root) if root else Path(__file__).resolve().parents[2]
    return [f"{f}:{x['line']}: {describe(x)}" for f in naming_files(root) if (root / f).is_file()
            for x in scan_file(root / f, t=t)]


def named_commands_gate(root):
    """Preflight gate: -> None (pass) or the first finding, at the push and not one CI run later."""
    bad = named_command_findings(root)
    if not bad:
        return None
    more = f" (and {len(bad) - 1} more)" if len(bad) > 1 else ""
    return f"{bad[0]}{more}. Name a command that exists, or say it in other words"
