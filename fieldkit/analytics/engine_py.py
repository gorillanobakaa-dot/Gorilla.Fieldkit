"""The rules of rust/gorilla-analytics/src/extract.rs, in Python: used when the Rust program is not built here.

Both give the same answers on rust/gorilla-analytics/tests/golden.jsonl (tests/test_analytics.py, cargo test).
Change a rule in both, then the golden file.
"""
import json
import os
from collections import Counter

KINDS = ["gh-error", "pytest-failed", "go-fail", "cargo-fail", "compiler", "panic", "exception", "pytest-e",
         "generic", "annotation", "step", "job"]
GENERIC_ANNOTATION = "Process completed with exit code"
# Runner notices GitHub attaches to every job of an old workflow: never the cause of a failure.
NOTICES = ("Node.js ", "The following actions use", "The `set-output` command", "The `save-state` command")


def _lines(text):
    """Rust's str::lines(): split on a newline, drop one carriage return before it, no empty last line."""
    parts = (text or "").split("\n")
    out = [x[:-1] if x.endswith("\r") else x for x in parts[:-1]] + parts[-1:]   # a last line keeps a bare \r
    if out and out[-1] == "":
        out.pop()
    return out


def clean(line):
    out, i, n = [], 0, len(line)
    while i < n:
        c = line[i]
        if c == "\x1b":
            if i + 1 < n and line[i + 1] == "[":
                i += 2
                while i < n:
                    d = line[i]
                    i += 1
                    if d.isascii() and d.isalpha():
                        break
            else:
                i += 1
            continue
        if c != "\r":
            out.append(c)
        i += 1
    s = "".join(out)
    first = s.split(" ")[0]
    if len(first) >= 20 and first[0] in "0123456789" and first.endswith("Z") and first[10:11] == "T":
        s = s[len(first):]
    return s.strip()


def _cut(s, most):
    b = s.encode("utf-8")
    if len(b) <= most:
        return s
    return b[:most].decode("utf-8", "ignore")


def _is_exception(t):
    at = t.find(": ")
    if at <= 0:
        return False
    head = t[:at]
    return head not in ("Error", "Exception") and all((c.isascii() and c.isalnum()) or c in "_." for c in head) and (head.endswith("Error") or head.endswith("Exception"))


def kind_of(t):
    if t.startswith("##[error]"):
        rest = t[len("##[error]"):].strip()
        if rest and not rest.startswith(GENERIC_ANNOTATION):
            return 0, rest
        return None
    if t.startswith("FAILED "):
        return 1, t
    if t.startswith("--- FAIL: "):
        return 2, t
    if t.startswith("test ") and t.endswith(" ... FAILED"):
        return 3, t
    if t.startswith("error[") or t.startswith("error: ") or ": error: " in t or ": error TS" in t:
        return 4, t
    if "panicked at" in t:
        return 5, t
    if _is_exception(t):
        return 6, t
    if len(t.encode("utf-8")) > 4 and t.startswith("E   "):
        rest = t[1:].strip()
        if rest:
            return 7, rest
    if t.startswith(("Error:", "ERROR:", "ERROR ", "fatal:", "FATAL:")):
        return 8, t
    return None


def test_id(t):
    if t.startswith("FAILED "):
        tid = t[len("FAILED "):].split(" ")[0]
        if "::" in tid:
            return "pytest:" + tid
    if t.endswith(" FAILED") and not t.startswith("test "):
        tid = t.split(" ")[0]
        if "::" in tid:
            return "pytest:" + tid
    if t.startswith("--- FAIL: "):
        tid = t[len("--- FAIL: "):].split(" ")[0]
        if tid:
            return "go:" + tid
    if t.startswith("test ") and t.endswith(" ... FAILED"):
        tid = t[len("test "):len(t) - len(" ... FAILED")].strip()
        if tid:
            return "rust:" + tid
    return ""


_HEX = set("0123456789abcdefABCDEF")


def _alnum(c):
    return c.isascii() and c.isalnum()


def _is_hex_run(run):
    return (len(run) >= 7 and all(c in _HEX for c in run) and any(c.isdigit() for c in run)
            and any(c.isalpha() for c in run))


def _abs_path(tok):
    return (tok.startswith("/") and "/" in tok[1:]) or (len(tok) > 3 and tok[0].isascii() and tok[0].isalpha()
                                                       and tok[1] == ":" and tok[2] == "/")


def normalize(line):
    toks = []
    for raw in line.split():
        tok = raw.replace("\\", "/")
        lead = ""
        for c in tok:
            if c in "'\"([`":
                lead += c
            else:
                break
        body = tok[len(lead):]
        if _abs_path(body):
            last = body.rstrip("'\")],:`")
            tail = body[len(last):]
            tok = f"{lead}<abs>/{last.rsplit('/', 1)[-1]}{tail}"
        out, i = [], 0
        while i < len(tok):
            if _alnum(tok[i]):
                j = i
                while j < len(tok) and _alnum(tok[j]):
                    j += 1
                run = tok[i:j]
                if _is_hex_run(run):
                    out.append("<h>")
                else:
                    prev = False
                    for c in run:
                        if c.isdigit():
                            if not prev:
                                out.append("#")
                            prev = True
                        else:
                            out.append(c)
                            prev = False
                i = j
            else:
                out.append(tok[i])
                i += 1
        toks.append("".join(out))
    return _cut(" ".join(toks), 200)


def fnv1a(s):
    h = 0xcbf29ce484222325
    for b in s.encode("utf-8"):
        h ^= b
        h = (h * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return h


def classify(excerpt, annotations, failed_steps, job_name):
    best, tests = None, []

    def add(tid):
        if tid and len(tests) < 20 and tid not in tests:
            tests.append(tid)
    for raw in _lines(excerpt):
        t = clean(raw)
        if not t:
            continue
        add(test_id(t))
        k = kind_of(_cut(t, 400))
        if k and (best is None or k[0] < best[0]):
            best = k
    for a in annotations or []:
        for raw in _lines(a):
            add(test_id(clean(raw)))
    if best is None:
        ann = next((x for x in (clean((_lines(a) or [""])[0]) for a in annotations or [])
                    if x and not x.startswith(GENERIC_ANNOTATION) and not x.startswith(NOTICES)), None)
        if ann:
            best = (9, ann)
        else:
            step = next((s.strip() for s in failed_steps or [] if s.strip()), None)
            best = (10, f"step failed: {step}") if step else (11, f"job failed: {(job_name or '').strip()}")
    kind, line = KINDS[best[0]], _cut(best[1], 400)
    norm = normalize(line)
    return {"kind": kind, "line": line, "norm": norm, "key": f"c-{fnv1a(kind + '|' + norm):016x}", "tests": tests}


def _top(counter, most):
    return dict(sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[:most])


def run(lines):
    """-> (clusters list, [(repo, job_id, key)], bad lines): the same output as `gorilla-analytics classify`."""
    acc, jobs, bad = {}, [], 0
    for line in lines:
        if not line.strip():
            continue
        try:
            j = json.loads(line)
        except ValueError:
            bad += 1
            continue
        anns = [a if isinstance(a, str) else (a.get("message", "") + ("\n" + a["title"] if a.get("title") else ""))
                for a in j.get("annotations") or []]
        v = classify(j.get("excerpt", ""), anns, j.get("failed_steps") or [], j.get("job_name", ""))
        ids = {k: str(j.get(k)) if j.get(k) is not None else "" for k in ("run_id", "job_id", "pr")}
        jobs.append((j.get("repo", ""), ids["job_id"], v["key"]))
        c = acc.setdefault(v["key"], {"key": v["key"], "kind": v["kind"], "norm": v["norm"], "jobs": 0, "runs": set(),
                                      "repos": Counter(), "workflows": Counter(), "steps": Counter(),
                                      "tests": Counter(), "first_seen": "", "last_seen": "", "samples": []})
        c["jobs"] += 1
        c["runs"].add((j.get("repo", ""), ids["run_id"]))
        for field, vals in (("repos", [j.get("repo", "")]), ("workflows", [j.get("workflow", "")]),
                            ("steps", j.get("failed_steps") or []), ("tests", v["tests"])):
            for x in vals:
                if x:
                    c[field][x] += 1
        created = j.get("created", "")
        if not c["first_seen"] or created < c["first_seen"]:
            c["first_seen"] = created
        if created > c["last_seen"]:
            c["last_seen"] = created
        tail = "\n".join(_lines(j.get("excerpt", ""))[-40:])
        c["samples"].append((created, ids["job_id"], {
            "repo": j.get("repo", ""), "run_id": ids["run_id"], "job_id": ids["job_id"],
            "job_name": j.get("job_name", ""), "workflow": j.get("workflow", ""), "branch": j.get("branch", ""),
            "pr": ids["pr"], "created": created, "url": j.get("url", ""), "line": v["line"],
            "annotations": anns, "excerpt_tail": tail}))
        c["samples"] = sorted(c["samples"], key=lambda s: (s[0], s[1]))[:3]
    out = []
    for c in sorted(acc.values(), key=lambda c: (-c["jobs"], c["key"])):
        out.append({"key": c["key"], "kind": c["kind"], "norm": c["norm"], "jobs": c["jobs"], "runs": len(c["runs"]),
                    "repos": _top(c["repos"], 50), "workflows": _top(c["workflows"], 10),
                    "steps": _top(c["steps"], 10), "tests": _top(c["tests"], 10), "first_seen": c["first_seen"],
                    "last_seen": c["last_seen"], "samples": [s[2] for s in c["samples"]]})
    return out, sorted(jobs), bad


def classify_file(src, out_dir):
    """The Python twin of `gorilla-analytics classify --in SRC --out OUT_DIR`."""
    with open(src, encoding="utf-8") as f:
        clusters, jobs, bad = run(f)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "clusters.json"), "w", encoding="utf-8", newline="\n") as f:
        f.write("[\n" + ",\n".join(json.dumps(c, ensure_ascii=False, separators=(",", ":")) for c in clusters)
                + "\n]\n")
    with open(os.path.join(out_dir, "jobs.classified.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for repo, job, key in jobs:
            f.write(json.dumps({"repo": repo, "job_id": job, "key": key}, ensure_ascii=False,
                               separators=(",", ":")) + "\n")
    return {"engine": "python", "jobs": len(jobs) + bad, "bad_lines": bad, "clusters": len(clusters),
            "threads": 1, "machine": {"cores": os.cpu_count() or 1}}
