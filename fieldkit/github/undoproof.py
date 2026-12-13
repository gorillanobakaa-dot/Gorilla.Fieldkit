"""Undo a change Fieldkit itself made to a GitHub ruleset, PROVEN from Fieldkit's own records (P59, owner 2026-12-13 04:28).

2026-12-13 01:06: `fieldkit github` apply copied every main check, shards included, into the required checks; no pull request
reports a shard, so every merge waited for the owner at 04:00. The restore was refused as "removing a protection". This module
is the proof that a restore is an UNDO, not a removal: engine._put_ruleset keeps, for each ruleset change, the full before and
after body in state/github/standing-log.jsonl (kind ruleset-change) and the before-body as a snapshot file.

A restore is proven only when ALL hold (else it is the owner's, fail closed):
  1. the log has a ruleset-change row for this repository with this snapshot file, and no LATER row for that ruleset;
  2. before and after differ ONLY in the required-status-checks list (never the name, target, enforcement, bypass actors,
     deletion, force-push, pull-request, secret or any other rule);
  3. github-blocking-check: the restore only DROPS checks, and every dropped check was reported by none of the pull requests
     read at that time (pr_ran_counts), over at least MIN_PRS of them: it could only block forever.

    fieldkit github restore SNAPSHOT --repo OWNER/NAME     put the before-body back (refuses unless proven; logged with undo)
"""
import json

MIN_PRS = 5
CLASSES = ("undo-own-change", "github-blocking-check")


def read_log(path=None):
    """-> every row of standing-log.jsonl (unreadable lines skipped)."""
    from . import standing
    f = path or (standing.folder() / "standing-log.jsonl")
    try:
        lines = f.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    rows = []
    for ln in lines:
        try:
            rows.append(json.loads(ln))
        except ValueError:
            pass
    return rows


def checks_of(body):
    """-> the sorted required check names of a ruleset body."""
    out = set()
    for r in (body or {}).get("rules") or []:
        if r.get("type") == "required_status_checks":
            out |= {c.get("context") for c in (r.get("parameters") or {}).get("required_status_checks", []) if c.get("context")}
    return sorted(out)


def _rest(body):
    """The body without its required-status-checks list (its other parameters stay: strictness is a setting too)."""
    b = json.loads(json.dumps(body or {}))
    keep = []
    for r in b.get("rules") or []:
        if r.get("type") == "required_status_checks":
            r = dict(r, parameters={k: v for k, v in (r.get("parameters") or {}).items() if k != "required_status_checks"})
        keep.append(r)
    b["rules"] = sorted(keep, key=lambda r: json.dumps(r, sort_keys=True))
    return b


def prove(cls, repo, snapshot, rows=None):
    """-> (ok, evidence, row): is restoring `snapshot` of `repo` an undo of Fieldkit's own change, in class `cls`?"""
    if cls not in CLASSES:
        return False, f"unknown class {cls!r}", None
    if not repo or not snapshot:
        return False, "the item names no repository and snapshot (fieldkit inbox add --item-repo R --snapshot FILE)", None
    rows = read_log() if rows is None else rows
    changes = [r for r in rows if r.get("kind") == "ruleset-change" and r.get("repo") == repo]
    hit = [r for r in changes if r.get("snapshot") == snapshot]
    if not hit:
        return False, f"no record of a Fieldkit change with snapshot {snapshot} on {repo}", None
    row = hit[-1]
    later = [r for r in changes if r.get("ruleset_id") == row.get("ruleset_id") and r.get("at", "") > row.get("at", "")]
    if later:
        return False, f"a later Fieldkit change ({later[0].get('at')}) of the same ruleset exists: undo that one first", row
    before, after = row.get("before"), row.get("after")
    if not isinstance(before, dict) or not isinstance(after, dict):
        return False, "the record has no full before/after body", row
    if _rest(before) != _rest(after):
        return False, "the change touched more than the required-checks list: it is the owner's to undo", row
    b, a = set(checks_of(before)), set(checks_of(after))
    if b == a:
        return False, "the change did not alter the required checks: nothing to undo", row
    if cls == "github-blocking-check":
        if not b <= a:
            return False, "the change also REMOVED a check: restoring would re-add it, not only drop", row
        counts, sampled = row.get("pr_ran_counts") or {}, row.get("pr_sampled")
        if not isinstance(sampled, int) or sampled < MIN_PRS:
            return False, f"too few pull requests were read at the time ({sampled}); need {MIN_PRS}", row
        seen = [n for n in sorted(a - b) if counts.get(n, 0) > 0]
        if seen:
            return False, f"{', '.join(seen)} WAS reported by pull requests: not a blocking check", row
        return True, (f"{', '.join(sorted(a - b))} was added by Fieldkit at {row.get('at')} and none of the {sampled} pull "
                      f"requests read then reported it: it could only block forever"), row
    return True, (f"Fieldkit changed only the required checks of ruleset {row.get('ruleset_id')} at {row.get('at')}; "
                  f"restoring snapshot {snapshot} puts back the version before"), row


def restore(repo, snapshot, cls="undo-own-change", rows=None, put=None, out=print):
    """Put the before-body back when proven. -> 0 done, 3 refused."""
    ok, ev, row = prove(cls, repo, snapshot, rows)
    if not ok:
        out(f"REFUSED: {ev}")
        return 3
    from . import engine
    st = {"repo": repo, "pr_sampled": row.get("pr_sampled"), "pr_ran_counts": row.get("pr_ran_counts")}
    cur = {"id": row["ruleset_id"], **row["after"]}
    (put or engine._put_ruleset)(st, cur, row["before"], "restore " + snapshot)
    out(f"RESTORED {repo} ruleset {row['ruleset_id']} to {snapshot}: {ev}")
    return 0
