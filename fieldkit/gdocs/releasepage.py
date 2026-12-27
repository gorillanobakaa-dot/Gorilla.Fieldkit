"""The release page: where the philosophy is enforced instead of remembered.

WHY THIS EXISTS
    On 2026-10-04 three releases of Gorilla OpenCode were published with the
    plain-language track behind a link at the bottom of the page:

        ## Full notes
        - v0.1.137-release-notes.layman.md — plain English

    The link was relative, so on a release page it did not even open. A complete
    layman document had been written, validated, attached, and then hidden from
    the one reader it was written for, on the page where that reader decides
    whether to download anything. PHILOSOPHY.md calls this "transparent in
    theory, a closed door in practice", and says: "No one should have to trust a
    summary they cannot verify."

    The writer had the philosophy, the guide and the generator, and still did
    it, by copying the shape of an earlier page. A rule that depends on being
    remembered is not a rule. So the page is now BUILT from the two tracks, and
    CHECKED, by code.

WHAT IT DOES
    compose()  builds the page in a fixed order:
                 1. the opening, written for someone who has never heard of the
                    project: what it is, whether to download it, why it matters
                 2. the plain-language track, IN FULL, on the page
                 3. every tool the release carries, a table generated from the
                    cards in fieldkit/desk/tools.yaml (never typed by hand)
                 4. extra material (what the program printed, pictures)
                 5. the developer track, IN FULL, on the page
    check()    refuses a page that breaks the order, hides either track behind
               a link, uses a link that cannot open from a release page, or
               opens without telling the reader whether to bother.

WHAT IT CANNOT DO
    Judge whether the opening is well written, whether a comparison is true, or
    whether the reader would understand it. LAYMAN_GUIDE.md is for that part.

Nothing here contacts the network. Publishing the page is a separate step.
"""
import re
from pathlib import Path
from fieldkit.core.settings import load_yaml

PHILOSOPHY = Path(__file__).resolve().parent / "PHILOSOPHY.md"

# The opening must answer these, in the reader's words, before anything else.
OPENING_QUESTIONS = (
    ("what it is", r"(?im)^#{2,3} .*\bwhat (?:is this|this is|it is)\b"),
    ("whether to download it", r"(?im)^#{2,3} .*\bshould you\b"),
    ("why it matters", r"(?im)^#{2,3} .*\bwhy (?:this|it) matters\b"),
)
# How far down the page the opening may start. A reader who has to scroll past
# a changelog to learn what the program is has already left.
OPENING_WITHIN_LINES = 40

LAYMAN_MARK = "<!-- plain-language track: in full, on this page -->"
DEVELOPER_MARK = "<!-- developer track: in full, on this page -->"
TOOLS_BEGIN, TOOLS_END = "<!-- tools:begin (generated from fieldkit/desk/tools.yaml) -->", "<!-- tools:end -->"
CARDS = Path("fieldkit") / "desk" / "tools.yaml"   # the published cards only; local/tools.yaml is private
DUAL_TRACK_LAYMAN_MARK = "*Auto-generated plain-language release notes.*"
DUAL_TRACK_DEVELOPER_MARK = "*Auto-generated DITA-structured technical release notes.*"
LAYMAN_INSTALL_RE = re.compile(r"(?im)^#{2,4}\s+how to install\b")

_LINK = re.compile(r"(?<!!)\[([^\]]*)\]\(([^)\s]+)\)")
_IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")


def _body(track_md: str) -> str:
    """A rendered track without its own title block: the page has one title."""
    lines = track_md.replace("\r\n", "\n").strip().split("\n")
    i = 0
    if lines and lines[0].startswith("# "):
        i = 1
        while i < len(lines) and not lines[i].startswith("## "):
            i += 1
    return "\n".join(lines[i:]).strip()


def _demote(md: str) -> str:
    """One heading level down, outside code fences, so a track's sections sit
    under the page's own section for it."""
    out, fenced = [], False
    for line in md.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        if not fenced and re.match(r"#{1,5} ", line):
            line = "#" + line
        out.append(line)
    return "\n".join(out)


def _cell(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).replace("|", "\\|").strip()


def _body_max():
    from ..github import ghdocs     # the number is data (fieldkit/github/docs.yaml, entry release-body-limit)
    return int(ghdocs.value("release_body_max_chars"))


GITHUB_BODY_MAX = _body_max()   # GitHub refuses a longer release body (HTTP 422), only after the tag is pushed
WARN_SHARE = 0.8                # `release-page budget` warns at this share of the limit, weeks before a release
LEVELS = ("full", "rows", "names")   # tool section, longest first; compose steps down until the page fits
ROW_FIELDS = ("title", "platforms", "entry")   # what a row shows: a card whose row would read the same is "unchanged"


def _cards_at(repo, ref):
    """-> {id: card} of the cards at git REF, or None when REF has no cards file (or git cannot read it)."""
    import yaml
    from .. import proc as fkproc
    try:
        r = fkproc.run(["git", "-C", str(repo), "show", f"{ref}:{CARDS.as_posix()}"], capture_output=True,
                       text=True, encoding="utf-8", timeout=60)
    except (OSError, ValueError):
        return None
    if r.returncode != 0:
        return None
    data = yaml.load(r.stdout, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) or {}
    return {str(c["id"]): c for c in data.get("tools") or [] if isinstance(c, dict) and c.get("id")}


def tool_table(repo=".", since=None, level="full") -> str:
    """-> the "every tool" section built from the repository's cards (tools.yaml), or "" when it has none. Each card
    is one row: the command, what it does, the systems it runs on. Generated, so a tool added to the cards is on the
    next release page without anyone remembering it (docs/INTEGRATION.md point 4).

    With SINCE (the previous release tag): a tool that is new, or whose row would read differently, keeps its row and
    its "why"; every other tool is still named, in one line of commands. With 413 tools the full form came to 180,000
    characters, over GitHub's release body limit (v0.11.0, 2026-12-19); the release-to-release form stays bounded.

    LEVEL (one of LEVELS) is how much each listed tool says when even that does not fit: "full" a row and its why,
    "rows" the row only, "names" every tool by name only. Each tool is on the page at every level."""
    if level not in LEVELS:
        raise ValueError(f"level {level!r}: one of {', '.join(LEVELS)}")
    f = Path(repo) / CARDS
    if not f.is_file():
        return ""
    cards = (load_yaml(f.read_text(encoding="utf-8")) or {}).get("tools") or []
    before = _cards_at(repo, since) if since else None
    bad = [str(c.get("id") if isinstance(c, dict) else c)[:40] for c in cards
           if not (isinstance(c, dict) and c.get("id") and c.get("title") and c.get("platforms"))]
    if bad:   # a card with no id, title or platforms would silently have no row
        raise ValueError(f"{len(bad)} card(s) in {CARDS} lack an id, title or platforms: {', '.join(bad[:5])}")
    from ..desk import rationalecheck as rc
    rows, why, same = [], [], []
    for c in sorted(cards, key=lambda c: str(c["id"])):
        entry = c.get("entry") or []
        cmd = " ".join(str(x) for x in entry[2:]) if list(entry[:2]) == ["python", "-m"] else str(c["id"])
        old = before.get(str(c["id"])) if before is not None else None
        if level == "names" or (old is not None and all(old.get(k) == c.get(k) for k in ROW_FIELDS)):
            same.append(f"`{_cell(cmd)}`")
            continue
        rows.append(f"| `{_cell(cmd)}` | {_cell(c.get('title'))} | {_cell(', '.join(c.get('platforms') or []))} |")
        r = rc.rationale(c, Path(repo) / "fieldkit" / "desk" / "rationale")
        if level == "full" and r and r.get("problem"):
            why.append(f"- **`{_cell(cmd)}`**: {_cell(r['problem'])} It protects against: "
                       f"{_cell(r.get('protects_against'))}")
    if not rows and not same:
        return ""
    # owner order 2026-12-10: a reader must see WHY each tool exists, not only what it does (fieldkit explain TOOL)
    why_part = ["", f"## Why these tools exist ({len(why)} of {len(rows)} explained so far)", "",
                "The problem each tool solves and the danger it covers, in plain words. The full explanation of any "
                "tool: `fieldkit explain TOOL`.", "", *why] if why else []
    if before is None:
        head = [f"# Every tool in this release ({len(rows)})", "",
                "Each line is one tool: the command you type, what it does, and the systems it runs on. "
                "This list is made from the tool cards, so nothing the release carries is left off it."]
    else:
        head = [f"# Every tool in this release ({len(rows) + len(same)})", "",
                f"Each line is one tool that is new or changed since {since} ({len(rows)}): the command you type, what "
                "it does, and the systems it runs on. This list is made from the tool cards, so nothing the release "
                "carries is left off it. The tools that did not change follow the table by name; `fieldkit explain "
                "TOOL` explains any of them."]
    if level != "full":   # said on the page, so a shorter list never looks like a forgotten one
        head += ["", f"This list is shortened to fit GitHub's release page limit of {GITHUB_BODY_MAX:,} characters: "
                 + ("each tool is named only." if level == "names" else "the reason for each tool is left out.")
                 + " `fieldkit explain TOOL` gives the full explanation of any tool."]
    same_title = f"Every tool by name ({len(same)})" if level == "names" else f"Unchanged since {since} ({len(same)})"
    same_part = ["", f"## {same_title}", "", " · ".join(same)] if same else []
    table = ["", "| command | what it does | runs on |", "|---|---|---|", *rows] if rows else []
    return "\n".join([TOOLS_BEGIN, *head, *table, *same_part, *why_part, TOOLS_END])


def fit(opening, layman_md, developer_md, extra="", tools_at=None, who=None):
    """-> (page, tools, level): the page at the longest tool LEVEL that fits GitHub's limit. tools_at(level) builds
    the tool section. The two tracks are never cut: when even every tool by name does not fit, ValueError names the
    sizes, so the developer track is shortened by a person or dual_track.py, before any tag."""
    sizes = {}
    for level in LEVELS:
        tools = tools_at(level) if tools_at else ""
        page = compose(opening, layman_md, developer_md, extra, tools=tools, who=WHO_BLOCK if who is None else who)
        sizes[level] = len(page)
        if len(page) <= GITHUB_BODY_MAX:
            return page, tools, level
        if not tools_at:
            break
    raise ValueError(f"the page does not fit GitHub's release body limit of {GITHUB_BODY_MAX} characters at any tool "
                     f"level ({', '.join(f'{k} {v}' for k, v in sizes.items())}; plain-language track "
                     f"{len(layman_md)}, developer track {len(developer_md)}): shorten the developer track")


def budget(repo=".", since=None):
    """How close the NEXT release page is to GitHub's limit, measured on every change, weeks before a release.
    The tool section is built from the cards since SINCE (the last tag); the two tracks are not written yet, so the
    last release's own tracks stand in for them (releases/notes/SINCE/). -> {chars, max, share, level, warn, fails}."""
    base = Path(repo) / "releases" / "notes"
    notes = base / str(since or "")

    def _ver(p):
        return tuple(int(x) if x.isdigit() else 0 for x in re.findall(r"\d+", p.name))
    # the tracks of the NEXT version when written (both files), else the newest release's that has them
    have = sorted((p for p in base.glob("v*") if (p / "developer.md").is_file()), key=_ver) if base.is_dir() else []
    both = [p for p in have if (p / "layman.md").is_file()]
    notes = (both or have or [notes])[-1]
    read = lambda n: (notes / n).read_text(encoding="utf-8") if (notes / n).is_file() else ""
    opening, lay, dev = read("opening.md"), read("layman.md"), read("developer.md")
    who = who_block(repo)
    extra = "\n\n".join(x for x in (defaults_section(repo), commands_section(repo)) if x)   # as `compose` does
    full = len(compose(opening, lay, dev, extra, tools=tool_table(repo, since=since, level="full"), who=who))
    try:
        _, _, level = fit(opening, lay, dev, extra, tools_at=lambda lv: tool_table(repo, since=since, level=lv), who=who)
    except ValueError:
        level = None
    share = full / GITHUB_BODY_MAX
    return {"chars": full, "max": GITHUB_BODY_MAX, "share": round(share, 3), "since": since, "level": level,
            "warn": share >= WARN_SHARE, "fails": level is None,
            "tracks_from": str(notes) if (notes / "developer.md").is_file() else None}


DEFAULTS_DIR = Path("docs") / "release" / "defaults"   # one YAML per default chosen for the release (plan G15.16)
DEFAULTS_BEGIN, DEFAULTS_END = "<!-- defaults:begin (generated from docs/release/defaults) -->", "<!-- defaults:end -->"
DEFAULT_LAYMAN_FIELDS = ("what", "why", "how_to_change")


ALIASES = Path("fieldkit") / "desk" / "aliases.yaml"   # the hand-written short names; each has a plain line (`does`)

def commands_section(repo=".") -> str:
    """P131 (idea I-136): every short command of the release in plain words, grouped by the program it starts, built
    from fieldkit/desk/aliases.yaml. Refuses (ValueError) an alias with no plain line, so a command that new users
    could never learn about cannot ship. "" when the repository has no alias file."""
    f = Path(repo) / ALIASES
    if not f.is_file():
        return ""
    entries = (load_yaml(f.read_text(encoding="utf-8")) or {}).get("aliases") or {}
    bare = sorted(str(n) for n, e in entries.items() if not (isinstance(e, dict) and str(e.get("does") or "").strip()))
    if bare:
        raise ValueError("these short commands have no plain line (`does:` in fieldkit/desk/aliases.yaml): "
                         + ", ".join(bare[:12]) + (f" and {len(bare) - 12} more" if len(bare) > 12 else ""))
    groups = {}
    for name, e in sorted(entries.items()):
        words = str(e.get("run") or "").split()
        groups.setdefault(words[0] if words else "other", []).append((name, " ".join(str(e["does"]).split())))
    lines = ["## Every short command, in plain words", "",
             "Type `fk NAME` (or `fk NAME value`): it shows the full command, then runs it. Grouped by what it starts.", ""]
    for group, rows in sorted(groups.items()):
        lines += [f"**{group}**", ""] + [f"- `fk {n}` - {d}" for n, d in rows] + [""]
    return "\n".join(lines).rstrip() + "\n"

def defaults_section(repo=".") -> str:
    """Every default chosen for the release, each explained to a lay reader first (what, why, how to change it),
    then to developers. Refuses (ValueError) a default without those three plain answers, a developer part or a
    rationale card, so no default ships unexplained."""
    d = Path(repo) / DEFAULTS_DIR
    files = sorted(d.glob("*.yaml")) if d.is_dir() else []
    if not files:
        return ""
    lay, dev, bad = [], [], []
    for f in files:
        y = load_yaml(f.read_text(encoding="utf-8")) or {}
        L = y.get("layman") or {}
        miss = [k for k in DEFAULT_LAYMAN_FIELDS if not str(L.get(k) or "").strip()]
        if not str(y.get("developer") or "").strip():
            miss.append("developer")
        card = str(y.get("card") or "")
        if not card or not (Path(repo) / "fieldkit" / "desk" / "rationale" / f"{card}.yaml").is_file():
            miss.append("card (fieldkit/desk/rationale/<card>.yaml)")
        if miss:
            bad.append(f"{f.name}: missing {', '.join(miss)}")
            continue
        t = str(y.get("title") or y.get("name") or f.stem).strip()
        lay += [f"## {t}", "", f"**What:** {L['what'].strip()}", "", f"**Why:** {L['why'].strip()}", ""]
        if str(L.get("comparison") or "").strip():
            lay += [f"**Like:** {L['comparison'].strip()}", ""]
        lay += [f"**How to change it:** {L['how_to_change'].strip()}", ""]
        if str(L.get("limits") or "").strip():
            lay += [f"**Limits:** {L['limits'].strip()}", ""]
        dev += [f"## {t}", "", str(y["developer"]).strip(), ""]
    if bad:
        raise ValueError("a default is not explained: " + "; ".join(bad))
    return "\n".join([DEFAULTS_BEGIN, f"# Defaults chosen in this release ({len(files)})", "",
                      "Each default below is explained in plain words first: what it is, why, and how to change "
                      "it. You can always choose differently.", "", *lay,
                      "# Defaults: for developers", "", *dev, DEFAULTS_END])


HEADLINE = "The first AI harness built for neurodivergent people"
WHO_FOR = ("For people with ADHD, autism, dyslexia or bipolar disorder, people with no IT background, and people with no money. "
           "Free, offline, made for old laptops.")
WHO_BLOCK = f"# {HEADLINE}\n\n{WHO_FOR}\n"   # G16.3: Fieldkit's own release page opens with this, before anything else


def who_block(repo=".") -> str:
    """The block a project's release page opens with. A project names its own in .github/fieldkit-release.yaml
    (`headline:`, `who_for:`); Fieldkit's own repository gets Fieldkit's; any other project gets none.
    2026-12-20: Fieldkit's tagline opened the public Gorilla OpenCode v0.1.190 page, because compose() stamped it on
    every project's page."""
    root = Path(repo)
    policy = root / ".github" / "fieldkit-release.yaml"
    if policy.is_file():
        import yaml
        try:
            y = load_yaml(policy.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            y = {}
        head = str(y.get("headline") or "").strip() if isinstance(y, dict) else ""
        if head:
            who = str(y.get("who_for") or "").strip()
            return f"# {head}\n\n{who}\n" if who else f"# {head}\n"
    if (root / "fieldkit" / "gdocs" / "releasepage.py").is_file():
        return WHO_BLOCK
    return ""


def compose(opening: str, layman_md: str, developer_md: str, extra: str = "", tools: str = "",
            who: str = WHO_BLOCK) -> str:
    """Build the page. The order is the point and is not configurable. `who`: who_block(repo) of the project."""
    parts = [
        *([who] if who.strip() else []),
        opening.replace("\r\n", "\n").strip(),
        # The blank line is load-bearing. A rule directly under a line of text is
        # SETEXT syntax, so GitHub rendered the opening's last sentence as a
        # heading ("It is free, and stays free." became an h2) (found 2026-10-13).
        "",
        "---",
        "# In plain language: everything in this release",
        "",
        "This is the complete explanation, not a summary of one. Nothing below is "
        "behind a link.",
        "",
        LAYMAN_MARK,
        "",
        _demote(_body(layman_md)),
    ]
    if tools.strip():
        parts += ["", "---", "", tools.strip()]
    if extra.strip():
        parts += ["", "---", "", extra.replace("\r\n", "\n").strip()]
    parts += [
        "",
        "---",
        "",
        "# For developers: how it works, and how to check it",
        "",
        "Written for someone who will audit, fork or change the code. It covers "
        "the same release as the plain-language part above; neither is a summary "
        "of the other.",
        "",
        DEVELOPER_MARK,
        "",
        _demote(_body(developer_md)),
        "",
    ]
    return "\n".join(parts)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def check_dual_track(page: str = "", layman_md: str = "", developer_md: str = "") -> list:
    """Require both tracks to come from dual_track.py (including the plain-language How to install section)."""
    findings = []
    lay_src = layman_md if layman_md else page
    dev_src = developer_md if developer_md else page
    if lay_src:
        if DUAL_TRACK_LAYMAN_MARK not in lay_src:
            findings.append(
                f"the plain-language track was not rendered by dual_track.py "
                f"(missing {DUAL_TRACK_LAYMAN_MARK!r}): run `dual_track.py release prep` and `release render --validate`"
            )
        if not LAYMAN_INSTALL_RE.search(lay_src):
            findings.append(
                "the plain-language track lacks a 'How to install' section: "
                "fill install_task in dual_track.py so non-technical readers have step-by-step install instructions"
            )
    if dev_src and DUAL_TRACK_DEVELOPER_MARK not in dev_src:
        findings.append(
            f"the developer track was not rendered by dual_track.py "
            f"(missing {DUAL_TRACK_DEVELOPER_MARK!r}): run `dual_track.py release prep` and `release render --validate`"
        )
    return findings


# Owner order 2026-12-18 (P59): each release puts its screenshots IN the page and in the README gallery.
# A picture whose name or caption shows an email address, an account or swearing is never used.
_PIC_BLOCK = re.compile(r"(?i)@|%40|\b(?:e-?mail|account|inbox|login|log-?in|sign-?in|password|username|"
                        r"fuck\w*|shit\w*|cunt|bitch\w*|asshole)\b|(?:email|account|inbox|password|fuck|shit|cunt)")


def check_pictures(page: str, readme: str, version: str) -> list:
    """Every reason the pictures of a release are not right: the page embeds none (a link is not a picture), the
    README gallery has none from this version (its address or caption holds the version), or a picture's name or
    caption shows an email address, an account or swearing. Judging the pixels is not possible here: the name and
    caption are the contract, so name pictures for what they show."""
    findings = []
    v = version.lstrip("vV")
    pg = _IMAGE.findall(page.replace("\r\n", "\n"))
    rd = _IMAGE.findall(readme.replace("\r\n", "\n"))
    if not pg:
        findings.append("the release page has no embedded picture: put the new screenshots in it as ![caption](https://...)")
    if not any(v and v in (alt + url) for alt, url in rd):
        findings.append(f"the README gallery has no picture from version {v}: replace the old pictures with current "
                        f"ones whose address or caption holds {v}")
    for where, imgs in (("page", pg), ("README", rd)):
        for alt, url in imgs:
            if _PIC_BLOCK.search(alt + " " + url):
                findings.append(f"a picture on the {where} ({url}) names an email address, account or swearing: leave it out")
    return findings


def check(page: str, layman_md: str = "", developer_md: str = "", tools: str = "",
          require_dual_track: bool = True, readme: str = None, version: str = "", who: str = WHO_BLOCK) -> list:
    """Every reason the page must not be published. Empty means none found. `tools`: the generated table that must
    be on the page whole (a hand-edited or missing row is refused). `who`: who_block(repo) of the project the page
    is for; "" means the project names no headline, and then Fieldkit's own must not be on it."""
    page = page.replace("\r\n", "\n")
    findings = []
    if readme is not None:
        findings.extend(check_pictures(page, readme, version))
    if len(page) > GITHUB_BODY_MAX:   # GitHub would refuse it only after the tag is pushed
        findings.append(f"the page is {len(page)} characters, over GitHub's release body limit of {GITHUB_BODY_MAX}: "
                        "compose with --since the previous tag, or shorten the developer track")
    if tools.strip() and _norm(tools) not in _norm(page):
        findings.append("the tool table generated from the cards is not on the page whole: compose it again")
    if require_dual_track:
        findings.extend(check_dual_track(page=page, layman_md=layman_md, developer_md=developer_md))

    # 1. The opening answers the reader's three questions, near the top.
    lines = page.split("\n")
    for label, pattern in OPENING_QUESTIONS:
        m = re.search(pattern, page)
        if not m:
            findings.append(f"the page never tells the reader {label}: no heading matching {pattern!r}")
            continue
        at = page.count("\n", 0, m.start()) + 1
        if label == "what it is" and at > OPENING_WITHIN_LINES:
            findings.append(f"the page does not say {label} until line {at}; it must be within the first "
                            f"{OPENING_WITHIN_LINES} lines")

    # 2. Both tracks are ON the page, whole, plain language first.
    for name, track in (("plain-language", layman_md), ("developer", developer_md)):
        if not track:
            continue
        body = _norm(_demote(_body(track)))
        if body not in _norm(page):
            findings.append(f"the {name} track is not on the page in full: its text was not found. "
                            f"A reader must not have to open another file to read it")
    li, di = page.find(LAYMAN_MARK), page.find(DEVELOPER_MARK)
    if li < 0:
        findings.append("the page has no plain-language part (marker missing): build it with compose()")
    if di >= 0 and li >= 0 and di < li:
        findings.append("the developer part comes before the plain-language part")

    # 3. No link that sends the reader away for what should be here, and no
    #    link that cannot open from a release page at all.
    for text, target in _LINK.findall(page):
        if re.search(r"release-notes\.(?:layman|developer)\.md", target) or \
           re.search(r"release-notes\.(?:layman|developer)\.md", text):
            findings.append(f"link [{text}]({target}) sends the reader to the notes file instead of "
                            f"putting the notes on the page")
        elif not re.match(r"(?:https?://|#|mailto:)", target):
            findings.append(f"link [{text}]({target}) is relative: it does not open from a release page")
    for alt, target in _IMAGE.findall(page):
        if not target.startswith("https://"):
            findings.append(f"image ({target}) is relative: it does not show on a release page")
    head = who.strip().split("\n", 1)[0].lstrip("# ").strip() if who.strip() else ""
    if who == WHO_BLOCK and (HEADLINE not in page[:600] or "ADHD" not in page[:900]):
        findings.append(f'the page does not open with the headline "{HEADLINE}" and who it is for (G16.3)')
    elif head and who != WHO_BLOCK and head not in page[:600]:
        findings.append(f'the page does not open with the project\'s headline "{head}" (.github/fieldkit-release.yaml)')
    elif who != WHO_BLOCK and HEADLINE in page:
        findings.append(f'the page carries Fieldkit\'s own headline "{HEADLINE}", but it is not Fieldkit\'s page: '
                        'a project names its own in .github/fieldkit-release.yaml (headline:, who_for:)')
    if re.search(r"(?im)^#{1,3} +full notes\b", page):
        findings.append('the page has a "Full notes" section: that is the closed door. The notes go on the page')

    return findings


def philosophy_text() -> str:
    return PHILOSOPHY.read_text(encoding="utf-8")
