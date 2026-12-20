#!/usr/bin/env python3
"""
Export-KnowledgePayload.py - turn the decision records into embeddable payloads.

WHY
  The decision records are written for a person to read and for a tool to
  verify. This produces a third form: chunks with metadata, ready to embed
  into a vector store, so a future model working on this machine can ask
  "why is XblGameSave disabled?" and get the record - the vendor's words, the
  rationale, the counter-evidence and the reversal - instead of guessing, or
  worse, re-deciding from a forum post.

  The offline Microsoft corpus next door is itself a Chroma store built with
  all-MiniLM-L6-v2 (384 dimensions). This payload is deliberately shaped to
  match, so both can be queried the same way and, if wanted, live side by
  side in one collection.

WHAT IT WRITES  (into decision-records/export/)
  knowledge-payload.jsonl  one JSON object per line:
                             {id, document, metadata}
                           `document` is the text to embed. Each decision is
                           emitted as ONE self-contained chunk, because a
                           decision split across chunks retrieves as a
                           half-argument, which is the failure mode this whole
                           system exists to avoid.
  references-payload.jsonl one object per cited source, so a query can also
                           land on the vendor quote directly.
  load-into-chroma.py      a loader that uses the corpus's own bundled model.
  MANIFEST.txt             counts and a SHA-256 of each payload.

READ-ONLY with respect to the repository; writes only under export/.

USAGE:  python Export-KnowledgePayload.py
"""

import hashlib
import io
import json
import os
import sys
import re
import xml.etree.ElementTree as ET
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RECORDS = os.path.join(ROOT, "decision-records")
EXPORT = os.path.join(RECORDS, "export")

LOADER = '''#!/usr/bin/env python3
"""
load-into-chroma.py - load the decision-record payloads into a Chroma store.

Uses the SAME embedding model as the offline Microsoft corpus
(all-MiniLM-L6-v2, 384 dims) so the two are query-compatible.

    pip install chromadb onnxruntime tokenizers numpy

    python load-into-chroma.py --store ./store --collection hardening_decisions

If chromadb misbehaves on Windows (it does - see the corpus's own
ask-semantic.py, which bypasses it), the JSONL is plain text: any vector
store will take it.
"""
import argparse, json, os, sys

def read_jsonl(p):
    with open(p, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", default="./store")
    ap.add_argument("--collection", default="hardening_decisions")
    ap.add_argument("--payload", default="knowledge-payload.jsonl")
    ap.add_argument("--references", default="references-payload.jsonl")
    a = ap.parse_args()

    try:
        os.environ['ANONYMIZED_TELEMETRY'] = 'False'   # telemetry-ok: this line turns chromadb's PostHog telemetry OFF (owner rule)
        import chromadb
        from chromadb.config import Settings
    except ImportError:
        print("chromadb is not installed:  pip install chromadb")
        return 2

    here = os.path.dirname(os.path.abspath(__file__))
    client = chromadb.PersistentClient(path=a.store, settings=Settings(anonymized_telemetry=False))
    col = client.get_or_create_collection(a.collection)

    ids, docs, metas = [], [], []
    for src in (a.payload, a.references):
        p = os.path.join(here, src)
        if not os.path.exists(p):
            continue
        for rec in read_jsonl(p):
            ids.append(rec["id"])
            docs.append(rec["document"])
            metas.append(rec["metadata"])

    if not ids:
        print("nothing to load")
        return 1
    col.upsert(ids=ids, documents=docs, metadatas=metas)
    print("loaded %d chunks into collection '%s' at %s" % (len(ids), a.collection, a.store))
    return 0

if __name__ == "__main__":
    sys.exit(main())
'''


def text_of(elem, tag):
    """Pull the prose out of a section, whether it sits directly on the
    element or in its named child.

    Note the `if own:` rather than `if e.text:` - after pretty-printing, an
    element with children has whitespace as its .text, which is truthy and
    collapses to an empty string. Testing the COLLAPSED value is what makes
    this fall through to the child correctly."""
    e = elem.find(tag)
    if e is None:
        return ""
    own = " ".join((e.text or "").split())
    if own:
        return own
    for child in ("statement", "change", "because", "argument"):
        c = e.find(child)
        if c is not None and c.text:
            return " ".join(c.text.split())
    return ""


def cites_of(elem):
    return sorted(set(c.get("ref") for c in elem.iter("cite") if c.get("ref")))


def main():
    if not os.path.isdir(EXPORT):
        os.makedirs(EXPORT)

    print("")
    print("  Knowledge payload export")
    print("  " + "-" * 72)

    # ---------------------------------------------------- references ----
    refs = {}
    rpath = os.path.join(RECORDS, "references.xml")
    if os.path.exists(rpath):
        for e in ET.parse(rpath).getroot():
            refs[e.get("id")] = {
                "quote": e.findtext("quote") or "",
                "title": e.findtext("title") or "",
                "apa7": e.findtext("apa7") or "",
                "claim": e.findtext("claim") or "",
                "url": e.findtext("url") or "",
                "path": e.find("locator").get("corpus-path") if e.find("locator") is not None else "",
                "line": e.find("locator").get("line") if e.find("locator") is not None else "",
                "verified": e.get("verified") == "true",
            }

    ref_lines = []
    for rid, r in sorted(refs.items(), key=lambda kv: int(kv[0].split("-")[1])):
        doc = (
            "Microsoft documentation source %s. %s\n"
            "Quoted text: \"%s\"\n"
            "Cited in this project for: %s\n"
            "Locator: %s line %s. %s"
            % (rid, r["title"], r["quote"], r["claim"], r["path"], r["line"], r["apa7"])
        )
        ref_lines.append(json.dumps({
            "id": "ref-%s" % rid,
            "document": doc,
            "metadata": {
                "kind": "reference", "ref_id": rid, "title": r["title"],
                "corpus_path": r["path"], "line": int(r["line"] or 0),
                "url": r["url"], "verified": r["verified"],
                "project": "win11-hardening",
            },
        }, ensure_ascii=False))

    # ----------------------------------------------------- decisions ----
    dec_lines = []
    n_dec = 0
    for fname in sorted(os.listdir(RECORDS)):
        if not (fname.startswith("decisions-") and fname.endswith(".xml")):
            continue
        root = ET.parse(os.path.join(RECORDS, fname)).getroot()
        module = root.get("module", "")
        mod_title = root.findtext("module-title") or module
        for dec in root.findall("decision"):
            n_dec += 1
            did = dec.get("id")
            kind = dec.get("kind")
            subj = dec.find("subject")
            name = subj.findtext("name") if subj is not None else ""
            locus = subj.findtext("locus") if subj is not None else ""
            scope = subj.findtext("scope") if subj is not None else ""
            used = cites_of(dec)

            # ---------------------------------------------------------------
            # Anything this exporter does not name explicitly would otherwise
            # be SILENTLY DROPPED. That already happened once: a <hypothesis>
            # section carrying the CBS/servicing evidence for DEC-06-012 was
            # written, verified, exported - and arrived in the database with
            # the evidence missing, because the format string below did not
            # mention it. Same failure class as the reference builder's
            # hardcoded README list (LESSONS-LEARNED L17).
            #
            # So: emit every section that is NOT already placed by name, in
            # document order. New sections reach the database automatically;
            # nothing is lost by omission again.
            # ---------------------------------------------------------------
            PLACED = {
                "subject", "what-it-is", "observed-before", "action",
                "rationale", "why-the-decision-is-defensible",
                "evidence-against", "cost", "reversal", "verification",
            }
            # NOTE: deliberately NOT text_of(). text_of stops at the first of
            # statement/change/because/argument it finds, which is right for a
            # named section and wrong here: <hypothesis> carries statement,
            # supporting, against AND consequence, and text_of returned only
            # the statement - dropping the entire evidential body. Emitting a
            # hypothesis without its counter-evidence is exactly the
            # half-argument this file's own header warns about.
            extra_parts = []
            for child in dec:
                if child.tag in PLACED:
                    continue
                bits = []
                own = " ".join((child.text or "").split())
                if own:
                    bits.append(own)
                for g in child.iter():
                    if g is child:
                        continue
                    t = " ".join((g.text or "").split())
                    if t:
                        bits.append("%s: %s" % (g.tag.replace("-", " "), t))
                if bits:
                    extra_parts.append(
                        "%s - %s" % (child.tag.upper().replace("-", " "), " | ".join(bits)))
            extra = ("\n\n" + "\n\n".join(extra_parts)) if extra_parts else ""

            # One decision = one chunk. A retrieved half-argument is worse
            # than no answer, because it reads complete.
            doc = (
                "DECISION %s (%s) - module %s: %s\n"
                "SUBJECT: %s\n"
                "WHERE: %s  SCOPE: %s\n\n"
                "WHAT IT IS (vendor's description): %s\n\n"
                "WHAT WAS FOUND ON THIS MACHINE BEFORE: %s\n\n"
                "WHAT WAS DONE: %s\n\n"
                "WHY: %s\n\n"
                "WHY THE DECISION IS DEFENSIBLE: %s\n\n"
                "EVIDENCE AGAINST / LIMITS OF THE CLAIM: %s\n\n"
                "COST TO THE USER: %s\n\n"
                "HOW TO REVERSE IT: %s\n\n"
                "HOW IT WAS VERIFIED: %s%s\n\n"
                "MICROSOFT SOURCES CITED: %s"
                % (did, kind, module, mod_title, name, locus, scope,
                   text_of(dec, "what-it-is"),
                   text_of(dec, "observed-before"),
                   text_of(dec, "action"),
                   text_of(dec, "rationale"),
                   text_of(dec, "why-the-decision-is-defensible"),
                   text_of(dec, "evidence-against"),
                   text_of(dec, "cost"),
                   text_of(dec, "reversal"),
                   text_of(dec, "verification"),
                   extra,
                   ", ".join("%s (%s)" % (r, refs[r]["title"]) for r in used if r in refs) or "none - uncited, and labelled as such")
            )
            dec_lines.append(json.dumps({
                "id": did,
                "document": doc,
                "metadata": {
                    "kind": "decision", "decision_kind": kind, "module": module,
                    "subject": name, "locus": locus, "scope": scope,
                    "cites": ",".join(used),
                    "machine": root.get("machine", ""),
                    "project": "win11-hardening",
                },
            }, ensure_ascii=False))

    # -----------------------------------------------------------------------
    #  LESSONS. Every rule in LESSONS-LEARNED.md was bought with a real failure
    #  on this machine, and none of them reached the database until now - the
    #  exporter only knew about decisions and references, so 27 hard-won rules
    #  lived in one markdown file that nothing indexed. A lesson nobody can
    #  retrieve is a lesson that will be learned again the expensive way.
    #
    #  One lesson = one chunk, same rule as decisions: the rule, the failure it
    #  came from, and what catches its return belong together.
    # -----------------------------------------------------------------------
    lesson_lines = []
    lp = os.path.join(ROOT, "LESSONS-LEARNED.md")
    if os.path.exists(lp):
        ltext = io.open(lp, encoding="utf-8-sig", errors="replace").read()
        row = re.compile(r"^\|\s*(L\d+)\s*\|(.+?)\|(.+?)\|(.+?)\|\s*$", re.M)
        for m in row.finditer(ltext):
            lid, rule, failure, caught = (x.strip() for x in m.groups())
            doc = ("LESSON %s - a correctness rule from the win11-hardening project.\n"
                   "Every rule here was bought with a real failure on a real machine.\n\n"
                   "THE RULE: %s\n\n"
                   "THE FAILURE IT CAME FROM: %s\n\n"
                   "WHAT CATCHES ITS RETURN: %s"
                   % (lid, rule, failure, caught))
            lesson_lines.append(json.dumps({
                "id": "LESSON-%s" % lid,
                "document": doc,
                "metadata": {"kind": "lesson", "lesson_id": lid,
                             "project": "win11-hardening",
                             "source": "LESSONS-LEARNED.md"},
            }, ensure_ascii=False))

        # the narrative sections carry the reasoning the table cannot hold
        for hm in re.finditer(r"^###\s+(.+?)\s*$", ltext, re.M):
            title = hm.group(1).strip()
            start = hm.end()
            nxt = re.search(r"^#{2,3}\s+", ltext[start:], re.M)
            body = ltext[start:start + (nxt.start() if nxt else 4000)].strip()
            if len(body) < 200:
                continue
            slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60]
            lesson_lines.append(json.dumps({
                "id": "LESSON-NARRATIVE-%s" % slug,
                "document": ("LESSON (narrative) - %s\n\nFrom the win11-hardening "
                             "project's LESSONS-LEARNED.md:\n\n%s" % (title, body[:3500])),
                "metadata": {"kind": "lesson", "lesson_id": slug,
                             "project": "win11-hardening",
                             "source": "LESSONS-LEARNED.md"},
            }, ensure_ascii=False))

    dec_lines = dec_lines + lesson_lines

    def write(name, lines):
        p = os.path.join(EXPORT, name)
        with io.open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(lines) + "\n")
        h = hashlib.sha256(io.open(p, "rb").read()).hexdigest()
        print("    %-28s %4d chunks   sha256 %s" % (name, len(lines), h[:16]))
        return h

    h1 = write("knowledge-payload.jsonl", dec_lines)
    h2 = write("references-payload.jsonl", ref_lines)

    lp = os.path.join(EXPORT, "load-into-chroma.py")
    with io.open(lp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(LOADER)
    print("    %-28s loader" % "load-into-chroma.py")

    with io.open(os.path.join(EXPORT, "MANIFEST.txt"), "w",
                 encoding="utf-8", newline="\n") as fh:
        fh.write("Decision-record and lessons knowledge payload\n")
        fh.write("generated %s\n\n" % date.today().isoformat())
        fh.write("knowledge-payload.jsonl   %d chunks (%d decisions + %d lessons)   sha256 %s\n"
                 % (len(dec_lines), n_dec, len(lesson_lines), h1))
        fh.write("references-payload.jsonl  %d source chunks     sha256 %s\n" % (len(ref_lines), h2))
        fh.write("\nEmbedding model to use: all-MiniLM-L6-v2 (384 dims) - the model that\n")
        fh.write("built the offline Microsoft corpus, so both stores stay query-compatible.\n")
        fh.write("\nOne decision is one chunk, deliberately. A decision retrieved in halves\n")
        fh.write("reads like a complete argument while missing its counter-evidence.\n")
    print("    %-28s counts and hashes" % "MANIFEST.txt")
    print("")
    print("  %d decisions and %d sources exported to decision-records/export/\n"
          % (n_dec, len(ref_lines)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
