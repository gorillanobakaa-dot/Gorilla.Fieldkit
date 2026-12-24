"""THE Fieldkit runner: a workflow is an ordered list of steps in YAML; a step runs ANY verb or program.

One event log (events.jsonl: started / finished / failed / fixed / needs-model, each with an evidence path), one
checkpoint store (checkpoint.json), one resume (a stopped run restarts at the first unfinished step), one progress file
(progress.json, rewritten at most once a second). A failed step goes to triage first: a signature with a scripted fix
runs it and retries the step once, with no model; a known failure with no script stops with its cause and fix; only an
unknown failure says a model job is needed. No step is ever killed on time alone (a slow step is not a dead step).
Nothing here names a repository, an account or a product: the repo comes from the project folder's git remote or
fieldkit.local.json.
"""
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

from fieldkit import proc
from ..core import heldfile
from fieldkit.core.settings import load_yaml

try:
    import yaml
except ImportError:                                # pragma: no cover
    yaml = None

WORKFLOWS = Path(__file__).resolve().parent / "workflows"
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def workflow_names():
    return sorted(p.stem for p in WORKFLOWS.glob("*.yaml"))


def load_workflow(name_or_path):
    p = Path(name_or_path)
    if not p.is_file():
        p = WORKFLOWS / f"{name_or_path}.yaml"
    if not p.is_file():
        raise FileNotFoundError(f"no workflow {name_or_path!r}; have {workflow_names()}")
    wf = load_yaml(p.read_text(encoding="utf-8"))
    ids = [s.get("id") for s in wf.get("steps", [])]
    if not ids or None in ids or len(set(ids)) != len(ids):
        raise ValueError(f"{p.name}: every step needs a unique id")
    for s in wf["steps"]:
        if not s.get("run"):
            raise ValueError(f"{p.name}: step {s['id']!r} has no `run`")
    wf.setdefault("name", p.stem)
    return wf


def repo_of(folder):
    """OWNER/NAME of a project folder: fieldkit.local.json `repo`, else the git remote. None when unknown."""
    folder = Path(folder)
    try:
        v = json.loads((folder / "fieldkit.local.json").read_text(encoding="utf-8")).get("repo")
        if v:
            return v
    except (OSError, ValueError):
        pass
    try:
        url = proc.run(["git", "-C", str(folder), "remote", "get-url", "origin"], capture_output=True, text=True,
                             timeout=20).stdout.strip()  # waiter: only this repo-name lookup gives up (returns None); no job is stopped
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"[:/]([^/:]+/[^/]+?)(?:\.git)?/?$", url)
    return m.group(1) if m else None


def argv_of(run, variables):
    """A step's command line as an argument list: `fieldkit`/`fk` run this Python's fieldkit, `python` this Python."""
    words = shlex.split(run, posix=(os.name != "nt")) if isinstance(run, str) else list(run)
    words = [w[1:-1] if len(w) > 1 and w[0] == w[-1] and w[0] in "'\"" else w for w in words]
    words = [PLACEHOLDER.sub(lambda m: str(variables.get(m.group(1), m.group(0))), w) for w in words]
    if words[0] in ("fieldkit", "fk"):
        words = [sys.executable, "-m", "fieldkit"] + words[1:]
    elif words[0] in ("python", "python3"):
        words[0] = sys.executable
    return words


class Progress:
    """progress.json: step, bytes done, bytes left, ETA; rewritten at most once a second."""

    def __init__(self, path, clock=time.monotonic, every=1.0):
        self.path, self.clock, self.every = Path(path), clock, every
        self.last = None
        self.t0 = clock()
        self.writes = 0

    def update(self, step, done=0, total=0, force=False):
        now = self.clock()
        if not force and self.last is not None and now - self.last < self.every:
            return False
        self.last = now
        spent = max(now - self.t0, 1e-9)
        left = max(total - done, 0)
        eta = round(left / (done / spent)) if done and total else None
        doc = {"step": step, "bytes_done": done, "bytes_left": left, "eta_seconds": eta, "updated": time.time()}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc), encoding="utf-8")
        heldfile.replace_quiet(tmp, self.path)
        self.writes += 1
        return True


class Run:
    def __init__(self, wf, out, project=".", variables=None, again=False, runner=None):
        self.wf, self.out, self.project = wf, Path(out), Path(project).resolve()
        self.again = again
        self.runner = runner or self._spawn
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "steps").mkdir(exist_ok=True)
        self.vars = {"out": str(self.out), "project": str(self.project), "repo": repo_of(self.project) or ""}
        self.vars.update(wf.get("vars") or {})
        self.vars.update(variables or {})
        self.events = self.out / "events.jsonl"
        self.checkpoint_file = self.out / "checkpoint.json"
        self.checkpoint = self._load()
        self.progress = Progress(self.out / "progress.json")

    def _load(self):
        try:
            return json.loads(self.checkpoint_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save(self):
        tmp = self.checkpoint_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.checkpoint, indent=1), encoding="utf-8")
        heldfile.replace_quiet(tmp, self.checkpoint_file)

    def event(self, step, what, **kw):
        row = {"ts": time.time(), "workflow": self.wf["name"], "step": step, "event": what} | kw
        with open(self.events, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")

    def _spawn(self, argv, log):
        env = dict(os.environ, FK_FLOW_PROGRESS=str(self.progress.path), FK_FLOW_OUT=str(self.out), PYTHONUTF8="1")
        with open(log, "wb") as f:
            try:
                return proc.run(argv, cwd=self.project, stdout=f, stderr=subprocess.STDOUT, env=env).returncode
            except OSError as e:
                f.write(f"cannot start {argv[0]}: {e}\n".encode())
                return 127

    def _triage(self, step, log):
        """-> (verdict, info). A workflow `fixes:` row or a signature `script:` is a scripted fix; no model is involved."""
        text = Path(log).read_text(encoding="utf-8", errors="replace")
        for fx in (self.wf.get("fixes") or []) + (step.get("fixes") or []):
            if re.search(fx["pattern"], text, re.I | re.M):
                return "scripted", {"id": fx.get("id", "workflow-fix"), "script": fx["run"], "cause": fx.get("cause", "")}
        try:
            from fieldkit.build import triage
            r = triage.triage_text(text, "auto")
            sigs = {s["id"]: s for s in triage.load_signatures("auto")}
        except Exception as e:                       # triage broken: say so, never hide the failure
            return "unknown", {"why": f"triage failed: {e}"}
        for m in r["matches"]:
            if sigs.get(m["id"], {}).get("script"):
                return "scripted", {"id": m["id"], "script": sigs[m["id"]]["script"], "cause": m.get("cause", "")}
        if r["matches"]:
            m = r["matches"][0]
            return "known", {"id": m["id"], "cause": m.get("cause", ""), "fix": m.get("fix", "")}
        return "unknown", {"lines": [e["line"] for e in r["errors"][:5]]}

    def _step(self, step):
        sid = step["id"]
        log = self.out / "steps" / f"{sid}.log"
        self.progress.update(sid, force=True)
        self.event(sid, "started")
        argv = argv_of(step["run"], self.vars)
        rc = self.runner(argv, log)
        retried = False
        while rc != 0:
            verdict, info = self._triage(step, log)
            if verdict == "scripted" and not retried:
                self.event(sid, "fixed-attempt", evidence=str(log), signature=info["id"], script=str(info["script"]))
                fix_log = self.out / "steps" / f"{sid}.fix.log"
                if self.runner(argv_of(info["script"], self.vars), fix_log) == 0:
                    retried = True
                    rc = self.runner(argv, log)
                    if rc == 0:
                        self.event(sid, "fixed", evidence=str(log), signature=info["id"])
                    continue
            if verdict == "unknown":
                self.event(sid, "needs-model", evidence=str(log), rc=rc, **info)
            self.event(sid, "failed", evidence=str(log), rc=rc, verdict=verdict, **{k: v for k, v in info.items() if k != "script"})
            self.checkpoint[sid] = {"status": "failed", "rc": rc, "evidence": str(log), "verdict": verdict, "info": info}
            self._save()
            return rc, verdict, info
        self.checkpoint[sid] = {"status": "done", "rc": 0, "evidence": str(log), "ts": time.time()}
        self._save()
        self.event(sid, "finished", evidence=str(log), rc=0)
        return 0, "done", {}

    def run(self):
        """Run the steps in order; return (exit code, NEXT line). 0 done, 3 a step failed."""
        failed, left_out = None, []
        for step in self.wf["steps"]:
            sid = step["id"]
            if not self.again and self.checkpoint.get(sid, {}).get("status") == "done":
                self.event(sid, "skipped", why="already done")
                continue
            rc, verdict, info = self._step(step)
            if rc == 0:
                continue
            if not step.get("optional"):
                failed = (sid, verdict, info)
                break
            left_out.append(sid)
        self.progress.update("end", force=True)
        return self._next_line(failed, left_out)

    def _next_line(self, failed, left_out):
        if failed:
            sid, verdict, info = failed
            if verdict == "unknown":
                nxt = f"NEXT: find the cause of step {sid} in {self.out / 'steps' / (sid + '.log')} and add its signature; then: fieldkit flow run {self.wf['name']} --out {self.out}"
            elif verdict == "known":
                nxt = f"NEXT: {info.get('fix') or info.get('cause')}; then: fieldkit flow run {self.wf['name']} --out {self.out}"
            else:
                nxt = f"NEXT: the scripted fix for step {sid} did not clear it: read {self.out / 'steps' / (sid + '.log')}"
            return 3, nxt
        said = f"; optional step(s) that failed: {', '.join(left_out)} (logs in {self.out / 'steps'})" if left_out else ""
        return 0, f"NEXT: read the results in {self.out}{said}"
