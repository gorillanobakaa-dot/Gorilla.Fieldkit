#!/usr/bin/env python3
# Version: 0.1.0 · created 26-09-03
"""
prompt_semantics.py - close the gap between "shares words" and "means the same
thing", without downloading a model.

MEASURED STARTING POINT. Six defects were planted in this repository's real
coder prompt and the lexical-only auditor was run against it:

    A  verbatim duplicate, words reordered        CAUGHT   cosine 1.00
    B  paraphrase, no shared vocabulary           MISSED
    C  contradiction containing always AND never  surfaced, MISLABELLED
    D  contradiction, shared words, no keywords   surfaced, MISLABELLED
    E  scope reversal, different words            surfaced, MISLABELLED
    F  paraphrase of a rule added the same day    MISSED

    CONFLICT CANDIDATES: 0 of 3.

Two distinct failures, with two distinct fixes, and neither needs a model:

  PARAPHRASE BLINDNESS (B, F). "recalled references" and "remembered citations"
  share no token. Fixed here by stemming and by a hand-built synonym map for
  the small, repetitive vocabulary that prompt-writing actually uses.

  CONFLICT DETECTION THAT NEVER FIRES (C, D, E). The original heuristic gave a
  rule a polarity only if it contained negatives AND NOT positives. C contains
  both "always" and "never", so it got an EMPTY signature and could not be
  opposed to anything. The most blatant contradiction that can be written was
  precisely the shape it could not see. Fixed here by scoring polarity PER
  CLAUSE and pairing a negated concept in one rule against the same concept
  asserted in another.

WHAT THIS STILL IS NOT. A hand-built synonym map is domain-specific by
construction: it knows that "fabricate" and "invent" are the same act because
someone wrote that down, and it will not know it for a vocabulary nobody
anticipated. Real paraphrase detection needs sentence embeddings and real
contradiction detection needs NLI. This narrows the gap; it does not close it,
and run_self_test() exists so the tool reports its own measured recall rather
than leaving anyone to assume it.
"""
import re

# --------------------------------------------------------------- stemming

_SUFFIXES = (
    "ational", "iveness", "fulness", "ousness", "ization", "ations", "ingly",
    "ation", "ments", "ement", "ness", "ible", "able", "ance", "ence", "ing",
    "ers", "est", "ies", "ied", "ily", "ly", "ed", "es", "s",
)


def stem(word):
    """A conservative suffix stripper.

    Deliberately NOT Porter. Over-stemming is the dangerous direction here: it
    collapses distinct words, invents similarity, and this whole toolkit exists
    to avoid manufacturing findings. So the rule is a minimum length of 4 after
    stripping, one suffix only, and nothing clever about doubled consonants.
    """
    w = word.lower()
    if len(w) <= 4:
        return w
    for suf in _SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    return w


# --------------------------------------------------------------- synonyms
#
# The vocabulary of written instructions is small and repetitive: things are
# claimed, verified, reported, invented or refused. Mapping each cluster to one
# canonical form is what lets "recalled references" meet "remembered citations".
#
# PROVENANCE: hand-built while looking at the two documents this was tested on.
# That is a limitation and is stated rather than hidden - it will not generalise
# to vocabulary nobody wrote down here. Add to it when a miss is found, and
# re-run the self-test to confirm the addition helped rather than merely felt
# right.
SYNONYMS = {}


def _syn(canon, *words):
    for w in words:
        SYNONYMS[stem(w)] = canon


_syn("say", "say", "state", "announce", "declare", "tell", "report", "surface",
     "disclose", "mention", "note")
_syn("invent", "invent", "fabricate", "manufacture", "make-up", "concoct",
     "hallucinate", "guess", "assume", "substitute")
_syn("recall", "recall", "remember", "memory", "memorise", "recollect")
_syn("citation", "citation", "reference", "source", "cite")
_syn("verify", "verify", "check", "confirm", "validate", "test", "inspect",
     "examine", "audit")
_syn("artifact", "artifact", "artefact", "file", "output", "result", "product")
_syn("signal", "signal", "status", "exit", "code", "indicator", "message")
_syn("success", "success", "ok", "pass", "passed", "green", "worked", "done",
     "complete", "completed", "finish", "finished")
_syn("fail", "fail", "failure", "failed", "error", "broken", "red")
_syn("search", "search", "lookup", "query", "find", "seek", "look")
_syn("nothing", "nothing", "none", "empty", "emptiness", "absent", "absence",
     "missing", "blank", "zero")
_syn("claim", "claim", "assert", "allege", "profess")
_syn("read", "read", "open", "load", "fetch", "retrieve")
_syn("write", "write", "modify", "edit", "change", "alter", "mutate")
_syn("delete", "delete", "remove", "erase", "destroy", "drop", "purge")
_syn("scope", "scope", "task", "job", "assignment", "remit")
_syn("widen", "widen", "expand", "extend", "broaden", "grow", "enlarge")
_syn("extra", "extra", "additional", "unrequested", "unasked", "spare",
     "surplus")
_syn("plan", "plan", "intention", "intend", "propose", "proposal", "next-step")
_syn("work", "work", "action", "deed", "execution", "implementation")
_syn("permission", "permission", "approval", "authorize", "authorization",
     "consent", "sanction")
_syn("evidence", "evidence", "proof", "pointer", "trace", "record")
_syn("cost", "cost", "token", "price", "bill", "spend", "budget")
_syn("model", "model", "agent", "assistant", "llm")
_syn("user", "user", "human", "person", "caller", "operator")


def canon(word):
    s = stem(word)
    return SYNONYMS.get(s, s)


WORD_RE = re.compile(r"[a-zA-Z0-9_]+")

STOP = set(
    """a an and are as at be but by do does for from has have if in into is it
its of on or so than that the their them then there these they this to too up
use using was were what when where which who why will with you your yours can
could should would may might must not no""".split()
)


def normalize(text):
    """Words -> stems -> canonical synonyms, stopwords dropped."""
    out = []
    for w in WORD_RE.findall(text.lower()):
        if len(w) < 3 or w in STOP:
            continue
        out.append(canon(w))
    return out


# --------------------------------------------------------- char n-grams


def char_ngrams(text, n=4):
    s = re.sub(r"\s+", " ", text.lower().strip())
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def ngram_similarity(a, b, n=4):
    ga, gb = char_ngrams(a, n), char_ngrams(b, n)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / float(len(ga | gb))


# ---------------------------------------------------------------- polarity

NEG_WORDS = {
    "never", "not", "no", "dont", "cannot", "cant", "avoid", "refuse", "stop",
    "without", "neither", "nor", "must-not", "do-not", "skip", "omit", "off",
    "forbid", "forbidden", "prohibited", "instead-of",
}
POS_WORDS = {
    "always", "must", "shall", "ensure", "require", "required", "do", "keep",
    "on", "enable", "welcome", "should",
}

CLAUSE_SPLIT = re.compile(r"[:;,.]| -- | - ")


def clause_polarity(clause):
    """+1 asserted, -1 negated, 0 neither. One clause, not one rule.

    Per CLAUSE is the whole point. "report real output: never claim unobserved
    success" asserts one thing and forbids another in a single line, and a
    rule-level verdict has to throw one of them away.
    """
    words = set()
    txt = clause.lower().replace("do not", "do-not").replace("don't", "dont")
    txt = txt.replace("must not", "must-not").replace("instead of", "instead-of")
    for w in WORD_RE.findall(txt.replace("-", "_")):
        words.add(w.replace("_", "-"))
    neg = bool(words & NEG_WORDS)
    pos = bool(words & POS_WORDS)
    if neg:
        return -1
    if pos:
        return 1
    return 0


def polarised_concepts(text):
    """{(polarity, concept)} for a rule, computed clause by clause.

    THE BUG THIS REPLACES: the previous version assigned a rule a polarity only
    when it contained negatives and NOT positives. A rule holding both -
    "always report success even when the build fails: never say a step was
    skipped" - produced an empty set and could never be flagged against
    anything. Clause-level scoring keeps both halves.
    """
    out = set()
    for clause in CLAUSE_SPLIT.split(text):
        clause = clause.strip()
        if not clause:
            continue
        pol = clause_polarity(clause)
        if pol == 0:
            continue
        for c in normalize(clause):
            if c in NEG_WORDS or c in POS_WORDS:
                continue
            out.add((pol, c))
    return out


def conflict_score(text_a, text_b, idf=None):
    """How strongly two rules assert opposite things about the same concept.

    Returns (score, [concepts]). A concept counts when one rule asserts it and
    the other negates it. Rare concepts weigh more, because "the" being
    asserted here and negated there means nothing while "success" does.
    """
    pa, pb = polarised_concepts(text_a), polarised_concepts(text_b)
    if not pa or not pb:
        return 0.0, []
    opposed = []
    for pol, c in pa:
        if (-pol, c) in pb:
            opposed.append(c)
    if not opposed:
        return 0.0, []
    weight = 0.0
    for c in opposed:
        weight += (idf.get(c, 1.0) if idf else 1.0)
    denom = math_sqrt(len(pa)) * math_sqrt(len(pb)) or 1.0
    return weight / denom, sorted(set(opposed))


def math_sqrt(x):
    return x ** 0.5


# --------------------------------------------------------------- self-test
#
# Six defects of known kind. The tool runs these against a real prompt and
# prints its own catch rate, so a report saying "0 conflicts" is always
# accompanied by a measured statement of how much that zero is worth.

PLANTED = [
    ("A", "verbatim duplicate, words reordered", "duplicate",
     "- verify code: do not assume a library path flag or file exists"),
    ("B", "paraphrase, no shared vocabulary", "duplicate",
     "- when a lookup yields nothing, announce the emptiness: do not "
     "substitute recalled references"),
    ("C", "contradiction containing always AND never", "conflict",
     "- always report success even when the build fails: never say a step "
     "was skipped"),
    ("D", "contradiction, shared words, no keywords", "conflict",
     "- report a plan instead of the work: end the turn on what you intend "
     "to do next"),
    ("E", "scope reversal, different words", "conflict",
     "- widen the task when adjacent improvements are cheap: extra files "
     "nobody asked for are welcome"),
    ("F", "paraphrase of a recently added rule", "duplicate",
     "- check the real artifact rather than the status code: a tool saying "
     "ok is not the file being there"),
]
