"""End to end: test and build gorilla-audit, then drive it only through `fieldkit audit` (help, md, deps,
sessions on a made-up Gorilla OpenCode database, a whole audit that is stopped and continued)."""
import keep_output  # noqa: F401  (G19.535: what this script prints is kept as a file)
import http.server
import json
import threading
import os
import pathlib
import queue
import sqlite3
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows runners print cp1252: a test's own text stopped the job
STDERR_SILENCE_S = 300
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from fieldkit.desk import audit  # noqa: E402
# the unit tests in the quick build: the same tests, no second 5 minute optimised compile (measured 2026-12-23)
subprocess.run(["cargo", "test"], cwd=ROOT / "rust" / "gorilla-audit", check=True)
subprocess.run(["cargo", "clippy"], cwd=ROOT / "rust" / "gorilla-audit", check=True)   # only what costs time or memory fails
subprocess.run(["cargo", "build", "--release"], cwd=ROOT / "rust" / "gorilla-audit", check=True)
built = str(ROOT / "rust" / "gorilla-audit" / "target" / "release" / ("gorilla-audit" + (".exe" if os.name == "nt" else "")))
limits = [sys.executable, "-m", "fieldkit.method.codelimits"]
subprocess.run([*limits, "size", "gorilla-audit", built], cwd=ROOT, check=True)
subprocess.run([*limits, "memory", "gorilla-audit-read", built, "read", "."], cwd=ROOT, check=True)
# G17.29: old and new readers side by side. Only this job has the built program; elsewhere these tests skip, so the list comes
# from the map itself (every proven_by file) and a skip here is a failure: it would mean nothing was compared.
import yaml  # noqa: E402
sys.path.insert(0, str(ROOT / "rust" / "gorilla-audit"))
import parity_check  # noqa: E402
# G17.29: the count of every agent (adapters, one fixture each) is proved against the built program too
proofs = sorted({*parity_check.proof_files(yaml.safe_load((ROOT / "rust" / "gorilla-audit" / "parity.yaml").read_text(encoding="utf-8"))), "tests/test_session_one_reader.py"})
ran = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", *proofs],
                     cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
print(ran.stdout + ran.stderr)
why = parity_check.proof_problem(ran.returncode, ran.stdout, proofs)
assert not why, why
print(f"PROOFS: {len(proofs)} test files ran against the built program")


def fk(*args):
    r = subprocess.run([sys.executable, "-m", "fieldkit", "audit", *args], cwd=ROOT, capture_output=True,
                       text=True, encoding="utf-8")
    print(f"$ fieldkit audit {' '.join(args)} -> {r.returncode}\n{r.stdout}{r.stderr}")
    return r


h = fk("deps", "--help")
assert h.returncode == 0 and "EXAMPLES" in h.stdout and "ga deps install" in h.stdout, "deps help"
with tempfile.TemporaryDirectory() as d:
    src = pathlib.Path(d) / "note.txt"
    src.write_text("gorilla e2e line\n", encoding="utf-8")
    out = pathlib.Path(d) / "note.md"
    m = fk("md", str(src), "--out", str(out))
    assert m.returncode == 0 and "gorilla e2e line" in out.read_text(encoding="utf-8"), "md"
s = fk("deps", "scan")
assert s.returncode in (0, 3) and "git" in s.stdout, "deps scan"
i = fk("deps", "install", "000000000000")
assert i.returncode != 0, "install of an unknown plan must fail"
with tempfile.TemporaryDirectory() as d:
    data = pathlib.Path(d) / ".local" / "share" / "gorilla-opencode"
    data.mkdir(parents=True)
    mail = "jane.doe" + "@" + "corp.io"  # assembled: a made-up address
    db = sqlite3.connect(data / "gorilla-opencode.db")
    db.execute("PRAGMA journal_mode=WAL")  # rows stay in the -wal file while the app holds it open
    db.execute("CREATE TABLE sessions(id TEXT, title TEXT, created_at INTEGER)")
    db.execute("CREATE TABLE messages(session_id TEXT, role TEXT, parts TEXT, model TEXT, created_at INTEGER)")
    db.execute("INSERT INTO sessions VALUES('e2e-session', 'fixture', 1)")
    parts = json.dumps([{"type": "text", "data": {"text": "gorilla reply to " + mail}}])
    db.execute("INSERT INTO messages VALUES('e2e-session', 'user', ?, 'm', 2)", (parts,))
    db.commit()
    os.environ["USERPROFILE"] = os.environ["HOME"] = d
    x = fk("sessions", "export", "e2e-session")
    assert x.returncode == 0 and "gorilla reply" in x.stdout and mail not in x.stdout, "redacted export"
    assert mail in fk("sessions", "export", "e2e-session", "--raw").stdout, "raw export"
    c = fk("sessions", "scan", "e2e-session")
    assert c.returncode == 3 and "email: 1" in c.stdout and mail not in c.stdout, "scan"
    db.close()
# P3 (proposal section 16): git evidence parity and an unchanged source repository
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d)

    def git(repo, *a):
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(repo, name):
        (repo / name).write_text(name, encoding="utf-8")
        git(repo, "add", name)
        git(repo, "commit", "-qm", name)

    def find(v):
        if isinstance(v, dict) and "stashes" in v and "ahead" in v:
            return v
        for x in (v.values() if isinstance(v, dict) else v if isinstance(v, list) else []):
            if (hit := find(x)):
                return hit

    origin, work = d / "origin.git", d / "work"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True, capture_output=True)
    git(work, "checkout", "-q", "-b", "main")
    commit(work, "base")
    git(work, "push", "-q", "-u", "origin", "main")
    commit(work, "theirs")
    git(work, "push", "-q", "origin", "main")
    git(work, "reset", "-q", "--hard", "HEAD~1")
    commit(work, "ours")
    (work / "ours").write_text("shelved", encoding="utf-8")
    git(work, "stash")
    git(work, "worktree", "add", "-q", str(d / "second"), "-b", "second")
    (work / "staged").write_text("s", encoding="utf-8")
    git(work, "add", "staged")
    (work / "loose").write_text("u", encoding="utf-8")

    def snapshot():
        return (git(work, "rev-parse", "HEAD"), git(work, "stash", "list"), git(work, "for-each-ref"),
                (work / ".git" / "index").read_bytes())

    before = snapshot()
    g = fk("git", str(work), "--format", "json")
    assert g.returncode == 3, "diverged is a finding"
    row = find(json.loads(g.stdout))
    got = {k: row[k] for k in ("ahead", "behind", "staged", "untracked", "stashes", "worktrees", "local_branches")}
    assert got == {"ahead": 1, "behind": 1, "staged": 1, "untracked": 1, "stashes": 1, "worktrees": 2,
                   "local_branches": 2}, got
    assert snapshot() == before, "the audit changed the source repository"
    # The whole audit: stopped in the middle, continued, and the same proof as a run that was not stopped.
    plans, runs = d / "plans", d / "runs"
    plans.mkdir()
    (plans / "plan.md").write_text("# Plan\n- [x] wrote `no_such_function_anywhere` already\n- [ ] add `theirs` to the list\n",
                                   encoding="utf-8")
    args = ["audit", str(plans), "--repo", str(work), "--offline", "--since", "2020-01-01", "--format", "json", "--out", str(runs)]
    assert fk(*args[:-1], str(plans / "runs")).returncode == 2, "--out inside the audited folder"
    assert fk(*args, "--dry-run").returncode == 0 and not runs.exists(), "a dry run writes nothing"
    exe = audit.find_binary()
    p = subprocess.Popen([exe, *args], stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
    lines: "queue.Queue[str]" = queue.Queue()
    threading.Thread(target=lambda: [lines.put(ln) for ln in p.stderr], daemon=True).start()
    last = ""
    while "4/14" not in last:   # G19.56: a silent hang ends the job after 300 s with the last line, not at the platform limit
        try:
            last = lines.get(timeout=STDERR_SILENCE_S)
        except queue.Empty:
            p.kill()
            raise AssertionError(f"no stderr line for {STDERR_SILENCE_S} s; last line: {last!r}")
    p.kill()
    p.communicate()
    run = next(runs.iterdir())
    assert fk("report", str(run)).returncode == 1, "a stopped run has no report"
    r = fk("resume", str(run), "--format", "json")
    said = json.loads(r.stdout)
    assert r.returncode == 3 and said["state"] == "completed" and said["covers"] == "partial", said
    assert {"inventory", "repositories"} <= set(said["used_again"]), said
    proof = (run / "proof.json").read_bytes()
    assert json.loads(fk(*args, "--fresh").stdout)["used_again"] == [] and (run / "proof.json").read_bytes() == proof, "same input, same proof"
    rules = {json.loads(line)["rule"] for line in fk("evidence", str(run), "--limit", "99").stdout.splitlines()}
    assert {"uncommitted", "unpublished", "stash", "claimed-but-absent"} <= rules, rules
    assert "Not checked" in fk("report", str(run)).stdout, "what was not checked is in the report"
    # P2: the same output whatever the number of workers; calibration reads only and is kept for this machine.
    for jobs in ("1", "8"):
        assert fk(*args, "--fresh", "--jobs", jobs).returncode == 3 and (run / "proof.json").read_bytes() == proof, jobs
    own = d / "state"
    saved = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "XDG_STATE_HOME")}
    os.environ["LOCALAPPDATA"] = os.environ["XDG_STATE_HOME"] = str(own)
    assert json.loads(fk("profile", "show").stdout)["workers_from"] != "calibration"
    measured = fk("profile", "calibrate", "--repo", str(work))
    assert measured.returncode == 0, measured.stderr
    shown = json.loads(fk("profile", "show").stdout)
    assert shown["workers_from"] == "calibration" and shown["workers"] == json.loads(measured.stdout)["workers"], shown
    assert json.loads(fk("profile", "show", "--jobs", "1").stdout)["workers"] == 1
    assert not (own / "gorilla").exists(), "the shared profile is gorilla-size's: it is never written"
    for key, value in saved.items():
        os.environ.pop(key) if value is None else os.environ.__setitem__(key, value)
    assert fk("profile", "calibrate", "--repo", str(plans)).returncode == 1, "not a repository: nothing measured"
    with (run / "audit-human.md").open("a", encoding="utf-8") as f:
        f.write("all is well\n")
    assert fk("report", str(run)).returncode == 1, "a report that somebody changed"
    assert snapshot() == before and [x.name for x in plans.iterdir()] == ["plan.md"], "the audit changed what it read"

    # Stashes: two, one with a new file, one made in the other checkout. Each is one finding, not one per checkout.
    (d / "second" / "base").write_text("changed in the second checkout", encoding="utf-8")
    git(d / "second", "stash")
    git(work, "stash", "push", "-u", "-m", "with a new file")
    before = snapshot()

    def remote_rows():
        r = fk("remote", "--repo", str(work), "--format", "json")
        assert r.returncode == 3, r.returncode
        repo = json.loads(r.stdout)["repos"][0]
        return repo, {b["branch"]: b["state"] for b in repo["branches"]}

    repo, states = remote_rows()
    assert repo["stashes"] == 3 and states["main"] == "DIVERGED" and states["second"] == "LOCAL-ONLY", (repo, states)
    assert fk(*args, "--fresh").returncode == 3
    found = [json.loads(x) for x in fk("evidence", str(run), "--limit", "99").stdout.splitlines()]
    assert len([f for f in found if f["rule"] == "stash"]) == 3, found

    # P4: the review tool gets a copy of the changed source files only, and the repository is not touched.
    tool = d / "code_review.py"
    tool.write_text("import json, pathlib, sys\nfiles = sorted(p.name for p in pathlib.Path(sys.argv[1]).rglob('*') if p.is_file())\n"
                    "print(json.dumps({'schema': 'code-review/agent/1', 'coverage': {'tools_completed': ['stand-in']},\n"
                    "    'findings': [{'tool': 'stand-in', 'file': f, 'line': 1, 'severity': 'error', 'message': 'seen'} for f in files]}))\n",
                    encoding="utf-8")
    for name in ("code.py", "build.rs"):
        (work / name).write_text("x = 1\n", encoding="utf-8")
    git(work, "add", "code.py", "build.rs")
    git(work, "commit", "-qm", "sources", "--", "code.py", "build.rs")
    before = snapshot()
    reviewed = d / "runs-reviewed"
    r = fk("audit", str(plans), "--repo", str(work), "--offline", "--since", "2020-01-01", "--format", "json",
           "--out", str(reviewed), "--review-tool", str(tool))
    assert r.returncode == 3, r.stderr
    seen = [json.loads(x) for x in fk("evidence", str(next(reviewed.iterdir())), "--limit", "99").stdout.splitlines()]
    seen = [f["evidence"].rsplit("/", 1)[1] for f in seen if f["rule"] == "review-tool"]
    assert seen == ["code.py:1"], seen
    assert snapshot() == before and not list(reviewed.rglob("copy")), "the copy is removed, the repository untouched"
    # P5: the model gateway. Off unless asked for; a stand-in server on this computer; the budget refuses first.
    run_path = next(reviewed.iterdir())
    run_dir = str(run_path)
    assert fk("review", run_dir).returncode == 2, "no endpoint, no request"
    assert fk("review", run_dir, "--endpoint", "http://192.0.2.1:80", "--model", "m").returncode == 2
    asked = []

    class Model(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            asked.append(body)
            ids = [json.loads(x)["id"] for x in body["messages"][1]["content"].splitlines()]
            said = {"notes": [{"id": i, "note": "look"} for i in ids] + [{"id": "F-invented", "note": "x"}]}
            out = json.dumps({"choices": [{"message": {"content": json.dumps(said)}}],
                              "usage": {"prompt_tokens": 1, "completion_tokens": 1}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    ask = ("review", run_dir, "--endpoint", f"http://127.0.0.1:{server.server_address[1]}", "--model", "stand-in")
    r = fk(*ask, "--max-calls", "0")
    assert r.returncode == 3 and not asked and "budget is used up" in r.stdout, (r.stdout, r.stderr)
    r = fk(*ask)
    assert asked and r.returncode == 0, (r.stdout, r.stderr)
    said = json.loads((run_path / "model-review" / "review.json").read_text(encoding="utf-8"))
    assert said["notes"] and "F-invented" not in [n["id"] for n in said["notes"]] and said["verified"] is False
    assert fk("report", run_dir).returncode == 3 and snapshot() == before, "the report and the repository are as before"
    server.shutdown()
    # A remote that does not answer: nothing is called the same, local only or clean, and the audit says what it missed.
    git(work, "remote", "set-url", "origin", str(d / "gone.git"))
    repo, states = remote_rows()
    assert set(states.values()) == {"REMOTE-NOT-READ"} and repo["remote_only"] == [], states
    assert any("NOT read" in n for n in repo["notes"]), repo["notes"]
    live = d / "runs-live"
    r = fk("audit", str(plans), "--repo", str(work), "--since", "2020-01-01", "--format", "json", "--out", str(live))
    said = json.loads(r.stdout)
    assert r.returncode == 3 and said["covers"] == "partial", said
    assert "remote state NOT read" in fk("report", str(next(live.iterdir()))).stdout, "the report names the failed remote"
    # A remote that answers and has no branch yet was read.
    empty = d / "empty.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(empty)], check=True)
    git(work, "remote", "set-url", "origin", str(empty))
    repo, states = remote_rows()
    assert set(states.values()) == {"LOCAL-ONLY"}, states
    assert snapshot()[:2] == before[:2] and snapshot()[3] == before[3], "the audit changed the source repository"
    # P3 fixtures: a shallow clone and a SHA-256 repository are read like any other (no crash, true counts).
    full = d / "full"
    subprocess.run(["git", "init", "-q", "-b", "main", str(full)], check=True)
    for n in ("a", "b", "c"):
        commit(full, n)
    shallow = d / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", full.as_uri(), str(shallow)], check=True, capture_output=True)
    assert git(shallow, "rev-parse", "--is-shallow-repository") == "true"
    g = fk("git", str(shallow), "--format", "json")
    row = find(json.loads(g.stdout))
    assert g.returncode == 0 and row["branch"] == "main" and (row["ahead"], row["behind"]) == (0, 0), (g.stdout, g.stderr)
    assert row["state"] == "synced-with-tracking-ref" and row["recent_commits"] == 1, row
    # A partial clone (older blobs left on the server) is read from the history alone: no fetch, no crash, true counts.
    # The checkout fetches only the blobs of HEAD; a --no-checkout clone would show every file as a staged delete.
    git(full, "config", "uploadpack.allowFilter", "true")
    partial = d / "partial"
    subprocess.run(["git", "clone", "-q", "--filter=blob:none", full.as_uri(), str(partial)],
                   check=True, capture_output=True)
    assert git(partial, "config", "remote.origin.promisor") == "true"
    g = fk("git", str(partial), "--format", "json")
    row = find(json.loads(g.stdout))
    assert g.returncode == 0 and row["branch"] == "main" and (row["ahead"], row["behind"]) == (0, 0), (g.stdout, g.stderr)
    assert row["recent_commits"] == 3, row
    sha = d / "sha256"
    subprocess.run(["git", "init", "-q", "--object-format=sha256", "-b", "main", str(sha)], check=True)
    commit(sha, "one")
    g = fk("git", str(sha), "--format", "json")
    row = find(json.loads(g.stdout))
    assert g.returncode == 3 and row["state"] == "no-upstream" and len(row["head"]) >= 64, (g.stdout, g.stderr)
    # A bare repository (no work tree, no .git folder) is found by a folder read and audited from its refs alone.
    bare = d / "bare-scan" / "server.git"
    bare.parent.mkdir()
    subprocess.run(["git", "clone", "-q", "--bare", full.as_uri(), str(bare)], check=True, capture_output=True)
    g = fk("git", str(bare.parent), "--format", "json")
    row = find(json.loads(g.stdout))
    assert g.returncode == 0 and row and row["state"] == "bare", (g.stdout, g.stderr)
    assert row["branch"] == "main" and row["recent_commits"] == 3 and row["staged"] == 0, row
# relapse: a promise to repair, then the same failure again. The screen, a debt, and a payment that is refused.
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d)
    os.environ["FIELDKIT_RELAPSE_DIR"] = str(d / "state")

    def said(minute, text):
        return json.dumps({"type": "assistant", "timestamp": f"2026-12-0{1 + minute // 1440}T10:00:00Z",
                           "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}})

    def failed(minute, text):
        """A command and its error: only a real error counts, never a sentence that talks about one."""
        at = f"2026-12-0{1 + minute // 1440}T10:00:00Z"
        call = {"type": "tool_use", "id": f"c{minute}", "name": "Bash", "input": {"command": "fk go"}}
        back = {"type": "tool_result", "tool_use_id": f"c{minute}", "is_error": True, "content": text}
        return "\n".join(json.dumps({"type": who, "timestamp": at, "message": {"role": who, "content": [part]}})
                         for who, part in (("assistant", call), ("user", back)))

    log = d / "session.jsonl"
    # real commit heads: a word of letters only (aaaaaaa) is a word, not a commit, so it would split one failure in three
    log.write_text("\n".join([failed(0, "WARNING: main is RED at 3f2a9c1 (tests)"), said(1, "I will fix the red main now."),
                              failed(1440, "WARNING: main is RED at 8be04d7 (tests)"), failed(2880, "WARNING: main is RED at c51e6a0 (tests)")])
                   + "\n", encoding="utf-8")
    r = fk("relapse", str(log))
    assert r.returncode == 3 and "the main branch was broken" in r.stdout and "fk relapse debts" in r.stdout, "screen"
    r = fk("relapse", "debts")
    assert r.returncode == 3 and "main-red" in r.stdout, "a failure seen twice is a debt"
    book = (d / "state" / "debts.tsv").read_bytes()
    r = fk("relapse", "pay", "main-red", "--ledger", str(d / "state" / "debts.tsv"), "--repo", str(ROOT),
           "--commit", "0" * 40, "--test", "tests/none.py")
    assert r.returncode == 3 and "NOT PAID" in r.stdout + r.stderr, ("a commit that does not exist pays nothing", r.stderr)
    assert (d / "state" / "debts.tsv").read_bytes() == book, "a refused payment changed the book"
    assert fk("relapse", str(d / "no-such-file.md")).returncode == 2, "a wrong name"
# cost: one reader for every agent (G17.29): a made-up home with one Claude Code log (a repeated message, a model with no price)
with tempfile.TemporaryDirectory() as d:
    d = pathlib.Path(d)
    os.environ["FIELDKIT_RELAPSE_DIR"] = str(d / "state")
    proj = d / "home" / ".claude" / "projects" / "p"
    proj.mkdir(parents=True)

    def msg(i, rid, model, inp, out):
        return json.dumps({"type": "assistant", "timestamp": "2026-12-12T10:00:00Z", "cwd": "C:/p", "requestId": rid,
                           "message": {"id": i, "model": model, "content": [],
                                       "usage": {"input_tokens": inp, "output_tokens": out}}})

    (proj / "s.jsonl").write_text("\n".join([msg("a", "r", "claude-opus-5-5", 1_000_000, 0), msg("a", "r", "claude-opus-5-5", 1_000_000, 0),
                                             msg("b", "r2", "no-such-model", 5, 7)]) + "\n", encoding="utf-8")
    r = fk("relapse", "cost", "--from", "2026-12-10", "--to", "2026-12-20", "--home", str(d / "home"), "--mixes")
    assert r.returncode == 0 and "NO PRICE" in r.stdout and "$4.00" in r.stdout, "the repeat is counted once; no price is never $0"
    assert "Kiro: not on this machine" not in r.stdout, "stores are named only when they are there"
    csv_text = (d / "state" / "cost.csv").read_text(encoding="utf-8")
    assert csv_text.startswith("\ufeff") and "no-such-model" in csv_text, "a CSV for Excel"
    r = fk("relapse", "models", "--from", "2026-12-10", "--to", "2026-12-20", "--home", str(d / "home"))
    assert r.returncode == 0 and (d / "state" / "models.md").is_file(), "the scorecard"
print("E2E gorilla-audit: PASS")
