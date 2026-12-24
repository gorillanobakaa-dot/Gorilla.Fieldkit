# Version: 1.0.0 · updated 26-10-23-02-23
"""fk: short, plain-English names for long Fieldkit commands. It always prints the full command before running it.

    fk                          every short name, what it does, and the full command
    fk NAME [values] [more]     say in one line what it does and the full command, then run it; its exit code is fk's
    fk NAME --show              print the full command only
    fk man NAME                 the manual page (also: fk NAME --help, fk manual NAME, fk help NAME), offline
    fk man                      every manual page (also: fk manual, fk help)
    fk --all                    every short name: one for every command, generated from the command tree
    fk --generate | --check     write the generated names | fail when a command has none or they are stale (CI)
    fk --json                   the list as JSON (Gorilla OpenCode reads it to offer the same names as /commands)

Owner, 2026-10-23: "comenzile sunt astronomic de lungi. dureaza mai mult sa le tastezi de mana daca vrei sa lucrezi
manual decat sa faci tu lucrul singur ... alias-uri ca in linux si comenzile sa fie scurte si in limbaj uman. comanda
intreaga va fi afisata ca sa stie user-ul ce face". Names in English: the projects are for everyone.

The names are data: fieldkit/desk/aliases.yaml, plus local/aliases.yaml (git-ignored) for a person's own names and
their defaults, e.g. which Mac. A {placeholder} is filled by the values typed after the name, in order; {name=x} has
a default; a default in local/aliases.yaml covers the rest. A missing value is asked for in words, never guessed.
"""
import difflib
import ast
import json
import re
import shlex
import subprocess
from fieldkit import proc as fkproc
from fieldkit.core import generated, nowindow
from fieldkit import readable
import os
import sys
from pathlib import Path

import yaml
from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "fieldkit" / "desk" / "aliases.yaml"
LOCAL = ROOT / "local" / "aliases.yaml"
MANUAL = ("man", "manual", "help")                 # one command, under the words a person tries
FRONT = ("what", "primer")                         # the front door (fieldkit/front.py)
SLOT = re.compile(r"\{(\w+)(?:=([^}]*))?\}")


_READ = {}                                          # file -> (digest of its bytes, parsed)


def _yaml(path):
    """One file of names, parsed once per process while its bytes are the same, with libyaml where it is built in.
    Every `fieldkit NAME` call parsed 159 KB of names in pure Python (0.25 s on a fast laptop), and one build of the
    command tree parsed them 85 times, 60 of its 70 s (2026-12-23). The key is the content, never the file's time: two
    writes in one clock tick are two contents. The caller gets a copy, so a changed entry never reaches the next reader."""
    import copy
    import hashlib
    raw = Path(path).read_bytes()
    key = hashlib.blake2b(raw, digest_size=16).digest()
    hit = _READ.get(str(path))
    if hit is None or hit[0] != key:
        hit = _READ[str(path)] = (key, load_yaml(raw) or {})
    return copy.deepcopy(hit[1])


def load(public=PUBLIC, local=LOCAL):
    """-> (aliases, defaults). A local alias of the same name wins."""
    pub = _yaml(public)
    loc = _yaml(local) if Path(local).is_file() else {}
    aliases = dict(pub.get("aliases") or {})
    aliases.update(loc.get("aliases") or {})
    return aliases, dict(loc.get("defaults") or {})


GENERATED = ROOT / "fieldkit" / "desk" / "aliases_generated.yaml"
TREE = ROOT / "fieldkit" / "core" / "cmdtree.json"


def load_all(public=PUBLIC, local=LOCAL, generated=GENERATED):
    """-> (aliases, defaults): the names generated from the command tree, under the hand-written ones, under local."""
    aliases, defaults = load(public, local)
    gen = {}
    if Path(generated).is_file():
        gen = _yaml(generated).get("aliases") or {}
    return {**gen, **aliases}, defaults


def known(word):
    """True when WORD is a short name `fk` runs (fk what, fk master, fk progress ...)."""
    w = (word or "").lower()
    return w in MANUAL or w in FRONT or w in load_all()[0]


def fk_only(word):
    """True when WORD is a short name but not a `fieldkit` verb: `fieldkit WORD` then runs `fk WORD`.

    One name space (owner, 2026-12-21): in one audited week 93 calls were refused as "no such fieldkit command"
    although `fk` knew the name (fieldkit what, master, progress, gh-findings, row, tests, man)."""
    if not known(word):
        return False
    try:
        if word in json.loads(TREE.read_text(encoding="utf-8")).get("v", {}):
            return False
    except (OSError, ValueError):
        pass
    from .core import cmdtree
    return not cmdtree._live_verb(word)


def key(run):
    """-> the command words of a `run` line up to its first flag or {slot}: 'privacy scan {path=.} --git' -> (privacy, scan)."""
    out = []
    for w in run.split():
        if w.startswith(("-", "{")):
            break
        out.append(w)
    return tuple(out)


def commands(tree):
    """-> every command with a short name owed: each verb and each of its first-level subcommands, as word tuples."""
    out = []
    for v, node in sorted(tree.get("v", {}).items()):
        out.append((v,))
        out += [(v, s) for s in sorted({*node.get("c", []), *node.get("v", {})})]
    return out


def uncovered(tree, aliases):
    """-> the commands of the tree that no short name runs. CI fails when this is not empty."""
    have = {key(e["run"]) for e in aliases.values()}
    return [c for c in commands(tree) if c not in have]


def _verb_helps():
    from . import cli
    sub = next(a for a in cli.build_parser()._actions if a.dest == "cmd")
    return {a.dest: _one_line(a.help) for a in sub._choices_actions}


def _one_line(text, limit=90):
    """-> the first clause of a help text, whole words only: 'academic work in 7 countries: the deadline...' -> 'academic work in 7 countries'."""
    first = " ".join((text or "").split())
    for stop in (": ", " (", "; "):
        first = first.split(stop)[0]
    if len(first) > limit:
        first = first[:limit].rsplit(" ", 1)[0]
    return first.rstrip(" ,.")


#: top-level words that say nothing on their own get their tool in front (owner, 2026-12-01)
PREFIXED = {"show": "wifi-show", "connect": "wifi-connect", "reconnect": "wifi-reconnect", "install": "app-install",
            "repair": "tool-repair"}
#: a subcommand word -> what it does, as a verb phrase; {a} is the area (the command's own name in words)
PHRASES = {
    "add": "add one {a} entry", "list": "list the {a} entries", "show": "show one {a} entry or the current state",
    "status": "show the current state of {a}", "run": "run {a} now", "check": "check {a} and report problems",
    "plan": "show what {a} would do, without doing it", "apply": "apply the {a} changes", "scan": "scan for {a} findings",
    "init": "set up {a} for the first time", "new": "make a new {a} entry", "remove": "remove one {a} entry",
    "delete": "delete one {a} entry", "set": "set a {a} value", "get": "show a {a} value", "log": "show the {a} log",
    "report": "write the {a} report", "verify": "check that {a} really holds", "test": "test {a}",
    "self-test": "test that {a} itself works", "build": "build the {a} output", "install": "install {a} here",
    "uninstall": "remove {a} from this computer", "start": "start {a}", "stop": "stop {a}", "restart": "restart {a}",
    "watch": "watch {a} and print changes", "wait": "wait until {a} finishes", "find": "find {a} entries by words",
    "search": "search the {a} entries", "send": "send a {a} message", "done": "mark a {a} entry as done",
    "close": "close one {a} entry", "open": "open one {a} entry", "update": "update one {a} entry",
    "export": "export {a} to a file", "import": "import {a} from a file", "help": "show the help of {a}",
    "all": "show everything {a} knows", "clean": "clean up {a} leftovers", "audit": "audit {a} for problems",
    "draft": "write a draft {a} entry for review", "diff": "show what differs in {a}", "sync": "bring {a} up to date",
    "enable": "turn {a} on", "disable": "turn {a} off", "review": "review the {a} entries", "next": "show the next {a} step",
}
VERBS = frozenset(w.split()[0] for w in PHRASES.values()) | frozenset(
    "ask bring capture choose collect compare compose copy count create decide download fetch fix hand join keep "
    "launch load mark measure merge move prepare print prove publish push read rebuild record recycle refuse renew "
    "repair replace restore resume rotate save sign sort switch take tell tidy turn use walk write".split())
USAGE = re.compile(r"^\s*(?:python -m )?fieldkit ([a-z][\w-]*) ([a-z][\w-]*)\b.*?\s{2,}(\S.*)$")
USAGE_ANYWHERE = re.compile(USAGE.pattern, re.M)


def _docstring(text):
    """The module's docstring, parsed without the code below it when the file opens with a triple-quoted text."""
    parts = text.split('"""', 2)
    if len(parts) == 3 and not parts[0].strip():
        text = f'"""{parts[1]}"""'
    return ast.get_docstring(ast.parse(text)) or ""


def _sub_helps():
    """-> {(verb, sub): the subcommand's own help}: from its parser, else from the usage line in `fieldkit --help`."""
    from . import cli
    out = {}
    docs = [cli.__doc__ or ""]
    for path in sorted((ROOT / "fieldkit").rglob("*.py")):          # usage lines in the modules' own docstrings
        text = path.read_text(encoding="utf-8-sig")
        if USAGE_ANYWHERE.search(text):                             # parsing every file to its end took 5 s
            docs.append(_docstring(text))
    for doc in docs:
        for line in doc.splitlines():
            m = USAGE.match(line)
            if m:
                out.setdefault((m[1], m[2]), _one_line(m[3]))
    sub = next(a for a in cli.build_parser()._actions if a.dest == "cmd")
    for verb, parser in sub.choices.items():
        for action in parser._actions:
            for choice in getattr(action, "_choices_actions", []):
                if choice.help:
                    out[(verb, choice.dest)] = _one_line(choice.help)
    return out


def phrase(verb, sub, own=""):
    """-> what `fieldkit VERB SUB` does, starting with a verb: its own help when that does, else the word's phrase."""
    words = own.split()
    if len(words) > 1 and words[0].lower() in VERBS:
        return words[0].lower() + own[len(words[0]):]
    area = verb.replace("-", " ")
    if sub in PHRASES:
        return PHRASES[sub].format(a=area)
    run = f"run {sub.replace('-', ' ')} in {area}"
    return f"{run}: {own}" if len(words) > 2 and own[0].isalpha() and words[0] != "exit" else run


def generate(tree, curated, helps, sub_helps=None):
    """-> {name: {run, does}} for every command no hand-written name covers. Deterministic, so CI can check it is current.
    A verb is named by itself; a subcommand by its own word when that is unique, else 'verb-sub'."""
    taken = {*MANUAL, *FRONT, "list", *curated}
    have = {key(e["run"]) for e in curated.values()}
    subs = {}
    for c in commands(tree):
        if len(c) == 2:
            subs.setdefault(c[1], []).append(c[0])
    out = {}
    cmds = commands(tree)
    for c in [c for c in cmds if len(c) == 1] + [c for c in cmds if len(c) == 2]:
        if c in have:
            continue
        v = c[0]
        about = helps.get(v) or f"see fk man {v}"
        if len(c) == 1:
            names, does = [PREFIXED.get(v, v), f"{v}-cmd"], about
        else:
            names = [f"{v}-{c[1]}"]
            does = phrase(v, c[1], (sub_helps or {}).get(c, ""))
        name = next((n for n in names if n not in taken), None)
        n = 2
        while name is None:
            name = f"{names[-1]}-{n}" if f"{names[-1]}-{n}" not in taken else None
            n += 1
        taken.add(name)
        out[name] = {"run": " ".join(c), "does": does[:140]}
    return out


def generated_text(tree=None, curated=None, helps=None):
    tree = json.loads(TREE.read_text(encoding="utf-8")) if tree is None else tree
    curated = load()[0] if curated is None else curated
    helps = _verb_helps() if helps is None else helps
    head = ("# Generated by `fk --generate` from core/cmdtree.json: a short name for every command no hand-written name in\n"
            "# aliases.yaml covers. Never edit by hand; tests/test_alias_coverage.py fails when it is stale.\n")
    return head + yaml.safe_dump({"aliases": generate(tree, curated, helps, _sub_helps())}, sort_keys=True, allow_unicode=True,
                                 width=1000, default_flow_style=None)


def expand(entry, values, defaults):
    """-> (argv after 'fieldkit', missing slot names). Values fill the slots in order; the rest go on the end."""
    values = list(values)
    missing = []
    def fill(m):
        name, default = m.group(1), m.group(2)
        if values:
            return shlex.quote(values.pop(0))
        if default is not None:
            return default
        if name in defaults:
            return shlex.quote(str(defaults[name]))
        missing.append(name)
        return m.group(0)
    line = SLOT.sub(fill, entry["run"])
    return shlex.split(line) + values, missing


def listing(aliases):
    w = max((len(n) for n in aliases), default=4)
    out = ["SHORT NAMES (fk NAME runs the command; fk NAME --show only prints it)"]
    for n, e in aliases.items():
        out.append(f"  {n:<{w}}  {e.get('does', '')}")
        out.append(f"  {'':<{w}}    fieldkit {e['run']}")
    return out


VERSION_ARGS = ("--version", "-version", "-V", "-v", "version", "-release", "--release")


def ending(name, rc):
    """The last words after a command that did not end well: is anything lost, and what to type (owner 2026-12-19:
    no message leaves an open question). Exit codes have one meaning in Fieldkit: 2 = it did not start, 3 = it finished
    and found something, anything else = it stopped on the way, and then only the true words are said."""
    if rc == 2:
        safe = "Nothing was started, so nothing is lost."
    elif rc == 3:
        safe = "It finished and found something to look at, shown above. What it had already done stays done."
    else:
        safe = "It stopped before the end; the reason is above. What it had already done stays done."
    # never a second "Next:": the command may have said one, and two next steps are a question again
    return f"{safe}\nAbout this command: fk man {name}"


def main(argv=None, run=fkproc.run):
    """Ctrl+C anywhere in fk is one plain line and exit 130, never a traceback (E10 test 2, finding 9)."""
    nowindow.attach_terminal()
    try:
        return _entry(argv, run)
    except KeyboardInterrupt:
        print("\nStopped. Nothing was changed.", file=sys.stderr)
        return 130


def _entry(argv, run):
    generated.ensure()
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        from . import front, pager

        def listing():
            with pager.budget(argv):
                from .man import main as man
                man([])                              # the same grouped first screen as `fk help`

        done = front.first(listing)                  # before the pager: a person's first screen is one screen
        if done is not None:
            return done
    if argv and argv[0] in VERSION_ARGS:
        return _main(argv, run)
    # `fk NAME` runs a child that limits itself; only fk's own pages are limited here
    if argv and argv[0] not in MANUAL and argv[0] not in FRONT and not argv[0].startswith("-"):
        return _main(argv, run)
    from . import pager
    with pager.budget(argv):
        return _main(argv, run)


def sitrep_words(rest):
    """`fk sitrep` alone is the page; `17h`, `30m`, `last 17 hours` are natural forms of --hours (finding 26)."""
    import re
    words = list(rest)
    if not words:
        return ["gather", "--render"]
    if words[0] == "sessions":
        return ["roundup", *words[1:]]
    if words[0] in ("gather", "roundup", "state", "check", "render", "template", "example", "doctor", "types", "rhythm", "numbers"):
        return words
    text = " ".join(words).lower()
    m = re.fullmatch(r"(?:last\s+|in the last\s+)?(\d+)\s*(h|hr|hrs|hour|hours|m|min|mins|minute|minutes|d|day|days)", text)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        hours = n * 24 if unit.startswith("d") else n if unit.startswith("h") else max(1, -(-n // 60))
        return ["gather", "--render", "--hours", str(hours)]
    if words[0].startswith("-"):
        return ["gather", "--render", *words]
    return words

def _framed(title, hint, fn, *args, quiet=False):
    """Run fn on the shared layout (title, key line, colours); --json and pipes keep the plain text."""
    if quiet:
        return fn(*args)
    from fieldkit.ui import layout
    return layout.capture(title, hint, fn, *args)

PICKER_WORDS = ("menu", "start", "home", "options", "commands", "begin")   # the first words a person tries (owner test 1)

def picker_word(word):
    return str(word).lower() in PICKER_WORDS

def refusal(name, near=()):
    """The screen for a name fk does not know: what is wrong, then what to type. 3 lines at most, nothing else first."""
    return (f"fk: no short name '{name}'." + (f" Did you mean: {', '.join(near)}?" if near else "") +
            "\nNext: type fk (the groups to pick from)   or   fk ask WORDS (say what you want)")

def _spoken_screen(name, rest, sentence):
    """The search answers words that are no command. -> its exit code, or None when it had nothing to show (the caller then
    prints the refusal, with no empty frame above it)."""
    import contextlib
    import io
    from .desk import finder
    words = rest if sentence else [name, *rest]
    if "--json" in rest:
        return finder.spoken(words)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = finder.spoken(words)
    body = buf.getvalue().rstrip("\n").split("\n")
    if rc is None:
        return None
    if not any(x.strip() for x in body):
        return rc
    from fieldkit.ui import layout
    layout.show("fk " + name, body, "Next: fk man NAME shows one; fk NAME runs it")
    return rc

FRAMED_NAMES = {"inbox", "master", "find", "theme", "review"}     # their screen shows the echo line itself
def person_at_console():
    """True when a person (not an agent, not a pipe, not NUL) sits at this console and can press keys."""
    from fieldkit import pager
    from fieldkit.buildh import task
    return bool(pager.is_terminal(sys.__stdin__) and pager.is_terminal(sys.__stdout__) and task.owner_terminal())

SCREEN_NAMES = {"inbox": "fk inbox: what only you can do", "master": "fk master: the one plan", "find": "fk find: files and lines"}   # read-only screens

def _frame_words(name):
    """-> (hint, title, env for a captured child): the frame of a read-only screen in the person's language (G17.50).
    Only a person at a terminal gets another language; the child, captured through a pipe, is told the language."""
    from fieldkit.core import uilang
    words = Path(__file__).with_name("aliases_words.yaml")
    lang = uilang.screen()
    return (uilang.say(words, "hint", lang, name=name), uilang.say(words, "title_" + name, lang),
            {**os.environ, "FIELDKIT_SCREEN_LANG": lang})


def _main(argv, run):
    if argv and argv[0] in VERSION_ARGS and all(x == "--json" for x in argv[1:]):
        from . import __version__
        if "--json" in argv[1:]:
            print(json.dumps({"program": "fieldkit", "version": __version__, "root": str(ROOT)}))
        else:
            print(f"fieldkit {__version__}")
        return 0
    if argv and argv[0] in MANUAL:
        from .man import main as man
        return man(argv[1:])
    if argv == ["--generate"]:
        from .core.generated import put
        put(GENERATED, generated_text())
        print(f"fk: wrote {GENERATED}")
        return 0
    if argv == ["--check"]:
        tree = json.loads(TREE.read_text(encoding="utf-8"))
        missing = uncovered(tree, load_all(local="/nonexistent")[0])
        stale = not GENERATED.is_file() or GENERATED.read_text(encoding="utf-8") != generated_text(tree)
        for c in missing:
            print("no short name: fieldkit " + " ".join(c))
        if stale:
            print("the generated names are stale. Copy this:\n  fk --generate")
        return 3 if missing or stale else 0
    aliases, defaults = load_all()
    if len(argv) == 2 and argv[0] in aliases and argv[1] in ("-h", "--help"):
        from .man import main as man
        return man(argv[:1])
    if argv and argv[0] in FRONT:
        from . import front
        return front.main(argv, aliases)
    if not argv or argv[0] in ("-h", "--help", "list", "--all"):
        from .man import main as man
        if argv[:1] in (["-h"], ["--help"]):
            print(__doc__.split("\n\n")[1] + "\n")          # the usage lines: NAME, --show, --json
        return man(["--all"] if argv[:1] == ["--all"] else [])
    if argv[0] == "--json":
        print(json.dumps({n: {"run": "fieldkit " + e["run"], "does": e.get("does", "")} for n, e in aliases.items()},
                         indent=1))
        return 0
    name, rest = argv[0], argv[1:]
    if name not in aliases and name.lower() in aliases:
        name = name.lower()                              # FK RELAPSE OPEN with Caps Lock on is the same command (owner, 2026-12-20)
    show = "--show" in rest
    rest = [r for r in rest if r != "--show"]
    from .desk import finder
    # `fk find` looks for files. A sentence after it is no file: "fk find my computer is too hot".
    sentence = name == "find" and len(rest) > 2 and not any(Path(r).exists() or set(r) & set("*?/\\") for r in rest)
    if name not in aliases and not rest and picker_word(name):
        from .man import main as man
        return man([])                                   # "menu" is the first word a person tries: the same picker as `fk`
    if name not in aliases or sentence or finder.not_a_subcommand([name, *rest]):
        answered = None if show else _spoken_screen(name, rest, sentence)
        if answered is not None:
            return answered
    if name not in aliases:
        near = difflib.get_close_matches(name, list(aliases), n=3, cutoff=0.5)
        readable.err(refusal(name, near), stream=sys.stdout)    # the error and what to type come first, the Next line stands out (G15.34)
        return 2
    if name == "sitrep" and not show:
        rest = sitrep_words(rest)
    words, missing = expand(aliases[name], rest, defaults)
    full = "fieldkit " + shlex.join(words)
    if missing:
        readable.err(f"fk {name} needs: {', '.join(missing)}.  Full command: fieldkit {aliases[name]['run']}\n"
                     f"Next: type it after the name (fk {name} {' '.join('<' + m + '>' for m in missing)}), "
              f"or set it once in {LOCAL} under defaults:", stream=sys.stdout)
        return 2
    does = aliases[name].get("does", "").rstrip(".")
    echo = f"{name} = {does}{'' if show else '; doing it now'} (full command: {full})"
    captured = name in SCREEN_NAMES and not show and "--json" not in rest and (not rest or name == "find")
    if name in FRAMED_NAMES and not show and not captured and "--json" not in rest:
        os.environ["FK_ECHO"] = echo               # the screen shows it under its title (layout.show), not above it
    elif not captured:
        print(echo, flush=True)
    if show:
        return 0
    hint, title, child = _frame_words(name)
    # A person at a real console typed `fk inbox`: open the inbox itself (arrows, Enter, answer keys), never a captured
    # list with no way in (owner 2026-12-19: "once you type fk inbox you are already in the inbox").
    if name == "inbox" and not rest and person_at_console():
        from fieldkit.ui import layout
        streams = {"stdout": sys.__stdout__, "stderr": sys.__stderr__} if run is fkproc.run else {}
        rc = run([sys.executable, "-m", "fieldkit", *words], **streams).returncode
        print("\n".join(layout.frame(title, [], hint) or [hint]))     # the manual line stays
        return rc
    # the streams are named: a console-less parent (a pipe) otherwise loses the child's output (as in desk/size.py)
    if captured:
        r = fkproc.run([sys.executable, "-m", "fieldkit", *words], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", stdin=subprocess.DEVNULL, env=child)
        from fieldkit.ui import layout
        layout.show(title, [echo, ""] + (r.stdout + r.stderr).rstrip("\n").split("\n"),
                    hint)
        return r.returncode
    streams = {"stdout": sys.__stdout__, "stderr": sys.__stderr__} if run is fkproc.run else {}
    os.environ["FIELDKIT_PLAIN_USAGE"] = "1"                  # a person typed it: examples, not argparse text
    rc = run([sys.executable, "-m", "fieldkit", *words], **streams).returncode
    if rc and "--json" not in rest:
        readable.err(ending(name, rc))
    return rc


if __name__ == "__main__":
    sys.exit(main())
