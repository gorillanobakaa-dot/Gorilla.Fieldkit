"""Proof that a clean took what its preview named: record before, check after. It only reads.

    aiclean proof record [LIST.txt]     before the clean: every place the preview list names and what is in it now
    aiclean proof check [RECORD.json]   after the clean: which recorded places are gone, which still hold something

With no file, `record` takes the newest preview list (CLEAN-PREVIEW-*.txt) and `check` the newest record.
`check` ends with 3 while a recorded place still holds something; the cleaner's own screen says what it kept on purpose
(a running tool keeps what it touched lately). Like counting the boxes on the list before the removal van comes, and
walking the rooms after it left.

Why (owner order 2026-12-26 21:33): a cleaner that was brought into Fieldkit must still clean everything the original
cleaned. "It said it cleaned" is not proof; the places are.
"""
import glob
import json
import os
import re
import sys
import time

# A tool's heading: `=== kiro  295.0 MB` (clean list) or `=== kiro` (uninstall list). A heading in words ("=== left alone
# on purpose") names what the cleaner keeps and is no tool.
HEAD = re.compile(r"^=== ([\w.-]+)(?:\s+[\d.]+ (?:B|KB|MB|GB|TB))?\s*$")
# One place: `  [group]  12.3 MB  PATH   - what it is`; the uninstall list ends a place found by its name with `  (by name)`.
PLACE = re.compile(r"^\s+\[([\w-]+)\]\s+[\d.]+\s+(?:B|KB|MB|GB|TB)\s+(.+?)(?:\s{3}- .*|\s{2}\(by name\))?$")
SHOWN = 40                                             # places named on the screen; the whole list goes to a file


def measure(path):
    """-> (kind, files, bytes) of what stands at path now; ("gone", 0, 0) when nothing does."""
    if not os.path.lexists(path):
        return "gone", 0, 0
    if not os.path.isdir(path) or os.path.islink(path):
        return "file", 1, _size(path)
    files = size = 0
    for base, _dirs, names in os.walk(path):
        files += len(names)
        size += sum(_size(os.path.join(base, n)) for n in names)
    return "folder", files, size


def _size(path):
    try:
        return os.lstat(path).st_size
    except OSError:
        return 0


def places(lines):
    """-> [(tool, group, path)] of a preview list: the places a clean would move, each under its tool."""
    out, tool = [], ""
    for line in lines:
        line = line.rstrip("\n")
        head = HEAD.match(line)
        tool = head.group(1) if head else tool
        m = PLACE.match(line)
        if m:
            out.append((tool, m.group(1), m.group(2).strip()))
    return out


def record(listing, out=None):
    """Write what every place of the preview list holds now. -> (path of the record, its rows)."""
    with open(listing, encoding="utf-8-sig") as fh:
        found = places(fh)
    rows = []
    for tool, group, path in found:
        kind, files, size = measure(path)
        rows.append({"tool": tool, "group": group, "path": path, "kind": kind, "files": files, "bytes": size})
    out = out or os.path.splitext(listing)[0] + ".record.json"
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"list": listing, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "rows": rows}, fh, indent=1)
    return out, rows


def emptied(row):
    """True when a recorded place is gone now, or is a folder with no file left in it."""
    kind, files, _size_now = measure(row["path"])
    return kind == "gone" or (kind == "folder" and files == 0)


def check(rec):
    """-> (places that were there, of them gone, [rows that still hold something, with what they hold now])."""
    with open(rec, encoding="utf-8") as fh:
        rows = [r for r in json.load(fh)["rows"] if r["kind"] != "gone"]
    left = []
    for r in rows:
        if not emptied(r):
            _kind, files, size = measure(r["path"])
            left.append({**r, "now_files": files, "now_bytes": size})
    return len(rows), len(rows) - len(left), left


def _mb(n):
    return "%.1f MB" % (n / 1e6)


def _say_record(out, rows):
    print("RECORDED %d place(s), %d file(s), %s; %d of them already gone" % (
        len(rows), sum(r["files"] for r in rows), _mb(sum(r["bytes"] for r in rows)), sum(r["kind"] == "gone" for r in rows)))
    for tool in sorted({r["tool"] for r in rows}):
        mine = [r for r in rows if r["tool"] == tool]
        print("  %-22s %5d place(s) %7d file(s) %10s" % (tool, len(mine), sum(r["files"] for r in mine),
                                                        _mb(sum(r["bytes"] for r in mine))))
    print("The record: %s\nNEXT: clean, then: fieldkit aiclean proof check \"%s\"" % (out, out))
    return 0


def _say_check(rec, there, gone, left):
    print("CHECK: %d recorded place(s) were there; %d gone or empty now; %d still hold something" % (there, gone, len(left)))
    for r in left[:SHOWN]:
        print("  LEFT [%s/%s] %d file(s) %s (was %d, %s)  %s" % (r["tool"], r["group"], r["now_files"], _mb(r["now_bytes"]),
                                                                r["files"], _mb(r["bytes"]), r["path"]))
    if not left:
        print("Every recorded place is gone. NEXT: put something back: fieldkit size trash")
        return 0
    out = os.path.splitext(rec)[0] + ".left.json"
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(left, fh, indent=1)
    print("All %d: %s\nNEXT: read what the cleaner kept on purpose (its screen says why); anything else is a fault to report"
          % (len(left), out))
    return 3


def newest(pattern, root=None):
    """The newest file of the cleaner's own folder that matches, or None."""
    if root is None:
        from fieldkit.aiclean import mapper
        root = mapper.out_root()
    found = sorted(glob.glob(os.path.join(root, pattern)), key=os.path.getmtime)
    return found[-1] if found else None


def _file(rest, pattern, what):
    path = rest[0] if rest else newest(pattern)
    if path and os.path.isfile(path):
        return path
    print("fieldkit aiclean proof: no %s%s. Nothing was changed.\nNEXT: fieldkit aiclean slate --only ID --preview"
          % (what, " at %s" % path if path else " found"), file=sys.stderr)
    return None


def cmd(rest):
    verb, rest = (rest[0], rest[1:]) if rest else ("", [])
    if verb == "record":
        listing = _file(rest, "CLEAN-PREVIEW-*.txt", "preview list")
        return _say_record(*record(listing)) if listing else 3
    if verb == "check":
        rec = _file(rest, "*.record.json", "record")
        return _say_check(rec, *check(rec)) if rec else 3
    print(__doc__.strip())
    return 0 if verb in ("", "-h", "--help", "help") else 2
