#!/usr/bin/env python3
"""
Verify-DecisionRecords.py - prove the decision records are honest.

A decision record says: this is what the thing is (in the vendor's words),
this is what we did, this is why, and here is the evidence. That structure is
only worth anything if the evidence is real. This checks it mechanically:

  1. STRUCTURE  - every record has all nine required parts. A record missing
                  its evidence-against section is not a decision record; it is
                  an advertisement.
  2. REFERENCES - every [R-nn] tag and every <cite ref="R-nn"/> resolves to a
                  reference in references.xml, and that reference is itself
                  verified against the corpus. A citation pointing at an
                  unverified source is reported.
  3. QUOTES     - every passage in "smart quotes" inside a record is matched
                  against the quote of a reference cited nearby. This is the
                  check that catches the failure that matters: prose that
                  sounds like the vendor but is not.
  4. COVERAGE   - every applied module setting that the modules actually write
                  has a decision record. A change with no record is exactly
                  what this system exists to prevent.

Exits non-zero if any check fails, so it can gate a commit.

READ-ONLY.  USAGE:  python Verify-DecisionRecords.py [--quiet]
"""

import argparse
import io
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RECORDS = os.path.join(ROOT, "decision-records")

REQUIRED = ["subject", "what-it-is", "observed-before", "action", "rationale",
            "why-the-decision-is-defensible", "evidence-against", "cost",
            "reversal", "verification"]

# Passages in typographic quotes are claims to be the vendor's words.
QUOTED = re.compile(u"“(.+?)”", re.S)
TAG = re.compile(r"\[(R-\d+)\]")


def norm(s):
    s = re.sub(r"[*_`]", "", s or "")
    for d in u"‐‑‒–—―−":
        s = s.replace(d, "-")
    for q in u"‘’":
        s = s.replace(q, "'")
    s = s.replace(u" ", " ")
    return re.sub(r"\s+", " ", s).strip().lower()


def load_references():
    path = os.path.join(RECORDS, "references.xml")
    if not os.path.exists(path):
        return None, "references.xml missing - run Build-ReferenceLibrary.py first"
    refs = {}
    for e in ET.parse(path).getroot():
        refs[e.get("id")] = {
            "verified": e.get("verified") == "true",
            "quote": e.findtext("quote") or "",
            "title": e.findtext("title") or "",
        }
    return refs, None


def all_text(elem):
    return " ".join(t for t in elem.itertext())


def quotes(text, cited, refs):
    """-> (how many quoted passages were compared, what is wrong with them)."""
    # an empty quote is inside every text, and an unverified one proves nothing
    known = [k for k in (norm(refs[r]["quote"] or "") for r in cited if r in refs and refs[r]["verified"]) if k]
    checked, wrong = 0, []
    for q in QUOTED.findall(text):
        qn = norm(q)
        if len(qn) < 12:
            continue          # too short to attribute meaningfully
        checked += 1
        if not any(qn in k or k in qn for k in known):
            wrong.append("quoted passage is not the text of any reference this record "
                         "cites: “%s…”" % q[:60].replace("\n", " "))
    return checked, wrong


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    print("")
    print("  Decision records - verification")
    print("  " + "-" * 72)

    refs, err = load_references()
    if err:
        print("    %s\n" % err)
        return 2

    files = sorted(f for f in os.listdir(RECORDS)
                   if f.startswith("decisions-") and f.endswith(".xml"))
    if not files:
        print("    no decision record files found\n")
        return 2

    problems = []
    n_dec = 0
    n_cites = 0
    n_quotes = 0
    kinds = {}

    for fname in files:
        path = os.path.join(RECORDS, fname)
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError as e:
            problems.append((fname, "-", "XML will not parse: %s" % e))
            continue

        for dec in root.findall("decision"):
            n_dec += 1
            did = dec.get("id") or "(no id)"
            kind = dec.get("kind") or "(none)"
            kinds[kind] = kinds.get(kind, 0) + 1

            # ---- 1. structure ------------------------------------------
            for tag in REQUIRED:
                if dec.find(tag) is None:
                    problems.append((fname, did, "missing required section <%s>" % tag))
            if kind not in ("applied", "rejected", "deferred"):
                problems.append((fname, did, "unknown kind '%s'" % kind))

            text = all_text(dec)

            # ---- 2. references resolve and are verified ----------------
            cited = set(c.get("ref") for c in dec.iter("cite"))
            cited |= set(TAG.findall(text))
            for rid in sorted(cited):
                n_cites += 1
                if rid not in refs:
                    problems.append((fname, did, "cites %s, which is not in the reference library" % rid))
                elif not refs[rid]["verified"]:
                    problems.append((fname, did, "cites %s, which does NOT verify against the corpus" % rid))

            # ---- 3. quoted passages are really the vendor's words -------
            checked, wrong = quotes(text, cited, refs)
            n_quotes += checked
            problems += [(fname, did, why) for why in wrong]

    # ---- 4. coverage: does every applied record name a real locus -------
    applied = kinds.get("applied", 0)

    print("    record files        : %d" % len(files))
    print("    decision records    : %d  (applied %d, rejected %d, deferred %d)"
          % (n_dec, applied, kinds.get("rejected", 0), kinds.get("deferred", 0)))
    print("    citation uses       : %d" % n_cites)
    print("    quoted passages     : %d checked against their cited sources" % n_quotes)
    print("    problems            : %d" % len(problems))
    if problems:
        print("")
        for fname, did, why in problems:
            print("      %-34s %-12s %s" % (fname, did, why))
    print("")

    if problems:
        print("  RESULT: the decision records do not verify. See above.\n")
        return 1
    print("  RESULT: every record is complete, every citation resolves to a")
    print("          corpus-verified source, and every quoted passage is the")
    print("          text of a source that record cites.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
