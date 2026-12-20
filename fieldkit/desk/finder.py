"""fieldkit find [words]: say what you want to do and see what Fieldkit has for it. Runs the fieldkit-find program
(rust/fieldkit-find) on a list made from Fieldkit's own metadata. At a person's terminal it asks, explains, and starts a
tool when told to (findstart.py); for a script or a model it only finds. Searching FILES is `fieldkit size find`."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.desk import findbin, findlist, findstart

EXE = "fieldkit-find.exe" if sys.platform == "win32" else "fieldkit-find"
HELP = """fieldkit find                 asks what you want to do, in your own words
fieldkit find WORDS           up to three results
fieldkit find --json WORDS    the same as one short JSON line (under 512 bytes), for a model or a script
fieldkit find --show ID       one result in full, with the command that explains it
fieldkit find --read ID       how to use it, as a short page
fieldkit find --start ID      does it: asks for what is missing, and for a yes before a change
fieldkit find --shortcut      a "Find with Fieldkit" shortcut on the desktop and in the menu (--check, --remove)
fieldkit find --harness [NAME]  the tools by the job they do (windows, firefox, github, ...); a name lists its tools
Languages: the system's, or the one chosen on the first screen; FIELDKIT_LANG=ro for once
To search files: fieldkit size find"""


def home() -> Path:
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Fieldkit"
    return Path.home() / ".cache" / "fieldkit"


def language() -> str:
    """The language of the screens: FIELDKIT_LANG, else the one chosen before, else the host's default
    (FIELDKIT_LANG_DEFAULT: Gorilla OpenCode sets `en`), else the system's."""
    return language_and_source()[0]


def language_and_source() -> tuple[str, str]:
    """(language, where it came from, in words), so the first screen can say why it is in that language."""
    if os.environ.get("FIELDKIT_LANG"):
        return os.environ["FIELDKIT_LANG"], "FIELDKIT_LANG"
    saved = home() / "find-language"
    try:
        chosen = saved.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        chosen = ""
    if chosen:
        return chosen, f"your choice, kept in {saved}"
    if os.environ.get("FIELDKIT_LANG_DEFAULT"):
        return os.environ["FIELDKIT_LANG_DEFAULT"], "the program that opened Find"
    return system_language(), "this computer's language"


def where_from(code: str, source: str) -> str:
    """One English line over the first screen: the owner saw Romanian screens and could not tell why (qwen.4 trial)."""
    short = code.lower().replace("-", "_").split("_")[0].split(".")[0]
    doc = findlist.languages().get(short)
    name = findlist.shown_name(doc) if doc else "English"
    return f"Language: {name}, from {source}. To change it, choose Language (2)."


def system_language() -> str:
    if sys.platform == "win32":
        import ctypes
        import locale
        return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "en")
    said = next((os.environ[k] for k in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(k)), "")
    if sys.platform == "darwin" and said.split(".")[0] in ("", "C", "POSIX"):       # a Mac says it in its settings
        try:
            r = fkproc.run(["defaults", "read", "-g", "AppleLocale"], capture_output=True, text=True, timeout=5)
            said = r.stdout.strip()
        except OSError:
            pass
    return said or "en"


def snapshot_name(root: Path | None = None) -> str:
    """The number is the format's: an older Fieldkit on this computer keeps its own list. The rest names the checkout:
    two checkouts on one computer (a worktree and the main one) each keep their own list, or the last one to search
    writes its tools over the other's (2026-12-09: a worktree measured 30 wrong answers against the main checkout's)."""
    where = os.path.normcase(str(Path(root or findlist.ROOT).resolve()))
    return f"fieldkit-find-2-{hashlib.sha256(where.encode('utf-8')).hexdigest()[:10]}.tsv"


def snapshot() -> Path:
    return prepared(findlist.fresh(home() / snapshot_name()))


def prepared(listed: Path, exe: Path | None = None) -> Path:
    """The list, with its index built when the list is newer than it: the searches after that read no list. A program
    that cannot (an older one) leaves the list to be read as text."""
    if not listed.is_file():
        return listed
    changed = listed.stat().st_mtime
    if any(index.stat().st_mtime >= changed for index in listed.parent.glob(listed.name + ".*.idx")):
        return listed
    exe = exe or find_binary()
    if exe is not None:
        try:
            fkproc.run([str(exe), "--snapshot", str(listed), "--prepare"], capture_output=True, timeout=120)
        except (OSError, subprocess.SubprocessError):
            pass                                                      # the search still works, from the text
    return listed


def complete(words: list[str]) -> list[str]:
    """What the last word may become, for Tab; nothing when the program is not built here."""
    exe = find_binary()
    if exe is None:
        return []
    r = fkproc.run([str(exe), "--snapshot", str(snapshot()), "--lang", language(), "--complete", *words[-1:]],
                   capture_output=True, text=True, encoding="utf-8", timeout=15)
    return r.stdout.split() if r.returncode == 0 else []


def find_binary() -> Path | None:
    """This checkout's own build first, then the ready program that came with it (findbin: hash and sources checked),
    then one installed on this computer."""
    built = findlist.ROOT / "rust" / "fieldkit-find" / "target" / "release" / EXE
    if built.is_file():
        return built
    ready = findbin.packaged()[0]
    if ready:
        return ready
    hit = shutil.which("fieldkit-find")
    if hit:
        return Path(hit)
    installed = home() / "bin" / EXE if sys.platform == "win32" else Path.home() / ".local" / "bin" / EXE
    return installed if installed.is_file() else None

def install(ctx=None) -> dict:
    """Copy this checkout's build to the folder every checkout looks in. The last stage of the emerge recipe."""
    built = findlist.ROOT / "rust" / "fieldkit-find" / "target" / "release" / EXE
    built = built if built.is_file() else findbin.packaged()[0]
    if built is None:
        return {"ok": False, "detail": findbin.packaged()[1]}
    folder = home() / "bin" if sys.platform == "win32" else Path.home() / ".local" / "bin"
    folder.mkdir(parents=True, exist_ok=True)
    new = folder / (EXE + ".fieldkit-new")
    shutil.copy2(built, new)
    os.replace(new, folder / EXE)
    listed = folder / "fieldkit-find.tsv"
    findlist.fresh(listed)                                     # the program opened on its own, without Python, reads this
    prepared(listed, folder / EXE)
    return {"ok": True, "installed": str(folder / EXE)}

def speed(ctx=None, src: str = "") -> dict:
    """Time the searches and measure the memory inside one program: on this computer's list, and on 70 and 700 copies of
    it (about 100,000 and 1,000,000 records), one search at a time and eight at once."""
    r = fkproc.run(["cargo", "run", "--release", "--offline", "--locked", "-q", "--example", "speed", "--", str(snapshot()), "70", "700"],
                   cwd=Path(src or findlist.ROOT) / "rust" / "fieldkit-find", capture_output=True, text=True, encoding="utf-8",
                   timeout=1700)
    print(r.stdout or r.stderr)
    return {"ok": r.returncode == 0, "detail": (r.stdout or r.stderr).strip()[-600:]}


def compact(exe: Path, asked: list[tuple[str, str]]) -> list[dict]:
    """The `--compact` answer to each (language, query), all of them through fieldkit.many (one console)."""
    from fieldkit import many
    listed = str(snapshot())
    report = many.run([[str(exe), "--snapshot", listed, "--lang", code, "--compact", query] for code, query in asked],
                      timeout=120)
    rows = sorted((json.loads(line) for line in Path(report["results"]).read_text(encoding="utf-8").splitlines()),
                  key=lambda row: row["n"])
    answers = []
    for row in rows:
        try:
            answers.append(json.loads(Path(row["output"]).read_text(encoding="utf-8").strip() or "{}"))
        except (OSError, ValueError):
            answers.append({})
    return answers


def golden(exe: Path | None = None) -> dict:
    """{language: [(query, wanted, first result or "")]} for every golden query that does not put the wanted tool first
    (find_golden.yaml). Each query is asked in its own language."""
    exe = exe or find_binary()
    if exe is None:
        return {"": [("", "", "the search program is not on this computer")]}
    asked = [(code, query, tool)
             for code, wanted in findlist.read_yaml(Path(__file__).with_name("find_golden.yaml")).items()
             for tool, queries in wanted.items() for query in queries]
    wrong = {}
    for (code, query, tool), answer in zip(asked, compact(exe, [(code, query) for code, query, _ in asked])):
        first = ((answer.get("results") or [{}])[0].get("id") or "").removeprefix("tool:")
        if first != tool:
            wrong.setdefault(code, []).append((query, tool, first))
    return wrong


#: What each group of find_golden_words.yaml requires of the answer's status (G3.3, G8.4).
WORDS_STATUS = {"asks-how": lambda status: status == "how", "never-corrected": lambda status: status != "suggestion"}


def golden_words(exe: Path | None = None) -> list[tuple[str, str, str, str]]:
    """(group, language, query, status) for every query of find_golden_words.yaml whose answer breaks its group's rule:
    a "how does it work" not sent to browse, or a sentence of real words answered with "did you mean"."""
    exe = exe or find_binary()
    if exe is None:
        return [("", "", "", "the search program is not on this computer")]
    asked = [(group, code, query)
             for group, spoken in findlist.read_yaml(Path(__file__).with_name("find_golden_words.yaml")).items()
             for code, queries in spoken.items() for query in queries]
    answers = compact(exe, [(code, query) for _, code, query in asked])
    return [(group, code, query, answer.get("status", "")) for (group, code, query), answer in zip(asked, answers)
            if not WORDS_STATUS[group](answer.get("status", ""))]


def carried(records: dict, catalogue: dict) -> dict:
    """What Gorilla OpenCode may point a model at: a tool only when the catalogue has it (reviewed), and nothing of the
    menus. Its search (`offer`) does not use the other languages, so they are left out too."""
    reviewed = {f"tool:{tool['id']}" for tool in catalogue["tools"]}
    def said(row):                                   # nothing to say about it: its sentence in everyday words
        does = (row[6] if len(row) > 6 else {}).get("does.en")
        return row[:6] if row[3] or not does else (*row[:3], does[0], *row[4:6])

    return {key: said(row) for key, row in records.items()
            if row[1] not in ("topic", "lang") and (row[1] != "tool" or key in reviewed)}


def carry(ctx=None, opencode: str = "") -> dict:
    """Write the search, its list and the catalogue into a Gorilla OpenCode checkout, all three from this commit."""
    from fieldkit.desk import cards
    folder = Path(opencode) / "internal" / "fieldkit"
    if not opencode or not folder.is_dir():
        return {"ok": False, "detail": "name the checkout: --var opencode=C:/path/to/Gorilla.Opencode"}
    catalogue = cards.catalogue()
    (folder / "catalogue.json").write_text(json.dumps(catalogue, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                                           newline="\n")
    (folder / "find.tsv").write_text(findlist.text(carried(findlist.export(), catalogue)), encoding="utf-8", newline="\n")
    shutil.copyfile(findlist.ROOT / "rust/fieldkit-find/target/wasm32-unknown-unknown/release/fieldkit_find.wasm",
                    folder / "find.wasm")
    return {"ok": True, "detail": f"{folder}: find.wasm, find.tsv, catalogue.json ({catalogue['fieldkit_commit']})"}


def search(words: list[str], kind: str | None = None) -> list[str] | None:
    """The IDs found for `words`, best first, of one kind ("tool", "skill") or of all; None when the program is not
    built here or does not answer, and the caller's own search answers alone."""
    exe = find_binary()
    if exe is None:
        return None
    only = ["--kind", kind] if kind else []
    try:
        r = fkproc.run([str(exe), "--snapshot", str(snapshot()), *only, "--compact", *words], capture_output=True,
                       text=True, encoding="utf-8", timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return [x["id"] for x in json.loads(r.stdout)["results"]] if r.returncode == 0 else None

#: a ready value for what a tool asks for, when its card names none: a page never shows an uppercase placeholder, which a
#: person types back as it is (E10 test 2, finding 22: the tester typed QUERY)
EXAMPLES = {"query": "panda", "words": "panda", "path": ".", "folder": ".", "file": "notes.txt", "job": "1", "task": "1",
            "name": "example", "url": "https://example.com", "host": "localhost"}


def example(item: dict) -> str:
    """A ready example for one input of a card: the card's own `example`, else by its name, else the name in lower case."""
    name = str(item.get("name") or "value")
    return str(item.get("example") or EXAMPLES.get(name.lower()) or name.lower())


def page(card: dict, spoken: dict | None = None, plain: str = "") -> str:
    """How to use one tool, for a person: what it does, what to type, what it needs, what it changes. The help of each
    input exists in English only, and the page says so in another language."""
    spoken = spoken or {}
    say = {"type": "Type:", "needs": "It needs:", "add": "You can add:", "value": "a value", "reads": "It only reads.",
           "changes": "It can change things on this computer.", "english": "",
           "nothere": "This does not work on this computer. It is made for: {found}. Nothing was started.",
           **(spoken.get("say") or {})}
    label = ((spoken.get("goals") or {}).get(card["id"]) or [""])[0]
    entry = list(card.get("entry") or [])
    if entry[:3] == ["python", "-m", "fieldkit"]:
        entry = ["fieldkit", *(part for part in entry[3:] if part != "--json")]
    inputs = card.get("inputs") or []
    need = [i for i in inputs if i.get("required")]
    typed = " ".join([*entry, *(f"{i['flag'] + ' ' if i.get('flag') else ''}{example(i)}" for i in need)])
    plain = (spoken.get("does") or {}).get(card["id"]) or plain
    top = [*([label[:1].upper() + label[1:], ""] if label else []), plain or str(card.get("title") or card["id"])]
    from fieldkit.agent import platform_ok
    how = findstart.starts().get(card.get("id")) or {}
    answered = how.get(findstart.system()) or (how.get("answer") and platform_ok(card.get("platforms")))
    if answered and os.environ.get("FIELDKIT_PLAIN_PAGE"):
        return "\n".join([*top, "", say["reads"]])       # Fieldkit answers it in plain words: nothing to type
    if how.get(findstart.system()):          # the tool does not run here, Fieldkit's own check does, and it only reads
        return "\n".join([*top, "", f"{say['type']}  fieldkit find --start tool:{card['id']}", "", say["reads"]])
    if not platform_ok(card.get("platforms")):                    # nothing to copy for what cannot run here
        names = {"windows": "Windows", "linux": "Linux", "darwin": "macOS"}
        made = ", ".join(names.get(s, s) for s in card["platforms"])
        return "\n".join([*top, "", say["nothere"].replace("{found}", made)])
    out = [*top, "", f"{say['type']}  {typed or 'fieldkit cards show ' + card['id']}"]
    if inputs and say["english"]:
        out += ["", say["english"]]
    if need:
        out += ["", say["needs"]] + [f"  {i.get('help') or say['value']} (for example: {example(i)})" for i in need]
    more = [i for i in inputs if not i.get("required")]
    if more:
        out += ["", say["add"]] + [f"  {i['flag']}: {i.get('help') or say['value']}" if i.get("flag") else
                                   f"  after the command, {i.get('help') or say['value']} (a {i['name'].lower()})" for i in more[:6]]
        if len(more) > 6:
            out.append(f"  and {len(more) - 6} more: fieldkit cards show {card['id']}")
    return "\n".join([*out, "", say["reads"] if card.get("safety") == "read-only" else say["changes"]])

def no_steps(row: list, code: str) -> str:
    """For a result with no longer page: the line to type and where the developer page is. Never "nothing yet": the menu
    shows an entry only when choosing it gives something (owner, 2026-12-12). The does-line is not repeated: the screen
    that led here has just said it."""
    say = {"type": "Type:", "technical": "More detail, for someone technical:", **((findlist.languages().get(code) or {}).get("say") or {})}
    typed = row[5]
    man = f"fk man {typed.split()[1]}" if typed.startswith("fieldkit ") and len(typed.split()) > 1 else typed
    return "\n".join([f"{say['type']}  {typed}", "", f"{say['technical']} {man}"])


def recipe_page(name: str, row: list, code: str = "") -> str:
    """A build recipe in plain words: what it does, its steps, how long it takes, what it changes, how to run it."""
    from fieldkit.emerge import recipe as emerge_recipe
    labels = row[6] if len(row) > 6 else {}
    does = (labels.get(f"does.{code}") or labels.get("does.en") or [row[3] or row[2]])[0]
    try:
        data = findlist.read_yaml(emerge_recipe.find(name)) or {}
    except Exception:                                      # a recipe that cannot be read: the line to type is still real
        data = {}
    stages = [st if isinstance(st, dict) else {"id": str(st)}      # a stage may be a bare name, not a mapping
              for st in data.get("stages") or []]
    out = ["What it does:", f"  {str(data.get('description') or does).strip()}", ""]
    if stages:
        out.append(f"Steps ({len(stages)}):")
        for n, st in enumerate(stages, 1):
            what = str(st.get("plain") or st.get("id", "")).replace("-", " ").replace("_", " ")
            tier = " (only for a release)" if st.get("tier") == "release" else ""
            out.append(f"  {n}. {what}{tier}")
        out.append("")
    minutes = data.get("baseline_minutes")
    if minutes:
        out.append(f"How long: about {minutes} minute{'s' if minutes != 1 else ''} the first time; a repeat run skips what has not changed.")
    changed = [str(p) for st in stages for p in (st.get("outputs") or [])]
    out.append("What it changes: " + (f"it writes {len(changed)} build file{'s' if len(changed) != 1 else ''}, in the build folder." if changed
               else "nothing outside the build folder; it checks or packages."))
    out += ["", f"See the plan first (it starts nothing): fieldkit emerge plan {name}", f"Do it:  fieldkit emerge run {name}"]
    return "\n".join(out)


def read(record_id: str, code: str = "") -> int:
    kind, _, name = record_id.partition(":")
    if kind == "tool":
        card = next((t for t in findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "tools.yaml")["tools"]
                     if t["id"] == name), None)
        if card:
            row = findlist.export().get(record_id) or []
            said = row[6] if len(row) > 6 else {}
            plain = (said.get(f"does.{code}") or said.get("does.en") or [""])[0]
            findstart.tell(page(card, findlist.languages().get(code), plain))
            return 0
    row = findlist.export().get(record_id)
    words = row[5].split() if row else []
    if kind == "build-recipe" and row and words[:3] == ["fieldkit", "emerge", "plan"] and len(words) >= 4:
        findstart.tell(recipe_page(words[3], row, code))              # shown in plain words, never started
        return 0
    # Only what explains: a build plan or anything else is named, never started.
    if words[:1] != ["fieldkit"] or not (words[-1] == "--help" or words[1:3] in (["recipes", "show"], ["skills", "load"])):
        findstart.tell(no_steps(row, code) if row and kind != "topic" else "That is not in the list.")
        return 0 if row else 3
    if kind == "command" and words[-1] == "--help":
        findstart.tell(command_page(row, code, words))              # plain text first; the developer help is one line away
        return 0
    child_env = None
    if os.environ.get("FIELDKIT_WIDTH"):
        child_env = {**os.environ, "COLUMNS": os.environ["FIELDKIT_WIDTH"]}   # the width of a command's own help, for the child only
    if words[1:3] in (["recipes", "show"], ["skills", "load"]):
        r = fkproc.run([sys.executable, "-m", *words], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       **({"env": child_env} if child_env else {}))
        if r.stdout:
            findstart.tell(r.stdout.rstrip("\n"))
        if r.stderr:
            sys.stderr.write(r.stderr)
        return r.returncode
    return fkproc.call([sys.executable, "-m", *words])

def command_page(row: list, code: str, words: list[str]) -> str:
    """What a command does in plain words, the line to type, and where the developer help is (E10 test 2, finding 6:
    the page used to be raw argparse: usage lines, flags, --json)."""
    labels = row[6] if len(row) > 6 else {}
    does = (labels.get(f"does.{code}") or labels.get("does.en") or [row[3] or row[2]])[0]
    typed = " ".join(words[:-1])
    return "\n".join([does, "", f"Type:  {typed}", "", f"More detail, for someone technical: {' '.join(words)}"])


#: sub-words a command's own main() routes by hand, so no argparse tree lists them: `fieldkit peers link serve` is an
#: exact, valid command and must run, never open the Find menu (owner, 2026-12-09)
HAND_ROUTED = {"peers": ("link",)}


def not_a_subcommand(words: list[str]) -> bool:
    """"wifi merge prost" starts with a command's name, but what follows is nothing that command takes."""
    if len(words) < 2:
        return False
    tree = json.loads((Path(__file__).resolve().parents[1] / "core" / "cmdtree.json").read_text(encoding="utf-8"))
    node = (tree.get("v") or {}).get(words[0]) or {}
    known = {*(node.get("c") or ()), *(node.get("v") or ()), *HAND_ROUTED.get(words[0], ())}
    return bool(known) and not node.get("open") and words[1] not in known | {"help"}


def is_placeholder(words: list[str]) -> bool:
    """`TASK: the build-harness task` is a label a page printed, not something to type (E10 test 2, 2026-12-11): typed
    back, it must not start a new search."""
    return bool(words) and re.fullmatch(r"[A-Z][A-Z0-9_]*:", words[0]) is not None

def placeholder_hint(words: list[str]) -> str:
    name = words[0].rstrip(":")
    return (f"{name} is only a label on the page, not a command. Put your own value where {name} stands, "
            f"or ask by what you want: fk status")

def plain_tools(as_json: bool = False) -> int:
    """Every tool of this computer A-Z, one plain line each: the name to look up, and what it does in everyday words
    (E10 test 2, finding 16: a layman wants one list, not topics inside topics)."""
    from fieldkit.agent import platform_ok
    cards = {c["id"]: c for c in findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "tools.yaml")["tools"]}
    rows = []
    for key, row in sorted(findlist.export().items()):
        kind, _, name = key.partition(":")
        if kind != "tool" or name not in cards or not platform_ok(cards[name].get("platforms")):
            continue
        labels = row[6] if len(row) > 6 else {}
        does = (labels.get("does.en") or [row[3] or row[2]])[0].strip().splitlines()[0]
        rows.append({"tool": name, "does": does[:110]})
    if as_json:
        print(json.dumps(rows, indent=1, ensure_ascii=False))
    else:
        print("\n".join(f"{r['tool']:<28} {r['does']}" for r in rows))
        print(f"\n{len(rows)} tools. NEXT: fk what WORDS  (find one)  or  fieldkit cards show NAME  (read one)")
    return 0


NOT_A_COMMAND = 4


def command_words(typed: str) -> list[str]:
    """The words of a command typed into the menu: a pasted `cd FOLDER; ` in front, `fk` or `fieldkit` in front, all
    dropped (E10 test 2, findings 7, 19, 23). Empty when nothing is left."""
    import shlex
    text = re.sub(r"^\s*(?:cd|set-location|sl)\s+[^;&]+[;&]+\s*(?:&\s*)?", "", typed.strip(), flags=re.I)
    try:
        words = shlex.split(text, posix=False)
    except ValueError:
        return []
    words = [w.strip("\"'") for w in words]
    if words and words[0].lower() in ("fk", "fieldkit", "fk.exe", "fieldkit.exe"):
        words = words[1:]
    return words


def run_command(typed: str, ask=input, run=None) -> int:
    """A command typed into the menu runs, after one "Run this? [Y/n]". NOT_A_COMMAND (4): it is no command, and the
    caller searches for the words. Never runs what is not a real command, and never without the yes."""
    from fieldkit import aliases
    from fieldkit.core import cmdtree
    words = command_words(typed)
    short = bool(words) and not words[0].startswith("-") and words[0] in aliases.load_all()[0]
    tree = cmdtree.tree()
    if not words or words[0].startswith("-") or not (short or words[0] in (tree.get("v") or {})):
        return NOT_A_COMMAND
    if not_a_subcommand(words) or (not short and cmdtree.check_argv(words, tree) is not None):
        return NOT_A_COMMAND
    prefixed = bool(re.match(r"^\s*(?:(?:cd|set-location|sl)\s+[^;&]+[;&]+\s*(?:&\s*)?)?(?:fk|fieldkit)(?:\.exe)?\s", typed, re.I))
    if not prefixed and not (len(words) >= 2 and words[1] in {*(node := (tree.get("v") or {}).get(words[0]) or {}).get("v", {}), *node.get("c", ())}):
        return NOT_A_COMMAND                       # "sync my computers" is a wish, not `sync`: only a typed fk or a command path runs
    shown = ("fk " if short else "fieldkit ") + " ".join(words)
    try:
        said = ask(f"Run this?  {shown}  [Y/n] ").strip().lower()
    except EOFError:
        said = "n"
    if said not in ("", "y", "yes", "da", "d"):
        findstart.tell("Not run.")
        return 0
    run = run or fkproc.call
    code = run([sys.executable, "-m", "fieldkit.aliases" if short else "fieldkit", *words])
    return 0 if code in (0, None) else code if isinstance(code, int) and code != NOT_A_COMMAND else 1


def spoken(words: list[str]) -> int | None:
    """Words typed straight after `fieldkit` or `fk` that are no command: at a person's terminal they are what the person
    wants, and the search answers. None: not a person, or an option was typed, and the caller says what is wrong."""
    if any(word.startswith("-") for word in words) or not findstart.person() or find_binary() is None:
        return None
    if is_placeholder(words):
        print(placeholder_hint(words))
        return 2
    return main(["--", *words] if words else [])


def main(argv: list[str]) -> int:
    if argv[:1] in (["--help"], ["-h"]):
        print(HELP)
        return 0
    if argv[:1] == ["--read"] and len(argv) in (2, 3):
        return read(*argv[1:])
    if argv[:1] == ["--run-command"] and len(argv) == 2:
        return run_command(argv[1])
    if argv[:1] == ["--start"] and len(argv) in (2, 3):
        return findstart.start(*argv[1:])
    if argv[:1] == ["--harness"] and len(argv) in (1, 2):   # G9.2: the public cards, listed by harness
        from fieldkit.desk import harnesses, registry
        return harnesses.main([*argv[1:], "--file", str(registry.REGISTRY)])
    if argv[:1] == ["--shortcut"]:
        from fieldkit.academic import shortcut
        do = {(): shortcut.make, ("--check",): shortcut.check, ("--remove",): shortcut.remove}.get(tuple(argv[1:]))
        if do is None:
            print(HELP, file=sys.stderr)
            return 2
        said = do(link=shortcut.FIND)
        print("\n".join(f"{k}: {v}" for k, v in said.items() if k != "ok"))
        return 0 if said["ok"] else 1
    lone = argv[1:] if argv[:1] == ["--"] else argv
    if len(lone) == 1 and (lone[0].lower() == "help" or __import__("fieldkit.aliases", fromlist=["x"]).picker_word(lone[0])):
        from fieldkit.man import main as man      # help, menu, start, home, options: each lands on the group picker
        return man([])
    exe = find_binary()
    if exe is None:
        print(f"The search cannot start: {findbin.packaged()[1]}.\nNEXT: python -m fieldkit emerge run fieldkit-find"
              + (" --var exe=.exe" if sys.platform == "win32" else ""), file=sys.stderr)
        return 1
    if argv and is_placeholder(argv[1:] if argv[0] == "--" else argv):
        print(placeholder_hint(argv[1:] if argv[0] == "--" else argv))
        return 2
    if argv:
        option = {"--json": "--compact", "--show": "--inspect", "--stdio": "--stdio"}.get(argv[0])
        # A person goes on from the results by number; a script gets the text it always got.
        words = "--guided" if findstart.person() else "--words"
        argv = [option, *argv[1:]] if option else [words, *(argv[1:] if argv[0] == "--" else argv)]
    else:
        argv = []
    # No "Language: ..., from <file path>" line: the Language row of the menu says which language is on (E10 finding 11)
    columns = shutil.get_terminal_size((0, 0)).columns if findstart.person() else 0
    sys.stdout.flush()
    cmd = [str(exe), "--snapshot", str(snapshot()), "--python", sys.executable, "--lang", language(),
           "--lang-file", str(home() / "find-language"), *argv]
    try:
        sys.stdout.fileno()
    except (AttributeError, OSError, ValueError):     # the caller framed the screen (ui/layout.capture): hand back its text
        r = fkproc.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
        sys.stdout.write(r.stdout + r.stderr)
        return r.returncode
    return fkproc.call(cmd, stdin=sys.stdin, stdout=sys.stdout,
                       stderr=sys.stderr, **({"env": {**os.environ, "FIELDKIT_WIDTH": str(columns - 1)}} if columns else {}))
