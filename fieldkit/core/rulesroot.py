# Version: 1.0.0 · updated 26-12-15
"""Where the rules/ folder is when Fieldkit runs from an installed wheel (G15.23).

A wheel puts the code in site-packages, where `<code root>/rules/rules.yaml` does not exist, so every reader of rules/
crashed (and the keeper rules ran there too, 'not a git repository'). The rules live in the checkout. Order: the code
root itself (a checkout), FIELDKIT_CHECKOUT, the folder the wheel was built from (the install stamp), the main
checkout of a worktree, the `Fieldkit-installed` folder (installed._sibling_installed, as sync.source_tree does).
Pure file reads, no git call. Windows and Linux alike.

2026-12-27: the stamp named a folder that was gone (a test had written it) and nothing else pointed at the checkout:
`fieldkit rules lint`, `rules check` and `rules hooks --held` ended in a FileNotFoundError under site-packages. The
stamp is one pointer, not the only one.
"""
import os
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[2]


def has_rules(p):
    return bool(p) and (Path(p) / "rules" / "rules.yaml").is_file()


def _sibling(env):
    from . import installed
    return installed._sibling_installed(env)


def _asked(code_root, env, stamp, sibling):
    """Every folder asked for rules/, in order; the sibling folder last and only when reached (it imports more)."""
    yield code_root
    yield env.get("FIELDKIT_CHECKOUT")
    try:
        from . import editable
        yield (stamp if stamp is not None else editable.read_stamp()).get("source")
        yield editable.main_checkout(code_root)
    except Exception:
        pass
    try:
        yield (sibling or _sibling)(env)     # looked up at the call: a test swaps `_sibling`
    except Exception:
        pass


def rules_root(code_root=None, env=None, stamp=None, sibling=None):
    """-> the folder holding rules/rules.yaml: `code_root` when it has it, else the checkout the install came from."""
    code_root = Path(code_root or CODE_ROOT)
    env = os.environ if env is None else env
    for c in _asked(code_root, env, stamp, sibling):
        if has_rules(c):
            return Path(c)
    return code_root                        # nothing found: `missing_line` says so in one line (G19.257)


def missing_line(code_root=None, env=None, stamp=None, sibling=None):
    """-> None when a folder holds rules/rules.yaml, else ONE plain line naming every folder asked (G19.257).

    A command a hook names (`fieldkit rules hooks --held`) says this line and ends with code 1; it never ends in a
    traceback under site-packages."""
    code_root = Path(code_root or CODE_ROOT)
    env = os.environ if env is None else env
    seen = []
    for c in _asked(code_root, env, stamp, sibling):
        if has_rules(c):
            return None
        if c and str(c) not in seen:
            seen.append(str(c))
    return ("fieldkit rules: no folder holds rules/rules.yaml. Asked: " + "; ".join(seen)
            + ". Set FIELDKIT_CHECKOUT to the Fieldkit folder, or run: fieldkit installed")
