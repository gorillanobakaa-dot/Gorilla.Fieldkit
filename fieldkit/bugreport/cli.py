"""fk bug.report: one verb per step of reporting a bug or asking for a feature upstream. Each verb prints NEXT:."""
from fieldkit import asking
import argparse
import json
import os
import sys
from pathlib import Path

from . import core


def _p(prog):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__)
    sub = ap.add_subparsers(dest="verb")
    n = sub.add_parser("new", help="start a draft folder from a profile (opens nothing)")
    n.add_argument("profile", help="one of: " + ", ".join(core.profiles()))
    n.add_argument("title")
    n.add_argument("--folder", help="default: ./bug-<words of the title>")
    n.add_argument("--repo", help="OWNER/REPO (github-generic)")
    for v, h in [("dupes", "search the tracker for similar reports"), ("check", "readability, privacy and size check"),
                 ("file", "create the issue (needs your yes)"), ("pictures", "guide the picture upload, then map the assets"),
                 ("fold", "fold your own comments into the body and delete them (needs your yes)"),
                 ("status", "url, state, labels, comment count, every picture answering 200")]:
        s = sub.add_parser(v, help=h)
        s.add_argument("folder", nargs="?" if v == "status" else None, default=None)
        if v == "pictures":
            s.add_argument("--readback", action="store_true", help="after dragging the files in: read the asset links back")
    a = sub.add_parser("add", help="merge FILE into the body (one post, backup first, needs your yes)")
    a.add_argument("folder")
    a.add_argument("file")
    sd = sub.add_parser("send", help="send what waits in outbox.json, in order (asks your yes per public post)")
    sd.add_argument("folder", nargs="?")
    ap.add_argument("--json", action="store_true")
    return ap


def _show(d, as_json):
    if as_json:
        print(json.dumps(d, indent=2))


def main(argv=None, prog="fk bug.report"):
    ap = _p(prog)
    a, rest = ap.parse_known_args(argv)
    as_json = a.json or "--json" in rest
    try:
        if a.verb is None:
            return _walk()
        return _run(a, as_json)
    except core.Offline as e:
        return _offline(a, e)
    except core.Refused as e:
        print(f"REFUSED: {e}")
        return 2
    except FileNotFoundError as e:
        print(f"REFUSED: {e}")
        return 2


def _c(text, code):
    """Colour helps but nothing depends on it: none on NO_COLOR, a pipe or a dumb terminal."""
    if os.environ.get("NO_COLOR") is not None or not sys.stdout.isatty() or os.environ.get("TERM") == "dumb":
        return text
    return f"\033[{code}m{text}\033[0m"

def _walk():
    folder = core.walk(asking.read, print)
    print(f"{_c('DRAFT', 1)}: {folder}/title.txt and {folder}/body.md (open body.md and finish any line that still says TODO)")
    print(f"NEXT: {core.next_step('new', folder)}")
    return 0

def _offline(a, e):
    if a.verb in ("file", "add", "fold"):
        if a.verb == "add" and not Path(a.file).is_file():
            print(f"REFUSED: {a.file} is not a file")
            return 2
        core.queue(a.folder, a.verb, getattr(a, "file", None))
        print(f"{_c('SAVED', 1)}: no network; this step is kept in {Path(a.folder) / 'outbox.json'} and goes out when you are online.")
        print("NEXT: fk bug.report send " + a.folder)
        return 0
    if a.verb == "dupes":
        print("SKIPPED: no network, the duplicate search could not run. It runs again before sending.")
        print(f"NEXT: fk bug.report check {a.folder}")
        return 0
    print(f"OFFLINE: {e}")
    print("NEXT: fk bug.report send  (when you are online)")
    return 0

def _status_all():
    rows = core.waiting(".")
    for f, ops in rows:
        print(f"WAITING: {f}: {', '.join(ops)}")
    if not rows:
        print("Nothing is waiting to be sent.")
    print("NEXT: " + ("fk bug.report send" if rows else "fk bug.report"))
    return 0

def _send(a, as_json):
    folders = [a.folder] if a.folder else [f for f, _ in core.waiting(".")]
    if not folders:
        print("Nothing is waiting to be sent.")
        print("NEXT: fk bug.report")
        return 0
    rc = 0
    for f in folders:
        r = core.send(f)
        _show(r, as_json)
        for it in r["sent"]:
            print(f"SENT: {f}: {it['op']}")
        if r["offline"]:
            print(f"OFFLINE: {f}: {len(r['waiting'])} step(s) still waiting")
            rc = 3
    print("NEXT: " + ("fk bug.report send  (when you are online)" if rc else f"fk bug.report status {folders[0]}"))
    return rc

def _run(a, as_json):
    v, nxt = a.verb, core.next_step
    if v == "send":
        return _send(a, as_json)
    if v == "status" and a.folder is None:
        return _status_all()
    if v in ("add", "fold") and core.outbox(a.folder):
        raise core.Offline("an earlier step is still waiting in the outbox; this one goes after it, in order")
    if v == "new":
        folder = a.folder or "bug-" + "-".join(core.slug(a.title) or ["draft"])
        core.new(a.profile, a.title, folder, a.repo)
        print(f"DRAFT: {folder}/title.txt and {folder}/body.md (replace every TODO with your own words)")
        print(f"NEXT: {nxt('new', folder)}")
        return 0
    if v == "dupes":
        d = core.dupes(a.folder)
        _show(d, as_json)
        if not as_json:
            if d["kind"] == "web":
                print(f"SEARCH in your browser: {d['url']}")
            for i in d["found"]:
                print(f"  #{i['number']} [{i['state']}] {i['title']}  {i['url']}")
            if d["kind"] == "github" and not d["found"]:
                print("No similar report found.")
            print("If one fits, write it on the Related line of body.md.")
        print(f"NEXT: {nxt('dupes', a.folder)}")
        return 0
    if v == "check":
        bad = core.check(a.folder)
        _show({"problems": bad}, as_json)
        if bad:
            for b in bad:
                print(f"FIX: {b}")
            return 3
        print("PASS: the draft is ready")
        print(f"NEXT: {nxt('check', a.folder)}")
        return 0
    if v == "file":
        r = core.file_issue(a.folder)
        if r.get("web"):
            print(r["steps"])
            print(f"NEXT: fk bug.report status {a.folder}")
            return 0
        _show(r, as_json)
        print(f"FILED: {r['url']}")
        print(f"NEXT: {nxt('file', a.folder)}")
        return 0
    if v == "pictures":
        r = core.pictures(a.folder, a.readback)
        _show(r, as_json)
        if a.readback:
            for k, u in r["mapped"].items():
                print(f"MAPPED: {k} -> {u}")
            for m in r["missing"]:
                print(f"NOT FOUND ONLINE: {m}")
            print("NEXT: " + (f"fk bug.report add {a.folder} body.md" if not r["missing"] else f"fk bug.report pictures {a.folder}"))
        else:
            print(f"OPENED: {r['url']}")
            print("DRAG these files into a comment box on that page, then press Comment (GitHub offers no other way):")
            for f in r["files"]:
                print(f"  {Path(a.folder) / f}")
            print(f"NEXT: {nxt('pictures', a.folder)}")
        return 0
    if v == "add":
        r = core.add(a.folder, a.file)
        return _verified(r, "add", a.folder, as_json)
    if v == "fold":
        r = core.fold(a.folder)
        return _verified(r, "fold", a.folder, as_json)
    r = core.status(a.folder)
    _show(r, as_json)
    if not as_json:
        print(f"{r['stage'].upper()}: {r['title']}")
        if r.get("url"):
            print(f"URL: {r['url']}")
        rem = r.get("remote")
        if rem:
            print(f"STATE: {rem['state']}  comments: {rem['comments']}  labels: {', '.join(rem['labels']) or 'none'}")
            print(f"SUMMARY FIRST: {'yes' if rem['summary_first'] else 'NO'}")
            for u, c in rem["images"].items():
                print(f"  picture {c}: {u}")
    for op in core.outbox(a.folder):
        print(f"WAITING: {op['op']} (goes out with: fk bug.report send {a.folder})")
    ok = not r.get("remote") or r["remote"]["ok"]
    print(f"NEXT: {nxt('status', a.folder)}")
    return 0 if ok else 3


def _verified(r, step, folder, as_json):
    _show(r, as_json)
    print(f"{'PASS' if r['ok'] else 'FAIL'}: {r['url']}  comments: {r['comments']}  summary first: {r['summary_first']}  "
          f"pictures answering 200: {sum(1 for c in r['images'].values() if c == 200)}/{len(r['images'])}")
    print(f"NEXT: {core.next_step(step, folder)}")
    return 0 if r["ok"] else 3


if __name__ == "__main__":
    sys.exit(main())
