"""What the harness learned in the last days, from git alone: new rules, cookbook steps, tests, gates and signatures.

One `git log -p` call per file class, never one per commit. No model, no network: the same history gives the same answer.
"""
import fnmatch
import re
from pathlib import Path

from fieldkit import proc as fkproc
from fieldkit.core.settings import load_yaml

ROOT = Path(__file__).resolve().parents[2]
SHOW = 5
# kind -> (git paths, regex of an added line that names one new item)
KINDS = {
    "rules": (["fieldkit/method/dont.yaml"], re.compile(r"^\+  - id: (\S+)")),
    "steps": (["projects/*/cookbook.yaml"], re.compile(r"^\+\s+- \{id: ([\w.-]+)")),
    "tests": (["tests"], re.compile(r"^\+\s*(?:async )?def (test_\w+)")),
    "gates": (["fieldkit/method/preflight.yaml"], re.compile(r"^\+- id: (\S+)")),
    "signatures": (["fieldkit/build/signatures"], re.compile(r"^\+- id: (\S+)")),
}
LABEL = {"rules": "rules", "steps": "cookbook steps", "tests": "tests", "gates": "gates", "signatures": "signatures"}


YAML_KINDS = ("rules", "steps", "gates", "signatures")
NOT_READ = "harness names, domains.yaml could not be read"


def _load(root, rel):
    """(data, ok): a file of the working tree; a missing or damaged file is said, never read as empty."""
    try:
        return load_yaml((Path(root) / rel).read_text(encoding="utf-8")) or {}, True
    except Exception:  # noqa: BLE001 - the caller reports it as NOT CHECKED
        return {}, False


class Names:
    """Where the harness of a test or a gate comes from: the cards' `test:`, the modules a file imports, domains.yaml."""

    def __init__(self, root):
        self.root = Path(root)
        data, ok = _load(root, "fieldkit/desk/domains.yaml")
        self.domains = data.get("domains") or {}
        self.not_checked = [] if ok and self.domains else [NOT_READ]
        self.by_test = self._cards()
        self.fns = {g.get("id"): g.get("fn", "") for g in _gate_rows(_load(root, "fieldkit/method/preflight.yaml")[0])}

    def _cards(self):
        out = {}
        for t in (_load(self.root, "fieldkit/desk/tools.yaml")[0].get("tools") or []):
            for part in t.get("test") or []:
                m = re.search(r"(test_\w+)\.py", str(part))
                if m and t.get("harness"):
                    out.setdefault(m.group(1), t["harness"])
        return out

    def by_module(self, mod):
        path = "/" + mod.split(":")[0].replace(".", "/")
        for name, rule in self.domains.items():
            if any(part.strip("/") and part.rstrip("/") in path + "/" for part in rule.get("paths") or []):
                return name
        return ""

    def of_test(self, path):
        stem = Path(path).stem
        if stem in self.by_test:
            return self.by_test[stem]
        try:
            text = (self.root / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        mods = [x or y or "fieldkit." + z for x, y, z in re.findall(
            r"^\s*(?:from (fieldkit\.[\w.]+) import|import (fieldkit\.[\w.]+)|from fieldkit import (\w+))", text, re.M)]
        return next((h for h in map(self.by_module, mods) if h), "") or next((self.package(m) for m in mods), "")

    @staticmethod
    def package(mod):
        """The package a module sits in (fieldkit.method.x -> method): known, though no domain lists it."""
        parts = mod.split(":")[0].split(".")
        return parts[1] if len(parts) > 1 else ""

    def by_prefix(self, word):
        for dom, rule in self.domains.items():
            if any(word.startswith(i) for i in rule.get("ids") or []):
                return dom
        return ""


def _gate_rows(data, kind="gates"):
    """The rows of one YAML file: the list under the kind's own name (rules, gates, signatures). The first list of a
    signature file is `success: []`, so 14 of 305 signatures were read and two days showed none (G19.191)."""
    rows = data if isinstance(data, list) else data.get(kind) or next((v for v in data.values() if isinstance(v, list)), [])
    return [r for r in rows if isinstance(r, dict)]


def harness_of(kind, path, name, names):
    """The harness of one new item: a rule's area, a step's project, a test's card or imports, a gate's module."""
    parts = path.split("/")
    if kind == "rules":
        return name.split(".", 1)[0]
    if kind == "steps" and len(parts) > 1:
        return parts[1]
    if kind == "tests":
        found = names.of_test(path)
    elif kind == "gates":
        fn = names.fns.get(name, "")
        found = (names.by_module(fn) or names.package(fn)) if fn else ""
    else:
        found = names.by_prefix(Path(path).stem)
    return found or names.by_prefix(name) or "other"


def _git(root, args, data=None):
    r = fkproc.run(["git", "-C", str(root), *args], capture_output=True, input=data)
    if r.returncode:
        raise RuntimeError(f"git {args[0]} failed: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return r.stdout.decode("utf-8", "replace") if data is None else r.stdout


def _git_log(root, days, paths):
    # every part of the form is named: the person's diff settings (prefix, rename search, colour) never change it
    return _git(root, ["log", f"--since={int(days)}.days.ago", "--format=\x01%cs", "-p", "-U0", "--no-color",
                       "--no-ext-diff", "--no-renames", "--src-prefix=a/", "--dst-prefix=b/", "--"] + paths)


def _commits(text, pattern):
    """Oldest first: (day, path of the first added line, names added, names removed) per commit."""
    out = []
    for chunk in reversed([c for c in text.split("\x01") if c.strip()]):
        day, _, body = chunk.partition("\n")
        path, added, removed = "", {}, set()
        for line in body.splitlines():
            if line.startswith(("--- a/", "+++ b/")):
                path = line[6:]
            elif line[:1] in "+-" and (m := pattern.match("+" + line[1:])):
                if line[0] == "+":
                    added.setdefault(m.group(1), path)
                else:
                    removed.add(m.group(1))
        out.append((day, added, removed))
    return out


def parse(text, pattern):
    """(date, path, name) of every item new in the log, newest first. An item is new when its first event is an
    addition and it still exists at the end; a name removed and added in one commit is a move or an edit."""
    new, old = {}, set()
    for day, added, removed in _commits(text, pattern):
        for n in removed - set(added):
            if new.pop(n, None) is None:
                old.add(n)
        for n in set(added) - removed:
            if n not in new and n not in old:
                new[n] = (day, added[n])
    return sorted(((d, p, n) for n, (d, p) in new.items()), key=lambda x: (x[0], x[2]), reverse=True)


def _start_rev(root, days):
    """The commit before the oldest one of the period; "" when the period holds no commit; "-" for a root commit."""
    revs = _git(root, ["log", f"--since={int(days)}.days.ago", "--format=%H"]).split()
    if not revs:
        return ""
    r = fkproc.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", revs[-1] + "^"], capture_output=True)
    return r.stdout.decode().strip() if r.returncode == 0 else "-"


def _yaml_texts(root, rev):
    """{path: text} of every YAML file the four YAML kinds read at rev: one ls-tree and one cat-file call."""
    if rev in ("", "-"):
        return {}
    names = [n for n in _git(root, ["ls-tree", "-r", "--name-only", rev, "--"] + YAML_DIRS).splitlines()
             if any(fnmatch.fnmatch(n, g) for g in YAML_FILES.values())]
    raw, out, pos = _git(root, ["cat-file", "--batch"], "".join(f"{rev}:{n}\n" for n in names).encode()), {}, 0
    for n in names:
        end = raw.index(b"\n", pos)
        size = int(raw[pos:end].split()[2])
        out[n] = raw[end + 1:end + 1 + size].decode("utf-8", "replace")
        pos = end + size + 2
    return out


def _items(kind, texts):
    """The set of (path, name) every YAML file names: a step as procedure/step."""
    out = set()
    for path, text in texts.items():
        data = load_yaml(text) or {}
        if kind == "steps":
            out |= {(path, f"{p.get('id')}/{s.get('id')}") for p in data.get("procedures") or []
                    for s in p.get("steps") or [] if isinstance(s, dict)}
        else:
            out |= {(path, str(r["id"])) for r in _gate_rows(data, kind) if "id" in r}
    return out


YAML_FILES = {"rules": "fieldkit/method/dont.yaml", "steps": "projects/*/cookbook.yaml",
              "gates": "fieldkit/method/preflight.yaml", "signatures": "fieldkit/build/signatures/*.yaml"}
YAML_DIRS = ["fieldkit/method/dont.yaml", "fieldkit/method/preflight.yaml", "fieldkit/build/signatures", "projects"]


def _new_yaml(kind, now, before, log):
    """Items in the end state and not in the start state, dated by the log; an edit of an old one is not new."""
    pick = lambda texts: {p: t for p, t in texts.items() if fnmatch.fnmatch(p, YAML_FILES[kind])}  # noqa: E731
    end, was = _items(kind, pick(now)), _items(kind, pick(before))
    seen = {}
    for day, added, _removed in reversed(_commits(log, KINDS[kind][1])):
        for n in added:
            seen.setdefault(n, day)
    fallback = max(seen.values(), default="")
    new = [(seen.get(n.split("/")[-1], fallback), p, n) for p, n in end if (p, n) not in was]
    return sorted(new, key=lambda x: (x[0], x[2]), reverse=True)


def learned(days=7, root=ROOT):
    names, start, result = Names(root), _start_rev(root, days), {}
    now, before = (_yaml_texts(root, "HEAD"), _yaml_texts(root, start)) if start else ({}, {})
    ylog = _git_log(root, days, YAML_DIRS) if start else ""
    for kind, (paths, pat) in KINDS.items():
        items = _new_yaml(kind, now, before, ylog) if kind in YAML_KINDS else parse(_git_log(root, days, paths), pat)
        by, newest = {}, []
        for i, (day, path, name) in enumerate(items):
            h = harness_of(kind, path, name, names)
            by[h] = by.get(h, 0) + 1
            if i < SHOW:
                newest.append({"date": day, "name": name, "harness": h})
        result[kind] = {"total": len(items), "by_harness": dict(sorted(by.items(), key=lambda kv: -kv[1])),
                        "newest": newest}
    return {"days": days, "kinds": result, "not_checked": names.not_checked}


def lines(res):
    out = [f"LEARNED in the last {res['days']} days: "
           + ", ".join(f"{v['total']} {LABEL[k]}" for k, v in res["kinds"].items())]
    out += [f"NOT CHECKED: {w}" for w in res.get("not_checked", [])]
    for kind, v in res["kinds"].items():
        by = ", ".join(f"{h} {n}" for h, n in list(v["by_harness"].items())[:6])
        out.append(f"{LABEL[kind]}: {v['total']}" + (f" ({by})" if by else ""))
        out += [f"  {x['date']}  {x['name']}  [{x['harness']}]" for x in v["newest"]]
    out.append("NEXT: fk learned --days 30 (a longer stretch), or fk dont WORDS to read a rule")
    return out
