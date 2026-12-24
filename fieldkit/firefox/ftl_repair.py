"""Repair Fluent (.ftl) files that a brand-rebrand pass poisoned, and the gate that proves they parse.

Three failures came out of a blind `sed s/Firefox/Gorilla/` over the locale files (SECOND.BRAIN lessons, 2026-07-31),
and each is silent: no error, the UI just loses text, menu items or buttons.

  dedup-brand    "Gorilla Gorilla" -> "Gorilla": repeated rebrand passes doubled the visible text.
  variant-keys   `{ PLATFORM() -> [Gorilla windows] ...}`: the brand word got into a variant key, the whole message
                 parses as Junk and disappears. Only keys are rewritten, never text.
  graft          messages the pristine (vanilla) tree has and the branded tree lacks, appended verbatim under a
                 `# GORILLA REPAIR` comment (vanilla strings use `{ -brand-* }` terms, so branding still flows).
  gate           every .ftl parsed: 0 Junk is a pass. Uses `fluent.syntax` when it is installed; without it the gate
                 still catches the variant-key poison by pattern and says so.

Every command is a dry run unless `--apply` is given. Files are read and written as bytes, so line endings stay.
Usage: python -m fieldkit.firefox.ftl_repair COMMAND TREE [--vault VANILLA_TREE] [--brands A,B] [--apply] [--json]
Exit codes: 0 fine, 3 findings (a gate failure, or something to repair), 2 bad usage.
"""
import argparse
import json
import re
import sys
from pathlib import Path

DEFAULT_BRANDS = ("Gorilla", "Unleashed")
PLATFORM_TOKENS = "windows|macos|linux|other|ios|android"
LOCALE_ROOTS = ("browser/locales", "toolkit/locales")
KEY_RE = re.compile(r"^(\s*\*?\[)([^\]\n]*?)(\])", re.M)
BLOCK_ID = re.compile(r"^(-?[a-zA-Z][a-zA-Z0-9_-]*) =")
MARK = "# GORILLA REPAIR"


def ftl_files(tree):
    """Every .ftl of the locale folders of a Firefox source tree (browser, toolkit, each branding)."""
    tree = Path(tree)
    roots = [tree / r for r in LOCALE_ROOTS] + sorted(tree.glob("browser/branding/*/locales"))
    out = []
    for root in roots:
        if root.is_dir():
            out.extend(sorted(root.rglob("*.ftl")))
    return out


def _read(p):
    return Path(p).read_bytes().decode("utf-8")


def _write(p, text):
    Path(p).write_bytes(text.encode("utf-8"))


def dedup_text(text, brands=DEFAULT_BRANDS):
    """(new text, number of collapses). Loops until stable so a triple collapses too. IDs never hold a space."""
    n = 0
    for b in brands:
        pair = f"{b} {b}"
        while pair in text:
            n += text.count(pair)
            text = text.replace(pair, b)
    return text, n


def fix_variant_keys_text(text, brands=DEFAULT_BRANDS):
    """(new text, number of keys changed): `[Gorilla windows]` and `[windows Gorilla]` -> `[windows]`."""
    brand = "(?:" + "|".join(re.escape(b) for b in brands) + ")"
    changed = 0

    def fix(m):
        nonlocal changed
        k = re.sub(rf"\b{brand} ({PLATFORM_TOKENS})\b", r"\1", m.group(2))
        k = re.sub(rf"\b({PLATFORM_TOKENS}) {brand}\b", r"\1", k)
        if k != m.group(2):
            changed += 1
        return m.group(1) + k + m.group(3)

    return KEY_RE.sub(fix, text), changed


def blocks(text):
    """{message or term id: its text block}; terms (-brand) count, they were the gap of the first version."""
    out, cur_id, cur = {}, None, []
    for ln in text.splitlines(keepends=True):
        m = BLOCK_ID.match(ln)
        if m or (ln.strip() and ln[0] not in " \t" and not ln.startswith("#")):
            if cur_id:
                out[cur_id] = "".join(cur)
            cur_id, cur = (m.group(1), [ln]) if m else (None, [])
        elif cur_id is not None:
            cur.append(ln)
    if cur_id:
        out[cur_id] = "".join(cur)
    return out


def missing_blocks(tree_text, vault_text):
    """(ids the vault has and the tree lacks, ids the tree has and the vault lacks) - extras are never removed."""
    vb, tb = blocks(vault_text), blocks(tree_text)
    return [i for i in vb if i not in tb], [i for i in tb if i not in vb]


def graft_text(tree_text, vault_text):
    """(text with the missing vanilla blocks appended, the ids grafted)."""
    miss, _ = missing_blocks(tree_text, vault_text)
    if not miss:
        return tree_text, []
    vb = blocks(vault_text)
    out = tree_text.rstrip("\n")
    out += (f"\n\n{MARK}: messages required by this Firefox version,\n"
            "# grafted verbatim from the vanilla tree (branding flows through the -brand terms).\n")
    for i in miss:
        b = vb[i]
        out += b if b.endswith("\n") else b + "\n"
    return out, miss


def junk_in(text):
    """Junk entries as (offset, snippet). Needs fluent.syntax; returns None when it is not installed."""
    try:
        from fluent.syntax import parse
    except ImportError:
        return None
    return [(e.span.start, text[e.span.start:e.span.start + 70].replace("\n", "\\n"))
            for e in parse(text).body if type(e).__name__ == "Junk"]


def poison_in(text, brands=DEFAULT_BRANDS):
    """Variant keys that still hold a brand word with a platform token: the poison the gate must always catch."""
    _, n = fix_variant_keys_text(text, brands)
    return n


def run(command, tree, vault=None, brands=DEFAULT_BRANDS, apply=False):
    """Run one command over a tree. Returns {"command", "files": {rel: count}, "findings": int, ...}."""
    if apply and command != "gate":
        from ..method import undo
        with undo.record("setting", ftl_files(Path(tree)), what=f"of the locale files ({command})"):
            return _run(command, tree, vault, brands, apply)
    return _run(command, tree, vault, brands, apply)


def _gate(tree, files, brands, res):
    """Count poison and Junk per file. Junk can only be seen with the parser: the result says whether it was there."""
    parser = bool(files)
    for f in files:
        text = _read(f)
        junk = junk_in(text)
        parser = parser and junk is not None
        n = poison_in(text, brands) + len(junk or [])
        if n:
            res["files"][str(f.relative_to(tree)).replace("\\", "/")] = n
            res["findings"] += n
    res["parser"] = "fluent.syntax" if parser else "pattern only (fluent.syntax is not installed)"
    return res


def _not_checked(res):
    """Why a gate without a finding is no pass, or None."""
    if res["command"] != "gate" or res["findings"] or res["parser"] == "fluent.syntax":
        return None
    return ("no text file was found" if not res["scanned"] else
            "Junk needs the Python package fluent.syntax, which is not installed")


def _run(command, tree, vault=None, brands=DEFAULT_BRANDS, apply=False):
    tree = Path(tree)
    files = ftl_files(tree)
    res = {"command": command, "apply": apply, "files": {}, "findings": 0, "scanned": len(files)}
    if command == "gate":
        return _gate(tree, files, brands, res)
    if command == "graft":
        if not vault:
            raise ValueError("graft needs --vault: the pristine tree to take the missing messages from")
        vault = Path(vault)
        for f in files:
            rel = f.relative_to(tree)
            vf = vault / rel
            if not vf.is_file():
                continue
            new, ids = graft_text(_read(f), _read(vf))
            if ids:
                res["files"][str(rel).replace("\\", "/")] = len(ids)
                res["findings"] += len(ids)
                if apply:
                    _write(f, new)
        return res
    fn = {"dedup-brand": dedup_text, "variant-keys": fix_variant_keys_text}.get(command)
    if fn is None:
        raise ValueError(f"unknown command {command!r}")
    for f in files:
        text = _read(f)
        new, n = fn(text, brands)
        if n:
            res["files"][str(f.relative_to(tree)).replace("\\", "/")] = n
            res["findings"] += n
            if apply:
                _write(f, new)
    return res


def _next(a, found):
    """The one thing to do now, for the last line."""
    if not found:
        return "nothing to do"
    if a.command == "gate":
        return "run variant-keys and dedup-brand on this tree with --apply, then gate again"
    return "rebuild, then flush the profile's startupCache" if a.apply else "fix with --apply, then run gate again"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ftl-repair", description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["dedup-brand", "variant-keys", "graft", "gate"])
    ap.add_argument("tree", help="the Firefox source tree (the folder holding browser/ and toolkit/)")
    ap.add_argument("--vault", help="graft: the pristine tree")
    ap.add_argument("--brands", default=",".join(DEFAULT_BRANDS), help="brand words, comma separated")
    ap.add_argument("--apply", action="store_true", help="write the repair (default: a dry run)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    brands = tuple(b for b in a.brands.split(",") if b)
    try:
        res = run(a.command, a.tree, a.vault, brands, a.apply)
    except (ValueError, OSError) as e:
        print(f"ftl-repair: {e}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(res, indent=1))
    else:
        for rel, n in res["files"].items():
            print(f"{n:5d}  {rel}")
        verb = "found" if a.command == "gate" else "written" if a.apply else "found (dry run)"
        print(f"{a.command}: {res['findings']} {verb} in {len(res['files'])} of {res['scanned']} files"
              + (f"; parser: {res['parser']}" if "parser" in res else ""))
        print("NEXT: " + _next(a, res["findings"]))
    why = _not_checked(res)
    if why:
        print(f"NOT CHECKED: {why}", file=sys.stderr)
        return 2
    return 3 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
