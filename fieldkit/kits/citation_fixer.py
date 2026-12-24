"""
python -m fieldkit.kits.citation_fixer - make sure every Microsoft citation a READER sees is a real,
clickable learn.microsoft.com link, not a path on your computer.

WHY
  The projects verify each Microsoft quote OFFLINE, against a local mirror of
  the Microsoft Learn site (the msdocs kit). The mirror's
  folder layout matches the site, so every corpus path translates into the
  public page it came from. Readers must get the public page, so they can check
  the quote on Microsoft's own site: that is the whole answer to "trust me bro".

  Private working files (git-ignored) keep corpus paths ON PURPOSE: the offline
  verifier needs them. This tool therefore only polices files git publishes.

WHAT IT CHECKS, in published .md files
  - a corpus path from any of the five mirrored collections
  - a link in the dead /windows/uwp/hub/ form an earlier version produced
  - "Retrieved from local corpus" wording

--fix rewrites them to the live URL, using the SAME translation table as
Build-ReferenceLibrary.py (the two must stay identical; checked 2026-09-28:
56 of 56 cited pages answer 200 at the translated address).

USAGE
  python -m fieldkit.kits.citation_fixer <repo dir>          scan; exit 1 if anything found
  python -m fieldkit.kits.citation_fixer <repo dir> --fix    rewrite, then exit 0
  python -m fieldkit.kits.citation_fixer <dir> --all-files   also scan files git does not track

"""
from fieldkit import proc as fkproc
import argparse
import os
import re
import subprocess
import sys

# corpus root -> live site root. Same as Build-ReferenceLibrary.py.
CORPUS_URL_ROOTS = [
    ("windows-itpro-docs/", "https://learn.microsoft.com/en-us/windows/"),
    ("win32/desktop-src/", "https://learn.microsoft.com/en-us/windows/win32/"),
    ("windowsserverdocs/WindowsServerDocs/", "https://learn.microsoft.com/en-us/windows-server/"),
    ("windows-driver-docs/windows-driver-docs-pr/", "https://learn.microsoft.com/en-us/windows-hardware/drivers/"),
    ("windows-uwp/hub/", "https://learn.microsoft.com/en-us/windows/"),
]
DEAD_URL_ROOTS = [
    ("https://learn.microsoft.com/en-us/windows/uwp/hub/", "https://learn.microsoft.com/en-us/windows/"),
]

# A corpus path: one of the roots, then path characters, ending .md. Not
# preceded by "/" or a letter, so it never matches inside an existing URL.
PATH_RE = re.compile(r"(?<![/\w])(" + "|".join(re.escape(r) for r, _ in CORPUS_URL_ROOTS) + r")([\w./-]+?)\.md\b")
DEAD_RE = re.compile("|".join(re.escape(d) for d, _ in DEAD_URL_ROOTS))
LOCAL_RE = re.compile(r"(?i)Retrieved from local corpus `?([^`\n]+)`?")


def to_url(root, rest):
    base = dict(CORPUS_URL_ROOTS)[root]
    if rest.endswith("/index"):
        rest = rest[:-len("index")]
    return base + rest


def published_md(directory, all_files):
    """The .md files git publishes (tracked or staged). Falls back to every
    .md file when the folder is not a git repository or --all-files is set."""
    if not all_files:
        try:
            out = fkproc.run(["git", "-C", directory, "ls-files", "--cached", "-z", "--", "*.md"],
                                 capture_output=True, text=True, check=True).stdout
            return [os.path.join(directory, p) for p in out.split("\0") if p]
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass
    found = []
    for root, dirs, files in os.walk(directory):
        dirs[:] = [d for d in dirs if d not in (".git", ".gemini")]
        found += [os.path.join(root, f) for f in files if f.endswith(".md") and f != "GEMINI.md"]
    return found


def fix_text(text):
    new = PATH_RE.sub(lambda m: to_url(m.group(1), m.group(2)), text)
    for dead, live in DEAD_URL_ROOTS:
        new = new.replace(dead, live)
    new = LOCAL_RE.sub(lambda m: "Retrieved from " + m.group(1), new)
    new = re.sub(r"(?i)Retrieved from local corpus", "Retrieved from", new)
    return new


def rewrite(path, new):
    try:                                       # the kit also runs as one file: the journal is optional there
        from fieldkit.method import undo
        rec = undo.record("setting", [path], what="of a file (citations fixed)")
    except ImportError:
        import contextlib
        rec = contextlib.nullcontext()
    with rec:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(new)
    print("Fixed citations in: %s" % path)


def main():
    ap = argparse.ArgumentParser(description="Public citations must be live learn.microsoft.com links.")
    ap.add_argument("dir")
    ap.add_argument("--fix", action="store_true", help="rewrite offline paths and dead links to live URLs")
    ap.add_argument("--all-files", action="store_true", help="also check files git does not publish")
    a = ap.parse_args()

    bad = unread = 0
    for path in published_md(a.dir, a.all_files):
        if os.path.basename(path) == "GEMINI.md" or not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
        except (UnicodeDecodeError, OSError) as why:
            print("[NOT READ] %s: %s" % (path, why))      # its links were not looked at: never a clean answer
            unread += 1
            continue
        new = fix_text(text)
        if new == text:
            continue
        if a.fix:
            rewrite(path, new)
        else:
            hits = len(PATH_RE.findall(text)) + len(DEAD_RE.findall(text)) + len(LOCAL_RE.findall(text))
            print("[CITATION VIOLATION] %d offline path(s) or dead link(s) in: %s" % (hits, path))
            bad += 1
    if unread or (bad and not a.fix):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
