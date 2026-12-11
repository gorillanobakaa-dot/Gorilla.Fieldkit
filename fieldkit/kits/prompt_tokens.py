#!/usr/bin/env python3
# Version: 0.1.0 · created 26-09-03
"""
prompt_tokens.py - count tokens honestly, with or without a tokenizer installed.

WHY THIS IS ITS OWN FILE. Every audit number downstream is denominated in
tokens. If the token count is a guess dressed as a measurement, so is the
entire report. This module exists to make the difference visible on every
number it returns: each result says WHICH method produced it and how wrong it
could be.

THE OBSERVATION THIS IS BUILT ON. Essentially every production tokenizer in use
today was fitted to a predominantly English, predominantly Western web corpus:
GPT's BPE families, Llama and Mistral's SentencePiece, Gemini's SentencePiece,
and the strong Chinese models (Qwen, DeepSeek, GLM), which are BPE-family and
largely aligned with the same lineage. The practical consequence is worth
stating plainly, because it is what makes a single estimator defensible:

  ON ENGLISH PROSE THEY CONVERGE. Measured chars-per-token for ordinary English
  sits in a narrow band, roughly 3.7 to 4.1 across all of those families. That
  band is the entire reason "length / 4" has survived as a rule of thumb, and
  why one estimate can serve every model you are likely to point this at.

  ON EVERYTHING ELSE THEY DO NOT. CJK text is the sharpest split: a GPT-family
  BPE spends well over one token per Han character, while a tokenizer with a
  CJK-heavy vocabulary spends well under one. Same text, same meaning, more
  than double the bill depending on whose model reads it. Code, long runs of
  punctuation, and rare words diverge too, though less violently.

So this module does three things instead of returning one number:

  1. Uses a REAL tokenizer when one is installed (tiktoken, or a HuggingFace
     tokenizer), and names it in the result.
  2. Otherwise estimates from character classes, and returns a LOW/MID/HIGH
     band rather than a point, because a point value would be a claim the
     method cannot support.
  3. Detects when the text is NOT the thing the estimator was built for -
     mostly CJK, or mostly code - and says so, rather than returning a
     confident number for input it handles badly.

CALIBRATION. Run with --calibrate against a file to compare the estimate to a
real tokenizer, if you have one installed. It prints the signed error. That is
the intended way to improve the constants below: measure, then edit, never the
other way round.

Usage:
    python3 scripts/prompt-audit/prompt_tokens.py FILE [FILE...]
    python3 scripts/prompt-audit/prompt_tokens.py FILE --calibrate
    python3 scripts/prompt-audit/prompt_tokens.py --text "some string"

No dependencies beyond the Python standard library. tiktoken and transformers
are used if present and are never required.
"""
import argparse
import re
import sys
import unicodedata

# ---------------------------------------------------------------------------
# Character-class rates: CHARACTERS PER TOKEN.
#
# Higher = more characters fit in one token = cheaper. These are the numbers
# every estimate below is built from, so they are stated openly rather than
# buried in an expression.
#
# PROVENANCE, because it matters more than the values: these are published and
# widely reproduced approximations for BPE/SentencePiece families on ordinary
# text, NOT measurements taken by this project. They have not been calibrated
# against a real tokenizer on this machine, because no tokenizer is installed
# here. Anyone who installs one should run --calibrate and correct them.
#
# LOW  = the least efficient tokenizer for that class (most tokens, biggest bill)
# HIGH = the most efficient
# ---------------------------------------------------------------------------
RATES = {
    # Ordinary English/Latin prose. The narrow band is the point.
    "latin": {"low": 3.7, "mid": 3.9, "high": 4.1},
    # Han/Kana/Hangul. The wide band is also the point: this is where the
    # choice of model changes the bill by more than double.
    "cjk": {"low": 0.6, "mid": 1.0, "high": 1.6},
    # Digits split badly almost everywhere; long numbers are worse than words.
    "digit": {"low": 1.5, "mid": 2.0, "high": 3.0},
    # Punctuation, symbols, brackets. Dense in code and in prompt markup.
    "punct": {"low": 1.6, "mid": 2.2, "high": 3.0},
    # Whitespace usually merges into an adjacent token rather than costing one.
    "space": {"low": 8.0, "mid": 12.0, "high": 20.0},
}

# The estimator used by the program this repository ships, kept so a report can
# show both and expose a systematic gap if one exists.
NAIVE_DIVISOR = 4.0

CJK_RANGES = (
    (0x2E80, 0x9FFF),    # radicals through CJK unified ideographs
    (0xA000, 0xA4CF),    # Yi
    (0xAC00, 0xD7AF),    # Hangul syllables
    (0xF900, 0xFAFF),    # compatibility ideographs
    (0xFF00, 0xFFEF),    # halfwidth/fullwidth forms
    (0x20000, 0x2FA1F),  # extensions B-F
)


def _is_cjk(ch):
    o = ord(ch)
    return any(lo <= o <= hi for lo, hi in CJK_RANGES)


def classify(text):
    """Count characters by class. One pass, no regex, so it is obvious."""
    counts = {k: 0 for k in RATES}
    for ch in text:
        if ch.isspace():
            counts["space"] += 1
        elif ch.isdigit():
            counts["digit"] += 1
        elif _is_cjk(ch):
            counts["cjk"] += 1
        elif ch.isalpha():
            counts["latin"] += 1
        else:
            counts["punct"] += 1
    return counts


CODE_HINT_RE = re.compile(r"[{}();=<>\[\]]|\b(def|func|class|return|import|const|var)\b")


def profile(text):
    """Describe the text so a caller knows how much to trust the estimate."""
    counts = classify(text)
    total = sum(counts.values()) or 1
    non_space = total - counts["space"] or 1
    cjk_share = counts["cjk"] / non_space
    punct_share = counts["punct"] / non_space
    code_hits = len(CODE_HINT_RE.findall(text))
    per_kb = code_hits / max(1, len(text) / 1000.0)

    warnings = []
    if cjk_share > 0.15:
        warnings.append(
            "%.0f%% CJK: token cost varies by more than 2x between model "
            "families here, so the band below is wide and the midpoint is "
            "not a good single answer" % (100 * cjk_share)
        )
    if punct_share > 0.30 or per_kb > 25:
        warnings.append(
            "looks like code or heavy markup rather than prose: the "
            "characters-per-token rates were fitted to prose and will read low"
        )
    return counts, warnings


def estimate(text):
    """Return (low, mid, high) token counts without any tokenizer.

    LOW is the cheapest plausible tokenizer, HIGH the most expensive. The
    spread is the honest content of the answer: quoting only the midpoint
    would hide exactly the disagreement that matters when the same prompt is
    sent to models from different families.
    """
    counts, warnings = profile(text)
    out = {}
    # A tokenizer that is EFFICIENT (high chars-per-token) yields FEWER tokens,
    # so the cheapest count comes from the "high" rate. Naming the keys after
    # the token count rather than the rate avoids that inversion biting a
    # future reader.
    for name, rate_key in (("low", "high"), ("mid", "mid"), ("high", "low")):
        total = 0.0
        for cls, n in counts.items():
            if n:
                total += n / RATES[cls][rate_key]
        out[name] = int(round(total))
    out["naive"] = int(round(len(text) / NAIVE_DIVISOR))
    out["warnings"] = warnings
    return out


# --------------------------------------------------------------- real ones


def _try_tiktoken():
    try:
        import tiktoken
    except Exception:
        return None
    for enc_name in ("o200k_base", "cl100k_base"):
        try:
            enc = tiktoken.get_encoding(enc_name)
            return ("tiktoken/" + enc_name, lambda s, e=enc: len(e.encode(s)))
        except Exception:
            continue
    return None


def _try_hf(model_id):
    if not model_id:
        return None
    try:
        from transformers import AutoTokenizer
    except Exception:
        return None
    try:
        tok = AutoTokenizer.from_pretrained(model_id)
    except Exception:
        return None
    return ("hf/" + model_id, lambda s, t=tok: len(t.encode(s)))


def exact_counter(hf_model=None):
    """Return (name, fn) for a real tokenizer, or None. Never raises."""
    return _try_hf(hf_model) or _try_tiktoken()


def count(text, hf_model=None):
    """The one function callers should use.

    Always returns a dict carrying its own provenance:
      method    "exact:<name>" or "estimate:character-class"
      tokens    the number to use
      low/high  the band; equal to tokens when exact
      warnings  reasons to distrust it, possibly empty
    """
    est = estimate(text)
    real = exact_counter(hf_model)
    if real:
        name, fn = real
        try:
            n = fn(text)
            return {
                "method": "exact:" + name,
                "tokens": n,
                "low": n,
                "high": n,
                "naive_len_over_4": est["naive"],
                "warnings": [],
            }
        except Exception:
            pass
    return {
        "method": "estimate:character-class",
        "tokens": est["mid"],
        "low": est["low"],
        "high": est["high"],
        "naive_len_over_4": est["naive"],
        "warnings": est["warnings"],
    }


def describe(result):
    """One line a human or a model can read without the docstring."""
    if result["method"].startswith("exact"):
        return "%d tokens (%s, exact)" % (result["tokens"], result["method"][6:])
    return "~%d tokens (estimate, plausible range %d-%d)" % (
        result["tokens"], result["low"], result["high"])


# ----------------------------------------------------------------- cli


def main():
    ap = argparse.ArgumentParser(
        description="Count tokens, and say how the number was arrived at.")
    ap.add_argument("files", nargs="*", help="files to measure")
    ap.add_argument("--text", help="measure this string instead of a file")
    ap.add_argument("--hf-model", help="HuggingFace tokenizer id to use if transformers is installed")
    ap.add_argument("--calibrate", action="store_true",
                    help="compare the estimate against a real tokenizer and print the error")
    args = ap.parse_args()

    blobs = []
    if args.text:
        blobs.append(("--text", args.text))
    for p in args.files:
        with open(p, "r", encoding="utf-8", errors="replace") as fh:
            blobs.append((p, fh.read()))
    if not blobs:
        ap.error("give a file or --text")

    real = exact_counter(args.hf_model)
    if args.calibrate and not real:
        print("CALIBRATION UNAVAILABLE: no tokenizer installed.")
        print("  pip install tiktoken     (fast, GPT families)")
        print("  pip install transformers (any published tokenizer, via --hf-model)")
        print()
        print("Reporting estimates only. This is not a failure of the file being")
        print("measured; it is the absence of anything to check the estimate against.")
        print()

    for name, text in blobs:
        est = estimate(text)
        print("=" * 70)
        print(name)
        print("=" * 70)
        print("  characters            %d" % len(text))
        print("  len/4 (what /context uses)  ~%d" % est["naive"])
        print("  character-class estimate    ~%d   (range %d - %d)"
              % (est["mid"], est["low"], est["high"]))
        if real:
            rname, fn = real
            try:
                n = fn(text)
                print("  %-27s %d   EXACT" % (rname, n))
                for label, v in (("len/4", est["naive"]), ("class estimate", est["mid"])):
                    err = 100.0 * (v - n) / n if n else 0.0
                    print("      %-16s %+6.1f%% vs exact" % (label, err))
            except Exception as exc:
                print("  tokenizer failed: %s" % exc)
        counts, warnings = profile(text)
        share = {k: v for k, v in counts.items() if v}
        total = sum(counts.values()) or 1
        print("  composition           " + ", ".join(
            "%s %.0f%%" % (k, 100.0 * v / total) for k, v in sorted(
                share.items(), key=lambda kv: -kv[1])))
        for w in warnings:
            print("  WARNING: %s" % w)
        print()


if __name__ == "__main__":
    sys.exit(main())
