"""End to end: test and build fieldkit-find, then use it only through `fieldkit find`, on the real list."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from fieldkit.core import uilang
from fieldkit.desk import finder, findlist

ROOT = Path(__file__).resolve().parents[2]
os.environ["FIELDKIT_LANG"] = "en"
# clippy: only what costs time or memory fails. The names stand here and not in Cargo.toml: the shipped programs are tied to
# the exact source, and a lint table would ask for four new builds of the same program.
LINTS = ["--", "-D", "clippy::perf", "-A", "clippy::large_enum_variant", "-D", "clippy::inefficient_to_string",
         "-D", "clippy::trivially_copy_pass_by_ref", "-D", "clippy::unnecessary_wraps", "-D", "clippy::redundant_clone"]
for verb in ("test", "build", "clippy"):
    subprocess.run(["cargo", verb, "--release", "--offline", "--locked", *(LINTS if verb == "clippy" else [])], cwd=ROOT / "rust" / "fieldkit-find", check=True)


def find(*words, typed=None):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "find", *words], input=typed, capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    assert r.returncode == 0, (words, r.stdout, r.stderr)
    return r.stdout


def ids(*words):
    line = find("--json", *words)
    assert len(line.encode()) < 513, line
    return [x["id"] for x in json.loads(line)["results"]]


# The searches that went wrong in the audit of 2026-12-05, and the one on the opening screen.
for words, want in (
        ("tool lmstudio", "alias:lmstudio-log"),
        ("why is my local model slow", "tool:models"),
        ("LLM", "tool:models-menu"),
        ("my computer gets too hot", "tool:thermal-monitor"),
        ("keep my laptop cool", "tool:thermal-monitor"),
        ("word file safe to send", "tool:office"),
        ("calculatorul se incinge", "tool:thermal-monitor"),
        ("delete a file", "tool:gorilla-size-recycle"),
        ("fna", "skill:fieldkit-fan-control-test"),
        ("SITREP", "tool:sitrep"),
        ("tool list", "command:tools list"),
        ("size find", "tool:gorilla-size-find"),
        ("dude i wanna make my computer faster", "tool:hog"),
        ("vreau să curăț discul", "tool:gorilla-size"),
        ("caut un fișier", "tool:gorilla-size-find"),
        ("send my branch to github", "command:ship push"),
        ("move files to the trash", "tool:gorilla-size-recycle"),
        ("find duplicates", "tool:gorilla-size-dupes")):
    got = ids(*words.split())
    assert want in got[:1], (words, want, got)
assert "build-recipe:firefox-windows" in ids("build", "firefox", "windows"), ids("build", "firefox", "windows")
assert "build-recipe:firefox-windows" in ids("firfox", "bild", "windos"), ids("firfox", "bild", "windos")
assert "did you mean" in find("lmstudoi"), find("lmstudoi")
assert "fieldkit cards show models" in find("--show", "tool:models")
assert ids("bake", "a", "chocolate", "cake", "tomorrow") == [], ids("bake", "a", "chocolate", "cake", "tomorrow")
guided = find(typed="my computer gets too hot\n1\n1\n0\n")
assert "What do you want to do?" in guided and "Type 1 for: My computer gets too hot" in guided, guided
offers = "Type 1 for: Read how to use it" if sys.platform == "darwin" else "Type 1 for: Do it now\nType 2 for: Read how to use it"   # no heat check on macOS
assert offers in guided and "fieldkit cards show" not in guided, guided
shelf = find(typed="1\n2\n1\n0\n")                # numbers only: things I can do, My computer, the first one
assert "Type 2 for: My computer" in shelf and "Type 1 for: Do it now" in shelf and "fieldkit cards show" not in shelf, shelf
assert "Which" not in find(typed="LLM\n0\n") and "AI models on this computer:" in find(typed="LLM\n0\n")
# Started from its screen: the question, the answer, and no change without a person who writes yes.
with tempfile.TemporaryDirectory() as home:
    note = Path(home) / "a note.txt"
    note.write_text("keep me", encoding="utf-8")
    if shutil.which("gorilla-size"):
        said = find("--start", "tool:gorilla-size-recycle", typed=f"{note}\nyes\n")
        assert "Nothing was changed." in said and note.is_file(), said
    if sys.platform != "darwin":                          # privacy-scan does not run on a Mac, and is not asked about there
        asked = find("--start", "tool:privacy-scan", typed=f"4\n{home}\n")       # heat emergency: it asks WHERE first
        assert "Where should it look?" in asked and "Which folder?" in asked, asked
# The same at a real terminal, with no command but the sentence: found, started, answered, left.
sys.path.insert(0, str(Path(__file__).parent))
import at_terminal  # noqa: E402
seen = at_terminal.screen([sys.executable, "-m", "fieldkit", "my", "computer", "is", "slow"], "1\n1\n0\n")
assert "Type 1 for: My computer is slow" in seen and "Type 1 for: Do it now" in seen and "These programs use the most now" in seen, seen
seen = at_terminal.screen([sys.executable, "-m", "fieldkit"], "0\n")
assert "What do you want to do?" in seen, seen
seen = at_terminal.screen([sys.executable, "-m", "fieldkit.aliases"], "my computer is slow\n0\n")
assert "Type 1 for: Find what I can do" in seen and "Type 1 for: My computer is slow" in seen, seen
# Everyday sentences: nearly all of those the words were written for, and most of those they were not.
import yaml  # noqa: E402
os.environ["FIELDKIT_LANG"] = "en"
for name, tools in yaml.safe_load(ROOT.joinpath(".github/e2e/find_sentences.yaml").read_text(encoding="utf-8")).items():
    # G17.50: only the languages Fieldkit offers are asked; the sentences in the others stay in the file, unused.
    said = [(tool, words) for tool, langs in tools.items() for code, words in langs.items() if code in uilang.LANGUAGES]
    spoken = {code for langs in tools.values() for code in langs}
    assert name == "unseen_other" or spoken >= set(uilang.LANGUAGES), (name, "an offered language has no sentence")
    missed = [(words, tool) for tool, words in said if (finder.search(words.split()) or [])[:1] != ["tool:" + tool]]
    print(f"sentences, {name}: {len(said) - len(missed)} of {len(said)}")
    assert len(missed) <= ({"unseen": 10, "unseen_other": 14}.get(name, 1)), (name, missed)
# Dyslexic typing in Romanian, and a request about something else stays without an answer (tester, 2026-12-07).
os.environ["FIELDKIT_LANG"] = "ro"
assert ids("calculatoru", "e", "pre", "cladd")[:1] == ["tool:thermal-monitor"], ids("calculatoru", "e", "pre", "cladd")
assert ids("vreau", "sa", "coc", "o", "prajitura", "maine") == [], ids("vreau", "sa", "coc", "o", "prajitura", "maine")
os.environ["FIELDKIT_LANG"] = "en"
# A Romanian screen has no English row where a Romanian sentence exists (tester, 2026-12-07).
os.environ["FIELDKIT_LANG"] = "ro"
back = find(typed="retele wifi din jur\n0\n")
assert "rețelele Wi-Fi din jur" in back and "Show wifi networks" not in back, back
os.environ["FIELDKIT_LANG"] = "en"
# The same jobs in every language, with the screens in English and then in that language.
for code, words, want in (
        ("ro", "laptopul e fierbinte", "tool:thermal-monitor"), ("ro", "curat discul", "tool:gorilla-size"),
        ("es", "mi computadora esta lenta", "tool:hog"), ("es", "borrar un archivo", "tool:gorilla-size-recycle"),
        ("pt", "o meu computador esta lento", "tool:hog"), ("pt", "arquivos duplicados", "tool:gorilla-size-dupes"),
        ("it", "il portatile scotta, la ventola fa rumore", "tool:thermal-monitor"), ("it", "leggere un pdf", "tool:office")):
    for screens in ("en", code):
        os.environ["FIELDKIT_LANG"] = screens
        got = finder.search(words.split()) or []            # G19.55: in process, as the sentences above (no Python start per pair)
        assert want in got[:1], (screens, words, want, got)
    back = find(typed="1\n2\n1\n2\n0\n")                # numbers only: things I can do, My computer, the first one, read it
    from fieldkit.desk import findlist      # hog is answered by Fieldkit itself: its page gives no command to type
    reads = findlist.languages()[code]["say"]["reads"]
    assert reads in back and "fieldkit hog" not in back and "What do you want to do?" not in back, back
os.environ["FIELDKIT_LANG"] = "en"
assert "computer" in finder.complete(["comp"]), finder.complete(["comp"])
# The other searches give the same first answer. `agent discover` offers only what runs on this system.
hot = "power-control" if sys.platform == "darwin" else "thermal-monitor"
for command, want in ((["tools", "find", "fna"], "thermal-monitor"), (["agent", "discover", "fna"], hot),
                      (["skills", "find", "what", "was", "done", "and", "what", "is", "left"], "fieldkit-sitrep")):
    r = subprocess.run([sys.executable, "-m", "fieldkit", *command], capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert want in r.stdout, (command, r.stdout, r.stderr)
# Copied somewhere else, without Python, PATH or a home folder: the program and its list are enough.
with tempfile.TemporaryDirectory(prefix="căutare ") as folder:
    alone = Path(folder) / finder.EXE
    shutil.copy2(ROOT / "rust" / "fieldkit-find" / "target" / "release" / finder.EXE, alone)
    findlist.fresh(alone.with_name("fieldkit-find.tsv"))
    bare = {k: v for k, v in os.environ.items() if k.upper() == "SYSTEMROOT"}
    r = subprocess.run([alone], input="ordenador lento\n1\n1\n0\n", capture_output=True, text=True, encoding="utf-8", cwd=folder,
                       env={**bare, "FIELDKIT_LANG": "es"}, timeout=60)
    assert r.returncode == 0 and "fieldkit cards show hog" in r.stdout and "What do you want" not in r.stdout, (r.stdout, r.stderr)
    # The computer's own language never decides: no FIELDKIT_LANG, so English.
    r = subprocess.run([alone], input="0\n", capture_output=True, text=True, encoding="utf-8", cwd=folder,
                       env={**bare, "LANG": "es_ES.UTF-8"}, timeout=60)
    assert "What do you want to do?" in r.stdout, (r.stdout, r.stderr)
if os.environ.get("CI"):                                # never on somebody's own desktop
    made = find("--shortcut")
    assert "Find with Fieldkit" in made and "nothing to do" in find("--shortcut", "--check"), made
    if sys.platform == "darwin":                        # what Finder does with a double-click
        opened = subprocess.run([Path.home() / "Desktop" / "Find with Fieldkit.command"], input="0\n", capture_output=True,
                                text=True, encoding="utf-8", timeout=120)
        assert "What do you want to do?" in opened.stdout, (opened.stdout, opened.stderr)
    find("--shortcut", "--remove")
print("E2E fieldkit-find: PASS")
# And as a person gets it: the downloaded zip, the installer, no Rust (find_new_computer.py).
subprocess.run([sys.executable, str(Path(__file__).with_name("find_new_computer.py"))], check=True)
