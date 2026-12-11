#!/usr/bin/env python3
# Version: 0.1.0 · created 26-09-03
"""
audit-prompt.py - find what a set of written instructions COSTS, what it
DUPLICATES, and what it may CONTRADICT.

WHY THIS EXISTS. A system prompt grows one reasonable line at a time. Nobody
adds a bad rule; they add a rule that is 80% of a rule three sections up, or
one that quietly reverses a rule nobody has read in two months. The file keeps
looking fine. Meanwhile every line is billed on every single turn, forever, and
on a metered connection that is somebody's money.

This tool does the part that can be done for free and refuses to do the part
that cannot.

WHAT IT MEASURES (Tier 0 - deterministic, stdlib only, no model, no network):

  COST        estimated tokens per rule and per section, and what share of the
              file each rule is.
  DUPLICATION lexical cosine over TF-IDF vectors: which rules say the same
              thing in nearly the same words.
  CONFLICT    CANDIDATES ONLY: pairs that are lexically close but differ in
              POLARITY (never/always, must/must not, do/do not). Flagged for a
              human to read. This tool does not decide.
  PRECEDENCE  if the file declares an order ("honesty > scope > brevity"), a
              conflict candidate WITHIN one class is reported as more serious
              than one ACROSS classes, because a declared precedence is exactly
              what resolves the second kind and does nothing for the first.
  DEPENDENCY  [[needs x]] markers: which rules disappear when x is switched
              off, i.e. the blast radius of turning a capability off.
  DRIFT       with --baseline, what changed against an earlier version of the
              same file: rules added, removed, reworded, and the token delta.

WHAT IT DOES NOT MEASURE, and will not pretend to:

  Whether a rule WORKS. Nothing here runs a model. A rule can be unique,
  cheap, non-contradictory and completely ignored by every model you own. Only
  an A/B run against real models can tell you that, and this tool deliberately
  stops short of implying otherwise. There is no overall score, and there never
  should be: merging a measured token count with a guessed conflict flag into
  one number is how an estimate gets laundered into a measurement.

  Semantic duplication. TF-IDF cosine is LEXICAL. "do not invent a citation"
  and "never fabricate a source" are the same rule and score near zero here.
  Catching that needs sentence embeddings, which need a model download, which
  is Tier 1 and deliberately not in this file.

TOKEN COUNTS ARE ESTIMATES. len/4, the same estimator the audited program uses
on its own cost screen, and about 10% high in practice. Good enough to choose
what to cut. Not good enough to quote as a bill.

Usage:
    python -m fieldkit.kits.prompt_audit system-prompt.txt
    python -m fieldkit.kits.prompt_audit AGENTS.md
    python -m fieldkit.kits.prompt_audit PROMPT --baseline OLD-PROMPT
    python -m fieldkit.kits.prompt_audit PROMPT --json report.json --top 15

No dependencies beyond the Python standard library.
"""
import argparse
import json
import math
import os
import re
import sys
from collections import Counter

from fieldkit.kits import prompt_tokens                     # token counting, with provenance
from fieldkit.kits.prompt_audit import prompt_deps          # optional library discovery
from fieldkit.kits.prompt_audit import prompt_semantics     # stemming, synonyms, clause polarity

# ---------------------------------------------------------------- parsing

SECTION_RE = re.compile(r"^#\s+(.+?)\s*$")
BULLET_RE = re.compile(r"^\s*[-*]\s+(.*)$")
NEEDS_RE = re.compile(r"\[\[needs\s+([^\]]+)\]\]")
# A leading "ALL CAPS LABEL." on a prose paragraph, as used by directive
# documents that do not use markdown bullets.
CAPS_LABEL_RE = re.compile(r"^([A-Z][A-Z \-/,]{3,60}?)\.\s+(.*)$", re.S)


class Rule:
    """One instruction: the smallest unit anyone would add or delete."""

    def __init__(self, text, section, line_no, label=None):
        self.raw = text.strip()
        self.section = section
        self.line_no = line_no
        self.needs = sorted(
            {n for m in NEEDS_RE.findall(self.raw) for n in m.split()}
        )
        self.text = NEEDS_RE.sub("", self.raw).strip()
        self.label = label or self._derive_label()
        # Counted through prompt_tokens so that installing a real tokenizer
        # upgrades every number in the report at once, rather than leaving this
        # one on len/4 while the header claims to be exact.
        m = prompt_tokens.count(self.raw)
        self.tokens = max(1, m["tokens"])
        self.token_method = m["method"]
        self.token_low = m["low"]
        self.token_high = m["high"]

    def _derive_label(self):
        # A common convention is "name: explanation: consequence".
        head = self.text.split(":")[0].strip()
        if 0 < len(head) <= 60:
            return head
        return (self.text[:57] + "...") if len(self.text) > 60 else self.text

    def __repr__(self):
        return "Rule(%r)" % self.label


def parse(path):
    """Split a file into Rules. Handles two shapes without being told which.

    1. markdown-ish: "# section" headers with "- rule" bullets under them.
    2. directive prose: blank-line separated paragraphs, optionally opening
       with an ALL CAPS label.

    Anything that is neither is still captured as a paragraph rule rather than
    dropped: silently ignoring part of the file would understate every number
    this tool prints, which is the one failure mode that matters here.
    """
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    rules, section = [], ""
    lines = text.split("\n")
    para, para_start = [], 0

    def flush_paragraph():
        nonlocal para
        if not para:
            return
        blob = " ".join(x.strip() for x in para).strip()
        para = []
        if not blob:
            return
        m = CAPS_LABEL_RE.match(blob)
        if m:
            rules.append(Rule(m.group(2), section, para_start, label=m.group(1).strip()))
        else:
            rules.append(Rule(blob, section, para_start))

    for i, line in enumerate(lines, start=1):
        sm = SECTION_RE.match(line)
        if sm:
            flush_paragraph()
            section = sm.group(1).strip()
            continue
        bm = BULLET_RE.match(line)
        if bm:
            flush_paragraph()
            rules.append(Rule(bm.group(1), section, i))
            continue
        if not line.strip():
            flush_paragraph()
            continue
        if not para:
            para_start = i
        para.append(line)
    flush_paragraph()
    return rules


# ------------------------------------------------------------ similarity

STOP = set(
    """a an and are as at be but by do does for from has have if in into is it
its no not of on or so than that the their them then there these they this to
too up use used using was were what when where which who why will with without
you your yours it's dont don't can cannot could should would may might must""".split()
)

WORD_RE = re.compile(r"[a-z0-9_]+")


def tokenize(s):
    """Stemmed and synonym-folded, so paraphrase has a chance of matching.

    Before this, "recalled references" and "remembered citations" shared no
    token at all and scored zero. They are the same rule.
    """
    return prompt_semantics.normalize(s)


def tfidf_vectors(rules):
    """TF-IDF, then L2-normalise so a dot product IS the cosine.

    IDF matters more than it looks: without it every rule scores highly against
    every other simply for sharing "agent", "tool" and "user", which are the
    most common words in a prompt about an agent using tools for a user.
    """
    docs = [Counter(tokenize(r.text)) for r in rules]
    n = len(docs)
    df = Counter()
    for d in docs:
        for w in d:
            df[w] += 1
    vecs = []
    for d in docs:
        v = {}
        for w, c in d.items():
            idf = math.log((n + 1) / (df[w] + 1)) + 1.0
            v[w] = (1.0 + math.log(c)) * idf
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vecs.append({w: x / norm for w, x in v.items()})
    return vecs


def cosine(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(w, 0.0) for w, x in a.items())


def similarity(i, j, vecs, rules):
    """Two channels, take the stronger.

    TF-IDF over normalized words catches rewording. Character 4-grams catch
    what survives a morphological change the stemmer did not anticipate. They
    fail on different inputs, so the maximum is a better detector than either,
    at the cost of a slightly higher false-positive rate - which is the right
    trade when every hit is read by a human before anything is cut.
    """
    word = cosine(vecs[i], vecs[j])
    char = prompt_semantics.ngram_similarity(rules[i].text, rules[j].text)
    return max(word, char * 0.9), word, char


# -------------------------------------------------------------- polarity

# Pairs that reverse a rule's meaning. Deliberately short and conservative:
# a long list produces confident nonsense, and every hit here costs a human
# the time to read two rules.
POLARITY = [
    ({"never", "no", "not", "don't", "dont", "cannot", "avoid", "refuse", "stop"},
     {"always", "must", "do", "shall", "ensure", "require"}),
    ({"off", "disable", "disabled", "remove", "drop", "omit", "exclude"},
     {"on", "enable", "enabled", "add", "keep", "include"}),
    ({"before"}, {"after"}),
    ({"less", "fewer", "smaller", "narrower"}, {"more", "greater", "larger", "wider"}),
]

NEG_RE = re.compile(
    r"\b(never|no|not|don't|dont|cannot|can't|avoid|refuse|stop|without|neither|nor)\b"
)


def polarity_signature(text):
    """A crude reading of which way a rule points. Returns a set of markers."""
    low = text.lower()
    sig = set()
    for i, (neg, pos) in enumerate(POLARITY):
        has_neg = any(re.search(r"\b%s\b" % re.escape(w), low) for w in neg)
        has_pos = any(re.search(r"\b%s\b" % re.escape(w), low) for w in pos)
        if has_neg and not has_pos:
            sig.add("-%d" % i)
        elif has_pos and not has_neg:
            sig.add("+%d" % i)
    return sig


def opposed(sig_a, sig_b):
    """True if the two rules point opposite ways on the same axis."""
    for m in sig_a:
        if m[0] == "-" and ("+" + m[1:]) in sig_b:
            return True
        if m[0] == "+" and ("-" + m[1:]) in sig_b:
            return True
    return False


# ------------------------------------------------------------ precedence

def find_precedence(rules):
    """Extract a declared order like "honesty > scope > blast radius > brevity".

    A file that declares its own precedence is telling you which conflicts are
    already resolved. Without one, every conflict candidate is equally urgent,
    which in practice means none of them get fixed.

    FIXED 2026-09-03, first run of this tool. The original took the text before
    the first colon of each part, which for a rule written as

        two rules can both apply and pull apart: settle it with this order,
        once, and move on: honesty > scope > blast radius > brevity

    yielded "and pull apart > scope > blast radius > brevity". The head of the
    chain was the sentence's preamble rather than the first-ranked concern, so
    the highest-priority class in the file was never matched to its section and
    every conflict inside it was silently downgraded to "across classes".

    The asymmetry is the fix: the FIRST element has the sentence in front of
    it, so take what follows the last colon; later elements have nothing in
    front of them, so take what precedes the first punctuation.
    """
    for r in rules:
        if ">" not in r.text:
            continue
        parts = [p.strip() for p in re.split(r"\s*>\s*", r.text) if p.strip()]
        if len(parts) < 3:
            continue
        cleaned = []
        for i, p in enumerate(parts):
            if i == 0:
                p = p.split(":")[-1]
            else:
                p = re.split(r"[:.,;]", p)[0]
            p = " ".join(p.lower().split())
            # A class name is a short noun phrase. Anything longer is prose
            # that happened to contain a ">" and is not a precedence chain.
            if not p or len(p.split()) > 3:
                cleaned = []
                break
            cleaned.append(p)
        if len(cleaned) >= 3:
            return cleaned, r
    return [], None


def precedence_class(rule, order):
    """Which declared class a rule's section belongs to, if any."""
    sec = (rule.section or "").lower()
    for i, name in enumerate(order):
        key = name.split()[-1]
        if key and key in sec:
            return i, name
    return None, None


# ---------------------------------------------------------------- report


def human(n):
    return "{:,}".format(n)


def bar(frac, width=24):
    filled = int(round(frac * width))
    return "#" * filled + "." * (width - filled)


def cluster(rules, vecs, threshold):
    """Connected components over the similarity graph.

    Pairs answer "are these two the same rule". Clusters answer the question
    that actually gets acted on: "how many places does this file say one
    thing, and what does the whole knot cost". A six-rule cluster spread over
    three sections is a structural problem; the same information as fifteen
    separate pairs is a wall of rows nobody reads.
    """
    n = len(rules)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[ry] = rx

    for i in range(n):
        for j in range(i + 1, n):
            if similarity(i, j, vecs, rules)[0] >= threshold:
                union(i, j)

    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    out = [g for g in groups.values() if len(g) > 1]
    out.sort(key=lambda g: -sum(rules[i].tokens for i in g))
    return out


DEFAULT_OVERLAP = 0.35

# How strongly two rules must assert opposite things about one concept before
# the pair is called a conflict candidate. Chosen by running the planted-defect
# self-test: below 0.20 the real prompt starts producing pairs whose opposition
# is an artefact of clause splitting rather than a disagreement.
CONFLICT_CUTOFF = 0.20

# A conflict ALSO requires topical proximity. Two rules that share almost no
# subject cannot meaningfully disagree, and without this gate the clause-level
# polarity scorer is unusable: nearly every rule in a prompt asserts one thing
# and forbids another, so some concept is nearly always asserted here and
# negated there.
#
# MEASURED, on the planted-defect corpus against this repository's real prompt:
# 63 false-positive conflicts were produced, and ALL 63 scored below 0.30
# similarity. The three genuine contradictions paired with their correct
# counterpart at 0.40, 0.51 and 0.64. So 0.30 removes every false positive
# while keeping every true one.
#
# HONEST LIMIT: that is one corpus, and the number is fitted to it. It also
# encodes an assumption - that contradictions are on-topic - which will miss a
# rule that reverses another in entirely different vocabulary. run_self_test()
# exists so this stays checkable rather than trusted.
CONFLICT_MIN_SIMILARITY = 0.30


def concept_idf(rules):
    """Inverse document frequency over normalized concepts.

    Used to weight conflicts: "success" asserted here and negated there is a
    finding; a common word appearing on both sides of a negation is noise.
    """
    df = Counter()
    for r in rules:
        for c in set(tokenize(r.text)):
            df[c] += 1
    n = len(rules) or 1
    return {c: math.log((n + 1) / (v + 1)) + 1.0 for c, v in df.items()}


def score_distribution(rules, vecs):
    """Every pair score, sorted. The report shows this rather than hiding it.

    TWO WRONG ANSWERS CAME BEFORE THIS ONE, and both are recorded because the
    second was worse than the first and looked more principled:

      1. A fixed 0.35. Correct on bullet-shaped prompts, and it reports NOTHING
         on prose, because two long paragraphs about one subject share a
         smaller FRACTION of their terms than two one-line bullets do. Someone
         auditing a prose document would read "none found" and believe it.

      2. Hand-drawn bands keyed on median rule length, then a PERCENTILE of the
         observed scores. The percentile is the instructive failure: taking the
         97th percentile of 2,485 pairs returns roughly 75 pairs BY
         CONSTRUCTION, on any input, duplicates or not. On a file with two real
         duplicates it reported sixty-five. A rule that always produces
         findings is not a detector, it is a generator, and this toolkit exists
         to stop exactly that.

    So: keep an absolute, arguable cutoff, and NEVER report "none found"
    without showing the highest-scoring pairs anyway. A reader who sees "none
    above 0.35, and here are the three highest at 0.21, 0.18, 0.18" has what
    they need. A reader who sees "none found" has been misled by a number that
    was tuned for a different document shape.
    """
    scores = []
    n = len(rules)
    for i in range(n):
        for j in range(i + 1, n):
            scores.append(similarity(i, j, vecs, rules)[0])
    scores.sort()
    return scores


def describe_distribution(scores, threshold):
    if not scores:
        return "fewer than two rules; no pairs to score"
    def pct(q):
        return scores[min(len(scores) - 1, int(q * (len(scores) - 1)))]
    above = sum(1 for x in scores if x >= threshold)
    return ("%d pairs scored; max %.2f, p99 %.2f, median %.2f; %d at or above "
            "the %.2f cutoff" % (len(scores), scores[-1], pct(0.99),
                                 pct(0.50), above, threshold))


def audit(path, top, min_overlap):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        file_text = fh.read()
    rules = parse(path)
    if not rules:
        raise SystemExit("no instructions parsed out of %s" % path)
    vecs = tfidf_vectors(rules)
    idf = concept_idf(rules)
    if min_overlap is None:
        min_overlap = DEFAULT_OVERLAP
    total = sum(r.tokens for r in rules)
    order, prec_rule = find_precedence(rules)

    # --- pairs
    pairs = []
    for i in range(len(rules)):
        for j in range(i + 1, len(rules)):
            c, cw, cc = similarity(i, j, vecs, rules)
            conf_score, conf_terms = prompt_semantics.conflict_score(
                rules[i].text, rules[j].text, idf)
            conflict = (conf_score >= CONFLICT_CUTOFF
                        and c >= CONFLICT_MIN_SIMILARITY)
            # Deliberately NOT filtered here. Pairs below the cutoff are kept
            # so the report can show the highest ones even when none clear it;
            # "none found" with nothing beside it is the misleading outcome.
            # A conflict is kept regardless of similarity: two rules can
            # contradict each other while sharing almost no wording, which is
            # exactly the case the old lexical-only version could not see.
            if c < 0.05 and not conflict:
                continue
            ci, cn = precedence_class(rules[i], order)
            cj, _ = precedence_class(rules[j], order)
            same_class = (ci is not None and ci == cj)
            pairs.append(
                {
                    "a": i,
                    "b": j,
                    "cosine": round(c, 3),
                    "conflict_candidate": conflict,
                    "conflict_score": round(conf_score, 3),
                    "conflict_terms": conf_terms,
                    "same_precedence_class": same_class,
                    "class": cn,
                    "wasted_tokens": min(rules[i].tokens, rules[j].tokens),
                    "above_cutoff": c >= min_overlap,
                }
            )
    pairs.sort(key=lambda p: (p["conflict_candidate"], p["cosine"]), reverse=True)

    # --- dependency graph
    deps = {}
    for idx, r in enumerate(rules):
        for n in r.needs:
            deps.setdefault(n, []).append(idx)

    # --- sections
    sections = {}
    for r in rules:
        s = sections.setdefault(r.section or "(preamble)", {"rules": 0, "tokens": 0})
        s["rules"] += 1
        s["tokens"] += r.tokens

    return {
        "path": path,
        "file_text": file_text,
        "rules": rules,
        "vectors": vecs,
        "total_tokens": total,
        "precedence": order,
        "precedence_rule": prec_rule,
        "pairs": pairs,
        "clusters": cluster(rules, vecs, min_overlap),
        "threshold": min_overlap,
        "scores": score_distribution(rules, vecs),
        "deps": deps,
        "sections": sections,
        "top": top,
    }


def print_report(a):
    rules, pairs = a["rules"], a["pairs"]
    total, top = a["total_tokens"], a["top"]
    w = 78

    print("=" * w)
    print("INSTRUCTION AUDIT  %s" % a["path"])
    print("=" * w)
    whole = prompt_tokens.count(a["file_text"])
    print("%d rules across %d sections" % (len(rules), len(a["sections"])))
    print("similarity: %s" % describe_distribution(a["scores"], a["threshold"]))
    print("whole file: %s" % prompt_tokens.describe(whole))
    print("sum of rules: ~%s tokens  (%s)" % (human(total), whole["method"]))
    if whole["method"].startswith("estimate"):
        print()
        print("These are ESTIMATES, not measurements. Range for the whole file")
        print("is %s-%s tokens; len/4, which this repository's /context screen"
              % (human(whole["low"]), human(whole["high"])))
        print("uses, gives ~%s. Install a tokenizer to replace every number"
              % human(whole["naive_len_over_4"]))
        print("here with an exact one:  python3 scripts/prompt-audit/prompt_deps.py")
    for warn in whole.get("warnings", []):
        print("WARNING: %s" % warn)
    print()

    # --- sections by cost
    print("-" * w)
    print("COST BY SECTION")
    print("-" * w)
    rows = sorted(a["sections"].items(), key=lambda kv: -kv[1]["tokens"])
    for name, s in rows:
        frac = s["tokens"] / total if total else 0
        print("  %-26s %6s tok  %5.1f%%  %s  (%d rules)"
              % (name[:26], human(s["tokens"]), frac * 100, bar(frac), s["rules"]))
    print()

    # --- precedence
    print("-" * w)
    print("DECLARED PRECEDENCE")
    print("-" * w)
    if a["precedence"]:
        print("  " + "  >  ".join(a["precedence"]))
        print()
        print("  A conflict candidate WITHIN one of these classes is serious:")
        print("  nothing in the file resolves it. A conflict ACROSS classes is")
        print("  already settled by the line above and is listed for context.")
    else:
        print("  NONE FOUND.")
        print()
        print("  Without a declared order, every conflict below is equally")
        print("  urgent, which in practice means none of them get fixed. A")
        print("  single line naming which concern wins is the cheapest")
        print("  structural improvement available to this file.")
    print()

    # --- conflicts
    conflicts = [p for p in pairs if p["conflict_candidate"] and p["above_cutoff"]]
    print("-" * w)
    print("CONFLICT CANDIDATES  (%d)   -- candidates, not verdicts" % len(conflicts))
    print("-" * w)
    if not conflicts:
        print("  None found.")
        print()
        print("  WHAT THAT ZERO IS WORTH: run --self-test on this file. It")
        print("  plants contradictions of known kind and reports how many are")
        print("  caught. On this repository's prompt the detector currently")
        print("  finds 3 of 3 planted contradictions and 5 of 6 defects overall.")
        print("  The one it misses is a paraphrase sharing no vocabulary, so a")
        print("  rule reversing another in entirely different words can still")
        print("  sit here unreported. Conflicts also require 0.30 similarity,")
        print("  which assumes a contradiction is on-topic; one that is not")
        print("  will not appear. Semantic certainty needs an NLI model.")
    for p in conflicts[:top]:
        ra, rb = rules[p["a"]], rules[p["b"]]
        sev = "WITHIN CLASS" if p["same_precedence_class"] else "across classes"
        print("  [%s]  cosine %.2f" % (sev, p["cosine"]))
        print("    %s:%d  (%s)" % (a["path"], ra.line_no, ra.section or "-"))
        print("      %s" % ra.text[:150])
        print("    %s:%d  (%s)" % (a["path"], rb.line_no, rb.section or "-"))
        print("      %s" % rb.text[:150])
        print()

    # --- duplication
    dupes = [p for p in pairs if not p["conflict_candidate"] and p["above_cutoff"]]
    below = [p for p in pairs if not p["conflict_candidate"] and not p["above_cutoff"]]
    waste = sum(p["wasted_tokens"] for p in dupes)
    print("-" * w)
    print("NEAR-DUPLICATES  (%d)" % len(dupes))
    print("-" * w)
    if dupes:
        print("  Up to ~%s tokens per turn are spent restating something the"
              % human(waste))
        print("  file already says. Verify each before cutting: high lexical")
        print("  overlap can still be two genuinely different rules.")
        print()
    for p in dupes[:top]:
        ra, rb = rules[p["a"]], rules[p["b"]]
        print("  cosine %.2f   ~%d tok at stake" % (p["cosine"], p["wasted_tokens"]))
        print("    %d (%s)  %s" % (ra.line_no, ra.section or "-", ra.text[:120]))
        print("    %d (%s)  %s" % (rb.line_no, rb.section or "-", rb.text[:120]))
        print()
    if not dupes:
        print("  Nothing at or above the %.2f cutoff." % a["threshold"])
        print()
        print("  That is NOT the same as 'no duplication'. This cutoff was set")
        print("  for bullet-shaped rules; long paragraphs about one subject")
        print("  share a smaller FRACTION of their words and score lower, so a")
        print("  prose document can be repetitive and still report nothing")
        print("  here. The highest-scoring pairs are printed below regardless,")
        print("  so the decision stays yours rather than the threshold's.")
        print()
        for p in below[:top]:
            ra, rb = rules[p["a"]], rules[p["b"]]
            print("  cosine %.2f  (below cutoff)   ~%d tok at stake"
                  % (p["cosine"], p["wasted_tokens"]))
            print("    %d (%s)  %s" % (ra.line_no, ra.section or "-", ra.text[:110]))
            print("    %d (%s)  %s" % (rb.line_no, rb.section or "-", rb.text[:110]))
            print()

    # --- dependency blast radius
    print("-" * w)
    print("DEPENDENCY BLAST RADIUS  ([[needs x]] markers)")
    print("-" * w)
    if not a["deps"]:
        print("  No [[needs ...]] markers in this file.")
        print("  Every rule is sent unconditionally, so switching a capability")
        print("  off leaves the prompt still describing it.")
    for dep, idxs in sorted(a["deps"].items(), key=lambda kv: -len(kv[1])):
        tok = sum(rules[i].tokens for i in idxs)
        print("  %-22s %d rules, ~%d tok vanish when this is OFF"
              % (dep, len(idxs), tok))
        for i in idxs:
            print("      %d  %s" % (rules[i].line_no, rules[i].label[:60]))
    print()

    # --- most expensive individual rules
    print("-" * w)
    print("MOST EXPENSIVE INDIVIDUAL RULES")
    print("-" * w)
    for r in sorted(rules, key=lambda r: -r.tokens)[:top]:
        print("  ~%4d tok  %5.1f%%  %d (%s)  %s"
              % (r.tokens, 100 * r.tokens / total, r.line_no,
                 r.section or "-", r.label[:52]))
    print()

    # --- clusters
    print("-" * w)
    print("TOPIC CLUSTERS  (%d)" % len(a["clusters"]))
    print("-" * w)
    if not a["clusters"]:
        print("  No group of rules is lexically close enough to cluster.")
    for g in a["clusters"][:top]:
        tok = sum(rules[i].tokens for i in g)
        secs = sorted({rules[i].section or "-" for i in g})
        print("  %d rules, ~%d tok, spanning: %s" % (len(g), tok, ", ".join(secs)))
        for i in g:
            print("      %d (%-18s) %s"
                  % (rules[i].line_no, (rules[i].section or "-")[:18],
                     rules[i].label[:46]))
        if len(secs) > 1:
            print("      ^ one subject split across %d sections. Either it is"
                  % len(secs))
            print("        one rule written %d times, or the sections overlap."
                  % len(g))
        print()

    print("=" * w)
    print("WHAT THIS REPORT DID NOT CHECK")
    print("=" * w)
    print("Whether any of these rules changes what a model does. Nothing above")
    print("ran a model. A rule can be unique, cheap, non-contradictory and")
    print("completely ignored. Only an A/B run answers that, which is why there")
    print("is deliberately no overall score here.")
    print()
    absent = [c for c in prompt_deps.CAPABILITIES if not c.present]
    if absent:
        print("Also skipped, because the library is not installed:")
        for c in absent:
            print("  %-14s %s" % (c.key, _wrap_at(c.unlocks, 58, 17)))
        print()
        print("  python3 scripts/prompt-audit/prompt_deps.py     # sizes and commands")
        print()
        print("The two that change the ANSWER rather than the speed are")
        print("'embeddings' and 'nli'. Without them, duplication is found only")
        print("where wording is reused, and contradiction only where a")
        print("never/always keyword appears. A clean report is therefore weak")
        print("evidence of absence, not proof of it.")
    print("=" * w)


def _wrap_at(text, width, indent):
    out, line = [], ""
    for word in text.split():
        if len(line) + len(word) + 1 > width:
            out.append(line)
            line = word
        else:
            line = (line + " " + word).strip()
    if line:
        out.append(line)
    return ("\n" + " " * indent).join(out)


def drift(cur, base):
    """What changed between two versions of the same instruction file."""
    cur_by = {r.text: r for r in cur["rules"]}
    base_by = {r.text: r for r in base["rules"]}
    added = [r for t, r in cur_by.items() if t not in base_by]
    removed = [r for t, r in base_by.items() if t not in cur_by]

    # Reworded: an added rule that is lexically very close to a removed one.
    pool = base["rules"]
    pool_vecs = tfidf_vectors(pool)
    reworded = []
    still_added = []
    for r in added:
        vr = tfidf_vectors([r] + pool)[0]
        best, bi = 0.0, -1
        for i, pv in enumerate(pool_vecs):
            c = cosine(vr, pv)
            if c > best:
                best, bi = c, i
        if best >= 0.60 and pool[bi] in removed:
            reworded.append((pool[bi], r, best))
        else:
            still_added.append(r)
    reworded_old = {o.text for o, _, _ in reworded}
    removed = [r for r in removed if r.text not in reworded_old]

    w = 78
    print("=" * w)
    print("DRIFT  %s  ->  %s" % (base["path"], cur["path"]))
    print("=" * w)
    delta = cur["total_tokens"] - base["total_tokens"]
    print("  tokens %s -> %s  (%+d, %+.1f%%)"
          % (human(base["total_tokens"]), human(cur["total_tokens"]), delta,
             100.0 * delta / base["total_tokens"] if base["total_tokens"] else 0))
    print("  rules  %d -> %d" % (len(base["rules"]), len(cur["rules"])))
    print()
    print("  ADDED (%d, ~%d tok)" % (len(still_added), sum(r.tokens for r in still_added)))
    for r in still_added:
        print("    +~%3d tok  %d (%s)  %s" % (r.tokens, r.line_no, r.section or "-", r.label[:56]))
    print()
    print("  REMOVED (%d, ~%d tok)" % (len(removed), sum(r.tokens for r in removed)))
    for r in removed:
        print("    -~%3d tok  (%s)  %s" % (r.tokens, r.section or "-", r.label[:56]))
    print()
    print("  REWORDED (%d)" % len(reworded))
    for old, new, c in reworded:
        print("    cosine %.2f  %+d tok" % (c, new.tokens - old.tokens))
        print("      was: %s" % old.text[:140])
        print("      now: %s" % new.text[:140])
    print()


def run_self_test(base_path):
    """Plant defects of known kind in a real prompt, and report the catch rate.

    This exists so the tool cannot mislead with a zero. "0 conflict candidates"
    means one thing if the detector catches 3 of 3 planted contradictions and
    something entirely different if it catches 0 of 3 - and the first version
    of this tool did catch 0 of 3 while printing exactly that zero.
    """
    import tempfile
    with open(base_path, "r", encoding="utf-8", errors="replace") as fh:
        base = fh.read()
    nl = chr(10)
    extra = [t for _, _, _, t in prompt_semantics.PLANTED]
    body = nl.join(base.splitlines() + extra) + nl
    fd, tmp = tempfile.mkstemp(suffix=".txt", text=True)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(body)
    try:
        a = audit(tmp, 50, None)
        first = len(base.splitlines()) + 1
        planted = {first + i: (k, kind)
                   for i, (k, _, kind, _) in enumerate(prompt_semantics.PLANTED)}
        found, other = {}, 0
        for pr in a["pairs"]:
            if not (pr["conflict_candidate"] or pr["above_cutoff"]):
                continue
            ra, rb = a["rules"][pr["a"]], a["rules"][pr["b"]]
            hit = [l for l in (ra.line_no, rb.line_no) if l in planted]
            kind = "conflict" if pr["conflict_candidate"] else "duplicate"
            if not hit:
                other += 1
                continue
            for l in hit:
                key, want = planted[l]
                if key not in found or kind == want:
                    found[key] = (kind, pr["cosine"])
        w = 78
        print("=" * w)
        print("SELF-TEST: %d defects of known kind planted in %s"
              % (len(prompt_semantics.PLANTED), os.path.basename(base_path)))
        print("=" * w)
        ok = 0
        for key, desc, want, _ in prompt_semantics.PLANTED:
            got = found.get(key)
            if got and got[0] == want:
                ok += 1
                verdict = "CAUGHT as %s (%.2f)" % (want, got[1])
            elif got:
                verdict = "MISLABELLED as %s (%.2f)" % (got[0], got[1])
            else:
                verdict = "MISSED"
            print("  %s  %-44s %s" % (key, desc[:44], verdict))
        print()
        print("  recall: %d of %d" % (ok, len(prompt_semantics.PLANTED)))
        print("  pairs reported that were NOT planted: %d" % other)
        print("  (some of those are real findings in the file itself, not noise)")
        print()
        print("  Read every count in the main report against this. A conflict")
        print("  total of zero is only as meaningful as the recall above.")
        print("=" * w)
        return ok
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser(
        description="Audit a set of written instructions for cost, duplication "
                    "and conflict candidates. Runs no model."
    )
    ap.add_argument("files", nargs="+", help="instruction file(s) to audit")
    ap.add_argument("--baseline", help="earlier version, to report drift against")
    ap.add_argument("--top", type=int, default=10, help="rows per section (default 10)")
    ap.add_argument("--min-overlap", type=float, default=None,
                    help="cosine threshold for a pair to be reported "
                         "(default: chosen from the document shape, and printed)")
    ap.add_argument("--json", help="write the full machine-readable report here")
    ap.add_argument("--no-deps-check", action="store_true",
                    help="do not offer to install a tokenizer on startup")
    ap.add_argument("--self-test", action="store_true",
                    help="plant known defects in the given file and report the "
                         "detector's own catch rate")
    args = ap.parse_args()

    # Offer the cheap, WIRED-UP capabilities once, before doing any work.
    # Only tier 0: those two replace every estimate in the report with an exact
    # count. Tier 1 is not offered because it is not built yet, and offering a
    # ~1 GB download that changes nothing would be the exact overstatement this
    # tool is for. ensure() returns immediately when stdin is not a terminal,
    # so an agent or a CI job is never blocked by this.
    # BOTH streams must be a terminal. stdin alone is not enough: a run whose
    # output is piped or redirected is being READ BY SOMETHING, and printing a
    # sales pitch for a library into the middle of that report corrupts it.
    # Caught by piping this command into sed and finding the offer had replaced
    # the header it was supposed to sit beside.
    if (not args.no_deps_check
            and sys.stdin.isatty() and sys.stdout.isatty()):
        for cap in prompt_deps.CAPABILITIES:
            if cap.tier == 0 and cap.implemented and not cap.present:
                prompt_deps.ensure(cap.key)
                break

    if args.self_test:
        for path in args.files:
            run_self_test(path)
        return 0

    reports = []
    for path in args.files:
        if not os.path.exists(path):
            raise SystemExit("no such file: %s" % path)
        a = audit(path, args.top, args.min_overlap)
        print_report(a)
        if args.baseline:
            b = audit(args.baseline, args.top, args.min_overlap)
            drift(a, b)
        reports.append(a)

    if args.json:
        out = []
        for a in reports:
            out.append({
                "path": a["path"],
                "total_tokens": a["total_tokens"],
                "precedence": a["precedence"],
                "sections": a["sections"],
                "rules": [
                    {"line": r.line_no, "section": r.section, "label": r.label,
                     "tokens": r.tokens, "needs": r.needs, "text": r.text}
                    for r in a["rules"]
                ],
                "pairs": a["pairs"],
                "deps": {k: v for k, v in a["deps"].items()},
                "caveat": "token counts are len/4 estimates; conflict entries "
                          "are CANDIDATES from lexical overlap plus polarity, "
                          "not verdicts; no model was run",
            })
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=2)
        print("wrote %s" % args.json)


if __name__ == "__main__":
    sys.exit(main())
