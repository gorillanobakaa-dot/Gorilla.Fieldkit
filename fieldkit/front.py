# Version: 1.0.0 · updated 26-12-01-00-00
"""The front door of Fieldkit (owner order, 2026-12-01): a person or an agent finds a command by asking, never by
reading source.

    fk                   one screen, grouped by task: plain words, then the exact command
    fk what WORDS        the command for a task in plain words: offline, no model, ranked over the short names,
                         what each does, and the tool cards
    fk primer            the map an agent gets at session start: 1,500 tokens or fewer

The groups of the menu are data (fieldkit/desk/menu.yaml); everything else is generated from the short names
(aliases.py) and the cards, so a new command shows up here without a edit.
"""
import re
import shlex
import sys
import textwrap
from pathlib import Path
from fieldkit.core.settings import load_yaml


ROOT = Path(__file__).resolve().parents[1]
MENU = ROOT / "fieldkit" / "desk" / "menu.yaml"
CARDS = ROOT / "fieldkit" / "desk" / "tools.yaml"
TOKEN_BUDGET = 1500
COLUMNS = 80                # the menu fits a default Windows console
DOES = 38                   # the description column of the menu
STOP = {"the", "a", "an", "to", "of", "for", "in", "on", "and", "or", "is", "it", "my", "me", "i", "how", "do", "can",
        "what", "this", "that", "with", "from", "up", "all", "fieldkit", "fk", "command"}


def words(text):
    """-> the lowercase words of `text`, a plural 's' dropped, the little words left out."""
    out = []
    for w in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if w in STOP:
            continue
        out.append(w[:-1] if len(w) > 3 and w.endswith("s") else w)
    return out


def tokens(text):
    """-> an upper estimate of the model tokens in `text` (the larger of chars/4 and 1.3 per word)."""
    return int(max(len(text) / 4, 1.3 * len(text.split()))) + 1


def _menu():
    return load_yaml(MENU.read_text(encoding="utf-8")) or {}


_CARDS = {}


def _cards():
    if _CARDS:
        return _CARDS
    cards = (load_yaml(CARDS.read_text(encoding="utf-8")) or {}).get("tools") or []
    _CARDS.update({c["id"]: c.get("title", "") for c in cards if c.get("id")})
    return _CARDS


def menu(aliases):
    """-> the lines of plain `fk`: each group, each name with what it does, then the exact command."""
    out = ["fk: say what you want to do, get the exact Fieldkit command",
           "    (it is always shown before it runs)", ""]
    w = max((len(n) for g in _menu().get("groups", []) for n in g["names"]), default=6)
    for g in _menu().get("groups", []):
        out.append(g["title"].upper())
        for n in [n for n in g["names"] if n in aliases]:        # a name this set does not have is not offered
            e = aliases[n]
            head = f"  fk {n:<{w}}  "
            does = textwrap.wrap(e["does"], DOES) or [""]        # never cut: a long one goes on more lines
            rows = [head + does[0]] + [" " * len(head) + d for d in does[1:]]
            run = f"= fieldkit {e['run']}"
            one = f"{rows[-1]:<{len(head) + DOES}} {run}"
            if len(one) <= COLUMNS:
                rows[-1] = one
            else:
                rows.append(" " * len(head) + run)
            out += rows
        out.append("")
    out += ["Not here? Type:  fk what <what you want, in plain words>", "Everything:   fk --all     A page:  fk man <name>"]
    return out


_INDEX = {}


def _index(aliases, cards):
    """-> the searchable form of every short name, built once: its field bags and how rare each word is."""
    import math
    from .aliases import key, load
    ck = (id(aliases), len(aliases))
    if ck in _INDEX:
        return _INDEX[ck]
    hand = set(load()[0])
    docs, df = [], {}
    for name, e in aliases.items():
        run_key = key(e["run"])
        bags = ((2, set(words(name))), (2, set(words(" ".join(run_key)))), (3, set(words(e.get("does", "")))),
                (1, set(words(cards.get(run_key[0], ""))) if len(run_key) == 1 else set()))
        docs.append((name, run_key, bags, 1.5 if name in hand else 1.0))
        for w in set().union(*(b for _, b in bags)):
            df[w] = df.get(w, 0) + 1
    idf = {w: math.log(1 + len(docs) / n) for w, n in df.items()}
    _INDEX.clear()
    _INDEX[ck] = (docs, idf)
    return _INDEX[ck]


def rank(query, aliases, cards=None):
    """-> [(score, name)] best first, for the words of `query`. Offline and deterministic: each word counts by how
    rare it is among the short names, by the field it is in, and a hand-written name counts more."""
    cards = _cards() if cards is None else cards
    q = words(query)
    if not q:
        return []
    docs, idf = _index(aliases, cards)
    exact = tuple(query.lower().split())         # the command typed out as it is: 'ship push', 'accept run'
    out = []
    # how rare each query word is does not depend on the short name: work it out once per query, not once per name
    rares = {t: (idf.get(t, 0) or max((v for w, v in idf.items() if w.startswith(t)), default=0)) if len(t) >= 3
             else idf.get(t, 0) for t in set(q)}
    # the words (every bag word is in idf) that start with each query word: one scan per query, not one per name
    starts = {t: frozenset(w for w in idf if w.startswith(t)) for t in set(q) if len(t) >= 3}
    for name, run_key, bags, boost in docs:
        score = 0.0
        for t in q:
            rare = rares[t]
            for weight, bag in bags:
                if t in bag:
                    score += weight * (idf.get(t, 0) or rare)
                elif len(t) >= 3 and not starts[t].isdisjoint(bag):
                    score += weight * rare / 2
        if score:
            out.append((score * boost + (100 if run_key and exact == run_key else 0), name))
    return sorted(out, key=lambda x: (-x[0], x[1]))


def what(query, aliases, n=5):
    """-> the lines answering `fk what QUERY`."""
    best = rank(query, aliases)[:n]
    if not best:
        return [f"fk what: nothing matches '{query}'. Try other words, or list everything:  fk --all"]
    out = [f"For '{query}':"]
    for _, name in best:
        e = aliases[name]
        out.append(f"  fk {name:<18} {e['does'][:70]}")
        out.append(f"  {'':<21} = fieldkit {e['run']}      (page: fk man {name})")
    return out


#: G3.8: what a prompt may be given about Fieldkit: at most HITS commands, HIT_CHARS characters in all
HITS, HIT_CHARS, HIT_WORDS = 3, 300, 40


def relevant(prompt, aliases):
    """-> "FK: ..." lines for the commands the prompt is about, or "". A command counts only when two different words of
    the prompt are in its name or its description: one shared word suggested commands that had nothing to do with the
    job (owner, qwen.4 trial). The first HIT_WORDS words of a long brief decide."""
    asked = " ".join(list(dict.fromkeys(words(prompt)))[:HIT_WORDS])
    q = set(asked.split())
    out = ""
    for _, name in rank(asked, aliases, cards={}):
        does = aliases[name].get("does", "")
        if len(q & set(words(name + " " + does))) < 2:
            continue
        line = f"FK: fk {name} = {does[:70]}"
        if len(out) + len(line) + 1 > HIT_CHARS or out.count("\n") >= HITS:
            break
        out += line + "\n"
    return out.rstrip("\n")


def primer(aliases, every=True):
    """-> the agent map: how to find a command, the groups, every top-level command. At most TOKEN_BUDGET tokens.
    every=False (the session hook): without the list of all commands, 1.4 KB that `fk what WORDS` searches anyway."""
    from .aliases import commands
    import json
    from . import aliases as A
    tree = json.loads(A.TREE.read_text(encoding="utf-8"))
    lines = ["FK PRIMER: find a Fieldkit command by asking, never by reading source.",
             "  fk what WORDS = the command for a task in plain words (offline). fk man NAME = its page. fk = the menu.",
             "  fk --all = every short name. fk NAME [values] prints the full command, then runs it; --show only prints it.",
             "  Hard lines stay: push only fk push; delete only fk rm; builds only fieldkit emerge; tests run in CI."]
    if not every:              # the session hook (unhobbling item 1, 2026-12-11): the two lines; `fk` shows the menus
        return "\n".join(lines[:2])
    for g in _menu().get("groups", []):
        lines.append(f"FK {g['title'].upper()}: " + "; ".join(f"{n} = {aliases[n]['does'][:48]}" for n in g["names"]))
    verbs = sorted({c[0] for c in commands(tree)})
    if every:
        lines.append("FK ALL COMMANDS (fk man NAME lists its subcommands): " + " ".join(verbs))
    text = "\n".join(lines)
    return text


def foreign_checkout(cwd=None, root=None):
    """G5: `fk` run inside a checkout or worktree of Fieldkit that is not the code being run. -> the warning line, or None.
    The installed code runs, not the files the person or model is editing, so a fix there looks untested."""
    try:
        here = Path(cwd or Path.cwd()).resolve()
        mine = Path(root or ROOT).resolve()
        for d in (here, *here.parents):
            if (d / "fieldkit" / "front.py").is_file() and (d / ".git").exists():
                if d == mine:
                    return None
                return (f"fieldkit: WARNING this runs the code in {mine}, not the checkout you are in ({d}); "
                        f"your edits there are not used. To use them: cd {d}, then python -m fieldkit ...")
    except Exception:  # noqa: BLE001  a warning never stops a command
        return None
    return None


def say_first(args):
    """The first line a command prints says what it is and what it does (owner order, 2026-12-01). On the screen of a
    person only: never into a pipe, never with --json, so no script or test sees a changed output."""
    try:
        import os
        warn = foreign_checkout() if sys.stderr.isatty() else None   # stderr, a person's screen only
        if warn and not os.environ.get("FIELDKIT_QUIET"):
            print(warn, file=sys.stderr)
        if not args or args[0].startswith("-") or "--json" in args or os.environ.get("FIELDKIT_QUIET"):
            return
        if not (sys.stderr.isatty() and sys.stdout.isatty()):
            return
        from . import aliases as A
        aliases = A.load_all()[0]
        for n in (2, 1):
            want = tuple(args[:n])
            hit = next((e for e in aliases.values() if A.key(e["run"]) == want), None)
            if hit:
                print(f"fieldkit {' '.join(want)}: {hit['does']}", file=sys.stderr)
                return
    except Exception:  # noqa: BLE001  a help line never stops a command
        return


def first(listing):
    """`fk` alone, for a person: the search first and nothing else on the screen; the short names are one number away.
    -> an exit code, or None for a pipe, an agent or a computer without the search program (they get the list)."""
    from .desk import finder, findstart
    if not findstart.person() or finder.find_binary() is None:
        return None
    code = re.split("[-_.]", finder.language())[0].lower()
    say = {"ask": "What do you want to do?", "can": "Find what I can do", "names": "Show the short command names",
           "pick": "Write what you want, or choose a number. Enter: leave."}
    spoken = finder.findlist.languages().get(code) or {}
    say.update(spoken.get("menu") or {})
    say["ask"] = (spoken.get("say") or {}).get("ask") or say["ask"]
    try:                                         # G13.11 part 10: Zero is offered once, here, never imposed
        from .zero import switch
        switch.offer()
    except Exception:  # noqa: BLE001
        pass
    try:
        number = (spoken.get("say") or {}).get("pick") or "Type {n} for: {row}"          # the same verb as the search screens
        lines = "\n".join(number.replace("{n}", n).replace("{row}", row) for n, row in (("1", say["can"]), ("2", say["names"])))
        typed = input(f"{say['ask']}\n\n{lines}\n\nFieldkit menu > {say['pick']} ").strip()
    except (EOFError, KeyboardInterrupt):
        return 0
    if typed == "2":
        listing()
        return 0
    return finder.main([] if typed == "1" else ["--", *typed.split()]) if typed not in ("", "0") else 0


def to_type(card_id, cards=None, aliases=None):
    """-> (the short name or None, the words of the command) of one tool card, or None when it is no Fieldkit command."""
    if cards is None:
        from .desk import registry
        cards = registry.load()
    entry = next((list(t.get("entry") or []) for t in cards if t.get("id") == card_id), [])
    if entry[:3] != ["python", "-m", "fieldkit"] or len(entry) < 4:
        return None
    run = " ".join(str(x) for x in entry[3:] if x != "--json")
    if aliases is None:
        from . import aliases as A
        aliases = A.load_all()[0]
    return _short_name(run, aliases), run


def _short_name(run, aliases):
    """-> the short name of a command, or None. Of several, the command's own last word wins (`recycle`, not `rm`, for
    `size recycle`)."""
    names = [n for n, e in aliases.items() if e["run"] == run]
    own = [n for n in names if n == run.split()[-1]]
    return (own or names or [None])[0]


CARD_LINE = re.compile(r"NEXT: fieldkit cards show (\S+)[ \t]*$", re.M)


def name_the_commands(text, cards=None, aliases=None):
    """The search's text with the command to type where it named a card (2026-12-24: a small model found the right tool
    and then typed its card's name as a command; it solved 2 of 10 everyday tasks). A card that is no command stays."""
    def line(m):
        got = to_type(m.group(1), cards, aliases)
        if not got:
            return m.group(0)
        name, run = got
        return f"NEXT: fk {name}   (its page: fk man {name})" if name else f"NEXT: fieldkit {run} --help"
    return CARD_LINE.sub(line, text)


def main(argv, aliases):
    """`fk what ...` and `fk primer`; -> exit code."""
    if argv[:1] == ["primer"]:
        print(primer(aliases))
        return 0
    if len(argv) < 2:
        print("fk what: say what you want, e.g.  fk what send my branch to github")
        return 2
    from .desk import finder
    if finder.find_binary():                     # the one search; the ranking above answers where it is not built
        if "--json" in argv or sys.stdout.isatty():
            return finder.main(["--", *argv[1:]])
        from .ui import layout
        return layout.capture("fk what: " + " ".join(argv[1:]), "Next: fk man NAME shows one; fk NAME runs it; --json for a script",
                              finder.main, ["--", *argv[1:]])
    rest = [a for a in argv[1:] if a != "--json"]
    found = what(shlex.join(rest), aliases)
    if "--json" in argv:
        import json
        print(json.dumps({"query": " ".join(rest), "lines": found}))
        return 0
    from .ui import layout
    layout.show("fk what: " + " ".join(rest), found, "Next: fk man NAME shows one; fk NAME runs it; --json for a script")
    return 0
