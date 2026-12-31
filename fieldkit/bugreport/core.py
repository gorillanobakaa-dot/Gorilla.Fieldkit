"""The steps of `fk bug.report`. Every step reads and writes one draft folder, so a stop halfway resumes with `fk bug.report status`.

Seams for tests: run_gh (the user's own gh), ask_yes (the user's yes), http_status, head_bytes, open_url.
Nothing here sends data anywhere except the user's own gh session and the image URLs the user's issue already holds."""
from fieldkit import asking
import json
import os
import re
import struct
import subprocess
import sys
import urllib.request
import webbrowser
from pathlib import Path


from .. import proc as fkproc
from fieldkit.core.settings import load_yaml

PROFILES = Path(__file__).parent / "profiles"
ASSET = re.compile(r"https://github\.com/user-attachments/assets/[0-9a-fA-F-]+")
IMG_MD = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
IMG_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")
TAIL_MARK = "\n---\n"          # what follows a line of three dashes is the author's own words: it stays last


class Refused(Exception):
    """A step the tool will not take; the message is the one plain line shown."""


class Offline(Refused):
    """gh could not reach the network: the step is saved in outbox.json and goes out with `send`."""


NET_WORDS = ("could not resolve host", "dial tcp", "timeout", "timed out", "connection refused", "no such host",
             "network is unreachable", "tls handshake", "error connecting", "unable to connect", "eof")


# ---- seams -------------------------------------------------------------------------------------------------

def run_gh(args, text=None):
    try:
        p = fkproc.run(["gh", *args], input=text, capture_output=True, text=True, encoding="utf-8", timeout=600)  # waiter: the step is saved and sent again
    except subprocess.TimeoutExpired:
        raise Offline("no network: GitHub did not answer for 10 minutes") from None
    if p.returncode:
        low = ((p.stderr or "") + (p.stdout or "")).lower()
        if any(w in low for w in NET_WORDS):
            raise Offline(f"no network: gh said: {low.strip()[:120]}")
        raise Refused(f"gh {' '.join(args[:3])} failed: {(p.stderr or p.stdout).strip()[:300]}")
    return p.stdout


def ask_yes(question):
    """The user's own yes. No flag and no environment variable answers for the user."""
    if not (sys.stdin and sys.stdin.isatty()):
        raise Refused("this step is public and needs your own yes at a terminal: run the same command yourself")
    return asking.yes(f"{question} [y/n] ", words=("y", "yes"))


def http_status(url):
    req = urllib.request.Request(url, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return 0


def head_bytes(url, n=64):
    req = urllib.request.Request(url, headers={"Range": f"bytes=0-{n - 1}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(n)


def open_url(url):
    webbrowser.open(url)


# ---- profiles and draft folder -----------------------------------------------------------------------------

def profiles():
    return sorted(p.stem for p in PROFILES.glob("*.yaml"))


def load_profile(name):
    f = PROFILES / f"{name}.yaml"
    if not f.is_file():
        raise Refused(f"no profile '{name}'; choose one of: {', '.join(profiles())}")
    return load_yaml(f.read_text(encoding="utf-8"))


def _state_file(folder):
    return Path(folder) / "state.json"


def load_state(folder):
    f = _state_file(folder)
    if not f.is_file():
        raise Refused(f"{folder} is not a draft folder (no state.json): start one with `fk bug.report new PROFILE \"TITLE\"`")
    return json.loads(f.read_text(encoding="utf-8"))


def save_state(folder, st):
    _state_file(folder).write_text(json.dumps(st, indent=2, sort_keys=True), encoding="utf-8")


def _repo(st):
    if not st.get("repo"):
        raise Refused("this draft has no GitHub repository: it is not on GitHub, or make a new one with --repo OWNER/REPO")
    return st["repo"]


def new(profile, title, folder, repo=None):
    prof = load_profile(profile)
    folder = Path(folder)
    if (folder / "state.json").exists():
        raise Refused(f"{folder} already holds a draft; resume it with `fk bug.report status {folder}`")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "title.txt").write_text(title.strip() + "\n", encoding="utf-8")
    (folder / "body.md").write_text(prof["template"], encoding="utf-8")
    repo = repo or prof["tracker"].get("repo") or ""
    if prof["tracker"]["kind"] == "github" and not repo:
        raise Refused("this profile needs the repository: add --repo OWNER/REPO")
    save_state(folder, {"profile": profile, "repo": repo, "number": None, "url": None, "assets": {}, "backups": [],
                        "picture_method": None})
    return folder


def _title(folder):
    return (Path(folder) / "title.txt").read_text(encoding="utf-8").strip()


def _body(folder):
    return (Path(folder) / "body.md").read_text(encoding="utf-8")


def slug(title):
    """The folder name words: every word of the title but the filler, so 'lost' stays."""
    return [w for w in re.findall(r"[A-Za-z0-9]+", title.lower()) if w not in {"the", "a", "an", "of", "to", "in", "on", "for", "and"}][:4]


def words(title):
    stop = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "is", "it", "add", "lost", "right", "with"}
    ws = [w for w in re.findall(r"[A-Za-z0-9]+", title.lower()) if w not in stop and len(w) > 2]
    return ws[:6]


# ---- dupes -------------------------------------------------------------------------------------------------

def dupes(folder):
    st = load_state(folder)
    prof = load_profile(st["profile"])
    ws = words(_title(folder))
    if prof["dupes"]["kind"] == "web":
        return {"kind": "web", "url": prof["dupes"]["url"].format(words="+".join(ws)), "found": []}
    out = run_gh(["issue", "list", "--repo", _repo(st), "--state", "all", "--search", " ".join(ws),
                  "--json", "number,title,url,state", "--limit", "10"])
    st["dupes_done"] = True
    save_state(folder, st)
    return {"kind": "github", "found": json.loads(out or "[]"), "words": ws}


# ---- check -------------------------------------------------------------------------------------------------

def png_size(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 24:
        return None
    return struct.unpack(">II", data[16:24])


def check(folder):
    """Returns a list of plain problems; an empty list is a pass."""
    from ..core import privacy
    st = load_state(folder)
    prof = load_profile(st["profile"])
    folder = Path(folder)
    title, body = _title(folder), _body(folder)
    bad = []
    if not title:
        bad.append("title.txt is empty")
    if "TODO" in body or "TODO" in title:
        bad.append("TODO is still in the draft: replace each TODO with your own words")
    lines = [l for l in body.splitlines() if l.strip()]
    if not lines or lines[0].lstrip().startswith("#") or len(lines[0]) > 400:
        bad.append("the first line must be a one-line summary (not a heading, at most 400 characters)")
    low = body.lower()
    for sec in prof["sections"]:
        if sec.lower() not in low:
            bad.append(f"section missing: {sec}")
    if len(body) > prof["max_body_chars"]:
        bad.append(f"body is {len(body)} characters; this tracker takes {prof['max_body_chars']}")
    if prof.get("plain_text"):
        if re.search(r"<[a-zA-Z/][^>]*>", body):
            bad.append("this tracker takes plain text: remove the HTML tags")
        if IMG_MD.search(body):
            bad.append("this tracker takes no pictures: remove the image lines")
        long_ = [i for i, l in enumerate(body.splitlines(), 1) if len(l) > prof.get("max_line", 72)]
        if long_:
            bad.append(f"lines longer than {prof.get('max_line', 72)} characters: {long_[:5]}")
    for alt, ref in IMG_MD.findall(body):
        if ref.startswith("http"):
            continue
        if not prof["images"]:
            bad.append(f"picture {ref}: this tracker takes no pictures")
        elif not (folder / ref).is_file():
            bad.append(f"picture file missing: {ref}")
    for kind_text in (title, body):
        for f in privacy.scan_text(kind_text, privacy.private_terms()):
            bad.append(f"private or secret text (line {f.get('line')}, {f.get('kind')}): remove it, then check again")
    return bad


def _must_pass(folder):
    bad = check(folder)
    if bad:
        raise Refused("the draft does not pass `fk bug.report check`: " + "; ".join(bad[:4]))


# ---- file --------------------------------------------------------------------------------------------------

def file_issue(folder):
    st = load_state(folder)
    prof = load_profile(st["profile"])
    if prof["tracker"]["kind"] != "github":
        return {"web": True, "steps": prof["how_to_file"].replace("FOLDER", str(folder))}
    if st.get("number"):
        raise Refused(f"already filed as #{st['number']}: {st['url']}; change it with `fk bug.report add`")
    _must_pass(folder)
    # Local picture lines cannot work in a post: they are placed after the pictures step.
    body = IMG_MD.sub(lambda m: m.group(0) if m.group(2).startswith("http") else f"*(picture: {m.group(1) or 'screenshot'}, added in the next step)*", _body(folder))  # never the local file name
    tmp = Path(folder) / ".body-to-post.md"
    tmp.write_text(body, encoding="utf-8")
    if not ask_yes(f"This will PUBLISH a new issue on {st['repo']}: '{_title(folder)}'. Post it?"):
        tmp.unlink()
        raise Refused("not posted: you said no")
    try:
        url = run_gh(["issue", "create", "--repo", st["repo"], "--title", _title(folder), "--body-file", str(tmp)]).strip().splitlines()[-1]
    finally:
        tmp.unlink(missing_ok=True)
    m = re.search(r"/issues/(\d+)", url)
    st["url"], st["number"] = url, int(m.group(1)) if m else None
    save_state(folder, st)
    return {"url": url, "number": st["number"]}


# ---- backups, remote body, publish -------------------------------------------------------------------------

def _backup(folder, st, name, text):
    f = Path(folder) / name
    f.write_text(text, encoding="utf-8")
    st["backups"].append(name)
    save_state(folder, st)


def remote_body(st):
    return run_gh(["issue", "view", str(st["number"]), "--repo", _repo(st), "--json", "body", "--jq", ".body"]).rstrip("\n") + "\n"


def comments(st):
    out = run_gh(["api", f"repos/{_repo(st)}/issues/{st['number']}/comments", "--paginate"])
    return json.loads(out or "[]")


def _need_filed(st):
    if not st.get("number"):
        raise Refused("not filed yet: run `fk bug.report file FOLDER` first")


def merge_text(body, addition, heading=None):
    """The unibody: the addition goes in before the author's own closing words (after a line of ---), else at the end."""
    addition = addition.strip("\n")
    if heading:
        addition = f"## {heading}\n{addition}"
    i = body.rfind(TAIL_MARK)
    if i >= 0:
        return body[:i].rstrip("\n") + "\n\n" + addition + "\n" + body[i:]
    return body.rstrip("\n") + "\n\n" + addition + "\n"


def with_pictures(body, assets, folder=None):
    """Local picture lines become the uploaded asset, sized, once the pictures step has mapped them."""
    def sub(m):
        alt, ref = m.groups()
        url = assets.get(Path(ref).name)
        if not url:
            return m.group(0)
        w = h = None
        if folder and (Path(folder) / ref).is_file():
            sz = png_size((Path(folder) / ref).read_bytes()[:32])
            if sz:
                w, h = sz
        dims = f' width="{w}" height="{h}"' if w else ""
        return f'<img{dims} alt="{alt}" src="{url}" />'
    return IMG_MD.sub(sub, body)


def _privacy_text(text):
    from ..core import privacy
    hits = privacy.scan_text(text, privacy.private_terms())
    if hits:
        raise Refused(f"private or secret text found (line {hits[0].get('line')}, {hits[0].get('kind')}): nothing was changed")


def _publish_body(folder, st, new_body, question):
    _privacy_text(new_body)
    if not ask_yes(question):
        raise Refused("nothing changed: you said no")
    tmp = Path(folder) / ".body-to-post.md"
    tmp.write_text(new_body, encoding="utf-8")
    try:
        run_gh(["issue", "edit", str(st["number"]), "--repo", _repo(st), "--body-file", str(tmp)])
    finally:
        tmp.unlink(missing_ok=True)
    (Path(folder) / "body.md").write_text(new_body, encoding="utf-8")


def add(folder, file):
    st = load_state(folder)
    _need_filed(st)
    cur = remote_body(st)
    n = len([b for b in st["backups"] if b.startswith("backup-body-")]) + 1
    _backup(folder, st, f"backup-body-{n:02d}.md", cur)
    text = with_pictures(Path(file).read_text(encoding="utf-8"), st["assets"], Path(file).parent)
    new_body = merge_text(cur, text)
    _publish_body(folder, st, new_body, f"This will EDIT the public issue #{st['number']} on {st['repo']} (backup saved). Go on?")
    return verify(folder)


def me(st):
    return run_gh(["api", "user", "--jq", ".login"]).strip()


def fold(folder):
    st = load_state(folder)
    _need_filed(st)
    mine = [c for c in comments(st) if c["user"]["login"] == me(st)]
    if not mine:
        raise Refused("no comment of yours to fold")
    cur = remote_body(st)
    n = len([b for b in st["backups"] if b.startswith("backup-body-")]) + 1
    _backup(folder, st, f"backup-body-{n:02d}.md", cur)
    new_body = cur
    for c in mine:
        _backup(folder, st, f"backup-comment-{c['id']}.md", c["body"])
        new_body = merge_text(new_body, with_pictures(c["body"], st["assets"]))
    _publish_body(folder, st, new_body,
                  f"This will EDIT issue #{st['number']} and DELETE your {len(mine)} comment(s) on {st['repo']} (backups saved). Go on?")
    for c in mine:
        run_gh(["api", "-X", "DELETE", f"repos/{_repo(st)}/issues/comments/{c['id']}"])
    return verify(folder)


# ---- pictures ----------------------------------------------------------------------------------------------

def local_pictures(folder):
    return sorted(p for p in Path(folder).iterdir() if p.suffix.lower() in IMG_EXT)


def pictures(folder, readback=False):
    """Step 1 (no flag): open the issue, name the files to drag. Step 2 (--readback): map the uploaded assets."""
    st = load_state(folder)
    prof = load_profile(st["profile"])
    if not prof["images"]:
        raise Refused("this tracker takes no pictures")
    if prof["tracker"]["kind"] != "github":
        raise Refused("pictures on this tracker are attached on its web page; see `fk bug.report file` for the steps")
    _need_filed(st)
    files = local_pictures(folder)
    if not readback:
        open_url(st["url"])
        st["picture_method"] = "browser"
        save_state(folder, st)
        return {"files": [p.name for p in files], "url": st["url"]}
    texts = [remote_body(st)] + [c["body"] for c in comments(st)]
    urls = list(dict.fromkeys(u for t in texts for u in ASSET.findall(t)))
    sizes = {}
    for u in urls:
        m = re.search(r'<img[^>]*width="(\d+)"[^>]*height="(\d+)"[^>]*' + re.escape(u), "\n".join(texts))
        sizes[u] = (int(m.group(1)), int(m.group(2))) if m else png_size(head_bytes(u))
    mapped, used = {}, set()
    for p in files:
        sz = png_size(p.read_bytes()[:32])
        hit = [u for u in urls if sizes.get(u) == sz and u not in used]
        if sz and hit:
            mapped[p.name] = hit[0]
            used.add(hit[0])
    st["assets"].update(mapped)
    save_state(folder, st)
    missing = [p.name for p in files if p.name not in st["assets"]]
    return {"mapped": mapped, "missing": missing, "unmatched_urls": [u for u in urls if u not in used]}


# ---- verify and status -------------------------------------------------------------------------------------

def verify(folder):
    st = load_state(folder)
    _need_filed(st)
    view = json.loads(run_gh(["issue", "view", str(st["number"]), "--repo", _repo(st), "--json",
                              "body,comments,state,labels,url,title"]))
    body = view.get("body") or ""
    first = next((l for l in body.splitlines() if l.strip()), "")
    urls = list(dict.fromkeys(ASSET.findall(body)))
    codes = {u: http_status(u) for u in urls}
    res = {"url": view["url"], "state": view["state"], "labels": [l["name"] for l in view.get("labels", [])],
           "comments": len(view.get("comments", [])), "first_line": first, "summary_first": bool(first) and not first.startswith("#"),
           "images": codes, "images_ok": all(c == 200 for c in codes.values())}
    res["ok"] = res["summary_first"] and res["images_ok"]
    return res


def status(folder):
    st = load_state(folder)
    prof = load_profile(st["profile"])
    out = {"profile": st["profile"], "title": _title(folder), "number": st.get("number"), "url": st.get("url"),
           "pictures": sorted(st["assets"]), "picture_method": st.get("picture_method"), "backups": st["backups"]}
    if prof["tracker"]["kind"] == "github" and st.get("number"):
        out["remote"] = verify(folder)
        out["stage"] = "filed"
    else:
        out["stage"] = "draft"
    return out


def next_step(stage, folder, prof_kind="github"):
    return {"new": f"fk bug.report dupes {folder}", "dupes": f"fk bug.report check {folder}", "check": f"fk bug.report file {folder}",
            "file": f"fk bug.report pictures {folder}", "pictures": f"fk bug.report pictures {folder} --readback",
            "readback": f"fk bug.report status {folder}", "add": f"fk bug.report status {folder}", "fold": f"fk bug.report status {folder}",
            "status": f"fk bug.report add {folder} FILE"}[stage]


# ---- the guided walk and the offline outbox (G15.36b; no model and no network needed) -----------------------

def _fill(template, title, happened, expected, steps):
    """Put the person's answers into the profile template: the summary line, then each matching section."""
    out, want = [], None
    for line in template.splitlines():
        key = re.sub(r"^(#+\s*)?(\d+\.\s*)?", "", line.strip()).lower()
        if "todo one sentence" in line.lower():
            line = title
        elif key in ("steps to reproduce",):
            want = steps
        elif key in ("expected", "expected results"):
            want = expected
        elif key in ("problem", "actual", "actual results", "summary"):
            want = happened
        elif "TODO" in line and want:
            line, want = re.sub(r"TODO.*", lambda m: want, line), None
        out.append(line)
    return "\n".join(out) + "\n"


def walk(read, say, base=None):
    """One plain question at a time. read(prompt) -> answer; say(line). Writes the folder; returns its path."""
    names = profiles()
    say("Which project is the problem in? Type a number:")
    for i, n in enumerate(names, 1):
        say(f"  {i}. {n}: {load_profile(n).get('about', '').strip()}")
    pick = read("Number: ").strip()
    prof = names[int(pick) - 1] if pick.isdigit() and 1 <= int(pick) <= len(names) else pick
    p = load_profile(prof)
    repo = ""
    if p["tracker"]["kind"] == "github" and not p["tracker"].get("repo"):
        repo = read("Which repository? Type OWNER/REPO (as in github.com/OWNER/REPO): ").strip()
    title = read("Give it a short title (one line): ").strip()
    happened = read("What happened? One or two sentences: ").strip()
    steps = read("What did you do, step by step? One line: ").strip()
    expected = read("What did you expect to happen instead? ").strip()
    pics = read("Pictures? Type each file path, separated by commas, or press Enter for none: ").strip()
    folder = Path(base or ".") / ("bug-" + "-".join(slug(title) or ["draft"]))
    new(prof, title, folder, repo or None)
    body = _fill(p["template"], title, happened, expected, steps)
    for f in [x.strip().strip('"') for x in pics.split(",") if x.strip()]:
        src = Path(f)
        if src.is_file() and src.suffix.lower() in IMG_EXT:
            (folder / src.name).write_bytes(src.read_bytes())
            body = body.rstrip("\n") + f"\n\n![{src.stem}]({src.name})\n"
        else:
            say(f"skipped (not a picture file I can find): {f}")
    (folder / "body.md").write_text(body, encoding="utf-8")
    return folder


def _outbox_file(folder):
    return Path(folder) / "outbox.json"


def outbox(folder):
    f = _outbox_file(folder)
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []


def _outbox_save(folder, items):
    f = _outbox_file(folder)
    if items:
        f.write_text(json.dumps(items, indent=2), encoding="utf-8")
    else:
        f.unlink(missing_ok=True)


def queue(folder, op, arg=None):
    """Save a step that needed the network. `add` keeps a copy of its file, so later edits do not change what goes out."""
    items = outbox(folder)
    item = {"op": op}
    if op == "add":
        copy = f"outbox-add-{len(items) + 1:02d}.md"
        (Path(folder) / copy).write_text(Path(arg).read_text(encoding="utf-8"), encoding="utf-8")
        item["file"] = copy
    if op == "file":
        item["dupes_skipped"] = not load_state(folder).get("dupes_done")
    items.append(item)
    _outbox_save(folder, items)
    return item


def send(folder, say=print):
    """Replay the outbox in order; each public post asks for its own yes. Stops at the first step that is offline again."""
    items = outbox(folder)
    done = []
    while items:
        it = items[0]
        try:
            if it["op"] == "file" and it.get("dupes_skipped"):
                say("Duplicate search was skipped offline; running it now:")
                for i in dupes(folder).get("found", []):
                    say(f"  #{i['number']} [{i['state']}] {i['title']}  {i['url']}")
            if it["op"] == "file":
                file_issue(folder)
            elif it["op"] == "add":
                add(folder, str(Path(folder) / it["file"]))
            else:
                fold(folder)
        except Offline:
            _outbox_save(folder, items)
            return {"sent": done, "waiting": items, "offline": True}
        except Refused:
            _outbox_save(folder, items)
            raise
        done.append(items.pop(0))
        _outbox_save(folder, items)
    return {"sent": done, "waiting": [], "offline": False}


def waiting(base="."):
    """-> [(folder, [steps])] for the draft folders in base (and base itself) that hold an outbox."""
    base = Path(base)
    out = []
    for d in [base, *sorted(p for p in base.iterdir() if p.is_dir())]:
        if (d / "state.json").is_file() and outbox(d):
            out.append((str(d), [i["op"] for i in outbox(d)]))
    return out
