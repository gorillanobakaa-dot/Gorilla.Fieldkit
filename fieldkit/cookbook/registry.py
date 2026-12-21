"""The project registry (P41a): projects/<id>/project.yaml -> a project, by id or by cwd. Never walks the filesystem:
the cwd lookup is a string match on the path's folder names against each project's cwd_markers."""
import fnmatch
import re
import subprocess
from fieldkit import proc as fkproc
from pathlib import Path

import yaml

from ..core import settings

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = ROOT / "projects"

REQUIRED = ("id", "name", "purpose", "repos", "recipes", "cookbook", "entry", "tests", "platforms", "cwd_markers")
PHILOSOPHY = "PHILOSOPHY.md"
LISTS = ("repos", "recipes", "cookbook", "entry", "tests", "platforms", "cwd_markers")
PLATFORMS = {"linux", "windows", "macos"}
# a machine path: a home folder, a drive letter or ~/ (the registry carries ${DOCUMENTS}/${LOCAL:..} only)
HOME_PATH = re.compile(r"(^|[\s\"'(=:])(/home/|/Users/|~/|[A-Za-z]:[\\/])")


def load_all(root=None):
    out = []
    for p in sorted(Path(root or PROJECTS).glob("*/project.yaml")):
        try:
            d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as e:
            d = {"_error": f"not valid YAML: {e}"}
        d["_file"] = p
        out.append(d)
    return out


def get(pid, root=None):
    for d in load_all(root):
        if d.get("id") == pid:
            return d
    return None


def by_cwd(cwd, root=None):
    """-> the project whose marker matches the deepest folder of cwd, else None. String match only."""
    parts = [x for x in re.split(r"[\\/]+", str(cwd)) if x]
    best = None
    for d in load_all(root):
        for m in d.get("cwd_markers") or []:
            for i, part in enumerate(parts):
                if fnmatch.fnmatchcase(part, str(m)) and (best is None or i > best[0]):
                    best = (i, d)
    return best[1] if best else None


def repo_path(proj, name):
    """-> the local folder of the project's repo NAME on this machine, or None (not configured / not here)."""
    for r in proj.get("repos") or []:
        if r.get("name") == name:
            try:
                p = Path(settings.expand(r.get("local") or "", strict=True))
            except settings.SettingsError:
                return None
            return p if r.get("local") else None
    return None


def _slug(url):
    m = re.search(r"github\.com[:/]+([^/\s]+/[^/\s]+?)(?:\.git)?/?$", url.strip())
    return m.group(1).lower() if m else None


def remote_slug(path):
    """-> owner/name of the origin remote of the git folder PATH (offline), else None."""
    try:
        r = fkproc.run(["git", "-C", str(path), "remote", "get-url", "origin"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return _slug(r.stdout) if r.returncode == 0 else None


def gh_slug(name):
    """-> the canonical owner/name GitHub reports for NAME, else None (gh missing, offline or not signed in)."""
    try:
        r = fkproc.run(["gh", "repo", "view", name, "--json", "nameWithOwner", "-q", ".nameWithOwner"],
                           capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip().lower() if r.returncode == 0 and r.stdout.strip() else None


def check_github(proj, remote=remote_slug, gh=gh_slug):
    """A repo's github name must equal its local clone's origin (offline); with no clone, `gh repo view` says; with
    neither, it is not checked. 2026-11-16: Fieldkit was registered as .../Fieldkit, the repo is .../Gorilla.Fieldkit."""
    probs = []
    for r in proj.get("repos") or []:
        want = r.get("github")
        if not want:
            continue
        base = repo_path(proj, r.get("name"))
        have = remote(base) if base and base.is_dir() else None
        how = "its local clone's origin remote"
        if have is None:
            have, how = gh(want), "`gh repo view`"
        if have is not None and have != str(want).lower():
            probs.append(f"{proj['id']}: repo {r.get('name')}: github {want} is not what {how} says ({have})")
    return probs


def gh_has_file(name, path):
    """-> True/False when GitHub answers whether repo NAME has PATH at its root; None when it cannot say."""
    try:
        r = fkproc.run(["gh", "api", f"repos/{name}/contents/{path}", "--silent"],
                       capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode == 0:
        return True
    return False if "HTTP 404" in (r.stderr or "") else None


def check_philosophy(proj, gh=gh_has_file):
    """Every published repo of a project has PHILOSOPHY.md at its root (PHILOSOPHY.md, owner 2026-12-11): read from the
    local clone; with no clone GitHub says (gh=None: offline); when neither can say, it is not checked."""
    probs = []
    for r in proj.get("repos") or []:
        if not r.get("github"):
            continue
        base = repo_path(proj, r.get("name"))
        if base and base.is_dir():
            have = (base / PHILOSOPHY).is_file()
        else:
            have = gh(r["github"], PHILOSOPHY) if gh else None
        if have is False:
            probs.append(f"{proj['id']}: repo {r.get('name')} ({r['github']}) has no {PHILOSOPHY} at its root")
    return probs


def repo_base(proj, name):
    """-> the folder of repo NAME here: Fieldkit itself is always this checkout (CI has no fieldkit.local.json)."""
    for r in proj.get("repos") or []:
        if r.get("name") == name and str(r.get("local") or "").strip() == "${FIELDKIT}":
            return ROOT
    return repo_path(proj, name)


def tracked(base, rel):
    """-> True when REL is committed to git in the clone BASE, False when it is not, None when git cannot say."""
    try:
        r = fkproc.run(["git", "-C", str(base), "ls-files", "--error-unmatch", "--", rel], capture_output=True,
                       text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.returncode == 0


def entry_problems(proj, f, names):
    """C3: a cookbook entry is refused when it is missing, not in git, or in a repository with no public address (a
    new user could never read it). A repository that is not cloned here is checked where it is cloned."""
    out = []
    public = {r.get("name") for r in proj.get("repos") or [] if isinstance(r, dict) and r.get("github")}
    for c in proj.get("cookbook") or []:
        if not isinstance(c, dict) or not c.get("path") or c.get("repo") not in names:
            out.append(f"{f}: cookbook entry {c!r} needs a path and a repo named in repos")
            continue
        if c["repo"] not in public:
            out.append(f"{f}: cookbook entry {c['path']} is in repo {c['repo']}, which has no public address "
                       "(github): a new user cannot read it; move it into the project's cookbook.yaml")
            continue
        base = repo_base(proj, c["repo"])
        if not base or not Path(base).is_dir():
            continue
        if not (Path(base) / c["path"]).exists():
            out.append(f"{f}: cookbook path {c['path']} does not exist in repo {c['repo']}")
        elif tracked(base, c["path"]) is False:
            out.append(f"{f}: cookbook path {c['path']} is not in git in repo {c['repo']} (commit it, or it is not "
                       "published)")
    return out


def cookbook_problems(proj, f, root, commands=True):
    """C1/C8: every project has projects/<id>/cookbook.yaml, in the one form, listed among its cookbook entries."""
    from . import schema
    book = Path(root) / f / "cookbook.yaml"
    if not book.is_file():
        return [f"{f}: no cookbook.yaml: every project has one (`fieldkit cookbook new {f}` writes the skeleton)"]
    out = [f"{f}/cookbook.yaml: {p}" for p in schema.problems(schema.load(book), f, commands=commands)]
    rel = f"projects/{f}/cookbook.yaml"
    if not any(isinstance(c, dict) and c.get("path") == rel for c in proj.get("cookbook") or []):
        out.append(f"{f}: cookbook entries must list {rel} (repo fieldkit)")
    return out


REASONS = "recipes.yaml"


def recipe_problems(docs, recipes, root):
    """C7/C8: every emerge recipe belongs to a project (which has a cookbook), or projects/recipes.yaml says why not.
    A new recipe in neither place is refused, so it cannot arrive without a cookbook."""
    out = []
    owned = {r for d in docs for r in d.get("recipes") or [] if isinstance(r, str)}
    f = Path(root) / REASONS
    try:
        why = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("without_project") or {}
    except (OSError, yaml.YAMLError) as e:
        return [f"{REASONS}: not readable ({e})"]
    for r in sorted(recipes):
        if r not in owned and r not in why:
            out.append(f"recipe {r} has no project with a cookbook: `fieldkit cookbook new ID --recipe {r}` (or a reason "
                       f"in projects/{REASONS})")
    for r, reason in why.items():
        if r in owned:
            out.append(f"{REASONS}: {r} belongs to a project; remove its reason")
        elif r not in recipes:
            out.append(f"{REASONS}: {r} is not in `fieldkit emerge list`; remove it")
        elif not isinstance(reason, str) or not reason.strip() or "\n" in reason.strip():
            out.append(f"{REASONS}: {r} needs one line saying why it has no project")
    return out


def tool_ids():
    import yaml as _y
    f = ROOT / "fieldkit" / "desk" / "tools.yaml"
    return {t.get("id") for t in (_y.safe_load(f.read_text(encoding="utf-8")) or {}).get("tools") or []}

def home_problems(docs, root_dir=ROOT, tools=None):
    """F4: each tool, recipe or skill has ONE home. A name listed by two projects, or a listed name that does not exist,
    is refused. A tool no project lists belongs to the fieldkit project (the default home)."""
    out, seen = [], {}
    tools = tool_ids() if tools is None else tools
    for d in docs:
        if "_error" in d:
            continue
        f = d["_file"].parent.name
        for kind in ("tools", "skills", "docs"):
            for n in d.get(kind) or []:
                if kind == "tools" and n not in tools:
                    out.append(f"{f}: tool {n} is not in fieldkit/desk/tools.yaml")
                elif kind == "skills" and not (Path(root_dir) / "skills" / str(n) / "SKILL.md").is_file():
                    out.append(f"{f}: skill {n} has no skills/{n}/SKILL.md")
                elif kind == "docs" and not (Path(root_dir) / str(n)).is_file():
                    out.append(f"{f}: document {n} does not exist")
                if (kind, n) in seen and seen[(kind, n)] != f:
                    out.append(f"{kind[:-1]} {n} has two homes: {seen[(kind, n)]} and {f}")
                seen.setdefault((kind, n), f)
        for r in d.get("recipes") or []:
            if ("recipes", r) in seen and seen[("recipes", r)] != f:
                out.append(f"recipe {r} has two homes: {seen[('recipes', r)]} and {f}")
            seen.setdefault(("recipes", r), f)
    return out

def home_of(name, docs=None):
    """-> (project id, kind) for a tool, recipe, skill, document or project id; unlisted tools are fieldkit's."""
    docs = docs if docs is not None else load_all()
    for d in docs:
        if d.get("id") == name:
            return d["id"], "project"
    for kind in ("tools", "skills", "docs", "recipes"):
        for d in docs:
            if name in (d.get(kind) or []):
                return d["id"], kind[:-1] if kind != "docs" else "document"
    return ("fieldkit", "tool") if name in tool_ids() else (None, None)

def look_problems(look) -> list:
    """The optional `look:` block of a project (G17.32): icon_description (path to a markdown file), colours, must."""
    if look in (None, {}):
        return []
    if not isinstance(look, dict):
        return ["look must be a mapping (icon_description, colours, must)"]
    out = [f"look: unknown key {k}" for k in look if k not in ("icon_description", "colours", "must", "palettes")]
    if look.get("icon_description") is not None and not isinstance(look["icon_description"], str):
        out.append("look.icon_description must be a path to a markdown file")
    for k in ("colours", "must"):
        if look.get(k) is not None and not isinstance(look[k], list):
            out.append(f"look.{k} must be a list")
    if look.get("palettes") is not None and not isinstance(look["palettes"], dict):
        out.append("look.palettes must be a mapping (product: colours)")
    return out


def check(root=None, recipes=None, github=True, commands=True):
    """-> list of problem strings; [] when every project.yaml is sound. recipes: names `emerge list` knows."""
    if recipes is None:
        from ..emerge import recipe
        recipes = set(recipe.available())
    problems, ids = [], set()
    docs = load_all(root)
    if not docs:
        return ["no project.yaml found"]
    base = Path(root or PROJECTS)
    for sub in sorted(x for x in base.iterdir() if x.is_dir() and not x.name.startswith((".", "_"))):
        if not (sub / "project.yaml").is_file():
            problems.append(f"{sub.name}: a project folder with no project.yaml and no cookbook: every project has "
                            f"both (`fieldkit cookbook new {sub.name}`)")
    for d in docs:
        f = d["_file"].parent.name
        if "_error" in d:
            problems.append(f"{f}: {d['_error']}")
            continue
        for k in REQUIRED:
            if not d.get(k):
                problems.append(f"{f}: missing field {k}")
        for k in LISTS:
            if d.get(k) and not isinstance(d[k], list):
                problems.append(f"{f}: {k} must be a list")
        problems += [f"{f}: {x}" for x in look_problems(d.get("look"))]
        pid = d.get("id")
        if pid != f:
            problems.append(f"{f}: id {pid!r} must equal its folder name")
        if pid in ids:
            problems.append(f"{f}: duplicate id {pid}")
        ids.add(pid)
        if len(PLATFORMS - set(d.get("platforms") or [])) and not d.get("platforms_why") and set(d.get("platforms") or []) != {"linux", "windows", "macos"} \
                and len(d.get("platforms") or []) == 1:
            problems.append(f"{f}: a one-system project needs platforms_why")
        for p in d.get("platforms") or []:
            if p not in PLATFORMS:
                problems.append(f"{f}: unknown platform {p}")
        names = {r.get("name") for r in d.get("repos") or [] if isinstance(r, dict)}
        for r in d.get("recipes") or []:
            if r not in recipes:
                problems.append(f"{f}: recipe {r} is not in `fieldkit emerge list`")
        problems += entry_problems(d, f, names)
        problems += cookbook_problems(d, f, Path(root or PROJECTS), commands=commands)
        for t in d.get("tests") or []:
            if not isinstance(t, dict) or not t.get("cmd") or not t.get("paths"):
                problems.append(f"{f}: test entry {t!r} needs cmd and paths")
        for e in d.get("entry") or []:
            if not isinstance(e, dict) or not e.get("cmd"):
                problems.append(f"{f}: entry {e!r} needs cmd")
        problems += check_philosophy(d, gh=gh_has_file if github else None)
        if github:
            problems += check_github(d)
        for line_no, line in enumerate(d["_file"].read_text(encoding="utf-8").splitlines(), 1):
            if HOME_PATH.search(line.split("#", 1)[0]):
                problems.append(f"{f}:{line_no}: a machine path (use ${{DOCUMENTS}} / ${{LOCAL:..}})")
    problems += home_problems(docs)
    problems += recipe_problems([d for d in docs if "_error" not in d], recipes, Path(root or PROJECTS))
    return problems
