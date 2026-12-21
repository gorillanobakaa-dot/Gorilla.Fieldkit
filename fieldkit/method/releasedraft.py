"""The DRAFT release that GitHub's own release checks read their files from (G8.8, `ship gh-release TAG -- --draft-inputs`).

A project whose installers are built on the owner's computer hands them to GitHub in a draft: release-inputs.yml takes
them from there and checks every digest. Nobody but the owner sees a draft. This module makes it or fills it and NEVER
publishes: only `--candidate` does, after the installer proofs (releasecandidate.py). The same mandate and the same
one-release-per-batch window as a release are asked first, the mandate again before the first write.

    run(repo, tag, args, mandate, log) -> the result dict of `ship gh-release`
    fill(gh, tag, title, page, files, authorize) -> the draft's address; raises Refused

A second run is safe: a file already there with the same digest is kept, a rebuilt one is replaced, the page is updated."""
import argparse
import re
import subprocess
import tempfile
from pathlib import Path

from .releasecandidate import LOCAL_SUMS, SLUG, GitHub, Refused, _lf, file_digest


def check_files(files):
    """-> {name: (path, sha256)}. Every file exists, is not empty, and the local sums list exactly the others."""
    from ..build import relfiles
    got = {}
    for f in map(Path, files):
        if not f.is_file() or not f.stat().st_size:
            raise Refused(f"{f} is missing or empty")
        if f.name in got:
            raise Refused(f"two files are named {f.name}")
        got[f.name] = (f, file_digest(f))
    if not got:
        return got
    if LOCAL_SUMS not in got:
        raise Refused(f"{LOCAL_SUMS} must be among the files: GitHub checks every installer against it")
    sums = relfiles.parse_sums(got[LOCAL_SUMS][0].read_text(encoding="utf-8"))
    if sums != {name: sha for name, (_, sha) in got.items() if name != LOCAL_SUMS}:
        raise Refused(f"{LOCAL_SUMS} does not list exactly these files with their real digests")
    return got


def _draft(gh, tag):
    """The draft row of TAG, read again from GitHub; a published release is never written to."""
    row = gh.release(tag)
    if row is None:
        return None
    if not row["draft"]:
        raise Refused(f"{tag} is already published: nothing was changed")
    return gh.api(f"releases/{row['id']}")


def fill(gh, tag, title, page, files, authorize):
    got = check_files(files)
    notes = _lf(Path(page).read_bytes().decode("utf-8"))
    if not title.strip() or not notes:
        raise Refused("a title and a page are required")
    row = _draft(gh, tag)
    if row is None and not got:
        raise Refused("there is no draft yet: give its files")
    authorize()
    with tempfile.TemporaryDirectory(prefix="fieldkit-draft-") as folder:
        lf_page = Path(folder) / "page.md"
        lf_page.write_bytes(notes.encode("utf-8"))
        if row is None:
            gh.gh("release", "create", tag, "-R", gh.slug, "--draft", "--verify-tag", "--latest=false",
                  "--title", title, "--notes-file", str(lf_page))
            for _ in range(4):                     # GitHub lists a new draft a moment later
                row = _draft(gh, tag)
                if row is not None:
                    break
                gh.pause(2)
            if row is None:
                raise Refused("the new draft could not be confirmed; run the same command again")
        elif row["name"] != title or _lf(row.get("body")) != notes or row.get("tag_name") != tag:
            gh.api(f"releases/{row['id']}", "-X", "PATCH", "-f", f"tag_name={tag}", "-f", f"name={title}", "-F", f"body=@{lf_page}")
    online = {a["name"]: a.get("digest") for a in row["assets"] if a.get("state") == "uploaded"}
    for name, (path, sha) in got.items():
        if online.get(name) != f"sha256:{sha}":
            _draft(gh, tag)                        # still a draft, read just before each write
            gh.gh("release", "upload", tag, str(path), "-R", gh.slug, "--clobber")
    row = _draft(gh, tag)
    online = {a["name"]: a.get("digest") for a in row["assets"] if a.get("state") == "uploaded"}
    wrong = [name for name, (_, sha) in got.items() if online.get(name) != f"sha256:{sha}"]
    if row.get("tag_name") != tag:                 # G17.16: a lost tag falls back to untagged-*
        raise Refused(f"the draft's tag reads back as {row.get('tag_name')!r}, not {tag}")
    if wrong or row["name"] != title or _lf(row.get("body")) != notes:
        raise Refused(f"the draft does not hold what was sent: {', '.join(wrong) or 'title or page'}")
    return row["html_url"]


def run(repo, tag, args, mandate, log, github=GitHub, hotfix="", gate=None):
    from ..core import sync
    from . import releasegate
    ap = argparse.ArgumentParser(prog="--draft-inputs", add_help=False, exit_on_error=False, allow_abbrev=False)
    ap.add_argument("--title", required=True)
    ap.add_argument("--notes-file", required=True)
    ap.add_argument("files", nargs="*")
    try:
        a, unknown = ap.parse_known_args(list(args))
        slug = sync._slug(repo)
        if unknown or not SLUG.fullmatch(slug or "") or not re.fullmatch(r"v[0-9][a-zA-Z0-9.+-]*", tag):
            raise Refused("expected a GitHub repository, a version tag, --title T --notes-file PAGE and files")
    except (argparse.ArgumentError, SystemExit, RuntimeError, Refused) as exc:
        return {"ok": False, "state": "bad-input", "tag": tag, "error": str(exc) or "--title and --notes-file are required",
                "next": "fieldkit ship gh-release TAG -- --draft-inputs --title T --notes-file PAGE FILES"}
    seen = {}

    def authorize():
        verdict, why, path = mandate("release_tag", repo_path=repo, tag=tag, single_publisher=True)
        if verdict != "allow":
            raise Refused(why)
        seen.update(why=why, path=path)

    here = [p if p.is_absolute() else Path(repo) / p for p in map(Path, [a.notes_file, *a.files])]
    try:
        authorize()
        window = (gate or releasegate.guard)(slug, tag, hotfix, published_only=True)   # no draft that could not be published
        if not window["ok"]:
            return window
        url = fill(github(slug), tag, a.title, here[0], here[1:], authorize)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "state": "draft-refused", "tag": tag, "error": str(exc),
                "next": "fix what it names and run the same command again; nothing was published"}
    log(seen["path"], "draft", seen["why"], tag=tag, url=url)
    return {"ok": True, "state": "draft-ready", "tag": tag, "mandate": seen["why"], "next": url}
