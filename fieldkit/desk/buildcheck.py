"""A card never compiles when it starts, and a built program's card names the recipe that builds it (G9.6).

Part of `fieldkit cards check`. Builds happen once, in `fieldkit emerge`; a card starts what was built.
"""
import re
from pathlib import Path

from ..core import settings

#: `cargo run`, `go run`, `dotnet run|watch`, with any options between the two words, also inside a shell string
RUNTIME_COMPILE = re.compile(
    r"(?<![\w-])(?:cargo(?:\.exe)?(?:\s+[+-]\S+(?:\s+(?!run(?![\w-]))[^-\s]\S*)?)*\s+(?:run|r)"
    r"|go(?:\.exe)?\s+run|dotnet(?:\.exe)?\s+(?:run|watch))(?![\w./-])", re.I)
#: where Cargo and MSBuild put what they build
BUILD_OUTPUT = re.compile(r"/target/(?:[^/]+/)?(?:release|debug)/|/bin/(?:[^/]+/)?(?:release|debug)/", re.I)
#: what a project folder of a compiled program holds (Rust, Go, C#, C)
SOURCE_NAMES = ("cargo.toml", "go.mod", "makefile")
SOURCE_SUFFIXES = (".csproj", ".sln", ".vcxproj", ".cs", ".c", ".cpp")


def _built(card) -> bool:
    first = str((card.get("entry") or [""])[0]).replace("\\", "/")
    if BUILD_OUTPUT.search(first):
        return True
    path = card.get("path")
    if not path:
        return False
    folder = Path(settings.expand(str(path), strict=False))
    try:
        return folder.is_dir() and any(f.name.lower() in SOURCE_NAMES or f.suffix.lower() in SOURCE_SUFFIXES
                                       for f in folder.iterdir() if f.is_file())
    except OSError:
        return False


def problems(card, recipes=None) -> list:
    """-> what is wrong with how this card starts; empty when nothing is. recipes: the names emerge knows."""
    if recipes is None:
        from ..emerge import recipe as R
        recipes = R.available()
    out = []
    commands = [card.get("entry")] + list((card.get("modes") or {}).values())
    for command in commands:
        text = command if isinstance(command, str) else " ".join(str(w) for w in command or [])
        found = RUNTIME_COMPILE.search(text)
        if found:
            out.append(f"compiles when it starts (`{found.group(0)}`): build it with an emerge recipe and start the "
                       "built program")
    name = card.get("recipe")
    if name and name not in recipes:
        out.append(f"recipe {name!r} is not an emerge recipe (fieldkit emerge list)")
    elif not name and _built(card):
        out.append("a built program with no `recipe:`: name the emerge recipe that builds it")
    return out
