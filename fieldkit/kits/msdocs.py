#!/usr/bin/env python3
"""
Combined Microsoft docs updater.

Two fetch strategies, used together:

1) REPO SOURCES (fast, comprehensive): clone specific MicrosoftDocs GitHub
   repos wholesale and extract their .md/.yml source files. Each repo's
   default branch and latest commit SHA are checked via the GitHub API, so
   a repo is only re-downloaded when it actually has new commits (or when
   --force is passed). This is the primary path for broad topic coverage
   (security, deployment, configuration, privacy, client-management,
   services/sc.exe, drivers, Copilot).

2) TOC / SINGLE-PAGE SOURCES (targeted, per-file staleness): fetch a single
   Microsoft Learn page or walk a toc.json tree, one markdown page at a
   time, using the ?accept=text/markdown content-negotiation trick. Each
   page gets a .meta.json sidecar (ETag / Last-Modified / content hash) so
   re-runs skip unchanged pages and only overwrite ones that actually
   changed. Use this for one-off URLs not covered by a repo above.

Usage:
    python combined_ms_docs.py                  # say what would be fetched and how much; fetches nothing
    python combined_ms_docs.py --all            # fetch all default repos + toc sources
    python combined_ms_docs.py --repos-only      # only the repo clones
    python combined_ms_docs.py --toc-only        # only the toc/page sources
    python combined_ms_docs.py <url>             # single Learn page or toc.json URL
    python combined_ms_docs.py --force           # ignore all staleness checks, refetch everything
"""

import urllib.request
import urllib.error
import urllib.parse
import json
import os
import time
import hashlib
import argparse
import zipfile
import io
from pathlib import Path

DOCS_ROOT = Path(os.environ.get("MSDOCS_ROOT") or "~/msdocs/docs").expanduser()
LOG_FILE = DOCS_ROOT / "scraper.log"
META_SUFFIX = ".meta.json"
REPO_META_NAME = ".repo_meta.json"
UA = {'User-Agent': 'Mozilla/5.0'}

# Repos chosen to cover: security/hardening, Windows Update policy, GUI/
# configuration, privacy/telemetry (bundled-app behavior), services + sc.exe
# (dependency / "blast radius" reference), drivers, and Copilot.
DEFAULT_REPOS = [
    ("MicrosoftDocs", "windowsserverdocs"),    # services, sc.exe reference, server administration, registry-touching how-tos
    ("MicrosoftDocs", "windows-driver-docs"),  # drivers
    ("MicrosoftDocs", "m365copilot-docs"),     # Copilot (best available public repo; admin-facing Copilot docs are less centralized)
]

# windows-itpro-docs (security/deployment/configuration/privacy/client-management)
# is currently returning 404 on GitHub - repo access issue on Microsoft's end,
# unrelated to this script. The live Learn pages still work fine, so that
# content is covered here instead via direct TOC crawls.
DEFAULT_TOC_SOURCES = [
    "https://learn.microsoft.com/en-us/copilot/toc.json",
    "https://learn.microsoft.com/en-us/windows/security/toc.json",
    "https://learn.microsoft.com/en-us/windows/deployment/toc.json",
    "https://learn.microsoft.com/en-us/windows/configuration/toc.json",
    "https://learn.microsoft.com/en-us/windows/privacy/toc.json",
    "https://learn.microsoft.com/en-us/windows/client-management/toc.json",
    "https://learn.microsoft.com/en-us/windows/whats-new/toc.json",
]


def log(msg):
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line)
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass  # logging failures shouldn't crash the run


# ---------------------------------------------------------------------------
# Per-page staleness engine (TOC / single-page path)
# ---------------------------------------------------------------------------

def meta_path_for(local_path: Path) -> Path:
    return local_path.parent / (local_path.name + META_SUFFIX)


def load_meta(local_path: Path) -> dict:
    mp = meta_path_for(local_path)
    if mp.exists():
        try:
            return json.loads(mp.read_text(encoding='utf-8'))
        except Exception:
            return {}
    return {}


def save_meta(local_path: Path, meta: dict):
    meta_path_for(local_path).write_text(json.dumps(meta, indent=2), encoding='utf-8')


def download_markdown(url, force=False):
    parsed = urllib.parse.urlparse(url)
    path_parts = [p for p in parsed.path.split('/') if p]

    if path_parts and '-' in path_parts[0] and len(path_parts[0]) == 5:
        path_parts = path_parts[1:]  # strip locale, e.g. en-us

    if not path_parts:
        log(f"[-] Invalid or root URL, skipping: {url}")
        return

    local_path = DOCS_ROOT.joinpath(*path_parts).with_suffix('.md')
    exists = local_path.exists()
    meta = load_meta(local_path) if exists else {}

    separator = '&' if '?' in url else '?'
    md_url = f"{url.split('#')[0]}{separator}accept=text/markdown"
    headers = dict(UA)

    if exists and not force:
        if meta.get('etag'):
            headers['If-None-Match'] = meta['etag']
        if meta.get('last_modified'):
            headers['If-Modified-Since'] = meta['last_modified']

    log(f"[FETCH] {url} -> {local_path}")
    req = urllib.request.Request(md_url, headers=headers)

    try:
        with urllib.request.urlopen(req, timeout=120) as response:  # waiter: 120 s without one byte, not a limit on the download
            content = response.read().decode('utf-8')
            etag = response.headers.get('ETag')
            last_modified = response.headers.get('Last-Modified')
    except urllib.error.HTTPError as e:
        if e.code == 304:
            log(f"[UP-TO-DATE] {local_path}")
            return
        log(f"[ERROR] HTTP {e.code} for {url}")
        return
    except Exception as e:
        log(f"[ERROR] Failed to fetch {url}: {e}")
        return

    new_hash = hashlib.sha256(content.encode('utf-8')).hexdigest()

    if exists and not force and meta.get('content_hash') == new_hash:
        log(f"[UNCHANGED] {local_path}")
        meta.update({'etag': etag, 'last_modified': last_modified, 'content_hash': new_hash,
                      'source_url': url, 'checked_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())})
        save_meta(local_path, meta)
        return

    if exists and not force:
        log(f"[STALE] {local_path} updated.")

    local_path.parent.mkdir(parents=True, exist_ok=True)
    with open(local_path, 'w', encoding='utf-8') as f:
        f.write(content)

    save_meta(local_path, {'etag': etag, 'last_modified': last_modified, 'content_hash': new_hash,
                            'source_url': url, 'checked_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())})
    log(f"[OK] Saved {len(content)} bytes.")
    time.sleep(0.3)


def parse_toc(url, force=False):
    log(f"[*] Fetching TOC: {url}")
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=120) as response:  # waiter: 120 s without one byte, not a limit on the download
            toc_data = json.loads(response.read().decode('utf-8'))
    except Exception as e:
        log(f"[ERROR] Failed to fetch TOC {url}: {e}")
        return
    base_url = url.rsplit('/', 1)[0]

    def extract_hrefs(nodes):
        for node in nodes:
            href = node.get('href')
            if href:
                full_url = href if href.startswith('http') else f"{base_url}/{href.lstrip('/')}"
                full_url = full_url.split('#')[0].split('?')[0]
                download_markdown(full_url, force)
            if 'items' in node:
                extract_hrefs(node['items'])
            if 'children' in node:
                extract_hrefs(node['children'])

    extract_hrefs(toc_data.get('items', [toc_data]))


# ---------------------------------------------------------------------------
# Repo-clone engine (bulk path)
# ---------------------------------------------------------------------------

def gh_api(path):
    req = urllib.request.Request(f"https://api.github.com{path}",
                                  headers={**UA, 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(req, timeout=120) as response:  # waiter: 120 s without one byte, not a limit on the download
        return json.loads(response.read().decode('utf-8'))



# Some MicrosoftDocs repos don't use 'main' as their default branch. Add
# entries here as they come up, to skip the API guess and go straight there.
BRANCH_OVERRIDES = {}
# If neither an override nor the GitHub API tells us the branch, try these
# in order until one actually has content.
CANDIDATE_BRANCHES = ["main", "public", "master", "live", "docs"]


def get_default_branch(org, repo):
    try:
        return gh_api(f"/repos/{org}/{repo}").get('default_branch')
    except Exception as e:
        log(f"[WARN] Couldn't look up default branch for {org}/{repo} via API: {e}")
        return None


def get_head_sha(org, repo, branch):
    if not branch:
        return None
    try:
        return gh_api(f"/repos/{org}/{repo}/commits/{branch}").get('sha')
    except Exception as e:
        log(f"[WARN] Couldn't check latest commit for {org}/{repo}@{branch}: {e}")
        return None


def try_download_zip(org, repo, branch):
    """Attempt the archive zip for one branch. Returns bytes on success,
    None if that specific branch doesn't exist (404), or raises for other
    errors (network issues, 5xx) so those aren't mistaken for a bad guess."""
    zip_url = f"https://github.com/{org}/{repo}/archive/refs/heads/{branch}.zip"
    req = urllib.request.Request(zip_url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=120) as response:  # waiter: 120 s without one byte, not a limit on the download
            return response.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def fetch_github_repo(org, repo, force=False):
    repo_root = DOCS_ROOT / repo
    repo_meta_path = repo_root / REPO_META_NAME

    branch = BRANCH_OVERRIDES.get(repo) or get_default_branch(org, repo)
    head_sha = get_head_sha(org, repo, branch)

    if repo_root.exists() and not force and head_sha:
        try:
            prev = json.loads(repo_meta_path.read_text(encoding='utf-8'))
            if prev.get('sha') == head_sha:
                log(f"[UP-TO-DATE] {org}/{repo} (no new commits on {branch})")
                return
        except Exception:
            pass  # no valid prior meta, fall through and fetch

    candidates = [branch] if branch else []
    candidates += [b for b in CANDIDATE_BRANCHES if b not in candidates]

    zip_data, used_branch = None, None
    for candidate in candidates:
        log(f"[FETCH] {org}/{repo}@{candidate} -> {repo_root}")
        try:
            zip_data = try_download_zip(org, repo, candidate)
        except Exception as e:
            log(f"[ERROR] Failed to download {org}/{repo}@{candidate}: {e}")
            continue
        if zip_data is not None:
            used_branch = candidate
            break
        log(f"[WARN] Branch '{candidate}' doesn't exist for {org}/{repo}, trying next guess.")

    if zip_data is None:
        log(f"[ERROR] Couldn't find a working branch for {org}/{repo}. Tried: {candidates}")
        return

    if used_branch != branch:
        head_sha = get_head_sha(org, repo, used_branch)

    extracted = 0
    try:
        with zipfile.ZipFile(io.BytesIO(zip_data)) as z:
            for info in z.infolist():
                if info.filename.endswith(('.md', '.yml')):
                    parts = info.filename.split('/', 1)  # drop the "<repo>-<branch>/" wrapper folder
                    if len(parts) == 2:
                        target = repo_root / parts[1]
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with open(target, 'wb') as f:
                            f.write(z.read(info.filename))
                        extracted += 1
    except zipfile.BadZipFile as e:
        log(f"[ERROR] Bad zip for {org}/{repo}: {e}")
        return

    repo_root.mkdir(parents=True, exist_ok=True)
    repo_meta_path.write_text(
        json.dumps({'sha': head_sha, 'branch': used_branch,
                    'checked_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}, indent=2),
        encoding='utf-8')
    log(f"[OK] {org}/{repo}@{used_branch}: extracted {extracted} files.")


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Update Microsoft Knowledge offline docs.")
    parser.add_argument("url", nargs="?", help="A single Microsoft Learn page or toc.json URL (ad-hoc mode).")
    parser.add_argument("--all", action="store_true", help="Fetch everything: up to 1.6 GB.")
    parser.add_argument("--force", action="store_true", help="Ignore staleness checks and refetch everything.")
    parser.add_argument("--repos-only", action="store_true", help="Only run the repo-clone sources.")
    parser.add_argument("--toc-only", action="store_true", help="Only run the toc/page sources.")
    args = parser.parse_args()

    if not (args.url or args.all or args.force or args.repos_only or args.toc_only):     # the word alone downloads nothing
        print(f"This keeps a copy of Microsoft's help pages on this computer, to read without internet.\n"
              f"Nothing was downloaded. The full copy is large: up to 1.6 GB, into {DOCS_ROOT}\n"
              "NEXT: fk ms-docs --all            get everything (it can take a long time)\n"
              "      fk ms-docs https://...      get one page")
        raise SystemExit(0)

    DOCS_ROOT.mkdir(parents=True, exist_ok=True)

    if args.url:
        # Ad-hoc single target, same behavior as before.
        if args.url.endswith('toc.json'):
            parse_toc(args.url, args.force)
        else:
            download_markdown(args.url, args.force)
    else:
        if not args.toc_only:
            for org, repo in DEFAULT_REPOS:
                fetch_github_repo(org, repo, args.force)
        if not args.repos_only:
            for toc_url in DEFAULT_TOC_SOURCES:
                parse_toc(toc_url, args.force)

    log("Run complete.")
