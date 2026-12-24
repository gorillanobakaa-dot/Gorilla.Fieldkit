#!/usr/bin/env python3
"""
Lookup-ServiceDocs.py - for every service a profile would disable, find what
the offline Microsoft corpus actually says about it.

WHY THIS EXISTS
  The first version of the service profiles was built from two things: a
  harvest of Microsoft's per-service guidance table, and reasoning about
  categories. That missed the obvious third source - the 6 GB documentation
  corpus sitting on this machine, which discusses these services in prose.

  The cost of that omission was concrete. StorSvc, DsSvc, NcbService and
  TimeBrokerSvc all declare ZERO dependents, so the dependency graph called
  them safe, and they went into a profile. They are documented. Reading the
  documentation first would have kept them out.

HOW IT SEARCHES
  The corpus ships as a Chroma store whose text lives in an FTS5 table with a
  TRIGRAM tokenizer. Trigram matching is substring matching, so a MATCH on a
  service name is fast but noisy - it will happily return a chunk that merely
  contains those three-letter sequences. So: MATCH to narrow, then an exact
  case-sensitive containment test in Python to decide, then a word-boundary
  test to rank. Read-only; the store is opened with mode=ro.

WHAT IT REPORTS
  Per service: how many corpus chunks mention it, which documents, and any
  sentence stating a CONSEQUENCE - the "if this service is stopped..." prose
  that says what breaks. Services with a consequence sentence are printed
  first, because those are the ones a profile author needs to have read.

USAGE
  python Lookup-ServiceDocs.py                     # every profile
  python Lookup-ServiceDocs.py --profile super
  python Lookup-ServiceDocs.py --service StorSvc   # one service, full detail
  python Lookup-ServiceDocs.py --undocumented      # only those with no hits
"""

import argparse
import io
import json
import os
import re
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROFILES = os.path.join(ROOT, "modules", "06-services", "profiles.json")
DEFAULT_STORE = r"C:\Users\Username\Documents\Microsoft.Knowledge\store\chroma.sqlite3"

# Sentences that state what breaks. Ordered worst first.
CONSEQUENCE = [
    (4, "sign-in",  re.compile(r"unable to log on|will not be able to log on", re.I)),
    (4, "boot",     re.compile(r"will not (be able to )?(start|boot)\b.{0,40}(computer|system)", re.I)),
    (4, "updates",  re.compile(r"not be able to download|updates will not|unable to install updates", re.I)),
    (4, "network",  re.compile(r"network connectivity will|no longer be available on this computer", re.I)),
    (3, "depends",  re.compile(r"services that explicitly depend on it will fail to start", re.I)),
    (3, "security", re.compile(r"security vulnerabilit|will not be protected|protection will", re.I)),
    (2, "function", re.compile(r"if this service is (stopped|disabled)[^.]{0,200}\.", re.I)),
    (2, "hedged",   re.compile(r"may not (work|function|operate) correctly", re.I)),
]

WORD = "[A-Za-z0-9_.-]"


def load_profiles():
    if not os.path.exists(PROFILES):
        print("\n  profiles.json not found at %s\n" % PROFILES)
        sys.exit(2)
    with io.open(PROFILES, encoding="utf-8-sig") as fh:
        return json.load(fh)


def tiers_for(doc, profile):
    order = ["light", "moderate", "super"]
    if profile:
        order = order[: order.index(profile) + 1]
    seen, out = set(), []
    for t in order:
        for e in doc["profiles"][t]["services"]:
            k = e["service"].lower()
            if k in seen:
                continue
            seen.add(k)
            out.append((e["service"], t, e.get("category", ""), e.get("reason", "")))
    return out


FAILED = {}             # service -> why its search did not run


def search(con, name, cap=250):
    """Narrow with trigram FTS, then decide with an exact test.

    The trigram index makes MATCH cheap; it does not make it precise. Every
    hit is re-checked for an exact, case-sensitive occurrence of the service
    name, and separately for a word-boundary occurrence, which is what
    separates 'this document is about StorSvc' from 'this document happens to
    contain those letters'."""
    q = name.replace("'", "''")
    try:
        rows = con.execute(
            "select rowid, string_value from embedding_fulltext_search "
            "where string_value match ? limit ?", (q, cap)).fetchall()
    except sqlite3.OperationalError as why:
        FAILED[name] = str(why)         # not "mentioned nowhere": nobody could look
        return []
    bound = re.compile(r"(?<!%s)%s(?!%s)" % (WORD, re.escape(name), WORD))
    out = []
    for rid, text in rows:
        if name not in text:            # exact, case-sensitive
            continue
        out.append({"id": rid, "text": text, "exact_word": bool(bound.search(text))})
    return out


def doc_of(con, rid):
    row = con.execute(
        "select string_value from embedding_metadata where id=? and key='rel_path'",
        (rid,)).fetchone()
    return row[0] if row else "(unknown)"


def consequences(hits, name):
    """Pull sentences that state what breaks - and ONLY ones that are actually
    about this service.

    The first version scored any consequence sentence found in the same CHUNK,
    which attributed a sentence about power management to SmsRouter and a
    sentence about downloading updates to upnphost. A chunk is several hundred
    words of documentation, often a table of many services; sharing a chunk
    with a service name is not evidence about that service. False attribution
    is the exact failure this project exists to avoid, so the rule is now
    strict: the sentence must name the service, or sit inside the same table
    row as a mention of it."""
    found = []
    bound = re.compile(r"(?<!%s)%s(?!%s)" % (WORD, re.escape(name), WORD))
    for h in hits:
        if not h["exact_word"]:
            continue
        # Markdown tables put a whole service's row on one line; split on row
        # boundaries first so a row cannot borrow its neighbour's sentence.
        for row in h["text"].splitlines():
            if not bound.search(row):
                continue              # this line is not about our service
            if "|" in row:
                # A markdown table row IS one service: the name sits in one
                # cell and the consequence in another, so the row is the unit.
                # (Scoping to the CELL was too strict and found nothing, which
                # is its own kind of wrong answer.)
                for sentence in re.split(r"(?<=\.)\s+", row):
                    if len(sentence) > 400:
                        continue
                    for score, kind, pat in CONSEQUENCE:
                        if pat.search(sentence):
                            found.append((score, kind,
                                          " ".join(sentence.split()), h["id"]))
                            break
            else:
                # Prose: require the service name in the sentence itself,
                # otherwise a neighbouring sentence borrows the attribution.
                for sentence in re.split(r"(?<=\.)\s+", row):
                    if len(sentence) > 400 or not bound.search(sentence):
                        continue
                    for score, kind, pat in CONSEQUENCE:
                        if pat.search(sentence):
                            found.append((score, kind,
                                          " ".join(sentence.split()), h["id"]))
                            break
    found.sort(key=lambda x: -x[0])
    # de-duplicate on the sentence text
    seen, out = set(), []
    for f in found:
        if f[2] in seen:
            continue
        seen.add(f[2])
        out.append(f)
    return out


def first_docs(con, exact, limit):
    docs = []
    for h in exact[: limit * 4]:
        d = doc_of(con, h["id"])
        if d not in docs:
            docs.append(d)
        if len(docs) >= limit:
            break
    return docs


def show_undocumented(undocumented, total):
    print("  NOT MENTIONED anywhere in the corpus (%d of %d)"
          % (len(undocumented), total))
    print("  " + "-" * 72)
    print("  These are the entries resting on category reasoning alone. That is")
    print("  allowed - it is labelled uncited - but it is where to look first when")
    print("  something breaks.")
    print("")
    for r in sorted(undocumented, key=lambda r: r["name"].lower()):
        print("    %-36s %-9s %s" % (r["name"], r["tier"], r["category"]))
    print("")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", default=DEFAULT_STORE)
    ap.add_argument("--profile", choices=["light", "moderate", "super"])
    ap.add_argument("--service")
    ap.add_argument("--undocumented", action="store_true")
    ap.add_argument("--limit-docs", type=int, default=3)
    a = ap.parse_args()

    if not os.path.exists(a.store):
        print("\n  corpus store not found at %s\n  Pass --store PATH.\n" % a.store)
        return 2
    con = sqlite3.connect("file:%s?mode=ro" % a.store.replace("\\", "/"), uri=True)

    if a.service:
        targets = [(a.service, "(explicit)", "", "")]
    else:
        targets = tiers_for(load_profiles(), a.profile)

    print("")
    print("  Service documentation lookup - the offline Microsoft corpus")
    print("  " + "=" * 72)
    print("  %d service(s) to check." % len(targets))
    print("  Trigram FTS narrows; an exact case-sensitive test decides.")
    print("")

    documented, undocumented, with_consequence = [], [], []
    for name, tier, category, reason in targets:
        hits = search(con, name)
        if name in FAILED:
            print("  QUERY FAILED for %s: %s" % (name, FAILED[name]))
            continue
        exact = [h for h in hits if h["exact_word"]]
        cons = consequences(hits, name)
        rec = {"name": name, "tier": tier, "category": category, "reason": reason,
               "hits": len(hits), "exact": len(exact), "cons": cons,
               "docs": first_docs(con, exact, a.limit_docs)}
        (documented if exact else undocumented).append(rec)
        if cons:
            with_consequence.append(rec)

    if a.undocumented:
        show_undocumented(undocumented, len(targets))
        return 1 if FAILED else 0

    print("  SERVICES WITH A DOCUMENTED CONSEQUENCE (%d) - read these first"
          % len(with_consequence))
    print("  " + "-" * 72)
    for r in sorted(with_consequence, key=lambda r: (-r["cons"][0][0], r["name"].lower())):
        top = r["cons"][0]
        flag = "SEVERE" if top[0] >= 4 else ("warn  " if top[0] == 3 else "notice")
        print("    %s %-30s [%s/%s]" % (flag, r["name"], r["tier"], r["category"]))
        print("           %s" % (top[2][:190]))
        if r["docs"]:
            print("           source: %s" % r["docs"][0])
    print("")
    print("  SUMMARY")
    print("  " + "-" * 72)
    print("    checked                      : %d" % len(targets))
    print("    mentioned in the corpus      : %d" % len(documented))
    print("    NOT mentioned at all         : %d   (--undocumented to list them)"
          % len(undocumented))
    print("    with a stated consequence    : %d" % len(with_consequence))
    print("    NOT LOOKED UP (query failed) : %d" % len(FAILED))
    print("")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
