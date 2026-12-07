"""fieldkit find [words]: say what you want to do and see what Fieldkit has for it. Runs the fieldkit-find program
(rust/fieldkit-find) on a list made from Fieldkit's own metadata. It finds and explains; it never runs what it found.
With no words it asks. Searching FILES is `fieldkit size find`."""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.desk import findlist

EXE = "fieldkit-find.exe" if sys.platform == "win32" else "fieldkit-find"
HELP = """fieldkit find                 asks what you want to do, in your own words
fieldkit find WORDS           up to three results
fieldkit find --json WORDS    the same as one short JSON line (under 512 bytes), for a model or a script
fieldkit find --show ID       one result in full, with the command that explains it
fieldkit find --read ID       how to use it, as a short page
To search files: fieldkit size find"""


def home() -> Path:
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Fieldkit"
    return Path.home() / ".cache" / "fieldkit"


def find_binary() -> Path | None:
    """This checkout's own build first: it belongs to this list's format."""
    built = findlist.ROOT / "rust" / "fieldkit-find" / "target" / "release" / EXE
    if built.is_file():
        return built
    hit = shutil.which("fieldkit-find")
    if hit:
        return Path(hit)
    installed = home() / "bin" / EXE if sys.platform == "win32" else Path.home() / ".local" / "bin" / EXE
    return installed if installed.is_file() else None


def install(ctx=None) -> dict:
    """Copy this checkout's build to the folder every checkout looks in. The last stage of the emerge recipe."""
    built = findlist.ROOT / "rust" / "fieldkit-find" / "target" / "release" / EXE
    folder = home() / "bin" if sys.platform == "win32" else Path.home() / ".local" / "bin"
    folder.mkdir(parents=True, exist_ok=True)
    new = folder / (EXE + ".fieldkit-new")
    shutil.copy2(built, new)
    os.replace(new, folder / EXE)
    return {"ok": True, "installed": str(folder / EXE)}

def carried(records: dict, catalogue: dict) -> dict:
    """What Gorilla OpenCode may point a model at: a tool only when the catalogue has it (reviewed), and no menu shelves."""
    reviewed = {f"tool:{tool['id']}" for tool in catalogue["tools"]}
    return {key: row for key, row in records.items() if row[1] != "topic" and (row[1] != "tool" or key in reviewed)}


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


def search(words: list[str]) -> list[str] | None:
    """The IDs found for `words`, best first; None when the program is not built here."""
    exe = find_binary()
    if exe is None:
        return None
    snapshot = findlist.fresh(home() / "fieldkit-find.tsv")
    r = fkproc.run([str(exe), "--snapshot", str(snapshot), "--compact", *words], capture_output=True, text=True,
                   encoding="utf-8", timeout=15)
    return [x["id"] for x in json.loads(r.stdout)["results"]] if r.returncode == 0 else None

def page(card: dict) -> str:
    """How to use one tool, for a person: what it does, what to type, what it needs, what it changes."""
    entry = list(card.get("entry") or [])
    if entry[:3] == ["python", "-m", "fieldkit"]:
        entry = ["fieldkit", *(part for part in entry[3:] if part != "--json")]
    inputs = card.get("inputs") or []
    need = [i for i in inputs if i.get("required")]
    typed = " ".join([*entry, *(f"{i['flag'] + ' ' if i.get('flag') else ''}{i['name'].upper()}" for i in need)])
    out = [str(card.get("title") or card["id"]), "", f"Type:  {typed or 'fieldkit cards show ' + card['id']}"]
    if need:
        out += ["", "It needs:"] + [f"  {i['name'].upper()}: {i.get('help') or 'a value'}" for i in need]
    more = [i for i in inputs if not i.get("required")]
    if more:
        out += ["", "You can add:"] + [f"  {i.get('flag') or i['name'].upper()}: {i.get('help') or 'a value'}" for i in more[:6]]
        if len(more) > 6:
            out.append(f"  and {len(more) - 6} more: fieldkit cards show {card['id']}")
    return "\n".join([*out, "", "It only reads." if card.get("safety") == "read-only" else "It can change things on this computer."])

def read(record_id: str) -> int:
    kind, _, name = record_id.partition(":")
    if kind == "tool":
        card = next((t for t in findlist.read_yaml(findlist.ROOT / "fieldkit" / "desk" / "tools.yaml")["tools"]
                     if t["id"] == name), None)
        if card:
            print(page(card))
            return 0
    row = findlist.export().get(record_id)
    words = row[5].split() if row else []
    # Only what explains: a build plan or anything else is named, never started.
    if words[:1] != ["fieldkit"] or not (words[-1] == "--help" or words[1:3] in (["recipes", "show"], ["skills", "load"])):
        print(f"Its page: {row[5]}" if row and kind != "topic" else "That is not in the list.")
        return 0 if row else 3
    return fkproc.call([sys.executable, "-m", *words])

def main(argv: list[str]) -> int:
    if argv[:1] in (["--help"], ["-h"]):
        print(HELP)
        return 0
    if argv[:1] == ["--read"] and len(argv) == 2:
        return read(argv[1])
    exe = find_binary()
    if exe is None:
        print("The search program is not built here.\nNEXT: python -m fieldkit emerge run fieldkit-find"
              + (" --var exe=.exe" if sys.platform == "win32" else ""), file=sys.stderr)
        return 1
    if argv:
        option = {"--json": "--compact", "--show": "--inspect", "--stdio": "--stdio"}.get(argv[0])
        argv = [option, *argv[1:]] if option else ["--words", *(argv[1:] if argv[0] == "--" else argv)]
    else:
        argv = ["--python", sys.executable]
    snapshot = findlist.fresh(home() / "fieldkit-find.tsv")
    sys.stdout.flush()
    return fkproc.call([str(exe), "--snapshot", str(snapshot), *argv], stdin=sys.stdin, stdout=sys.stdout,
                       stderr=sys.stderr)
