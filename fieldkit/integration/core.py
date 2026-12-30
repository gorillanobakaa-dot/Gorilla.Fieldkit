"""The integration check: read a repository's real registries, hold every capability to every surface in
surfaces.yaml, print one line per missing surface with the file to fix. Deterministic, offline, no OS-specific
calls (git is the only program it may start, and only for --changed)."""
import json
import re
import subprocess
import yaml
from fieldkit import proc as fkproc
from pathlib import Path

from fieldkit.core.settings import load_yaml

RULES_FILE = Path(__file__).with_name("surfaces.yaml")


def load_rules():
    return load_yaml(RULES_FILE.read_text(encoding="utf-8"))


class Repo:
    """A folder read through small cached helpers; paths are always POSIX-style relative strings."""

    def __init__(self, root):
        self.root = Path(root)
        self._text = {}
        self._data = {}
        self._then = {}

    def text(self, rel):
        if rel not in self._text:
            p = self.root / rel
            try:
                self._text[rel] = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None
            except OSError:
                self._text[rel] = None
        return self._text[rel]

    def data(self, rel):
        """A YAML file parsed once for the whole check; None when it is missing. Read it, never change it.
        2026-12-23: the card list (1,700 cards) was parsed again for every card a branch touched, so in a batch each
        further member took longer to join: 4 s for the 10th, 83 s for the 25th."""
        if rel not in self._data:
            text = self.text(rel)
            self._data[rel] = None if text is None else load_yaml(text)
        return self._data[rel]

    def exists(self, rel):
        return (self.root / rel).exists()

    def glob(self, pattern):
        if not any(c in pattern for c in "*?["):
            return [pattern] if (self.root / pattern).is_file() else []
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.glob(pattern) if p.is_file())

    def git(self, *args):
        r = fkproc.run(["git", "-C", str(self.root), *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        return r.returncode, r.stdout

    def _once(self, *args):
        """A git answer that cannot change while one check runs, asked once (G19.132: 7 programs a check, 3 checks a
        send, and the old card list of 630 KB parsed three times in each)."""
        if args not in self._then:
            self._then[args] = self.git(*args)
        return self._then[args]

    def fork(self, base):
        """-> where this branch left BASE, or BASE itself when git cannot say."""
        rc, out = self._once("merge-base", base, "HEAD")
        return out.strip() if rc == 0 and out.strip() else base

    def untouched(self, ref, rel):
        """True only when git says that nothing at or under REL differs from REF. No answer counts as touched."""
        rc, out = self._once("diff", "--name-only", "--no-renames", ref)
        return rc == 0 and not any(n == rel or n.startswith(rel + "/") for n in out.splitlines())

    def cards_then(self, ref, rel):
        """-> the card list REL as it was at REF, parsed once; None when REF has no such file."""
        key = ("cards", ref, rel)
        if key not in self._then:
            rc, old = self.git("show", f"{ref}:{rel}")
            self._then[key] = [c for c in (load_yaml(old) or {}).get("tools", []) if isinstance(c, dict)] if rc == 0 else None
        return self._then[key]


def detect_kind(repo, rules):
    for kind, cfg in rules.items():
        if repo.exists(cfg["repo_marker"]):
            return kind
    return None


def _norm(s):
    return re.sub(r"[-_.\s]", "", s.lower())


def _helper_name(rel):
    n = rel.rsplit("/", 1)[-1]
    for ext in (".gz", ".exe"):
        if n.endswith(ext):
            n = n[: -len(ext)]
    return n


def parse_sums(text):
    """-> [(sha, 'goos-goarch/file')] from a SHA256SUMS text; comments and blanks skipped."""
    out = []
    for line in (text or "").splitlines():
        m = re.match(r"([0-9a-fA-F]{64})\s+\*?(\S+)", line)
        if m:
            out.append((m.group(1), m.group(2)))
    return out


def gathered_elsewhere(repo, card, rel):
    """A tool from another repository (card `repo:`) lives under toolbox/<name>, which git ignores. While that
    folder was not gathered here (a fresh clone, a worktree, CI) there is nothing to check. Once it is, a
    wrong path inside it is a gap again."""
    parts = rel.replace("\\", "/").split("/")
    return bool(card.get("repo")) and len(parts) > 1 and parts[0] == "toolbox" and not repo.exists("/".join(parts[:2]))


def card_invocations(card):
    """Other ways a skill may name a card that is not a `fieldkit VERB`: `-m fieldkit.x.y` or its script file."""
    entry = [str(x) for x in (card.get("entry") or [])]
    if "fieldkit" in entry:
        return []
    return [f"-m {b}" for a, b in zip(entry, entry[1:]) if a == "-m" and b.startswith("fieldkit.")] + \
        [x.rsplit("/", 1)[-1] for x in entry if x.startswith("${FIELDKIT}/kits/") and x.endswith(".py")]


# --- discovery: which capabilities does the repository really have ---------------------------------------------

def _expand(path):
    return path.replace("${FIELDKIT}/", "").replace("${FIELDKIT}\\", "")


def load_cards(repo, rel):
    data = repo.data(rel) or {}
    return {str(c["id"]): c for c in data.get("tools", []) if isinstance(c, dict) and c.get("id")}


def card_command(card):
    entry = card.get("entry") or []
    if isinstance(entry, list) and "fieldkit" in entry:
        i = entry.index("fieldkit")
        if i + 1 < len(entry):
            return str(entry[i + 1])
    return str(card["id"])


def discover(repo, cfg, cap):
    """-> {name: {"card": dict | None}} in file order."""
    found = {}
    for src in cap["discover"]:
        t = src["type"]
        if t == "sums":
            for _, rel in parse_sums(repo.text(src["file"])):
                found.setdefault(_helper_name(rel), {})
        elif t == "bin_dirs":
            base = repo.root / src["dir"]
            if base.is_dir():
                for d in sorted(p for p in base.iterdir() if p.is_dir()):
                    for f in sorted(p for p in d.iterdir() if p.is_file() and not p.name.lower().startswith("readme")):
                        found.setdefault(_helper_name(f.name), {})
        elif t == "regex_names":
            for n in re.findall(src["regex"], repo.text(src["file"]) or ""):
                found.setdefault(n, {})
        elif t == "cards":
            for cid, card in load_cards(repo, src["file"]).items():
                found.setdefault(cid, {"card": card})
        elif t == "packages":
            base = repo.root / src["dir"]
            plumbing = set(cfg.get("plumbing", []))
            if base.is_dir():
                for d in sorted(p for p in base.iterdir() if p.is_dir()):
                    if (d / "__init__.py").is_file() and not d.name.startswith("_") and d.name not in plumbing:
                        found.setdefault(d.name, {})
    return found


# --- --changed: only what the diff adds or changes -------------------------------------------------------------

def changed_names(repo, base, cap):
    """The names of this capability type that `git diff BASE` adds or changes."""
    names = set()
    base = repo.fork(base)                           # what main added after the branch point is not this change's
    for ch in cap.get("changed", []):
        k, f = ch["kind"], ch["file"]
        if repo.untouched(base, f):
            continue
        if k in ("sums_added", "regex_added"):
            rc, out = repo.git("diff", base, "-U0", "--", f)
            added = [l[1:] for l in out.splitlines() if l.startswith("+") and not l.startswith("+++")]
            if k == "sums_added":
                names |= {_helper_name(r) for _, r in parse_sums("\n".join(added))}
            else:
                for l in added:
                    m = re.search(ch["regex"].replace("^\\+", "^"), l)
                    if m:
                        names.add(m.group(1))
        elif k == "cards_changed":
            before = {str(c["id"]): c for c in repo.cards_then(base, f) or [] if c.get("id")}
            derived = set(ch.get("derived") or [])      # written from data by a tool (surfaces.yaml says which)

            def _own(c):
                return {k: v for k, v in c.items() if k not in derived} if isinstance(c, dict) else c
            for cid, card in load_cards(repo, f).items():
                if _own(before.get(cid)) != _own(card):
                    names.add(cid)
        elif k == "packages_added":
            rc, out = repo.git("diff", "--name-status", base, "--", f)
            for l in out.splitlines():
                m = re.match(r"A\s+" + re.escape(f) + r"/([^/]+)/__init__\.py$", l.strip())
                if m:
                    names.add(m.group(1))
        elif k == "packages_lost_card":
            # A card merge ("X becomes an alias of Y; one card") can leave a package with no card at all. The PR
            # adds no package, so packages_added never looked again: gaps, who, agent-sessions and reports lost
            # their cards on 2026-12-14/17 and only the v0.11.0 release gate saw it (2026-12-19).
            old = repo.cards_then(base, f)
            if old is None:
                continue
            def _pkgs(cards):
                out = set()
                for c in cards:
                    m = re.match(r"fieldkit/([^/.]+)(?:/|\.py$|$)", _expand(str(c.get("path", ""))))
                    if m:
                        out.add(m.group(1))
                    out |= {str(x) for x in (c.get("packages") or [])}
                return out
            before = _pkgs(old)
            names |= before - _pkgs(load_cards(repo, f).values())
        elif k == "bin_changed":
            rc, out = repo.git("diff", "--name-only", base, "--", f)
            names |= {_helper_name(l) for l in out.splitlines() if l.strip()}
    return names


# --- rules -----------------------------------------------------------------------------------------------------

def _sub(s, name, command):
    return (s or "").replace("{name}", name).replace("{command}", command)


def _esc_sub(s, name, command):
    return (s or "").replace("{name}", re.escape(name)).replace("{command}", re.escape(command))


def fix_file(rule, name, command):
    if rule.get("create"):
        return rule["create"]
    if rule.get("files"):
        return rule["files"][0]
    if rule.get("path"):
        return _sub(rule["path"], name, command)
    if rule.get("file"):
        return rule["file"]
    if rule.get("glob"):
        return rule["glob"]
    return "fieldkit/desk/tools.yaml"


def _newest(files):
    def key(f):
        m = re.search(r"v(\d+)\.(\d+)\.(\d+)", f)
        return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)
    return max(files, key=key) if files else None


def manifest_entries(repo, rel):
    try:
        data = json.loads(repo.text(rel) or "")
    except ValueError:
        return []
    out = []

    def walk(o):
        if isinstance(o, dict):
            if "id" in o and "detect" in o:
                out.append(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(data)
    return out


def manifest_entry(repo, rule, name, aliases):
    want = {_norm(name)} | {_norm(a) for a in aliases.get(name, [])}
    for e in manifest_entries(repo, rule["file"]):
        bins = {_norm(_helper_name(b)) for b in (e.get("detect") or {}).get("binaries", [])}
        if _norm(str(e["id"])) in want or bins & want:
            return e
    return None


def check_rule(repo, cfg, rule, name, card=None):
    """-> None when the surface holds, else the sentence saying what is missing."""
    t = rule["type"]
    command = card_command(card) if card else name
    what = rule.get("what", "missing")
    if t == "word_in":
        pat = _esc_sub(rule.get("pattern"), name, command) if rule.get("pattern") else None
        tok = command if rule.get("token") == "command" else name
        rx = re.compile(pat or r"(?<![\w-])" + re.escape(tok) + r"(?![\w-])", re.I)
        for f in rule["files"]:
            for rel in repo.glob(f):
                text = repo.text(rel) or ""
                if rx.search(text):
                    return None
                if card and rule.get("token") == "command" and any(w in text for w in card_invocations(card)):
                    return None
        return what
    if t == "exists":
        return None if repo.exists(_sub(rule["path"], name, command)) else what
    if t == "manifest":
        return None if manifest_entry(repo, rule, name, cfg.get("aliases", {})) else what
    if t == "systems":
        sums = parse_sums(repo.text(rule.get("sums", "internal/toolbox/SHA256SUMS")))
        e = manifest_entry(repo, {"file": rule.get("manifest", "internal/arsenal/manifest.json")}, name,
                           cfg.get("aliases", {}))
        said = json.dumps((e or {}).get("absent_on", "")).lower()
        lacking = []
        for system, prefix in cfg["systems"].items():
            has = any(r.startswith(prefix) and _helper_name(r) == name for _, r in sums)
            if not has and system not in said:
                lacking.append(system)
        return f"{what}: {', '.join(lacking)}" if lacking else None
    if t == "block":
        newest = _newest(repo.glob(rule["glob"]))
        if not newest:
            return f"{what} (no release page found)"
        txt = repo.text(newest) or ""
        i, j = txt.find(rule["begin"]), txt.find(rule["end"])
        block = txt[i:j] if 0 <= i < j else ""
        return None if re.search(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])", block, re.I) else f"{what} ({newest})"
    if t == "hotpath_compiled":
        return hotpath_gap(repo, what)
    if t == "kind_has":
        rx = re.compile(rule["regex"])
        return None if any(rx.search(repo.text(r) or "") for f in rule["files"] for r in repo.glob(f)) else what
    if card is None:
        return None
    if t == "card_field":
        v = card.get(rule["field"])
        return None if (v and str(v).strip()) else what
    if t == "card_path":
        p = card.get("path")
        if not p:
            return what
        if "${" in _expand(str(p)):
            return None                      # lives outside this repository (${DOCUMENTS}...): not ours to check
        rel = _expand(str(p))
        return None if repo.exists(rel) or gathered_elsewhere(repo, card, rel) else what
    if t == "card_test":
        return test_gap(repo, card, what)
    if t == "card_e2e":
        return check_e2e(repo, cfg, card)
    if t == "card_rationale":
        return rationale_gap(repo, card, what)
    if t == "card_only":
        return only_one_gap(repo, card, what)
    if t == "card_undo":
        return undo_gap(repo, card, what)
    door = {"card_cli": cli_gap, "card_tui": tui_gap, "card_agents": agents_gap, "card_person": person_gap}.get(t)
    if door:
        return door(repo, card, what)
    if t == "card_platforms":
        pl = {str(x).lower() for x in (card.get("platforms") or [])}
        need = set(cfg.get("required_systems", []))
        return None if need <= pl or card.get("platforms_why") else what
    return f"unknown rule type {t!r} in surfaces.yaml"


RATIONALE_FIELDS = ("problem", "without_it", "analogy", "it_term", "protects_against", "how_it_works", "limits")
CHANGING = {"writes-files", "deletes-files", "registry", "services", "processes", "power", "git", "admin"}


def _backlog_ids(repo, rel):
    """The first word of every non-comment line of a ratchet/backlog file: the old cards the rule does not hold yet."""
    return {ln.split("#")[0].split()[0] for ln in (repo.text(rel) or "").splitlines() if ln.split("#")[0].split()}


# G17.33 two doors, every agent: the entry a card names must not be one vendor's own hook, settings file or tool name.
VENDOR_ONLY = re.compile(r"\.claude[/\\]|CLAUDE_CODE_|\bmcp__|\bclaude\s+mcp\b|\.codex[/\\]|\.gemini[/\\]|\.kiro[/\\]", re.I)

def _words(x):
    if isinstance(x, (list, tuple)):
        return " ".join(str(i) for i in x)
    return str(x or "")

def _doors(card):
    d = card.get("doors")
    return d if isinstance(d, dict) else {}

def cli_gap(repo, card, what):
    """Door 1: a plain command exists (doors.cli, else the card's entry) and is not one vendor's own entry point."""
    cmd = _words(_doors(card).get("cli")).strip() or _words(card.get("entry")).strip()
    if not cmd:
        return what
    if VENDOR_ONLY.search(cmd):
        return "the only way in is one vendor's hook, settings file or tool name (a plain command is needed): " + cmd[:80]
    return None

def tui_gap(repo, card, what):
    """Door 2: a text screen (doors.tui) or the plain reason there is none (doors.tui_why); old cards sit in the backlog."""
    d = _doors(card)
    if _words(d.get("tui")).strip() and _words(d.get("tui")).strip().lower() != "null":
        return None
    if _words(d.get("tui_why")).strip():
        return None
    return None if str(card.get("id")) in _backlog_ids(repo, "fieldkit/desk/doors_baseline.txt") else what

def agents_gap(repo, card, what):
    """Every agent: `agents` is absent or `all`; a list needs `agents_why`."""
    a = card.get("agents")
    if a is None or (isinstance(a, str) and a.strip().lower() == "all"):
        return None
    if _words(card.get("agents_why")).strip():
        return None
    return what

HOLDS = 4                  # Cowan (2001), docs/research/WHY-FIELDKIT-EXISTS.md part 2: what people in general hold in mind


def person_problems(person) -> list:
    """The design question every new tool answers before it exists: what must a person hold in mind, and what does a
    second press do? (owner, 2026-12-24: the research was on a page, and the tools were made without it)"""
    person = person if isinstance(person, dict) else {}
    holds, out = person.get("holds"), []
    if not isinstance(holds, list) or not [h for h in holds if str(h or "").strip()]:
        out.append(f"person.holds: name what a person must keep in mind to use it, 1 to {HOLDS} short lines")
    elif len(holds) > HOLDS:
        out.append(f"person.holds: {len(holds)} things; people hold about {HOLDS} (Cowan, 2001): split the tool or let "
                   "it remember the rest")
    if len(str(person.get("twice") or "").split()) < 4:
        out.append("person.twice: say what a second press or a second run does; people press twice (at least 4 words)")
    return out


def person_gap(repo, card, what):
    """Designed for a person: `person: {holds, twice}` on the card, or an old card in the backlog."""
    bad = person_problems(card.get("person"))
    if not bad or str(card.get("id")) in _backlog_ids(repo, "fieldkit/desk/person_baseline.txt"):
        return None
    return f"{what}: {'; '.join(bad)}"


def _own_test_folder(repo, card, args):
    folders = [d for d in args if d.startswith("toolbox/") and not d.endswith(".py")]
    return any(gathered_elsewhere(repo, card, d) or repo.glob(d + "/test_*.py") for d in folders)


def test_gap(repo, card, what):
    """A test file that is there and speaks of this card, or a gathered tool's own test folder, run as a whole."""
    args = [_expand(str(x)) for x in card.get("test") or []]
    files = list(filter(lambda f: f.endswith(".py"), args))
    if any(gathered_elsewhere(repo, card, f) or names_card(repo.text(f) or "", card) for f in files):
        return None
    if any(repo.exists(f) for f in files):
        return f"{what}: {', '.join(files)} never names {card.get('id')} nor its command"
    return None if _own_test_folder(repo, card, args) else what


def names_card(text, card):
    """The test file speaks of this card: its id, its module or a word of its command stands in it."""
    cid = str(card.get("id"))
    words = {cid, cid.replace("-", "_"), Path(str(card.get("path") or "")).stem}
    words |= {str(x).rsplit(".", 1)[-1] for x in (card.get("entry") or [])
              if not str(x).startswith(("-", "{", "$")) and str(x) not in ("python", "fieldkit")}
    return any(w and w in text for w in words)


def rationale_gap(repo, card, what):
    """A card has a complete rationale (inline or fieldkit/desk/rationale/<id>.yaml) or sits in the old backlog."""
    cid = str(card.get("id"))
    r = card.get("rationale")
    if not isinstance(r, dict):
        text = repo.text(f"fieldkit/desk/rationale/{cid}.yaml")
        r = load_yaml(text) if text else None
    if isinstance(r, dict):
        empty = [k for k in RATIONALE_FIELDS if not str(r.get(k) or "").strip()]
        return None if not empty else f"{what}: empty {', '.join(empty)}"
    return None if cid in _backlog_ids(repo, "fieldkit/desk/rationale_baseline.txt") else what


def only_one_gap(repo, card, what):
    """ONLY ONE: no other card has the same entry command (two tools for one job: merge them), or it is in the old backlog."""
    entry = tuple(str(x) for x in (card.get("entry") or []))
    cid = str(card.get("id"))
    if not entry or card.get("retired") or cid in _backlog_ids(repo, "fieldkit/desk/only_one_baseline.txt"):
        return None
    same = [i for i, c in load_cards(repo, "fieldkit/desk/tools.yaml").items()
            if i != cid and not c.get("retired") and tuple(str(x) for x in (c.get("entry") or [])) == entry]
    return f"{what}: same entry as {', '.join(same)}" if same else None


def undo_gap(repo, card, what):
    """A card that changes things has a way back (modes.undo) or a mark in fieldkit/desk/undo_marks.yaml."""
    if not (set(card.get("effects") or []) & CHANGING) or card.get("safety") == "read-only" or card.get("retired"):
        return None
    if (card.get("modes") or {}).get("undo"):
        return None
    marks = repo.data("fieldkit/desk/undo_marks.yaml") or {}
    cid = str(card.get("id"))
    for key in ("cannot_undo", "own_undo", "nothing_to_undo", "writes_new_only"):
        if cid in (marks.get(key) or {}):
            return None
    return None if cid in (marks.get("baseline") or []) else what


def hotpath_gap(repo, what):
    """Row "hot path compiled": every module on the hook path (fieldkit/pycache/hotpath.yaml) has a source that
    compiles, so `fieldkit pycache warm` can cache it. -> a message, or None."""
    import yaml
    txt = repo.text("fieldkit/pycache/hotpath.yaml")
    if not txt:
        return f"{what}: fieldkit/pycache/hotpath.yaml is missing"
    try:
        mods = [m["module"] for m in (load_yaml(txt) or {}).get("modules", [])]
    except (yaml.YAMLError, KeyError, TypeError) as e:
        return f"{what}: hotpath.yaml unreadable ({e})"
    bad = []
    for m in mods:
        rel = m.replace(".", "/")
        src = repo.text(rel + ".py")
        if src is None:
            src = repo.text(rel + "/__init__.py")
        try:
            compile(src, m, "exec") if src is not None else bad.append(f"{m} (no source file)")
        except (SyntaxError, ValueError) as e:
            bad.append(f"{m} ({type(e).__name__})")
    return f"{what}: {', '.join(bad)}" if bad else None


OS_RUNNER = {"windows": "windows", "linux": "ubuntu", "macos": "macos"}


def _runner_text(job):
    """The runs-on of a job; the systems of a matrix job stand in its matrix."""
    ro = str(job.get("runs-on", ""))
    return f"{ro} {(job.get('strategy') or {}).get('matrix')}" if "${{" in ro else ro


def workflow_jobs(repo):
    """-> {job id or job name: runs-on text} of every .github/workflows/*.yml (an e2e job a card names must be there)."""
    jobs = {}
    for rel in repo.glob(".github/workflows/*.yml") + repo.glob(".github/workflows/*.yaml"):
        try:
            data = load_yaml(repo.text(rel) or "") or {}
        except yaml.YAMLError:
            continue
        for jid, job in (data.get("jobs") or {}).items():
            if isinstance(job, dict):
                ro = _runner_text(job)
                jobs[str(jid)] = ro
                if job.get("name"):
                    jobs[str(job["name"])] = ro
    return jobs


def check_e2e(repo, cfg, card):
    """Plan P37: every OS a card claims needs the name of a CI job that RAN the real entry point on that OS (or
    platforms_why). -> None, or the sentence naming the OS that has no e2e job."""
    if card.get("platforms_why"):
        return None
    claimed = [str(x).lower() for x in (card.get("platforms") or []) if str(x).lower() in OS_RUNNER]
    named = card.get("e2e") or {}
    named = {str(k).lower(): str(v) for k, v in named.items()} if isinstance(named, dict) else {}
    jobs = workflow_jobs(repo)
    bad = []
    for osn in claimed:
        job = named.get(osn)
        if not job or job not in jobs:
            bad.append(f"{osn}: " + (f"job {job!r} is in no workflow" if job else "no e2e job named"))
        elif OS_RUNNER[osn] not in jobs[job].lower():
            bad.append(f"{osn}: job {job!r} runs on {jobs[job]}")
    return ("ran end to end on each OS it claims: " + "; ".join(bad)) if bad else None


def platforms_due(repo, base):
    """-> ids of the cards new since BASE or whose platforms changed: only those owe an e2e job (the 400 older cards
    are not blocked by a rule that did not exist when they were written)."""
    f = "fieldkit/desk/tools.yaml"
    if repo.untouched(base, f):
        return set()
    refs = [base]
    rc, _ = repo.git("rev-parse", "-q", "--verify", "MERGE_HEAD")
    if rc == 0:
        refs.append("MERGE_HEAD")        # a merge commit: a card that main (the other parent) already carries is not new here
    before = {}
    for ref in refs:
        for c in repo.cards_then(ref, f) or []:
            if c.get("id"):
                before.setdefault(str(c["id"]), []).append(sorted(map(str, c.get("platforms") or [])))
    return {cid for cid, c in load_cards(repo, f).items()
            if sorted(map(str, c.get("platforms") or [])) not in before.get(cid, [])}


def check_package_card(repo, cfg, rule, name):
    for card in load_cards(repo, "fieldkit/desk/tools.yaml").values():
        p = _expand(str(card.get("path", "")))
        if p == f"fieldkit/{name}" or p.startswith(f"fieldkit/{name}/") or p == f"fieldkit/{name}.py":
            return None
        if name in (card.get("packages") or []):     # a merged card owns the folded package (aliases stay)
            return None
    return rule.get("what")


def not_asked(result):
    """The line that says what a green check did not look at."""
    n = len(result.get("e2e_not_asked") or [])
    return [f"NOT CHECKED: the end-to-end job of {n} older card(s); only a new card or one whose platforms changed "
            "owes it"] if n else []


def caps_to_check(repo, cfg, cap, base):
    """-> {name: info} of this type: all of them, or with BASE those the change touches. Nothing of the type changed: {}
    and its registry is not even read."""
    if not base:
        return discover(repo, cfg, cap)
    wanted = changed_names(repo, base, cap)
    return {n: v for n, v in discover(repo, cfg, cap).items() if n in wanted} if wanted else {}


def run_check(root, base=None, kind=None, strict=False):
    """-> {"ok", "kind", "checked", "gaps": [{kind, capability, surface, what, fix}]}"""
    repo = Repo(root)
    rules = load_rules()
    kind = kind or detect_kind(repo, rules)
    if kind is None:
        return {"ok": False, "kind": None, "checked": [], "gaps": [], "error": "not a Gorilla.Opencode or Fieldkit repo"}
    cfg = rules[kind]
    gaps, checked, kind_done, passed_by = [], [], set(), []
    anything = False
    due = platforms_due(repo, base) if base else set()
    for ctype, cap in cfg["capabilities"].items():
        for name, info in caps_to_check(repo, cfg, cap, base).items():
            anything = True
            checked.append(f"{ctype}:{name}")
            card = info.get("card")
            command = card_command(card) if card else name
            for rule in cap["surfaces"]:
                if rule.get("scope") == "kind":
                    continue
                if rule.get("when") == "platforms_changed" and not strict and name not in due:
                    passed_by.append(name)
                    continue                 # a card that is old, or whose platforms did not change, owes no e2e job
                if rule["type"] == "package_card":
                    msg = check_package_card(repo, cfg, rule, name)
                else:
                    msg = check_rule(repo, cfg, rule, name, card)
                if msg:
                    gaps.append({"kind": ctype, "capability": name, "surface": rule["id"], "what": msg,
                                 "fix": fix_file(rule, name, command)})
    if anything or not base:
        for ctype, cap in cfg["capabilities"].items():
            for rule in cap["surfaces"]:
                if rule.get("scope") == "kind" and rule["id"] not in kind_done:
                    kind_done.add(rule["id"])
                    msg = check_rule(repo, cfg, rule, "*")
                    if msg:
                        gaps.append({"kind": ctype, "capability": "*", "surface": rule["id"], "what": msg,
                                     "fix": fix_file(rule, "*", "*")})
    return {"ok": not gaps, "kind": kind, "checked": checked, "gaps": gaps, "e2e_not_asked": sorted(set(passed_by))}
