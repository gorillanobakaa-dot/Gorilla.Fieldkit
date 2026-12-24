"""Firefox preflight from the lessons of the 154 build (SECOND.BRAIN ERROR_DATABASE and Lessons.Dual.Track) and the
telemetry forensics. Two commands, both read-only:

  tree TREE   source checks, each a failure that cost a build or a launch once:
                transparent-windows   widget.transparent-windows true in StaticPrefList.yaml (ERR-P-007: the whole
                                      window is transparent over the wallpaper)
                buffer-source-alias   BufferSourceBindingFwd.h aliases OwningArrayBufferViewOrArrayBuffer
                                      (ERR-BUILD-008: clang 21 then fails on the generated bindings)
                about-logo-variants   a branding folder with about-logo.svg but a missing or symlinked legacy logo
                                      name (about-logo.png, @2x, -private): ERR-THEME-001, the logo is a black void
                setting-group-duplicate  a settings group registered twice in the preferences config: the
                                      about:preferences links die silently
  prefs FILE  every pref of telemetry_prefs.yaml checked in a user.js, prefs.js or StaticPrefList.yaml: a pref set to
              the wrong value fails; a pref the file does not mention is counted as not set (the default may be on).

Usage: python -m fieldkit.firefox.lesson_preflight tree TREE | prefs FILE [--json]
Exit codes: 0 pass, 3 a check failed, 2 bad usage.
"""
import argparse
import json
import re
import sys
from pathlib import Path
from fieldkit.core.settings import load_yaml
from fieldkit.firefox.words import say

DATA = Path(__file__).resolve().parent / "telemetry_prefs.yaml"
LEGACY_LOGOS = ("about-logo.png", "about-logo@2x.png", "about-logo-private.png")


def _text(p):
    try:
        return Path(p).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def check_transparent(tree):
    t = _text(Path(tree) / "modules/libpref/init/StaticPrefList.yaml")
    if t is None:
        return None
    m = re.search(r"name:\s*widget\.transparent-windows\s*\n\s*type:\s*\S+\s*\n\s*value:\s*(\S+)", t)
    if m and m.group(1).lower() == "true":
        return ["StaticPrefList.yaml sets widget.transparent-windows: true (ERR-P-007: transparent window)"]
    return []


def check_buffer_alias(tree):
    t = _text(Path(tree) / "dom/bindings/BufferSourceBindingFwd.h")
    if t is None:
        return None
    if re.search(r"using\s+OwningArrayBufferViewOrArrayBuffer\s*=|typedef\s+.*OwningArrayBufferViewOrArrayBuffer\s*;", t):
        return ["BufferSourceBindingFwd.h aliases OwningArrayBufferViewOrArrayBuffer (ERR-BUILD-008): revert it to "
                "`class OwningArrayBufferViewOrArrayBuffer;`"]
    return []


def check_logos(tree):
    base = Path(tree) / "browser" / "branding"
    if not base.is_dir():
        return None
    bad = []
    for svg in sorted(base.rglob("about-logo.svg")):
        for name in LEGACY_LOGOS:
            p = svg.parent / name
            if p.is_symlink() or not p.is_file():
                what = "a symlink" if p.is_symlink() else "missing"
                bad.append(f"{p.relative_to(tree).as_posix()}: {what} (ERR-THEME-001: copy the SVG to this name)")
    return bad


def check_setting_groups(tree):
    base = Path(tree) / "browser" / "components" / "preferences" / "config"
    if not base.is_dir():
        return None
    seen, bad = {}, []
    for f in sorted(base.rglob("*.mjs")):
        t = _text(f) or ""
        for m in re.finditer(r"registerGroup\(\s*[\"']([\w.-]+)[\"']", t):
            where = f.relative_to(tree).as_posix()
            if m.group(1) in seen:
                bad.append(f"setting group {m.group(1)!r} is registered in {seen[m.group(1)]} and in {where}")
            else:
                seen[m.group(1)] = where
    return bad


TREE_CHECKS = (("transparent-windows", check_transparent), ("buffer-source-alias", check_buffer_alias),
               ("about-logo-variants", check_logos), ("setting-group-duplicate", check_setting_groups))


def check_tree(tree):
    """{check: [problems]}; a check whose file the tree does not have is None (not applicable)."""
    return {name: fn(tree) for name, fn in TREE_CHECKS}


def load_prefs(path=DATA):
    return load_yaml(Path(path).read_text(encoding="utf-8"))["prefs"]


def _val(raw):
    raw = raw.strip().rstrip(",")
    if raw.lower() in ("true", "false"):
        return raw.lower() == "true"
    if len(raw) >= 2 and raw[0] in "\"'" and raw[-1] == raw[0]:
        return raw[1:-1]
    return raw


def parse_pref_file(text):
    """{name: value} from user_pref("x", v) / pref("x", v) lines and name/type/value triples of a StaticPrefList."""
    out = {}
    for m in re.finditer(r"\b(?:user_)?pref\(\s*[\"']([^\"']+)[\"']\s*,\s*(.*?)\s*\)\s*;", text):
        out[m.group(1)] = _val(m.group(2))
    for m in re.finditer(r"name:\s*([\w.-]+)\s*\n\s*type:\s*\S+\s*\n\s*value:\s*(.*)", text):
        out.setdefault(m.group(1), _val(m.group(2)))
    return out


def check_prefs(text, prefs=None):
    """(wrong, unset): prefs set to something other than `want`, and prefs the file does not mention."""
    prefs = prefs or load_prefs()
    have = parse_pref_file(text)
    wrong, unset = [], []
    for p in prefs:
        n = p["name"]
        if n not in have:
            unset.append(n)
        elif have[n] != p["want"]:
            wrong.append(f"{n} is {have[n]!r}, want {p['want']!r} ({p['why']})")
    return wrong, unset


def _row(name, found):
    return "\n      ".join([f"{'n/a ' if found is None else 'FAIL' if found else 'PASS'}  {name}", *(found or [])])


def _tree(p, as_json):
    """-> (the failed checks, None) or (None, why nothing was checked)"""
    if not p.is_dir():
        return None, "not a folder"
    res = check_tree(p)
    if all(v is None for v in res.values()):
        return None, "not a Firefox source tree, nothing was checked"
    bad = {k: v for k, v in res.items() if v}
    if as_json:
        print(json.dumps({"checks": res, "ok": not bad}, indent=1))
    else:
        print("\n".join(_row(k, v) for k, v in res.items()))
    return bad, None


def _prefs(p, as_json):
    text = _text(p)
    if text is None:
        return None, "cannot read the file"
    wrong, unset = check_prefs(text)
    bad = wrong + unset                      # not mentioned = the browser's own default, which may be on
    if as_json:
        print(json.dumps({"wrong": wrong, "unset": unset, "ok": not bad}, indent=1))
        return bad, None
    for line in [f"FAIL  {w}" for w in wrong] + [f"UNSET {n}" for n in unset]:
        print(line)
    print(say("preflight_count", "{wrong} wrong, {unset} not set in this file (the default may be on)", wrong=len(wrong), unset=len(unset)))
    return bad, None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ff-lesson-preflight", description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["tree", "prefs"])
    ap.add_argument("path")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    bad, why = (_tree if a.command == "tree" else _prefs)(Path(a.path), a.json)
    if why:
        print(f"ff-lesson-preflight: {why}", file=sys.stderr)
        return 2
    print("NEXT: " + ("fix the failed checks before the build" if bad else "nothing to fix"))
    return 3 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
