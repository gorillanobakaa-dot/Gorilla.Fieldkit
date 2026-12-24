# Version: 1.0.0 · updated 26-12-17
"""Brief a small model (G15.26, owner order 2026-12-16). Small models need every step spelled out.

2026-12-16, Antigravity Gemini Hydrogen Low: it ran the push command joined to other commands with the AND operator,
the guard refused it, it reported "the owner's guard blocks pushing", then it opened a new branch, which opens a NEW
PR instead of updating the old one. The brief had not said: one command per line, what to do when refused, update the
branch of the PR.

    fieldkit task lint BRIEF.md --for small       the check (exit 3 on a finding); a person can run it too
    is_small(model)                                the models.yaml-style table in smallbrief.yaml marks small models
    with_rules(text)                               `task start` adds the rules block for a small model

Data in smallbrief.yaml; the same check for every agent and provider. No model is needed to follow or check a brief.
"""
import re
from functools import lru_cache
from pathlib import Path
from fieldkit.core.settings import load_yaml

CMD_START = re.compile(r"^\s*(?:fieldkit|fk|git|gh|python|py|pip|npm|cargo|pwsh|powershell|bash|sh)\b", re.I)
STEP = re.compile(r"^\s*(?:\d+[.)]|[-*]\s+step\b[^:]*:|step\s+\d+[.:)])\s*(.*)$", re.I)
SPAN = re.compile(r"`([^`\n]+)`")
PR_NAMED = re.compile(r"\bPR\s*#?\d+|\bpull request\b|(?<![\w/])#\d{2,}", re.I)
PUSH_WORD = re.compile(r"\bpush(?:es|ed|ing)?\b", re.I)
NEGATED = re.compile(r"\b(never|do not|don't|not)\b", re.I)
# "never push to main" forbids; it is no step. The "not" must govern the push itself: "do not wait, then push" is a step,
# and so is the second half of "never push to main, then push the branch" (only the forbidding words are taken out)
NO_PUSH = re.compile(r"\b(?:never|do not|don't|must not|may not|cannot)\s+(?:(?:ever|directly|run|use|commit (?:or|and))\s+)*"
                     r"`?(?:git\s+|force[- ])?push(?:es|ed|ing)?\b", re.I)


@lru_cache(maxsize=1)
def data():
    return load_yaml((Path(__file__).with_name("smallbrief.yaml")).read_text(encoding="utf-8")) or {}


def is_small(model):
    """-> True when the model name is a small one (Haiku, Gemini Hydrogen or Flash, local models ...)."""
    name = (model or "").lower()
    return bool(name) and any(s in name for s in data().get("small_models", []))


def with_rules(text):
    """-> the brief with the small-model rules block added once at the end."""
    block = data()["rules_block"].rstrip()
    return text if block.splitlines()[0] in text else text.rstrip() + "\n\n" + block + "\n"


def _commands(step):
    """-> the command texts one step line holds: its backtick spans that start a command, else the whole line."""
    spans = [s.strip() for s in SPAN.findall(step)]
    cmds = [s for s in spans if CMD_START.match(s)]
    if cmds:
        return cmds
    return [step.strip()] if CMD_START.match(step) else []


def check(text):
    """-> [(severity, message)] for a brief written for a small model; empty when it passes."""
    d = data()
    out = []
    lines = text.splitlines()
    joiners = d["joiners"]
    exact = d["push_commands"]
    for i, line in enumerate(lines, 1):
        m = STEP.match(line)
        low = line.lower()
        if m and not NEGATED.search(line):
            cmds = _commands(m.group(1))
            joined = [c for c in cmds if any(j in c for j in joiners)]
            if len(cmds) > 1 or joined:
                out.append(("refuse", f"line {i}: a step holds two commands; one command per step, each on its own "
                                      f"line (never joined with && ; |): {line.strip()[:90]}"))
        if PUSH_WORD.search(NO_PUSH.sub("", line)) and not any(c in low for c in exact):
            out.append(("refuse", f"line {i}: says push without the exact command; write: {exact[0]}"))
        if PR_NAMED.search(line):
            near = " ".join(lines[i - 1:i + 2]).lower()
            if not any(w in near for w in d["pr_words"]):
                out.append(("refuse", f"line {i}: names a PR without saying whether to update its branch or open a "
                                      f"new PR: {line.strip()[:90]}"))
    if not any(w in text.lower() for w in d["refused_words"]):
        out.append(("refuse", "no 'IF REFUSED:' line: say what to do when a step is refused (copy the refusal "
                              "text into the report and go on; never invent another way)"))
    return out
