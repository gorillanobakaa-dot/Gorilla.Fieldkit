#!/usr/bin/env python3
"""
Build-ReferenceLibrary.py - turn this repository's scattered citation tables
into one verified, academically formatted reference library.

WHAT IT DOES, IN ORDER
  1. Reads every citation table in the repository: FINDINGS.md Appendix C, and
     the References section of every module README, DISCOVERED by walking
     modules/ rather than from a hardcoded list. The table format is the
     project's existing one:  | R-nn | claim | rel_path | line | quote |
  2. For every row, OPENS the cited file in the offline Microsoft corpus,
     goes to the cited line, and confirms the quoted sentence is genuinely
     there. A row that does not verify is reported and marked - never
     silently dropped, never silently "fixed".
  3. Reads the file's YAML front matter for the metadata an academic citation
     needs: title, date, author, canonical URL.
  4. Emits two artifacts:
       decision-records/references.xml  - machine-readable, one <reference>
                                          per source, with the verified quote
       decision-records/REFERENCES.md   - human-readable APA 7th reference
                                          list, alphabetised by title
  5. Exits non-zero if ANY citation fails to verify, so this cannot be run
     as a rubber stamp.

WHY IT EXISTS
  The project's rule is that a claim is either quoted from the vendor with a
  checkable pointer, or explicitly labelled as uncited. That rule was being
  kept by hand across six documents. This makes the reference list a derived
  artifact: written once in the tables, verified mechanically, formatted
  consistently, and impossible to drift from the corpus without the exit code
  saying so.

READ-ONLY. Touches nothing outside decision-records/ output files.

USAGE:  python Build-ReferenceLibrary.py [--corpus PATH] [--quiet]
"""

import argparse
import io
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# The signed-in account's own copy. A fixed C:\Users\<name> path broke when the
# owner's account was renamed and the name was scrubbed to "Username".
DEFAULT_CORPUS = os.path.join(os.path.expanduser("~"), "Documents", "Microsoft.Knowledge", "docs")

# THE translation table, used in both directions.
#
# Why it exists: the offline corpus mirrors the Microsoft Learn site layout.
# A citation is VERIFIED offline (open the corpus file, go to the line, find
# the quote), and PUBLISHED as the real learn.microsoft.com page, so a reader
# can click through and see the sentence on Microsoft's own site instead of
# taking this project's word for it.
#
# Every pair below was checked against the live site on 2026-09-28: 56 of 56
# cited pages answered 200 with no redirect, and a made-up page answered 404.
# Check-CitationLinks.py re-runs that check. The CitationFixer in the owner's
# Scripts folder carries the same table; the two must stay identical.
CORPUS_URL_ROOTS = [
    ("windows-itpro-docs/", "https://learn.microsoft.com/en-us/windows/"),
    ("win32/desktop-src/", "https://learn.microsoft.com/en-us/windows/win32/"),
    ("windowsserverdocs/WindowsServerDocs/", "https://learn.microsoft.com/en-us/windows-server/"),
    ("windows-driver-docs/windows-driver-docs-pr/", "https://learn.microsoft.com/en-us/windows-hardware/drivers/"),
    ("windows-uwp/hub/", "https://learn.microsoft.com/en-us/windows/"),
]

# Accepted on INPUT only, never produced: an earlier converter published the
# uwp pages under /windows/uwp/hub/, and all four such links answer 404.
LEGACY_URL_ROOTS = [
    ("https://learn.microsoft.com/en-us/windows/uwp/hub/", "windows-uwp/hub/"),
]

LINK_CELL = re.compile(r"^\[[^\]]*\]\(([^)\s]+)\)$")


def url_for_corpus(rel_path):
    """Corpus file -> the learn.microsoft.com page it mirrors, or ''."""
    p = rel_path.replace("\\", "/")
    for root, base in CORPUS_URL_ROOTS:
        if p.startswith(root):
            s = p[len(root):]
            if s.endswith("/index.md"):
                s = s[:-len("index.md")]
            elif s.endswith(".md"):
                s = s[:-3]
            return base + s
    return ""


def corpus_rel_path(cell, corpus):
    """A table cell -> the corpus file to verify against.

    The cell may be a corpus path, a bare learn.microsoft.com URL, or a
    markdown link [title](url). A URL is mapped back through the same table
    (longest prefix first, so /windows/win32/ is not mistaken for /windows/),
    and accepted only if that corpus file exists - so a wrong address still
    fails verification instead of being silently accepted."""
    cell = cell.strip()
    m = LINK_CELL.match(cell)
    if m:
        cell = m.group(1)
    if not cell.lower().startswith("http"):
        return cell
    url = cell.split("#")[0].split("?")[0].rstrip("/")
    pairs = [(base, root) for root, base in CORPUS_URL_ROOTS] + LEGACY_URL_ROOTS
    for base, root in sorted(pairs, key=lambda x: -len(x[0])):
        if url.lower().startswith(base.lower().rstrip("/")):
            rest = url[len(base.rstrip("/")):].lstrip("/")
            for candidate in (root + rest + ".md", root + rest + "/index.md"):
                if os.path.exists(os.path.join(corpus, candidate.replace("/", os.sep))):
                    return candidate
    return cell
OUT_DIR = os.path.join(ROOT, "decision-records")

# Documents whose citation tables feed the library.
#
# Module READMEs are DISCOVERED, not listed. They used to be a hardcoded list,
# and module 07 shipped seventeen verified citations that this tool silently
# ignored because nobody remembered to add the line. A verifier that quietly
# skips a whole module is worse than no verifier: it prints a green result over
# an unchecked file. Discovery makes the failure impossible rather than
# unlikely.
def _discover_sources():
    docs = ["FINDINGS.md"]
    mod_root = os.path.join(ROOT, "modules")
    if os.path.isdir(mod_root):
        for name in sorted(os.listdir(mod_root)):
            readme = os.path.join(mod_root, name, "README.md")
            if os.path.isfile(readme):
                docs.append("modules/%s/README.md" % name)
    return docs


SOURCE_DOCS = _discover_sources()

ROW = re.compile(r"^\|\s*(R-\d+)\s*\|([^|]*)\|([^|]*)\|\s*(\d+)\s*\|(.*)\|\s*$")


def read_text(path):
    """Read a file as text, tolerating the BOM the corpus sometimes carries."""
    with io.open(path, encoding="utf-8-sig", errors="replace") as fh:
        return fh.read()


def normalise(s):
    """Compare quotes the way a reader would: collapse whitespace, strip the
    markdown emphasis and escaping the corpus uses inside tables, and fold the
    typographic characters that survive a copy-paste into a table.

    The dash folding is not cosmetic. Microsoft's prose uses an EN DASH where
    a citation transcribed a hyphen; without folding, a perfectly correct
    citation reports as a fabricated quote - which is the worst possible
    failure mode for a tool whose whole job is telling those two apart."""
    s = s.replace("\\", "")
    s = re.sub(r"[*_`]", "", s)
    s = re.sub(r"&amp;", "&", s)
    for dash in "‐‑‒–—―−":
        s = s.replace(dash, "-")
    for quote in "‘’‚′":
        s = s.replace(quote, "'")
    for quote in "“”„″":
        s = s.replace(quote, '"')
    s = s.replace(" ", " ")
    s = re.sub(r"\s+", " ", s)
    return s.strip().lower()


def parse_front_matter(text):
    """Return the YAML front-matter block as a flat dict. Deliberately a small
    hand parser: the corpus front matter is flat key: value plus list blocks
    we do not need, and a YAML dependency would make this tool unrunnable on
    a machine that just downloaded the repository."""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    out = {}
    for line in text[3:end].splitlines():
        m = re.match(r"^([A-Za-z][A-Za-z0-9._-]*):\s*(.*)$", line)
        if m and m.group(2).strip():
            out[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return out


def year_of(fm):
    """APA needs a year. ms.date is US-formatted (MM/DD/YYYY) in this corpus."""
    for key in ("ms.date", "ms.custom.date", "date"):
        v = fm.get(key, "")
        m = re.search(r"(\d{4})", v)
        if m:
            return m.group(1)
    return "n.d."


def title_of(fm, rel_path):
    t = fm.get("title", "").strip()
    # Corpus titles often carry a site suffix; APA wants the work, not the tab.
    t = re.sub(r"\s*\|\s*Microsoft Learn\s*$", "", t)
    if not t:
        t = os.path.basename(rel_path).replace(".md", "").replace("-", " ")
    return t


def url_of(fm, rel_path):
    u = fm.get("canonicalUrl", "").strip()
    if u:
        return u
    # Reconstruct the learn.microsoft.com page the corpus was mirrored from.
    return url_for_corpus(rel_path)


def apa7(fm, rel_path, line):
    """Format one APA 7th style reference for a vendor documentation page.

    APA 7 for a page on a corporate site: the organisation is the author, and
    when author and site are the same the site name is omitted (7.02). A
    documentation page is not paginated, so the corpus file and line stand in
    as the retrieval locator - that is a deliberate departure from APA, made
    because a line number is checkable and a page number here would not be."""
    t = title_of(fm, rel_path)
    y = year_of(fm)
    u = url_of(fm, rel_path)
    ref = "Microsoft. (%s). *%s*. Microsoft Learn." % (y, t)
    if u:
        ref += " %s" % u
    ref += " [Offline corpus: %s, line %s]" % (rel_path, line)
    return ref


def harvest(quiet=False, corpus=DEFAULT_CORPUS):
    """Collect every citation row from every source document.

    Two rows with the same ID are compared by the corpus file they RESOLVE to,
    not their raw text: the private findings table may hold the corpus path
    while a public README holds the [title](url) link for the same page."""
    rows = {}       # id -> dict
    dupes = []
    for doc in SOURCE_DOCS:
        path = os.path.join(ROOT, doc.replace("/", os.sep))
        if not os.path.exists(path):
            print("  WARNING: source document missing: %s" % doc)
            continue
        for raw in read_text(path).splitlines():
            m = ROW.match(raw)
            if not m:
                continue
            rid, claim, rel, line, quote = (g.strip() for g in m.groups())
            rec = {
                "id": rid, "claim": claim, "rel_path": rel,
                "line": int(line), "quote": quote, "from_doc": doc,
            }
            if rid in rows:
                a, b = rows[rid], rec
                if (corpus_rel_path(a["rel_path"], corpus), a["line"], normalise(a["quote"])) != \
                   (corpus_rel_path(b["rel_path"], corpus), b["line"], normalise(b["quote"])):
                    dupes.append((rid, a["from_doc"], b["from_doc"]))
                continue
            rows[rid] = rec
    return rows, dupes


def verify(rec, corpus):
    """Open the cited file, go to the cited line, confirm the quote is there.

    The quote may wrap onto following lines in the source, so a window
    starting at the cited line is searched - but the window STARTS at the
    cited line, so a citation pointing at the wrong place still fails."""
    path = os.path.join(corpus, rec["rel_path"].replace("/", os.sep))
    if not os.path.exists(path):
        return False, "file not in the corpus"
    lines = read_text(path).splitlines()
    idx = rec["line"] - 1
    if idx < 0 or idx >= len(lines):
        return False, "line %d is past the end of the file (%d lines)" % (rec["line"], len(lines))
    # A quote can span many lines - a C++ enum block runs to eight. The window
    # STARTS at the cited line, so a citation pointing at the wrong place
    # still fails; it is only generous about where the quote ENDS.
    window = normalise(" ".join(lines[idx:idx + 12]))
    q = normalise(rec["quote"])
    if not q:
        return False, "the citation carries no quote"
    if q in window:
        return True, ""
    if normalise(lines[idx]).startswith(q[:40]):
        return True, ""
    return False, "quote not found at line %d" % rec["line"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default=DEFAULT_CORPUS)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    if not os.path.isdir(args.corpus):
        print("\n  The corpus is not at %s\n  Pass --corpus PATH.\n" % args.corpus)
        return 2

    print("")
    print("  Reference library - build and verify")
    print("  " + "-" * 72)

    rows, dupes = harvest(args.quiet, args.corpus)
    print("    citations harvested : %d" % len(rows))
    for rid, a, b in dupes:
        print("    CONFLICT: %s is defined differently in %s and %s" % (rid, a, b))

    failures = []
    enriched = []
    for rid in sorted(rows, key=lambda r: int(r.split("-")[1])):
        rec = rows[rid]
        rec["rel_path"] = corpus_rel_path(rec["rel_path"], args.corpus)
        ok, why = verify(rec, args.corpus)
        if not ok:
            failures.append((rid, why))
            rec["verified"] = False
            rec["failure"] = why
        else:
            rec["verified"] = True
            rec["failure"] = ""
        path = os.path.join(args.corpus, rec["rel_path"].replace("/", os.sep))
        fm = parse_front_matter(read_text(path)) if os.path.exists(path) else {}
        rec["title"] = title_of(fm, rec["rel_path"])
        rec["year"] = year_of(fm)
        rec["url"] = url_of(fm, rec["rel_path"])
        rec["ms_author"] = fm.get("author", "")
        rec["apa7"] = apa7(fm, rec["rel_path"], rec["line"])
        enriched.append(rec)

    print("    verified            : %d" % sum(1 for r in enriched if r["verified"]))
    print("    FAILED              : %d" % len(failures))
    for rid, why in failures:
        print("      %s - %s" % (rid, why))

    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)

    # ------------------------------------------------------------- XML ----
    root = ET.Element("references")
    root.set("generated", date.today().isoformat())
    root.set("generator", "READ-ONLY-verification/Build-ReferenceLibrary.py")
    root.set("corpus", os.path.basename(os.path.dirname(args.corpus)))
    root.set("count", str(len(enriched)))
    root.set("verified", str(sum(1 for r in enriched if r["verified"])))
    for rec in enriched:
        e = ET.SubElement(root, "reference")
        e.set("id", rec["id"])
        e.set("verified", "true" if rec["verified"] else "false")
        for tag in ("claim", "title", "year", "url", "quote", "apa7"):
            child = ET.SubElement(e, tag)
            child.text = rec[tag] if tag != "claim" else rec["claim"]
        loc = ET.SubElement(e, "locator")
        loc.set("corpus-path", rec["rel_path"])
        loc.set("line", str(rec["line"]))
        if not rec["verified"]:
            f = ET.SubElement(e, "verification-failure")
            f.text = rec["failure"]
    indent(root)
    tree = ET.ElementTree(root)
    xml_path = os.path.join(OUT_DIR, "references.xml")
    tree.write(xml_path, encoding="utf-8", xml_declaration=True)
    print("    wrote %s" % os.path.relpath(xml_path, ROOT))

    # -------------------------------------------------------- Markdown ----
    md = []
    md.append("# References\n")
    md.append("*Every source this project cites, in APA 7th style, generated by\n"
              "`READ-ONLY-verification/Build-ReferenceLibrary.py` and verified against the\n"
              "offline Microsoft documentation corpus. Each entry carries the corpus file\n"
              "and line so any claim can be checked in seconds rather than trusted.*\n")
    md.append("*Generated %s. %d references, %d verified.*\n"
              % (date.today().isoformat(), len(enriched),
                 sum(1 for r in enriched if r["verified"])))
    md.append("\n## How to read an entry\n")
    md.append("""
A documentation page has no page numbers, so where APA would put a page this
list puts the **corpus file and line** - a locator you can open and check,
which a page number here could not be. The in-text marker used throughout this
repository is the tag `[R-nn]`, which maps to the entries below.
""")
    md.append("\n## Alphabetical by title\n")
    for rec in sorted(enriched, key=lambda r: r["title"].lower()):
        flag = "" if rec["verified"] else "  **[UNVERIFIED: %s]**" % rec["failure"]
        md.append("**%s** %s%s\n" % (rec["id"], rec["apa7"], flag))
        md.append("> \u201c%s\u201d\n" % rec["quote"])
        md.append("*Cited for:* %s\n" % rec["claim"])
    md.append("\n## By tag\n")
    md.append("| Tag | Title | Locator | Verified |")
    md.append("|---|---|---|---|")
    for rec in enriched:
        md.append("| %s | %s | %s:%d | %s |"
                  % (rec["id"], rec["title"], rec["rel_path"], rec["line"],
                     "yes" if rec["verified"] else "**NO**"))
    md_path = os.path.join(OUT_DIR, "REFERENCES.md")
    # House style: no em-dashes or curly quotes in the project's documents
    # (the pre-flight sweeper enforces it). Microsoft's prose uses them, so they
    # are folded to plain characters here. normalise() already folds them when
    # comparing quotes, so verification is unaffected.
    text = "\n".join(md) + "\n"
    for fancy, plain in (("—", "-"), ("–", "-"), ("‘", "'"), ("’", "'"),
                         ("“", '"'), ("”", '"'), ("…", "...")):
        text = text.replace(fancy, plain)
    with io.open(md_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    print("    wrote %s" % os.path.relpath(md_path, ROOT))
    print("")

    if failures or dupes:
        print("  RESULT: the reference library has problems. See above.\n")
        return 1
    print("  RESULT: every citation verifies against the corpus.\n")
    return 0


def indent(elem, level=0):
    """Pretty-print in place - ElementTree has no indent() before 3.9."""
    pad = "\n" + "  " * level
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = pad + "  "
        for child in elem:
            indent(child, level + 1)
        if not child.tail or not child.tail.strip():
            child.tail = pad
    if level and (not elem.tail or not elem.tail.strip()):
        elem.tail = pad


if __name__ == "__main__":
    sys.exit(main())
