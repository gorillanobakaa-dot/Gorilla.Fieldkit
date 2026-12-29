"""Select existing E2E jobs before their runners are provisioned.

PACKS (2026-12-22). A whole run (main after a merge, nightly, by hand) started one machine per e2e job: main run
51029545675 had 263 e2e jobs for 297 machine-minutes, 68 s each, most of it check-out and `pip install`, and its 300
jobs filled the account's 40 machines while pull requests waited. A job that is nothing but "check out, Python 3.12,
one install line, ONE e2e script" (`packable`) now shares a machine with others of the same system, install line and
check-out depth: `packs` plans them, `.github/ci_e2e_run.py` runs each script by name. Every other job keeps its own
machine. A pull request runs only the jobs `select` names, each alone; only a pull request
that changes the pack code itself (`PACK_CODE`) also runs the packs, because they are its proof.
"""
import ast
import functools
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml


WORKFLOWS = ("e2e", "e2e_l15")


def workflow_path(name):
    return Path(".github/workflows") / (name.replace("_", "-") + ".yml")


def jobs_of(name):
    """-> {job: the text of its run steps}."""
    data = yaml.safe_load(workflow_path(name).read_text(encoding="utf-8"))
    return {job: " ".join(str(s.get("run", "")) for s in body.get("steps") or []) for job, body in data["jobs"].items()}


PROOF_IMPORT = re.compile(r"^\s*from (fieldkit[\w.]*) import ([\w, ]+)", re.M)


def twins():
    """-> the files that rust/gorilla-audit answers for: every Python reader its parity tests compare it with, and every
    settings file built into it. 2026-12-22: a text in lifecycle/roundup.py changed, its Rust twin did not, the pull
    request merged green and main turned red, because only main compared the two."""
    out = set()
    for test in Path("tests").glob("test_session_parity*.py"):
        for pkg, names in PROOF_IMPORT.findall(test.read_text(encoding="utf-8")):
            base = pkg.replace(".", "/")
            for name in (n.split(" as ")[0].strip() for n in names.split(",")):
                at = (f"{base}/{name}.py", f"{base}/{name}/__init__.py", f"{base}.py", f"{base}/__init__.py")
                out.add(next((p for p in at if Path(p).is_file()), at[0]))
    for src in Path("rust/gorilla-audit/src").glob("*.rs"):
        out.update(re.findall(r'include_str!\("\.\./\.\./\.\./([^"]+)"\)', src.read_text(encoding="utf-8")))
    return out


E2E_IMPORT = re.compile(r"\bfrom\s+(fieldkit(?:\.\w+)*)\s+import\s+(\([^)]*\)|[\w ,]+)|\bimport\s+(fieldkit(?:\.\w+)+)")


def readers(folder=".github/e2e"):
    """-> {a file of the package: the e2e scripts that import it}, read from the scripts' own import lines (also the
    ones inside a `python -c` text). 2026-12-13, 12-19 and 12-22: a change of fieldkit/autopilot/inbox.py merged green
    and .github/e2e/mandate_inbox.py, which imports it, turned main red, because only main ran that script."""
    out = {}
    for script in sorted(Path(folder).glob("*.py")):
        for pkg, names, plain in E2E_IMPORT.findall(script.read_text(encoding="utf-8")):
            if plain:
                pkg, _, names = plain.rpartition(".")
            base = pkg.replace(".", "/")
            for name in (n.split(" as ")[0].strip() for n in names.strip("()").replace("\n", " ").split(",")):
                at = (f"{base}/{name}.py", f"{base}/{name}/__init__.py", f"{base}.py", f"{base}/__init__.py")
                found = next((p for p in at if name and Path(p).is_file()), None)
                if found:
                    out.setdefault(found, set()).add(script.as_posix())
    return out


VERB_LINE = re.compile(r'^\s*if args\[:1\] (?:==|in) ([^\n]*?\]\)?):[^\n]*\n((?:(?!\s*if args)[^\n]*\n){0,4})', re.M)
VERB_HOME = re.compile(r'from \.([\w.]*) import (\w+)|import_module\("\.([\w.]+)\." \+ args\[0\]')
VERB_USE = re.compile(r"""(?:\bfieldkit|\bfk)\s+([a-z][\w-]*)|["']fieldkit["']\s*,\s*["']([a-z][\w-]*)["']|\[\*(?:fk|FK),\s*["']([a-z][\w-]*)["']""")


def verb_files(cli="fieldkit/cli.py"):
    """-> {verb: the file that answers it}, read from the dispatch lines of fieldkit/cli.py
    (`if args[:1] == ["permanence"]:` then `from .lifecycle import permanence`). G18.5: a script that only runs the
    command line (`fieldkit VERB`) imports no file, so readers() cannot tie it to the verb's code. The line may name
    several verbs, and the module may come from the package itself or from the verb's own name (2026-12-23:
    `if args[:1] in (["rotate"], ["trim"]):` was not read, so the proof of trim ran only on main and turned it red)."""
    out = {}
    try:
        text = Path(cli).read_text(encoding="utf-8")
    except OSError:
        return out
    for verbs, body in VERB_LINE.findall(text):
        home = VERB_HOME.search(body)
        for verb in re.findall(r'\["([\w-]+)"\]', verbs) if home else ():
            pkg, name = home[1] if home[3] is None else home[3], home[2] or verb.replace("-", "_")
            base = "/".join(["fieldkit", *pkg.split(".")]).rstrip("/")
            at = (f"{base}/{name}.py", f"{base}/{name}/__init__.py", f"{base}.py")
            found = next((a for a in at if Path(a).is_file()), None)
            if found:
                out[verb] = found
    return out


WORDS_TO = re.compile(r"(?:^|_)(?:main|cli)$")


def _tree(path):
    """-> the parsed file, or an empty one: a file that does not parse turns the test jobs red by itself."""
    try:
        return ast.parse(Path(path).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return ast.Module(body=[], type_ignores=[])


def _imports(node, path):
    """-> {the name used in the code: (the package file it comes from, the name that was imported)}, also for imports
    inside a function."""
    here, out = Path(path).parent.parts, {}
    for n in ast.walk(node):
        if not isinstance(n, ast.ImportFrom):
            continue
        if n.level:
            base = "/".join([*here[:len(here) - n.level + 1], *(n.module or "").split(".")]).rstrip("/")
        elif (n.module or "").split(".")[0] == "fieldkit":
            base = n.module.replace(".", "/")
        else:
            continue
        for a in n.names:
            at = (f"{base}/{a.name}.py", f"{base}/{a.name}/__init__.py", f"{base}.py", f"{base}/__init__.py")
            found = next((p for p in at if Path(p).is_file()), None)
            if found and found not in ("fieldkit/__init__.py", "fieldkit/cli.py"):
                out[a.asname or a.name] = (found, a.name)
    return out


def hands_to(path):
    """-> the package files this file hands the typed words to: it imports them and calls their main or cli
    (fieldkit/plan.py calls planrows.cli). G19.174: planrows.py holds the row folder; a change of it alone selected no
    script. Every import would cost ten times as much (docs/plan/closed/2026-12-11--2026-12-26/rows/G19.174.md has the numbers)."""
    tree, out = _tree(path), set()
    names = _imports(tree, path)
    for c in ast.walk(tree):
        if isinstance(c, ast.Call):
            f = c.func
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and WORDS_TO.search(f.attr):
                out.update(names.get(f.value.id, ())[:1])
            elif isinstance(f, ast.Name) and f.id in names and WORDS_TO.search(names[f.id][1]):
                out.add(names[f.id][0])
    return out - {path}


VERB_TABLES = {"METHODS": "fieldkit/method/", "LESSON_TOOLS": ""}


def _table_verbs(tree):
    """-> {verb: file} of the tables of cli.py: `fieldkit ship` is fieldkit/method/ship.py (G19.174)."""
    out = {}
    for n in tree.body:
        table = getattr(n.targets[0], "id", "") if isinstance(n, ast.Assign) else ""
        if table in VERB_TABLES:
            for verb, (name, *_) in ast.literal_eval(n.value).items():
                base = VERB_TABLES[table] + name.replace(".", "/")
                out.update({verb: p for p in (f"{base}.py", f"{base}/__init__.py") if Path(p).is_file()})
    return out


def _parser_verbs(tree):
    """-> {verb: files} of the verbs cli.py answers in a function of its own: `st = sub.add_parser("sitrep")`, then
    `st.set_defaults(fn=cmd_sitrep)`; the files are what that function, and the functions of cli.py it calls, import."""
    functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    calls = sorted((c for c in ast.walk(functions["build_parser"]) if isinstance(c, ast.Call)
                    and isinstance(c.func, ast.Attribute)), key=lambda c: (c.end_lineno, c.end_col_offset)
                   ) if "build_parser" in functions else []
    verb_at = {id(c): c.args[0].value for c in calls if c.func.attr == "add_parser" and c.args
               and getattr(c.func.value, "id", "") == "sub" and isinstance(c.args[0], ast.Constant)}
    named = sorted((n.lineno, n.targets[0].id, verb_at.get(id(n.value))) for n in ast.walk(functions.get("build_parser", tree))
                   if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Call))
    out = {}
    for c in calls:
        fn = next((k.value.id for k in c.keywords if k.arg == "fn" and isinstance(k.value, ast.Name)), "")
        if c.func.attr != "set_defaults" or fn not in functions:
            continue
        on = c.func.value                                 # the last name given before this line: names are used again
        verb = verb_at.get(id(on)) or next((v for line, name, v in reversed(named)
                                            if name == getattr(on, "id", None) and line <= c.lineno), None)
        if not verb:
            continue
        todo, seen = [fn], set()
        while todo:
            name = todo.pop()
            if name in seen:
                continue
            seen.add(name)
            out.setdefault(verb, set()).update(f for f, _ in _imports(functions[name], "fieldkit/cli.py").values())
            todo += [x.func.id for x in ast.walk(functions[name]) if isinstance(x, ast.Call)
                     and isinstance(x.func, ast.Name) and x.func.id in functions]
    return out


def verb_code(wanted=None, cli="fieldkit/cli.py"):
    """-> {verb: every file that answers it}: its own file or files, and each file those hand the words to.
    `wanted`: only these verbs (reading the files of all 220 takes 11 s on a laptop)."""
    tree = _tree(cli)
    code = _parser_verbs(tree)
    code.update({v: {f} for v, f in {**_table_verbs(tree), **verb_files(cli)}.items()})
    code = {v: files for v, files in code.items() if wanted is None or v in wanted}
    step = functools.lru_cache(None)(hands_to)
    for files in code.values():
        todo = list(files)
        while todo:
            new = step(todo.pop()) - files
            files |= new
            todo += new
    return code


def _helper_verbs(tree):
    """-> the verbs a script runs through a helper of its own: `def fk(*args)` that runs
    `[sys.executable, "-m", "fieldkit", *args]`, called as `fk("plan", "master")` (one_master_plan.py, G19.174)."""
    out = set()
    for f in ast.walk(tree):
        if not isinstance(f, ast.FunctionDef) or not f.args.vararg:
            continue
        runs = any(isinstance(a, ast.Constant) and a.value == "fieldkit" and isinstance(b, ast.Starred)
                   and getattr(b.value, "id", "") == f.args.vararg.arg
                   for x in ast.walk(f) if isinstance(x, ast.List) for a, b in zip(x.elts, x.elts[1:]))
        for c in ast.walk(tree) if runs else ():
            if isinstance(c, ast.Call) and getattr(c.func, "id", "") == f.name:
                first = c.args[len(f.args.args):][:1]
                out.update(a.value for a in first if isinstance(a, ast.Constant) and isinstance(a.value, str))
    return out


def verbs_used(script):
    """-> every verb the script runs, in each of the forms the scripts use."""
    found = VERB_USE.findall(Path(script).read_text(encoding="utf-8"))
    return {a or b or c for a, b, c in found} | _helper_verbs(_tree(script))


def verb_readers(folder=".github/e2e"):
    """-> {a file of the package: the e2e scripts that run a command line verb it answers}."""
    used, out = {s.as_posix(): verbs_used(s) for s in sorted(Path(folder).glob("*.py"))}, {}
    code = verb_code(set().union(*used.values()))
    for script, verbs in used.items():
        for f in set().union(*(code.get(v, ()) for v in verbs)):
            out.setdefault(f, set()).add(script)
    return out


def hook_readers(paths, have=()):
    """A change of a git hook (hooks/NAME) selects the e2e scripts that name that hook: they read its text.
    2026-12-28 19:53: the commit hook's plan check moved into one program (fieldkit/method/hookrun.py); the pull request
    was green, because one_master_plan.py, which looked for the old words in hooks/pre-commit, ran only on main. Main
    turned red and every batch behind it with it."""
    names = [f'"{p.split("/", 1)[1]}"' for p in paths or [] if p.startswith("hooks/")]
    return [s.as_posix() for s in (sorted(Path(".github/e2e").glob("*.py")) if names else ())
            if s.as_posix() not in have and any(n in s.read_text(encoding="utf-8") for n in names)]


def select(paths):
    """A pull request runs the e2e jobs whose own script it adds or changes, so a new proof proves itself before the
    merge, and the ones whose script imports a file it changes or runs a command that file answers (verb_code). Every other e2e job runs on main after the merge and
    nightly (the GitHub fast path, G3)."""
    scripts = [p for p in paths or [] if p.startswith(".github/e2e/") and p.endswith(".py")]
    read = {}
    if any(p.startswith("fieldkit/") for p in paths or []):
        read = readers()
        for f, ss in verb_readers().items():                  # G18.5: the scripts that run the verb's command line
            read.setdefault(f, set()).update(ss)
    for p in paths or []:
        for s in sorted(read.get(p, ())):
            if s not in scripts:
                scripts.append(s)
    # a Rust program's own tests run where its e2e script does (G17.22, 2026-12-21: PR 2154 changed rust/gorilla-audit,
    # merged green and turned main red, because only main ran `cargo test`): rust/NAME/... selects .github/e2e/NAME.py
    for p in paths or []:
        parts = p.split("/")
        if len(parts) > 2 and parts[0] == "rust":
            own = f".github/e2e/{parts[1].replace('-', '_')}.py"
            if Path(own).is_file() and own not in scripts:
                scripts.append(own)
    # a settings file of the package selects the scripts that name it by its path (2026-12-23: profiles.yaml moved
    # to a new model, merged green, and jobmodel.py, run only on main, turned main red)
    # G19.529 step 3: workflow files, rules pages and docs are read as text by the scripts too
    data = [p for p in paths or [] if (p.startswith("fieldkit/") and not p.endswith(".py"))
            or p.startswith((".github/workflows/", "rules/", "docs/"))]
    for script in sorted(Path(".github/e2e").glob("*.py")) if data else ():
        if script.as_posix() not in scripts and any(p in script.read_text(encoding="utf-8") for p in data):
            scripts.append(script.as_posix())
    scripts += hook_readers(paths, scripts)
    own = ".github/e2e/gorilla_audit.py"
    if own not in scripts and not twins().isdisjoint(paths or []):
        scripts.append(own)
    return {name: sorted(job for job, run in jobs_of(name).items() if any(s in run for s in scripts))
            for name in WORKFLOWS}


CONDITION = ("github.event_name == 'workflow_dispatch' || contains(fromJSON(inputs.selected), '*') || "
             "contains(fromJSON(inputs.selected), '{name}')")
INSTALLS = {'python -m pip install -e ".[test]"': ".[test]", "python -m pip install -e .": "."}
ONE_SCRIPT = re.compile(r"python \.github/e2e/\w+\.py(?: [\w./=:,-]+)*")      # no shell words: it is started without a shell
PACK_OS = {"ubuntu-latest": "linux", "windows-latest": "windows"}
KEEP = "./.github/actions/keep-output"           # .github/kept_logs.yaml `step`


def _action(step, name, allowed):
    return (isinstance(step, dict) and not set(step) - {"uses", "with", "name"}
            and str(step.get("uses", "")).split("@")[0] == name and (step.get("with") or {}) in allowed)


def packable(name, job):
    """-> {os, install, depth, run} when the job is ONLY: check out, Python 3.12, one known install line, one e2e script
    with the usual condition; else None (its own machine, as before). Anything extra - a matrix, needs, env, a shell,
    a second command, another action, a Mac - is "else": the rule is the exact shape, never a guess."""
    if not isinstance(job, dict) or set(job) - {"if", "name", "runs-on", "steps", "timeout-minutes"}:
        return None
    steps = job.get("steps") or []
    if steps and isinstance(steps[-1], dict) and steps[-1].get("uses") == KEEP and steps[-1].get("if") == "always()":
        steps = steps[:-1]                       # G19.535: the step that saves the output is part of the shape too
    if len(steps) == 5 and steps[2] == {"uses": "./.github/actions/pip-cache"}:
        steps = steps[:2] + steps[3:]            # the pip cache step is part of the shape (the pack job has it too)
    if job.get("runs-on") not in PACK_OS or job.get("if") != CONDITION.format(name=name) or len(steps) != 4:
        return None
    out, python, install, run = steps
    if not _action(out, "actions/checkout", ({}, {"fetch-depth": 0})):
        return None
    if not _action(python, "actions/setup-python", ({"python-version": "3.12"},)):
        return None
    if any(not isinstance(s, dict) or set(s) - {"run", "name"} for s in (install, run)):
        return None
    line, command = str(install.get("run", "")).strip(), str(run.get("run", "")).strip()
    if line not in INSTALLS or not ONE_SCRIPT.fullmatch(command):
        return None
    return {"os": job["runs-on"], "install": INSTALLS[line], "depth": 0 if out.get("with") else 1, "run": command}


def workflow_jobs(name):
    return yaml.safe_load(workflow_path(name).read_text(encoding="utf-8"))["jobs"]


def per_pack(path=".github/ci.yaml"):
    return int((yaml.safe_load(Path(path).read_text(encoding="utf-8")).get("e2e_pack") or {})["per_pack"])


def packs(size=None):
    """-> (rows, packed): rows = the matrix of pack jobs [{id, os, install, depth, jobs}], jobs = "WORKFLOW/JOB,...";
    packed = {workflow: the job names that ride in a pack}. A name that two workflows share is never packed."""
    size = size or per_pack()
    every = {wf: workflow_jobs(wf) for wf in WORKFLOWS}
    names = [n for jobs in every.values() for n in jobs]
    groups, packed = {}, {wf: set() for wf in WORKFLOWS}
    for wf, jobs in every.items():
        for name, job in jobs.items():
            shape = packable(name, job)
            if shape and names.count(name) == 1:
                groups.setdefault((shape["os"], shape["install"], shape["depth"]), []).append(f"{wf}/{name}")
                packed[wf].add(name)
    rows = []
    for (runner, install, depth), members in sorted(groups.items()):
        members.sort()
        n = math.ceil(len(members) / size)
        for k in range(n):
            rows.append({"id": f"{PACK_OS[runner]}-{'test' if install != '.' else 'plain'}-"
                               f"{'history' if depth == 0 else 'shallow'}-{k + 1}",
                         "os": runner, "install": install, "depth": depth, "jobs": ",".join(members[k::n])})
    return rows, packed


#: the code that plans and runs the packs. A pull request that changes it runs the packs (about 18 machines): PR 2368
#: changed the runner and its own run started no pack ("PACK_SELECTED: []"), so a repair of the runner could be
#: proven only on main after the merge, where a mistake turns main red.
PACK_CODE = (".github/ci_e2e.py", ".github/ci_e2e_run.py")


def changed(base):
    if not re.fullmatch(r"[0-9a-f]{40}", base) or base == "0" * 40:
        return None
    try:
        raw = subprocess.check_output(["git", "diff", "--no-renames", "--name-only", "-z", base, "HEAD", "--"],
                                      stderr=subprocess.PIPE)
        return raw.decode("utf-8").split("\0")[:-1]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def main(base):
    if base == "full":       # everything: the packable jobs share machines, every other job is named and runs alone
        rows, packed = packs()
        choices = {wf: sorted(set(workflow_jobs(wf)) - packed[wf]) for wf in WORKFLOWS}
    else:
        paths = changed(base)
        rows, choices = [], select(paths)
        if any(p in PACK_CODE for p in paths or []):
            rows, packed = packs()
            choices = {wf: sorted(set(jobs) - packed[wf]) for wf, jobs in choices.items()}
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for workflow, jobs in choices.items():
            print(f"{workflow}={json.dumps(jobs, separators=(',', ':'))}", file=output)
            print(f"{workflow}: {', '.join(jobs) if jobs else 'none on this pull request (they run on main)'}")
        print(f"e2e_pack={json.dumps(rows, separators=(',', ':'))}", file=output)
        for row in rows:
            print(f"e2e_pack {row['id']}: {row['jobs'].count(',') + 1} job(s) on one {row['os']} machine")


if __name__ == "__main__":
    main(sys.argv[1])
