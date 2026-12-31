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
    asked = [f for f in (text or "").split(",") if f]
    if not all(f in PLAIN or f in DEEP for f in asked):
        return ""
    return " ".join(DEEP.get(f, f) for f in asked)


def _check(c):
    """One check in gh's words."""
    if c.get("__typename") == "StatusContext":
        return {"__typename": "StatusContext", "context": c.get("context") or "", "state": c.get("state") or "",
                "startedAt": c.get("createdAt"), "targetUrl": c.get("targetUrl") or ""}
    flow = ((c.get("checkSuite") or {}).get("workflowRun") or {}).get("workflow") or {}
    out = {k: c.get(k) or "" for k in ("__typename", "name", "status", "conclusion", "detailsUrl")}
    return dict(out, startedAt=c.get("startedAt") or NO_TIME, completedAt=c.get("completedAt") or NO_TIME,
                workflowName=flow.get("name") or "")


def _checks(node):
    commit = ((node.get("commits") or {}).get("nodes") or [{}])[0].get("commit") or {}
    return [_check(c) for c in ((commit.get("statusCheckRollup") or {}).get("contexts") or {}).get("nodes") or []]


def _pull(node, asked):
    """One pull request in gh's shape."""
    row = {}
    for f in asked:
        if f == "statusCheckRollup":
            row[f] = _checks(node)
        elif f in ("labels", "files"):
            row[f] = (node.get(f) or {}).get("nodes") or []
        else:
            row[f] = node[f]
    return row


def _graph(reader, query, slug, **more):
    """-> the `data` of a question; None when GitHub refused any part of it."""
    owner, _, name = slug.partition("/")
    pairs = [x for k, v in dict(more, o=owner, n=name).items() for x in ("-f", f"{k}={v}")]
    d, _ = reader.json("api", "graphql", "-f", f"query={query}", *pairs)
    return d.get("data") if isinstance(d, dict) and not d.get("errors") else None


def pulls(reader, args):
    """`gh pr list`: the open ones, or a search over all."""
    w = words(args, ("-R", "--state", "--limit", "--json", "--search"))
    fields = _fields((w or {}).get("--json"))
    if not fields or not w.get("-R") or (w.get("--state"), "--search" in w) not in (("open", False), ("all", True)):
        return None
    size = min(PAGE, int(w.get("--limit") or 30))
    if "--search" in w:
        q = f"query($q:String!){{found:search(type:ISSUE,query:$q,first:{size}){{pageInfo{{hasNextPage}}nodes{{... on PullRequest{{{fields}}}}}}}}}"
        d = _graph(reader, q, w["-R"], q=f"repo:{w['-R']} is:pr {w['--search']}")
    else:
        q = (f"query($o:String!,$n:String!){{repository(owner:$o,name:$n){{found:pullRequests(states:OPEN,first:{size},"
             f"orderBy:{{field:CREATED_AT,direction:DESC}}){{pageInfo{{hasNextPage}}nodes{{{fields}}}}}}}}}")
        d = (_graph(reader, q, w["-R"]) or {}).get("repository")
    found = (d or {}).get("found")
    if not found or found["pageInfo"]["hasNextPage"]:         # not read, or more than one page: gh reads the whole list
        return None
    return [_pull(n, w["--json"].split(",")) for n in found["nodes"]]


def pull(reader, args):
    """`gh pr view NUMBER`. A cut list of checks is no answer: gh reads them all."""
    w = words(args[1:], ("-R", "--json"))
    fields = _fields((w or {}).get("--json"))
    if not fields or not w.get("-R") or not str(args[0]).isdigit():
        return None
    q = f"query($o:String!,$n:String!){{repository(owner:$o,name:$n){{pullRequest(number:{int(args[0])}){{{fields}}}}}}}"
    node = ((_graph(reader, q, w["-R"]) or {}).get("repository") or {}).get("pullRequest")
    row = _pull(node, w["--json"].split(",")) if node else None
    return None if row and len(row.get("statusCheckRollup") or ()) >= PAGE else row


def runs(reader, args):
    """`gh run list` of at most RUNS_MAX runs, or of every run in one state when they are no more than that."""
    w = words(args, ("-R", "--limit", "--json", "--workflow", *RUN_WORDS))
    asked = [f for f in ((w or {}).get("--json") or "").split(",") if f]
    if not asked or not w.get("-R") or not set(asked) <= set(RUN):
        return None
    most = int(w.get("--limit") or 20)
    if most > RUNS_MAX and "--status" not in w:              # the runs in one state are few; all runs are thousands
        return None
    flow = w.get("--workflow", "")
    if flow and not re.fullmatch(r"[\w.-]+\.ya?ml", flow):
        return None                                          # a workflow's title: only gh knows its file
    more = "&".join([f"per_page={min(most, RUNS_MAX)}", "exclude_pull_requests=true",
                     *(f"{RUN_WORDS[k]}={v}" for k, v in w.items() if k in RUN_WORDS)])
    d, _ = reader.json("api", f"repos/{w['-R']}/actions/{f'workflows/{flow}/' if flow else ''}runs?{more}")
    rows = d.get("workflow_runs") if isinstance(d, dict) else None
    if rows is None or most > RUNS_MAX and d.get("total_count", most) > len(rows):       # not read, or a cut list
        return None
    return [{f: "" if r.get(RUN[f]) is None else r[RUN[f]] for f in asked} for r in rows]


def plain(reader, args):
    """`gh api PATH` with nothing else in the call."""
    if len(args) != 1 or not str(args[0]).startswith("repos/") or str(args[0]).endswith("/logs"):
        return None
    return reader.json("api", str(args[0]))[0]


KNOWN = {("pr", "list"): (pulls, 2), ("pr", "view"): (pull, 2), ("run", "list"): (runs, 2)}


def answer(args):
    """-> what `gh ARGS` would print, as JSON; None = ask gh."""
    how, skip = KNOWN.get(tuple(args[:2])) or ((plain, 1) if args[:1] == ("api",) else (None, 0))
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
    return ((d or {}).get("object") or {}).get("sha") or "" if isinstance(d, dict) else ""
