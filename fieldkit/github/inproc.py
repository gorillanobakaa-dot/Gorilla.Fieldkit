"""The questions of a keeper round to GitHub, asked by the round's own program.

2026-12-31, counted for two slow cores of 2010: each `gh` of a round costs about 0.45 CPU-seconds to start, the same
question sent from the running program under 0.1. A quiet round started 8 to 12 of them, more than its whole budget of
5 CPU-seconds. The answer has the shape `gh --json` gives, so no rule changes.

`answer(args)` -> that JSON, or None: "not mine, ask gh". None for a question it does not know, for a list longer than one
page, for a refused or failed call, outside the command that allows it and outside a round. So a doubt always ends
at the program that answered before, never in a shorter list. It only reads (ghclient.Client refuses everything else), with
the sign-in the round already keeps in memory (inbox 692); a run whose sign-in is hidden stays with gh.
"""
import contextlib
import os
import re

PAGE = 100                 # GitHub's own most for one page; a longer list goes to gh, which pages by itself
RUNS_MAX = 30              # 30 runs are 0.4 MB, 100 are 1.5 MB in this program's memory (core/sync.py, 2026-12-30)
NO_TIME = "0001-01-01T00:00:00Z"        # what gh writes for a check that has not started or ended
_ON = False

PLAIN = {"number", "title", "url", "state", "body", "headRefName", "headRefOid", "baseRefName", "isDraft", "mergeable",
         "mergeStateStatus", "updatedAt", "createdAt", "mergedAt", "closedAt", "isCrossRepository"}
CHECK = ("__typename ... on CheckRun{name status conclusion startedAt completedAt detailsUrl "
         "checkSuite{workflowRun{workflow{name}}}} ... on StatusContext{context state targetUrl createdAt}")
DEEP = {"labels": "labels(first:100){nodes{id name description color}}",
        "files": "files(first:100){nodes{path additions deletions changeType}}",
        "mergeCommit": "mergeCommit{oid}",
        "autoMergeRequest": "autoMergeRequest{enabledAt mergeMethod}",
        "statusCheckRollup": "commits(last:1){nodes{commit{statusCheckRollup{contexts(first:100){nodes{%s}}}}}}" % CHECK}
RUN = {"databaseId": "id", "name": "name", "displayTitle": "display_title", "status": "status", "conclusion": "conclusion",
       "headSha": "head_sha", "headBranch": "head_branch", "event": "event", "createdAt": "created_at",
       "updatedAt": "updated_at", "startedAt": "run_started_at", "url": "html_url", "attempt": "run_attempt",
       "number": "run_number", "workflowDatabaseId": "workflow_id"}
RUN_WORDS = {"--branch": "branch", "--status": "status", "--event": "event", "--commit": "head_sha"}


def _testing(env):
    """A test, a runner, or a stand-in for gh: nobody's computer (the same words as keeper.hook_off)."""
    return bool(env.get("PYTEST_CURRENT_TEST") or env.get("CI") or env.get("FIELDKIT_GH", "").strip())


@contextlib.contextmanager
def allowed(env=None):
    """From here to the end of the block this program asks GitHub by itself. Only the command that runs a round opens it."""
    global _ON
    before, _ON = _ON, not _testing(os.environ if env is None else env)
    try:
        yield
    finally:
        _ON = before


def _reader():
    """The reader of this round, None when this program must not ask by itself."""
    from ..core.ghhidden import gh_hidden
    from ..lifecycle import slotfill
    if not _ON or gh_hidden() or not slotfill.in_round():
        return None
    kept = slotfill.round_kept(("gh-reader",))
    if kept is None:
        from . import ghcore
        kept = slotfill.round_keep(("gh-reader",), ghcore.ApiReader())
    return kept


def words(args, known):
    """-> {option: value} of a gh call; None when it holds an option not in `known` or a value is missing."""
    rest = [str(a) for a in args]
    if len(rest) % 2 or any(o not in known for o in rest[::2]):
        return None
    return dict(zip(rest[::2], rest[1::2]))


def _fields(text):
    """-> the GraphQL words of the asked fields; "" when one of them is not known here."""
    asked = (text or "?").split(",")
    return " ".join(DEEP.get(f, f) for f in asked) if set(asked) <= PLAIN | set(DEEP) else ""


def _deep(d, *keys):
    """-> the value under `keys`, None when a step is missing or empty."""
    for k in keys:
        d = d.get(k) if isinstance(d, dict) else None
    return d


def _texts(d, *names):
    return {k: d.get(k) or "" for k in names}


def _state(c):
    """A status of the older kind in gh's words."""
    return dict(_texts(c, "__typename", "context", "state", "targetUrl"), startedAt=c.get("createdAt"))


def _check(c):
    """One check run in gh's words."""
    return dict(_texts(c, "__typename", "name", "status", "conclusion", "detailsUrl"),
                startedAt=c.get("startedAt") or NO_TIME, completedAt=c.get("completedAt") or NO_TIME,
                workflowName=_deep(c, "checkSuite", "workflowRun", "workflow", "name") or "")


def _checks(node):
    last = (_deep(node, "commits", "nodes") or [{}])[0]
    said = _deep(last, "commit", "statusCheckRollup", "contexts", "nodes") or []
    return [_state(c) if c.get("__typename") == "StatusContext" else _check(c) for c in said]


SHAPES = {"statusCheckRollup": _checks,
          "labels": lambda node: _deep(node, "labels", "nodes") or [],
          "files": lambda node: _deep(node, "files", "nodes") or []}


def _pull(node, asked):
    """One pull request in gh's shape."""
    return {f: SHAPES[f](node) if f in SHAPES else node[f] for f in asked.split(",")}


def _graph(reader, query, slug, **more):
    """-> the `data` of a question; None when GitHub refused any part of it."""
    owner, _, name = slug.partition("/")
    pairs = [x for k, v in dict(more, o=owner, n=name).items() for x in ("-f", f"{k}={v}")]
    d, _ = reader.json("api", "graphql", "-f", f"query={query}", *pairs)
    return d.get("data") if isinstance(d, dict) and not d.get("errors") else None


def _asked(args, known):
    """-> (the options of a call, its fields as GraphQL words); ({}, "") when a word or a field is not known here."""
    w = words(args, known) or {}
    fields = _fields(w.get("--json"))
    return (w, fields) if fields and w.get("-R") else ({}, "")


def _open_list(reader, w, fields, size):
    q = (f"query($o:String!,$n:String!){{repository(owner:$o,name:$n){{found:pullRequests(states:OPEN,first:{size},"
         f"orderBy:{{field:CREATED_AT,direction:DESC}}){{pageInfo{{hasNextPage}}nodes{{{fields}}}}}}}}}")
    return _deep(_graph(reader, q, w["-R"]), "repository", "found")


def _search(reader, w, fields, size):
    q = (f"query($q:String!){{found:search(type:ISSUE,query:$q,first:{size}){{pageInfo{{hasNextPage}}"
         f"nodes{{... on PullRequest{{{fields}}}}}}}}}")
    return _deep(_graph(reader, q, w["-R"], q=f"repo:{w['-R']} is:pr {w['--search']}"), "found")


LISTS = {("open", False): _open_list, ("all", True): _search}


def pulls(reader, args):
    """`gh pr list`: the open ones, or a search over all."""
    w, fields = _asked(args, ("-R", "--state", "--limit", "--json", "--search"))
    how = LISTS.get((w.get("--state"), "--search" in w))
    found = how(reader, w, fields, min(PAGE, int(w.get("--limit", 30)))) if how else None
    if not found or found["pageInfo"]["hasNextPage"]:         # not read, or more than one page: gh reads the whole list
        return None
    return [_pull(n, w["--json"]) for n in found["nodes"]]


def pull(reader, args):
    """`gh pr view NUMBER`. A cut list of checks is no answer: gh reads them all."""
    w, fields = _asked(args[1:], ("-R", "--json"))
    if not fields or not str(args[0]).isdigit():
        return None
    q = f"query($o:String!,$n:String!){{repository(owner:$o,name:$n){{pullRequest(number:{int(args[0])}){{{fields}}}}}}}"
    node = _deep(_graph(reader, q, w["-R"]), "repository", "pullRequest")
    row = _pull(node, w["--json"]) if node else {}
    return None if len(row.get("statusCheckRollup", ())) >= PAGE else row or None


def _runs_url(w, size):
    """-> the address of a list of runs, "" when gh must answer: a long list (the runs in one state are few, all runs are
    thousands), or a workflow's title, only gh knows its file."""
    if size > RUNS_MAX and "--status" not in w:
        return ""
    flow = w.get("--workflow", "")
    if flow and not re.fullmatch(r"[\w.-]+\.ya?ml", flow):
        return ""
    more = [f"{RUN_WORDS[k]}={v}" for k, v in w.items() if k in RUN_WORDS]
    place = f"workflows/{flow}/runs" if flow else "runs"
    return f"repos/{w['-R']}/actions/{place}?" + "&".join([f"per_page={min(size, RUNS_MAX)}", "exclude_pull_requests=true", *more])


def _run(r, asked):
    return {f: "" if r.get(RUN[f]) is None else r[RUN[f]] for f in asked}


def runs(reader, args):
    """`gh run list` of at most RUNS_MAX runs, or of every run in one state when they are no more than that."""
    w = words(args, ("-R", "--limit", "--json", "--workflow", *RUN_WORDS)) or {}
    asked, most = w.get("--json", "?").split(","), int(w.get("--limit", 20))
    if not w.get("-R") or not set(asked) <= set(RUN):
        return None
    url = _runs_url(w, most)
    d = reader.json("api", url)[0] if url else None
    if not d or most > RUNS_MAX and d["total_count"] > len(d["workflow_runs"]):       # not read, or a cut list
        return None
    return [_run(r, asked) for r in d["workflow_runs"]]


def plain(reader, args):
    """`gh api PATH` with nothing else in the call."""
    if len(args) != 1 or not re.fullmatch(r"repos/.*(?<!/logs)", str(args[0])):
        return None
    return reader.json("api", str(args[0]))[0]


KNOWN = {("pr", "list"): (pulls, 2), ("pr", "view"): (pull, 2), ("run", "list"): (runs, 2), ("api",): (plain, 1)}


def answer(args):
    """-> what `gh ARGS` would print, as JSON; None = ask gh."""
    how, skip = KNOWN.get(tuple(args[:2])) or KNOWN.get(tuple(args[:1])) or (None, 0)
    reader = _reader() if how else None
    if reader is None:
        return None
    try:
        return how(reader, args[skip:])
    except Exception:  # noqa: BLE001 - an answer of another shape: gh is asked as before
        return None


def main_sha(slug):
    """-> the commit GitHub's main is on; "" = ask git."""
    d = answer(("api", f"repos/{slug}/git/ref/heads/main"))
    return _deep(d, "object", "sha") or ""
