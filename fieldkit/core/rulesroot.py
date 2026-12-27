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


def rules_root(code_root=None, env=None, stamp=None, sibling=_sibling):
    """-> the folder holding rules/rules.yaml: `code_root` when it has it, else the checkout the install came from."""
    code_root = Path(code_root or CODE_ROOT)
    if has_rules(code_root):
        return code_root
    env = os.environ if env is None else env
    cands = [env.get("FIELDKIT_CHECKOUT")]
    try:
        from . import editable
        cands.append((stamp if stamp is not None else editable.read_stamp()).get("source"))
        m = editable.main_checkout(code_root)
        cands.append(m)
    except Exception:
        pass
    for c in cands:
        if has_rules(c):
            return Path(c)
    try:
        c = sibling(env)                    # asked last and only now: it imports more than the three above
    except Exception:
        c = None
    if has_rules(c):
        return Path(c)
    return code_root                        # nothing found: callers see the usual missing-file error
