# Version: 1.0.0 · updated 26-12-15
"""Where the rules/ folder is when Fieldkit runs from an installed wheel (G15.23).

A wheel puts the code in site-packages, where `<code root>/rules/rules.yaml` does not exist, so every reader of rules/
crashed (and the keeper rules ran there too, 'not a git repository'). The rules live in the checkout. Order: the code
root itself (a checkout), FIELDKIT_CHECKOUT, the folder the wheel was built from (the install stamp), the main
checkout of a worktree. Pure file reads, no git call. Windows and Linux alike.
"""
import os
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[2]


def has_rules(p):
    return bool(p) and (Path(p) / "rules" / "rules.yaml").is_file()


def rules_root(code_root=None, env=None, stamp=None):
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
    return code_root                        # nothing found: callers see the usual missing-file error
