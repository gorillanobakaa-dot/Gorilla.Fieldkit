#!/usr/bin/env python3
# Version: 0.1.0 · created 26-09-03
"""
prompt_deps.py - find out which optional libraries are present, say what
each one would buy, price it, and install ONLY when a human says so.

WHY THIS IS DELIBERATE AND NOT JUST A try/except. Three rules, and they are the
whole point of the file:

  1. NOTHING IS EVER INSTALLED AS A SIDE EFFECT. A tool that quietly runs
     `pip install transformers` has spent somebody's data allowance to improve
     its own output. On the connections this repository is written for, that is
     not a convenience, it is a bill arriving without a quote. Consent is asked
     for, per capability, with the size stated first.

  2. IT NEVER BLOCKS WHEN NOBODY IS THERE. If stdin is not a terminal - which
     is the normal case when an AI agent runs this script through a shell tool,
     or when it runs in CI - it prints the command and continues. It does not
     wait for an answer that cannot arrive. A script that hangs forever in an
     agent's tool call is worse than one that degrades.

  3. MISSING CAPABILITIES DEGRADE LOUDLY. Every report says which check was
     skipped and which number would have been better, by name. Silence is the
     failure this whole toolkit exists to prevent: a result that looks complete
     because the thing that would have contradicted it never ran.

SIZES ARE APPROXIMATE AND STATED AS SUCH. They are wheel sizes plus the obvious
transitive weight, rounded up, so that a decision made from them errs towards
"this is bigger than I thought" rather than the reverse. Anything marked
`downloads_at_runtime` fetches MORE over the network the first time it is used,
which is the part people get caught by.

Usage:
    python3 scripts/prompt-audit/prompt_deps.py            # report what is present
    python3 scripts/prompt-audit/prompt_deps.py --install tiktoken
    python3 scripts/prompt-audit/prompt_deps.py --install all --yes
"""
from fieldkit import asking
from fieldkit import proc as fkproc
from fieldkit.core import nowindow
import argparse
import importlib
import subprocess
import sys


class Capability:
    def __init__(self, key, module, pip, tier, unlocks, degraded, size_mb,
                 downloads_at_runtime=False, extra_download_mb=0,
                 implemented=True):
        self.key = key
        self.module = module
        self.pip = pip
        self.tier = tier
        self.unlocks = unlocks            # what you get
        self.degraded = degraded          # what you get INSTEAD, without it
        self.size_mb = size_mb
        self.downloads_at_runtime = downloads_at_runtime
        self.extra_download_mb = extra_download_mb
        # WHETHER ANY CODE ACTUALLY CONSUMES IT YET.
        #
        # Caught on 2026-09-03 by grepping the implementation for each module
        # named here: numpy, sentence-transformers and the NLI model were all
        # advertised with a size and a benefit, and NOTHING imported them.
        # Consenting to the ~1 GB download would have bought exactly nothing.
        #
        # That is the precise failure this whole toolkit exists to stop - a
        # confident claim with no implementation behind it - reproduced inside
        # the tool that checks for it. The flag stays so a capability cannot be
        # listed as available before it works.
        self.implemented = implemented

    @property
    def present(self):
        try:
            importlib.import_module(self.module)
            return True
        except Exception:
            return False

    def total_mb(self):
        return self.size_mb + self.extra_download_mb


# Ordered cheapest-first, so the first row is the one most people should say
# yes to and the last is the one that deserves a real think.
CAPABILITIES = [
    Capability(
        key="tiktoken", module="tiktoken", pip="tiktoken", tier=0,
        unlocks="EXACT token counts for GPT-family BPE, instead of an estimate",
        degraded="character-class estimate with a low/high band, typically "
                 "within about 10% on English prose",
        size_mb=3, downloads_at_runtime=True, extra_download_mb=4,
    ),
    Capability(
        key="transformers", module="transformers", pip="transformers", tier=0,
        unlocks="exact counts for ANY published tokenizer, including Llama, "
                "Mistral, Gemma, Qwen, DeepSeek and GLM - the only way to see "
                "how the same prompt is priced by a non-GPT family",
        degraded="one estimate for all families, which hides the disagreement "
                 "between them and is worst exactly where it matters most, on "
                 "CJK text",
        size_mb=45, downloads_at_runtime=True, extra_download_mb=15,
    ),
    Capability(
        key="numpy", module="numpy", pip="numpy", tier=1,
        unlocks="faster pairwise similarity on large instruction sets",
        degraded="pure-Python loops; fine up to a few hundred rules, slow "
                 "beyond that, and identical results either way",
        size_mb=20, implemented=False,
    ),
    Capability(
        key="embeddings", module="sentence_transformers",
        pip="sentence-transformers", tier=1,
        unlocks="SEMANTIC duplicate detection: catches two rules that mean the "
                "same thing in different words, which lexical overlap scores "
                "at almost zero and therefore misses entirely",
        degraded="lexical TF-IDF cosine only. It finds rules that REUSE "
                 "WORDING and is blind to paraphrase, so a clean report is "
                 "weak evidence of no duplication",
        size_mb=900, downloads_at_runtime=True, extra_download_mb=90,
        implemented=False,
    ),
    Capability(
        key="nli", module="sentence_transformers", pip="sentence-transformers",
        tier=1,
        unlocks="CONTRADICTION detection via natural language inference: the "
                "only method here that can tell 'always X' from 'never X', "
                "which score as near-identical under every similarity measure",
        degraded="polarity heuristics only - a short keyword list for "
                 "never/always, must/must not. It produces CANDIDATES for a "
                 "human to read and will miss any contradiction not carried by "
                 "one of those words",
        size_mb=900, downloads_at_runtime=True, extra_download_mb=450,
        implemented=False,
    ),
]

BY_KEY = {c.key: c for c in CAPABILITIES}


def status():
    """[(capability, present)] without importing anything twice."""
    return [(c, c.present) for c in CAPABILITIES]


def missing(tier=None):
    return [c for c in CAPABILITIES
            if not c.present and (tier is None or c.tier == tier)]


def report(stream=sys.stdout, tier=None):
    """Print what is available and what each absence costs the report."""
    rows = [(c, p) for c, p in status() if tier is None or c.tier == tier]
    w = 78
    print("=" * w, file=stream)
    print("OPTIONAL CAPABILITIES", file=stream)
    print("=" * w, file=stream)
    for c, present in rows:
        mark = "PRESENT" if present else "missing"
        if not c.implemented:
            mark = "NOT WIRED"
        size = ""
        if not present:
            size = "  ~%d MB" % c.total_mb()
            if c.downloads_at_runtime:
                size += " (incl. %d MB fetched on first use)" % c.extra_download_mb
        print("  [%s] tier %d  %-16s%s" % (mark, c.tier, c.key, size), file=stream)
        if not c.implemented:
            print("           PLANNED, NOT BUILT. Installing this today changes",
                  file=stream)
            print("           nothing: no code imports it yet. Do not spend the",
                  file=stream)
            print("           download on it.", file=stream)
            print("           would eventually give: %s"
                  % _wrap(c.unlocks, 46, 34), file=stream)
        elif present:
            print("           %s" % _wrap(c.unlocks, 60, 11), file=stream)
        else:
            print("           WOULD GIVE: %s" % _wrap(c.unlocks, 52, 23), file=stream)
            print("           USING INSTEAD: %s" % _wrap(c.degraded, 50, 25), file=stream)
        print(file=stream)
    absent = [c for c, p in rows if not p and c.implemented]
    if absent:
        print("  Nothing above is required. The report runs without all of it,", file=stream)
        print("  and says so at every point where one would have helped.", file=stream)
        print(file=stream)
        print("  To add one:", file=stream)
        print("    python3 %s --install %s" % (_self(), absent[0].key), file=stream)
        print(file=stream)
    return absent


def _self():
    return "scripts/prompt-audit/prompt_deps.py"


def _wrap(text, width, indent):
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


def ensure(key, assume_yes=False, stream=sys.stdout):
    """Offer to install one capability. Returns True if it is available after.

    Never installs without consent. Never blocks when stdin is not a terminal,
    because that is how an agent or a CI job runs this, and a hung tool call is
    worse than a missing feature.
    """
    cap = BY_KEY.get(key)
    if cap is None:
        print("unknown capability: %s" % key, file=stream)
        return False
    if not cap.implemented:
        print("%s is PLANNED, not built. Nothing imports it yet, so installing "
              "it would change nothing." % cap.key, file=stream)
        return False
    if cap.present:
        return True

    print(file=stream)
    print("MISSING CAPABILITY: %s" % cap.key, file=stream)
    print("  would give    : %s" % _wrap(cap.unlocks, 58, 18), file=stream)
    print("  without it    : %s" % _wrap(cap.degraded, 58, 18), file=stream)
    print("  download      : ~%d MB" % cap.size_mb, file=stream)
    if cap.downloads_at_runtime:
        print("  plus, on first use, ~%d MB more fetched over the network"
              % cap.extra_download_mb, file=stream)
        print("  TOTAL         : ~%d MB" % cap.total_mb(), file=stream)
    print("  command       : %s -m pip install %s" % (sys.executable, cap.pip),
          file=stream)
    print(file=stream)

    if not assume_yes:
        if not sys.stdin.isatty():
            print("  Not installing: no terminal attached, so there is nobody to ask.",
                  file=stream)
            print("  Run the command above, or re-run with --yes to consent in advance.",
                  file=stream)
            return False
        try:
            answer = asking.question("  Install it now? [y/n] ").lower()
        except (EOFError, KeyboardInterrupt):
            print(file=stream)
            return False
        if answer not in ("y", "yes"):
            print("  Skipped. Continuing without it.", file=stream)
            return False

    print("  installing %s ..." % cap.pip, file=stream)
    try:
        fkproc.run(nowindow.pip("install", cap.pip),
                       check=True, timeout=1800, moving=True)
    except subprocess.CalledProcessError as exc:
        print("  pip failed (exit %d). Nothing was changed by this script."
              % exc.returncode, file=stream)
        return False
    except subprocess.TimeoutExpired:
        print("  pip stood still for 30 minutes and was stopped. Run this again to retry.", file=stream)
        return False
    except Exception as exc:
        print("  could not run pip: %s" % exc, file=stream)
        return False

    importlib.invalidate_caches()
    ok = cap.present
    print("  %s" % ("installed and importable." if ok else
                    "pip reported success but the module still will not import."),
          file=stream)
    return ok


def main():
    ap = argparse.ArgumentParser(
        description="Report and optionally install the optional libraries the "
                    "prompt audit can use. Installs nothing without consent.")
    ap.add_argument("--install", metavar="KEY",
                    help="capability to install, or 'all'")
    ap.add_argument("--yes", action="store_true",
                    help="consent in advance; required for non-interactive install")
    ap.add_argument("--tier", type=int, choices=[0, 1],
                    help="only show one tier")
    args = ap.parse_args()

    if not args.install:
        report(tier=args.tier)
        return 0

    keys = [c.key for c in CAPABILITIES] if args.install == "all" else [args.install]
    # De-duplicate: two capabilities can share one pip package.
    seen, ordered = set(), []
    for k in keys:
        cap = BY_KEY.get(k)
        if cap and cap.pip in seen:
            continue
        if cap:
            seen.add(cap.pip)
        ordered.append(k)

    ok = True
    for k in ordered:
        ok = ensure(k, assume_yes=args.yes) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
