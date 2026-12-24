"""Every tool card says WHY it exists, in plain words a person who is not a developer can follow.

Owner order, 2026-12-10: a layman user must understand why each Fieldkit capability exists, what danger it covers and
how it works. The cards said "this tool does X", never why it matters; the reasoning lived in the owner's head and in
field-operations words (a post that does not answer, a burned machine, sealed orders) that a reader cannot decode.

A rationale is data, one YAML file per card in fieldkit/desk/rationale/<card-id>.yaml (so parallel work on cards
never collides in tools.yaml), or an inline `rationale:` mapping on the card itself. Fields (FIELDS below):

    problem           the problem, in plain words
    without_it        what goes wrong without it: a concrete story
    analogy           an everyday or field-operations picture of what it does
    it_term           the IT term next to that picture (failover, lease, checksum ...)
    protects_against  what it protects against
    how_it_works      how it works, at most 3 sentences
    limits            what it does NOT cover
    owner_words       optional: the owner's own words, quoted (a list)

Rules, fail closed:
  1. a card with no complete rationale is a problem, unless it is in the backlog (rationale_baseline.txt);
  2. the backlog only shrinks: a NEW card is never accepted into it (the cap below is the size it was seeded at), and
     a backlog card whose function CHANGED (its entry or its inputs) must get its rationale before it merges;
     each backlog line pins the card's function fingerprint, so a changed card is seen without git;
  3. a backlog line for a card that now has a rationale, or no longer exists, is a problem (delete the line);
  4. plain language: no model names or home paths, never one coding agent alone outside `limits` (name them all, or none), how_it_works at most 3 sentences, each field long enough.

    python -m fieldkit.desk.rationalecheck [--json]     problems and the backlog left
    python -m fieldkit.desk.rationalecheck --prune      delete backlog lines the rule above says must go
    python -m fieldkit.desk.rationalecheck --private    the LOCAL check (G11.36): every tool `cards distill` kept
                                                        local has local/rationale/<id>.yaml, same rules; the
                                                        backlog is local/rationale_baseline.txt. Never run in
                                                        public CI: there it refuses and names why.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

from fieldkit.core.settings import load_yaml

from . import platformcheck

HERE = Path(__file__).resolve().parent
RAT_DIR = HERE / "rationale"
BASELINE = HERE / "rationale_baseline.txt"
FIELDS = ("problem", "without_it", "analogy", "it_term", "protects_against", "how_it_works", "limits")
LABELS = {"problem": "The problem", "without_it": "Without it", "analogy": "Picture it as",
          "it_term": "IT term", "protects_against": "It protects against", "how_it_works": "How it works",
          "limits": "What it does not cover", "owner_words": "In the owner's words"}
MIN_WORDS = {"it_term": 1}
DEFAULT_MIN_WORDS = 5
MAX_SENTENCES = 3
#: model names say who wrote it, never what the tool does
MODELS = re.compile(r"\b(Opus|Sonnet|Haiku|Fable|Luna)\b")
#: owner 2026-12-10: a rationale is never centred on one coding agent; name every agent it works with, or none
AGENTS = re.compile(r"\b(Claude|Codex|Gemini|Antigravity|agy|OpenCode|ChatGPT|Kiro)\b", re.I)
#: a limit may name the one agent it applies to ("Gorilla OpenCode has no hook that can add text")
ONE_AGENT_OK = {"limits"}
HOME = re.compile(r"(%USERPROFILE%|~[/\\][A-Za-z]|[A-Za-z]:\\Users\\|/home/[a-z])", re.I)
SENT = re.compile(r"[^.!?]+[.!?]+(?=\s|$)|[^.!?]+$")


_CARDS = {}


def published():
    """The published cards only: local/tools.yaml is never named in a public file. Read once per process while the
    file is unchanged: `fk man` asks for every page's WHY, and 1,239 pages at 1 s of YAML each ran CI past its
    deadline (PR 985)."""
    f = HERE / "tools.yaml"
    key = (str(f), f.stat().st_mtime_ns, f.stat().st_size)
    if key not in _CARDS:
        _CARDS.clear()
        _CARDS[key] = platformcheck.cards([f])
    return _CARDS[key]


def fingerprint(card):
    """The card's function: what it runs and what it accepts. Wording, recipes and notes do not count."""
    shape = {"entry": [str(x) for x in card.get("entry") or []],
             "inputs": sorted(str(i.get("name") or i.get("flag") or "") for i in card.get("inputs") or [])}
    return hashlib.sha256(json.dumps(shape, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def rationale(card, rat_dir=None):
    """-> the card's rationale mapping, or None. The inline one wins over the file."""
    if isinstance(card.get("rationale"), dict):
        return card["rationale"]
    f = Path(rat_dir or RAT_DIR) / f"{card.get('id')}.yaml"
    if f.is_file():
        data = load_yaml(f.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    return None


def field_problems(r):
    """-> what is missing or unclear in one rationale."""
    out = []
    for k in FIELDS:
        v = " ".join(str(r.get(k) or "").split())
        if not v:
            out.append(f"{k} is missing")
            continue
        need = MIN_WORDS.get(k, DEFAULT_MIN_WORDS)
        if len(v.split()) < need:
            out.append(f"{k} is too short to explain anything ({len(v.split())} word(s), {need} at least)")
        if MODELS.search(v):
            out.append(f"{k} names a model ({MODELS.search(v).group(0)}); say what the tool does instead")
        agents = {a.lower() for a in AGENTS.findall(v)}
        if len(agents) == 1 and k not in ONE_AGENT_OK:
            out.append(f"{k} names one coding agent only ({agents.pop()}); name every agent it works with, or none")
        if HOME.search(v):
            out.append(f"{k} holds a home path")
    hw = " ".join(str(r.get("how_it_works") or "").split())
    n = len([s for s in SENT.findall(hw) if s.strip()])
    if n > MAX_SENTENCES:
        out.append(f"how_it_works has {n} sentences ({MAX_SENTENCES} at most)")
    ow = r.get("owner_words")
    if ow is not None and not (isinstance(ow, list) and all(isinstance(x, str) and x.strip() for x in ow)):
        out.append("owner_words must be a list of quotes")
    if ow and any(HOME.search(x) for x in ow):
        out.append("owner_words holds a home path")
    unknown = set(r) - set(FIELDS) - {"owner_words"}
    if unknown:
        out.append(f"unknown field(s): {', '.join(sorted(unknown))}")
    return out


def baseline(path=None):
    """-> ({card id: fingerprint}, cap)."""
    ids, cap = {}, None
    p = Path(path or BASELINE)
    if not p.is_file():
        return ids, cap
    for line in p.read_text(encoding="utf-8").splitlines():
        m = re.match(r"#\s*cap:\s*(\d+)", line)
        if m:
            cap = int(m.group(1))
        body = line.split("#")[0].split()
        if len(body) >= 2:
            ids[body[0]] = body[1]
    return ids, cap


def check(all_cards=None, frozen=None, cap=None, rat_dir=None):
    """-> {"problems": [...], "backlog": [ids], "done": n, "total": n}"""
    all_cards = published() if all_cards is None else all_cards
    if frozen is None:
        frozen, cap = baseline()
    problems, backlog, done = [], [], 0
    ids = set()
    for c in all_cards:
        cid = c.get("id")
        ids.add(cid)
        r = rationale(c, rat_dir)
        if r is not None:
            bad = field_problems(r)
            if bad:
                problems += [f"{cid}: rationale {b}" for b in bad]
            else:
                done += 1
            if cid in frozen:
                problems.append(f"{cid}: has a rationale now, delete its line from rationale_baseline.txt "
                                f"(python -m fieldkit.desk.rationalecheck --prune)")
            continue
        if cid not in frozen:
            problems.append(f"{cid}: no rationale - write fieldkit/desk/rationale/{cid}.yaml (fields: "
                            f"{', '.join(FIELDS)}); a new card never joins the backlog")
        elif frozen[cid] != fingerprint(c):
            problems.append(f"{cid}: its command changed (entry or inputs), so it needs its rationale before it "
                            f"merges: write fieldkit/desk/rationale/{cid}.yaml")
        else:
            backlog.append(cid)
    for cid in sorted(set(frozen) - ids):
        problems.append(f"{cid}: in rationale_baseline.txt but no such card any more - delete its line (--prune)")
    if cap is not None and len(frozen) > cap:
        problems.append(f"rationale_baseline.txt has {len(frozen)} lines, more than its cap {cap}: the backlog only "
                        f"shrinks")
    for f in sorted(Path(rat_dir or RAT_DIR).glob("*.yaml")):
        if f.stem not in ids:
            problems.append(f"{f.name}: a rationale for no card (rename it to the card's id)")
    return {"problems": problems, "backlog": sorted(backlog), "done": done, "total": len(all_cards)}


def private_root():
    """The checkout whose local/ holds the owner's tools (this one, or the main one when this is a worktree)."""
    from fieldkit.core.settings import ROOT, state_root
    for r in dict.fromkeys((Path(ROOT), Path(state_root()))):
        if (r / "local" / "tools.yaml").is_file():
            return r
    return None


def in_public_ci():
    import os
    return bool(os.environ.get("GITHUB_ACTIONS") or os.environ.get("CI"))


def private_cards(root):
    """-> the tools `cards distill` keeps local: the ledger's `local` group, else every local card not published."""
    ledger = root / "local" / "distill" / "ledger.json"
    data = load_yaml((root / "local" / "tools.yaml").read_text(encoding="utf-8")) or {}
    tools = data.get("tools") if isinstance(data, dict) else data or []
    pub = {c.get("id") for c in published()}
    keep = None
    if ledger.is_file():
        keep = {r["id"] for r in json.loads(ledger.read_text(encoding="utf-8")).get("tools", []) if r["group"] == "local"}
    return [t for t in tools if t.get("id") not in pub and (keep is None or t.get("id") in keep)]


def check_private(root=None):
    """The local check: same rules as the public one, on local files only. -> the check() dict, or None (no local)."""
    root = root or private_root()
    if root is None:
        return None
    base = root / "local" / "rationale_baseline.txt"
    cards = private_cards(root)
    frozen, cap = baseline(base)
    if not base.is_file():                      # first run seeds the backlog once; from then on it only shrinks
        seed = [f"# cap: {len(cards)}", "# LOCAL rationale backlog (G11.36): never published, only shrinks"]
        seed += [f"{c.get('id')} {fingerprint(c)}" for c in cards]
        base.write_text("\n".join(seed) + "\n", encoding="utf-8", newline="\n")
        frozen, cap = baseline(base)
    rat = root / "local" / "rationale"
    rat.mkdir(parents=True, exist_ok=True)
    r = check(cards, frozen, cap, rat)
    r["problems"] = [p.replace("fieldkit/desk/rationale/", "local/rationale/").replace(
        "rationale_baseline.txt", "local/rationale_baseline.txt") for p in r["problems"]]
    return r


def prune(path=None, all_cards=None, rat_dir=None):
    """Delete the backlog lines rule 3 says must go. Never adds a line. -> number removed."""
    p = Path(path or BASELINE)
    all_cards = published() if all_cards is None else all_cards
    keep = {c.get("id") for c in all_cards if rationale(c, rat_dir) is None}
    out, removed = [], 0
    for line in p.read_text(encoding="utf-8").splitlines():
        body = line.split("#")[0].split()
        if body and body[0] not in keep:
            removed += 1
            continue
        out.append(line)
    left = sum(1 for line in out if line.split("#")[0].split())
    out = [f"# cap: {left}" if re.match(r"#\s*cap:", line) else line for line in out]   # the ratchet follows
    p.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    return removed


def card(name, all_cards=None):
    """The card for a name: its id, or the card whose entry is `fieldkit NAME ...`."""
    all_cards = published() if all_cards is None else all_cards
    words = name.split()
    for c in all_cards:
        if c.get("id") == name:
            return c
    best, size, near = None, 0, None
    for c in all_cards:
        e = [str(x) for x in c.get("entry") or []]
        tail = e[3:] if e[:3] == ["python", "-m", "fieldkit"] else e[1:] if e[:1] == ["fieldkit"] else []
        tail = [t for t in tail if not t.startswith("-")]
        if tail and words[:len(tail)] == tail and len(tail) > size:
            best, size = c, len(tail)
        elif not best and tail[:len(words)] == words and (near is None or len(tail) < near[1]):
            near = (c, len(tail))                      # `privacy` -> the card for `privacy scan`
    return best or (near[0] if near else None)


def lines(r, title=""):
    """-> the rationale as plain-language lines, for explain, fk man and the release page."""
    out = []
    for k in FIELDS + ("owner_words",):
        v = r.get(k)
        if not v:
            continue
        if k == "owner_words":
            out.append(f"{LABELS[k]}:")
            out += [f'  "{q.strip()}"' for q in v]
        else:
            out.append(f"{LABELS[k]}: {' '.join(str(v).split())}")
    return out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--help" in argv or "-h" in argv:
        print("usage: python -m fieldkit.desk.rationalecheck [--json] [--prune]\n"
              "Every card's rationale (why it exists, in plain words). Exit 1 names each problem.")
        return 0
    if "--private" in argv:
        if in_public_ci():
            print("RATIONALE (local): refused - the local check reads private files and never runs in public CI")
            return 0
        r = check_private()
        if r is None:
            print("RATIONALE (local): no local/tools.yaml here; nothing private to check")
            return 0
        if "--json" in argv:
            print(json.dumps(r, indent=1))
        else:
            print(f"RATIONALE (local): {r['done']} of {r['total']} local tool(s) explained, {len(r['backlog'])} in "
                  f"the local backlog, {len(r['problems'])} problem(s)")
            for p in r["problems"]:
                print("  PROBLEM " + p)
            print("NEXT: write local/rationale/<id>.yaml for the next backlog tool")
        return 1 if r["problems"] else 0
    if "--prune" in argv:
        print(f"removed {prune()} backlog line(s)")
    r = check()
    if "--json" in argv:
        print(json.dumps(r, indent=1))
    else:
        print(f"RATIONALE: {r['done']} of {r['total']} card(s) explained, {len(r['backlog'])} in the backlog, "
              f"{len(r['problems'])} problem(s)")
        for p in r["problems"]:
            print("  PROBLEM " + p)
    return 1 if r["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
