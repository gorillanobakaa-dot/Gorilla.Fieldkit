"""fk bug: one verb per step of reporting a bug or asking for a feature upstream. Each verb prints NEXT:."""
import argparse
import json
import sys
from pathlib import Path

from . import core


def _p(prog):
    ap = argparse.ArgumentParser(prog=prog, description=__doc__)
    sub = ap.add_subparsers(dest="verb", required=True)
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
        s.add_argument("folder")
        if v == "pictures":
            s.add_argument("--readback", action="store_true", help="after dragging the files in: read the asset links back")
    a = sub.add_parser("add", help="merge FILE into the body (one post, backup first, needs your yes)")
    a.add_argument("folder")
    a.add_argument("file")
    ap.add_argument("--json", action="store_true")
    return ap


def _show(d, as_json):
    if as_json:
        print(json.dumps(d, indent=2))


def main(argv=None, prog="fk bug"):
    ap = _p(prog)
    a, rest = ap.parse_known_args(argv)
    as_json = a.json or "--json" in rest
    try:
        return _run(a, as_json)
    except core.Refused as e:
        print(f"REFUSED: {e}")
        return 2
    except FileNotFoundError as e:
        print(f"REFUSED: {e}")
        return 2


def _run(a, as_json):
    v, nxt = a.verb, core.next_step
    if v == "new":
        folder = a.folder or "bug-" + "-".join(core.words(a.title)[:4] or ["draft"])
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
            print(f"NEXT: fk bug status {a.folder}")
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
            print("NEXT: " + (f"fk bug add {a.folder} body.md" if not r["missing"] else f"fk bug pictures {a.folder}"))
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
