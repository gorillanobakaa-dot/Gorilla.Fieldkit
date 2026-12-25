"""fieldkit winadmin: every Windows admin and diagnostic command in one numbered menu.

    fieldkit winadmin                 the menu (type a number, Enter on its own to leave)
    fieldkit winadmin list            the same list, printed, nothing asked (for a script or a small model)
    fieldkit winadmin run KEY [VALUE] run one entry by its key or number
    fieldkit winadmin show KEY        what it runs and whether it changes the computer

The rows are data (menu.yaml); every row is an existing fieldkit command, and whether a fix previews
first is that command's own rule (`show KEY` says what it runs). Exit 0 done, 2 bad input, else the exit of the command that ran.
"""
from fieldkit import asking
import argparse
import sys
from pathlib import Path


from fieldkit import proc as fkproc
from fieldkit.core.settings import load_yaml

MENU = Path(__file__).with_name("menu.yaml")


def load(path=None):
    data = load_yaml(Path(path or MENU).read_text(encoding="utf-8"))
    return data["groups"], data["group_order"], data["items"]


def numbered(path=None):
    """-> [(number, item)] in menu order: grouped, numbered from 1."""
    groups, order, items = load(path)
    return list(enumerate([i for g in order for i in items if i["group"] == g], 1))


def find(token, path=None):
    for n, it in numbered(path):
        if token == str(n) or token == it["key"]:
            return n, it
    return None, None


def command_for(item, value=""):
    """-> the argument list after `fieldkit`; a row that needs a value takes it, else ''."""
    need = item.get("needs")
    if need and not value:
        return None
    return [w.replace("{%s}" % need, value) if need else w for w in item["run"].split()]     # the value stays one argument


def render(path=None):
    groups, order, _ = load(path)
    out, rows = [], numbered(path)
    for g in order:
        out.append(groups[g])
        for n, it in rows:
            if it["group"] == g:
                out.append(f"  {n}. {it['title']}   [fk wa run {it['key']}]")
    out.append("Press a number and Enter; Enter alone leaves.")
    return out


def run_item(item, value="", run=None):
    argv = command_for(item, value)
    if argv is None:
        print(f"{item['key']} needs a value ({item['needs']}): fk wa run {item['key']} <{item['needs']}>")
        return 2
    run = run or (lambda a: fkproc.run([sys.executable, "-m", "fieldkit", *a]).returncode)
    return run(argv)


def main(argv=None, ask=asking.read, run=None):
    ap = argparse.ArgumentParser(prog="fieldkit winadmin", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("verb", nargs="?", default="menu", choices=["menu", "list", "run", "show"])
    ap.add_argument("key", nargs="?")
    ap.add_argument("value", nargs="*")
    a = ap.parse_args(argv)
    if a.verb == "list":
        print("\n".join(render()))
        print("NEXT: fk wa run KEY")
        return 0
    if a.verb in ("run", "show"):
        n, it = find(a.key or "")
        if not it:
            print(f"no entry {a.key!r}. NEXT: fk wa list")
            return 2
        if a.verb == "show":
            print(f"{n}. {it['title']}\n  runs: fieldkit {it['run']}\n  changes the computer: {'yes' if it['changes'] else 'no'}")
            return 0
        return run_item(it, " ".join(a.value), run)
    print("\n".join(render()))
    try:
        said = ask("> ").strip()
    except EOFError:
        said = ""
    if not said:
        return 0
    n, it = find(said.split()[0])
    if not it:
        print(f"no entry {said!r}. NEXT: fk wa list")
        return 2
    value = " ".join(said.split()[1:])
    if it.get("needs") and not value:
        try:
            value = ask(f"{it['needs']}: ").strip()
        except EOFError:
            value = ""
    return run_item(it, value, run)


if __name__ == "__main__":
    sys.exit(main())
