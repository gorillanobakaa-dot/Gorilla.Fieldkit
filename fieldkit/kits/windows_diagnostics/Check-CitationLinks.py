#!/usr/bin/env python3
"""
Check-CitationLinks.py - confirm that every Microsoft page this project cites
still exists on learn.microsoft.com.

WHY
  Every citation is verified OFFLINE against the corpus (Build-ReferenceLibrary.py).
  What a reader sees, though, is the learn.microsoft.com link. A dead link on a
  project whose whole point is "check it yourself, we do not make things up"
  would undo that point. Microsoft moves and retires pages; this catches it.

WHAT IT DOES
  1. Reads decision-records/references.xml (build it first).
  2. Translates each cited corpus file to its learn.microsoft.com page with the
     SAME table the builder uses, so the two can never disagree.
  3. Sends one HEAD request per unique page ("does this exist?" - headers only,
     a few hundred bytes each) and follows redirects.
  4. CONTROL: first asks for a page that cannot exist. If the site answers 200
     for that, a 200 means nothing, and the tool stops without a verdict.

  Needs internet. About 60 requests, well under 0.5 MB in total.

EXIT
  0 every page answers 200 at its own address
  1 at least one page is missing (404/410) or moved (redirected elsewhere)
  2 no verdict possible: the control failed, or the network is unavailable

READ-ONLY. Changes no file.

USAGE:  python Check-CitationLinks.py [--quiet]
"""

import argparse
import importlib.util
import os
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

_spec = importlib.util.spec_from_file_location("builder", os.path.join(HERE, "Build-ReferenceLibrary.py"))
builder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(builder)

CONTROL_URL = "https://learn.microsoft.com/en-us/windows/privacy/this-page-cannot-exist-citation-control"


def head(url):
    req = urllib.request.Request(url, method="HEAD",
                                 headers={"User-Agent": "Mozilla/5.0 (citation link check)"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, url
    except Exception as e:  # network down, DNS, timeout
        return 0, str(e)[:100]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    lib = os.path.join(ROOT, "decision-records", "references.xml")
    if not os.path.exists(lib):
        print("\n  No references.xml. Run Build-ReferenceLibrary.py first.\n")
        return 2

    pages = {}
    for r in ET.parse(lib).getroot().iter("reference"):
        rel = r.find("locator").get("corpus-path")
        pages.setdefault(rel, []).append(r.get("id"))

    print("")
    print("  Citation links - do the Microsoft pages still exist?")
    print("  " + "-" * 72)

    code, _ = head(CONTROL_URL)
    if code == 0:
        print("    No network. Nothing was checked.\n")
        return 2
    if code == 200:
        print("    CONTROL FAILED: the site answered 200 for a page that cannot exist,")
        print("    so a 200 proves nothing today. No verdict.\n")
        return 2
    print("    control   : a made-up page answered %d, as it should" % code)

    bad = []
    for rel in sorted(pages):
        url = builder.url_for_corpus(rel)
        if not url:
            bad.append((rel, "", "no translation rule for this corpus folder"))
            continue
        code, final = head(url)
        moved = code == 200 and final.rstrip("/").lower() != url.rstrip("/").lower()
        if code != 200 or moved:
            why = ("moved to %s" % final) if moved else ("HTTP %s" % code)
            bad.append((rel, url, why))
        elif not args.quiet:
            print("    ok  %s" % url)

    print("")
    print("    pages checked : %d  (behind %d citations)" % (len(pages), sum(len(v) for v in pages.values())))
    print("    problems      : %d" % len(bad))
    for rel, url, why in bad:
        print("      %s  %s" % (", ".join(pages[rel]), why))
        print("        corpus: %s" % rel)
        if url:
            print("        link  : %s" % url)
    print("")
    if bad:
        print("  RESULT: some cited pages are gone or moved. Do not publish these links.\n")
        return 1
    print("  RESULT: every cited Microsoft page exists at the published address.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
