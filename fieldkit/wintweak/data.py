"""tweaks.yaml and ids.yaml, and the overlay that points an old card at fieldkit wintweak."""
from pathlib import Path

from ..core import settings

HERE = Path(__file__).resolve().parent


def tweaks():
    return {t["id"]: t for t in settings.read_file(HERE / "tweaks.yaml")["tweaks"]}


def ids():
    """Every card id from before the merge -> {op, tweak, params, file, calls}."""
    return settings.read_file(HERE / "ids.yaml")["ids"]


def module(tweak):
    """The tweaks framework's module behind a tweak (win11/modules.yaml, or the tweak's own `module`)."""
    if tweak.get("module"):
        return dict(tweak["module"], id=tweak["id"])
    from ..win11 import run
    return run.modules()[tweak["id"]]


def overlay(cards):
    """An old card (private, on the computer that has the scripts) starts the tool instead of its script. Its id, title
    and path stay; how it starts, previews and undoes now goes through `fieldkit wintweak`."""
    known = None
    out = []
    for card in cards:
        tid = str(card.get("id", ""))
        if tid.startswith(("tb-windows-tweaks-", "tweaks-")):
            known = ids() if known is None else known
            old = known.get(tid)
            if old:
                start = ["python", "-m", "fieldkit", "wintweak", tid]
                card = dict(card, entry=start)
                if old["op"] in ("apply", "undo"):
                    card["modes"] = {m: start + [f"--{m}"] for m in ("preview", "undo", "verify")}
        out.append(card)
    return out
