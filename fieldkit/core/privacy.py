"""Find what must never be published: secrets, personal paths, names, emails.

Generalised from Gorilla.firefox's publish_gate / scan_public_patchset and a
document harness's name hunt. Deterministic regexes plus a private word list.

The private word list (real names, ID numbers, your email) is
read from fieldkit.local.json -> "privacy": {"terms": [...]} so the list
itself is never committed. Values are never echoed in full: findings show a
masked excerpt, so the scan report is itself safe to paste.

    fieldkit privacy scan PATH [PATH...] [--json]
Exit code 0 = clean, 3 = findings.

Fail closed: anything that could not be read - a file or archive member over
TEXT_LIMIT, an unreadable file or folder, an encrypted or corrupt member, a PDF
stream whose filter cannot be undone - is itself a finding ("not-scanned"),
never a silent skip. PDF streams are decompressed (FlateDecode, ASCIIHex,
ASCII85; stdlib only) and the text layer is read with pypdfium2.
"""
import base64
import binascii
import bisect
import io
import os
import platform
import re
import zipfile
import zlib
from pathlib import Path

from . import settings

SECRETS = [
    ("github-token", r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b"),
    ("github-fine-token", r"\bgithub_pat_[A-Za-z0-9_]{40,}\b"),
    ("openai-key", r"(?<![\w.-])sk-(proj-)?[A-Za-z0-9_-]{20,}\b"),   # not glued to a word: imx53-sk-imx53-... is a file
    ("anthropic-key", r"\bsk-ant-[A-Za-z0-9_-]{20,}\b"),
    ("google-api-key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    # Google OAuth client secret (2026-10-19: a room line held one and nothing redacted it). Installed-app secrets
    # that a vendor ships publicly inside its own program still carry ALLOW_MARK with the reason on their line.
    ("google-oauth-secret", r"\bGOCSPX-[A-Za-z0-9_-]{28}\b"),
    ("aws-access-key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("private-key", r"-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    ("url-credentials", r"https?://[^/\s@\"']+@[^/\s]+"),   # user:pass@ or token@ in a URL
]
PERSONAL = [
    ("windows-user-path", r"[A-Za-z]:\\+Users\\+(?!Public\\|Default\\|Default User\\|All Users\\|<)([^\\\s\"'<>]+)"),
    ("windows-user-path", r"[A-Za-z]:/Users/(?!Public/|Default/)([^/\s\"']+)"),
    ("linux-home-path", r"/home/([a-z_][a-z0-9_-]*)"),
    ("email", r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
]
# Home-folder names used as documentation placeholders, not people's accounts.
PLACEHOLDER_USERS = {"", "you", "me", "user", "username", "name", "yourname", "your-name", "example",
                     "foo", "bar"}                 # kept short: when in doubt, report it
ALLOW_MARK = "privacy-scan: allow"          # put on a line holding a deliberate fake (tests)
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".pytest_cache"}
TEXT_LIMIT = 5_000_000
# Emails that are fine to publish (placeholders, bots).
EMAIL_OK = re.compile(r"(@example\.(com|org)|noreply|no-reply|@users\.noreply\.github\.com|@localhost"
                      # Mozilla's public add-on and theme ids (default-theme@mozilla.org), and picture files named
                      # name@2x.png, which the address pattern reads as an address (2026-10-16 push of the 158 set)
                      r"|@mozilla\.(org|com)|\.(png|jpe?g|svg|ico|webp|gif|avif|bmp))$", re.I)

# A build system's substitution token read as an address: Mozilla's package-manifest.in writes
# `@BINPATH@/@DLL_PREFIX@Microsoft.UI.Input@DLL_SUFFIX@`, and the address pattern takes `DLL_PREFIX@Microsoft.UI.Input`  # privacy-scan: allow (the example token)
# (2026-11-16 push of the 160 set). Only when the local part is an ALL-CAPS variable that itself opens with `@`
# (@NAME@...@NAME@): no person's address or handle has that shape.
_BUILD_VAR_LOCAL = re.compile(r"[A-Z][A-Z0-9_]*")


def _build_variable(line, m):
    local = m.group(0).split("@", 1)[0]
    return (bool(_BUILD_VAR_LOCAL.fullmatch(local)) and m.start() > 0 and line[m.start() - 1] == "@"
            and bool(re.match(r"@[A-Z][A-Z0-9_]*@", line[m.end():])))          # ...@DLL_SUFFIX@ closes it


# A browser profile: the person's bookmarks and history (places.sqlite), cookies, saved passwords (logins.json +
# key4.db), form entries, open tabs and sessions (.jsonlz4), certificates, site storage; Chromium's equivalents.
# Owner 2026-10-16: "make sure you don't upload my personal data like my bookmarks and history search ... those are
# mine, private". Never allowed by any flag or allow mark: a finding of these kinds always fails the scan.
PROFILE_FILE = re.compile(
    r"(^|/)("
    r"(places|cookies|formhistory|favicons|permissions|webappsstore|content-prefs|storage|protections|cert9|key4|"
    r"cert8|key3|signons|history|bookmarks|downloads|chromeappsstore)\.(sqlite|db)(-wal|-shm|-journal)?"
    r"|logins(-backup)?\.json|signedInUser\.json|sessionCheckpoints\.json|handlers\.json|extension-preferences\.json"
    r"|[^/]*\.(mozlz4|jsonlz4|baklz4)"
    r"|(bookmarkbackups|sessionstore-backups|datareporting|storage/default)/[^/]+"
    r"|Login Data|Web Data|History|Bookmarks|Cookies|Top Sites|Visited Links|Favicons"
    r")$", re.I)
PROFILE_KINDS = ("browser-profile-data", "browser-profile-data-in-patch", "sqlite-database", "bookmarks-export")
_PATCH_PATH = re.compile(r"^(?:diff --git a/(\S+) b/(\S+)|\+\+\+ b/(\S+)|--- a/(\S+))")


def profile_findings(rel, data):
    """Findings for browser profile data in one file: by its path (rel, '/' separated), by its first bytes (an SQLite
    database, Mozilla's mozLz4 compression, a bookmarks export) and, in a patch, by the paths the patch writes."""
    out = []
    rel = str(rel).replace("\\", "/")
    if PROFILE_FILE.search(rel):
        out.append({"kind": "browser-profile-data", "line": 0, "excerpt": _mask(rel.rsplit("/", 1)[-1])})
    head = data[:64] if isinstance(data, (bytes, bytearray)) else b""
    if head.startswith(b"SQLite format 3\x00"):
        out.append({"kind": "sqlite-database", "line": 0, "excerpt": "SQLite format 3"})
    if head.startswith(b"mozLz40\x00"):
        out.append({"kind": "browser-profile-data", "line": 0, "excerpt": "mozLz40 (session or backup)"})
    text = _as_text(data) if isinstance(data, (bytes, bytearray)) else str(data)
    if text.lstrip("\ufeff \r\n\t")[:40].upper().startswith("<!DOCTYPE NETSCAPE-BOOKMARK-FILE-1>"):   # how an export STARTS
        out.append({"kind": "bookmarks-export", "line": 1, "excerpt": "NETSCAPE-Bookmark-file-1"})
    if rel.endswith((".patch", ".diff")):
        for n, line in enumerate(text.splitlines(), 1):
            m = _PATCH_PATH.match(line)
            p = m and next((g for g in m.groups() if g), None)
            if p and PROFILE_FILE.search(p):
                out.append({"kind": "browser-profile-data-in-patch", "line": n, "excerpt": _mask(p.rsplit("/", 1)[-1])})
    return out


def _mask(s):
    s = s.strip()
    return s if len(s) <= 6 else s[:4] + "…" + s[-2:]


def computer_names():
    """This computer's own name: private on every computer, without a list. 2026-12-24: 143 public comments carried it,
    because nobody had put it on the private list. A plain word (`debian`, `laptop`) names nobody and stands in too many
    texts to be searched for, so only a name with a digit, a hyphen or an underscore counts."""
    names = {n.split(".")[0] for n in (os.environ.get("COMPUTERNAME") or "", platform.node() or "")}
    return sorted(n for n in names if len(n) > 4 and re.search(r"[\d_-]", n))


def private_terms(local=None):
    own = computer_names() if local is None else []
    local = settings.local_settings() if local is None else local
    return [t for t in (local.get("privacy", {}) or {}).get("terms", []) if t and len(t) > 2] + own



def term_pattern(term):
    """A private term matches as a whole word, not inside another one. 2026-10-14: a five-letter name
    matched inside 36 unrelated domain names in uBlock's third-party filter lists on the public
    Firefox tree, so the scan could not gate that repository. Letters and digits on either side
    mean 'inside a word'; punctuation, spaces and line ends do not."""
    return re.compile(r"(?<![a-z0-9])" + re.escape(term.lower()) + r"(?![a-z0-9])")


def _known_harmless(kind, line, m):
    if kind == "email":
        return bool(EMAIL_OK.search(m.group(0))) or _build_variable(line, m)
    return kind.endswith("-path") and bool(m.groups()) and \
        m.group(1).strip(".,;:()[]").lower() in PLACEHOLDER_USERS


def _rules(allow_paths, allow_emails):
    return SECRETS + [r for r in PERSONAL if not (allow_emails if r[0] == "email" else allow_paths)]


def _matches(text, terms=(), allow_paths=False, allow_emails=False):
    """(kind, line number, line, start, end) of every finding, for the scan and for `redact`."""
    rules = _rules(allow_paths, allow_emails)
    for lineno, line in enumerate(text.splitlines(), 1):
        if ALLOW_MARK in line:
            continue
        for kind, rx in rules:
            for m in re.finditer(rx, line):
                if not _known_harmless(kind, line, m):
                    yield kind, lineno, line, m.start(), m.end()
        low = line.lower()
        for t in terms:
            for m in term_pattern(t).finditer(low):
                yield "private-term", lineno, line, m.start(), m.end()


def scan_text(text, terms=(), allow_paths=False, allow_emails=False):
    """Return a list of findings {kind, line, excerpt} for one text; a private term counts once per line."""
    out, seen = [], set()
    for kind, n, line, a, b in _matches(text, terms, allow_paths, allow_emails):
        key = (n, line[a:b].lower())
        if kind != "private-term" or key not in seen:
            out.append({"kind": kind, "line": n, "excerpt": _mask(line[a:b])})
        if kind == "private-term":
            seen.add(key)
    return out


def redact(text, terms=()):
    """The same text with every finding taken out: a home folder becomes `~`, anything else names its kind."""
    lines, spans = text.splitlines(keepends=True), {}
    for kind, n, _line, a, b in _matches(text, terms):
        spans.setdefault(n, []).append((a, b, "~" if kind.endswith("-path") else f"[{kind} removed]"))
    for n, found in spans.items():
        s, left = lines[n - 1], len(lines[n - 1])
        for a, b, word in sorted(found, key=lambda x: (x[1], -x[0]), reverse=True):
            if b <= left:                              # one inside a longer one went with it
                s, left = s[:a] + word + s[b:], a
        lines[n - 1] = s
    return "".join(lines)


ZIP_LIKE = {".zip", ".docx", ".xlsx", ".pptx", ".docm", ".xlsm", ".pptm", ".jar", ".whl", ".xpi"}


def _as_text(data):
    # binary: still look for secrets and terms in the raw bytes
    return data.decode("latin-1") if b"\0" in data[:4096] else data.decode("utf-8", "replace")


def not_scanned(why):
    """A finding for something that could not be looked at. Fail closed: unread is never 'clean'."""
    return {"kind": "not-scanned", "line": 0, "excerpt": f"not scanned: {why}"}


LARGE_LIMIT = 1_000_000_000     # a text file up to this size is scanned in pieces; larger is reported, not skipped
CHUNK_LINES = 50_000


def _scan_large(f, size, terms, **kw):
    """A file over TEXT_LIMIT, line by line in pieces, with the same rules and true line numbers (2026-10-10: an 11 MB
    System.map and a source tree listing in the kernel repository were reported as not scanned, and blocked)."""
    if size > LARGE_LIMIT:
        return [not_scanned(f"too large ({size:,} bytes > {LARGE_LIMIT:,})")]
    if f.suffix.lower() == ".pdf":
        return [not_scanned(f"too large for a PDF scan ({size:,} bytes > {TEXT_LIMIT:,})")]
    hits, buf, start = [], [], 1
    try:
        with open(f, "rb") as fh:
            binary = b"\0" in fh.read(4096)
            fh.seek(0)
            for n, raw in enumerate(fh, 1):
                buf.append(raw.decode("latin-1") if binary else raw.decode("utf-8", "replace"))
                if len(buf) >= CHUNK_LINES:
                    for h in scan_text("".join(buf), terms, **kw):
                        hits.append(dict(h, line=h["line"] + start - 1))
                    buf, start = [], n + 1
            if buf:
                for h in scan_text("".join(buf), terms, **kw):
                    hits.append(dict(h, line=h["line"] + start - 1))
    except OSError as e:
        return [not_scanned(f"unreadable ({e.strerror or type(e).__name__})")]
    return hits


ZIP_DEPTH = 3          # archives inside archives inside archives; deeper is reported, not skipped


def _scan_zip(f, terms, label=None, depth=0, **kw):
    """Findings for each member, keyed 'archive.zip!member/path'.

    `f` is a path or a file-like object; `label` is how it is named in the report.
    Members over TEXT_LIMIT, unreadable members (encrypted, corrupt, unknown
    compression) and archives nested too deep are findings, not silent skips.
    """
    label = str(f) if label is None else label
    out = {}
    try:
        z = zipfile.ZipFile(f)
    except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError, EOFError) as e:
        return {label: [not_scanned(f"unreadable archive ({type(e).__name__}: {e})")]}
    with z:
        for info in z.infolist():
            if info.is_dir():
                continue
            key = f"{label}!{info.filename}"
            hits = [{"kind": "private-term-in-filename", "line": 0, "excerpt": _mask(t)}
                    for t in terms if t.lower() in info.filename.lower()]
            if info.file_size > TEXT_LIMIT:
                hits.append(not_scanned(f"too large ({info.file_size:,} bytes > {TEXT_LIMIT:,})"))
                out[key] = hits
                continue
            try:
                data = z.read(info)
            except (zipfile.BadZipFile, RuntimeError, NotImplementedError, zlib.error, EOFError, OSError,
                    ValueError) as e:
                hits.append(not_scanned(f"unreadable ({type(e).__name__}: {e})"))
                out[key] = hits
                continue
            suffix = Path(info.filename).suffix.lower()
            if suffix in ZIP_LIKE and data[:4] == b"PK\x03\x04":
                if depth + 1 >= ZIP_DEPTH:
                    hits.append(not_scanned(f"archive nested more than {ZIP_DEPTH} deep"))
                else:
                    out.update(_scan_zip(io.BytesIO(data), terms, label=key, depth=depth + 1, **kw))
                if hits:
                    out.setdefault(key, []).extend(hits)
                continue
            hits = scan_text(_as_text(data), terms, **kw) + hits
            if hits:
                out[key] = hits
            if data[:5] == b"%PDF-":
                out.update(_scan_pdf(data, terms, key, **kw))
    return out


# -- PDF: text hides in compressed streams; read them, or say they were not read ----------------
_PDF_OBJ = re.compile(rb"\d+\s+\d+\s+obj\b")
_PDF_STREAM = re.compile(rb"\bstream(?:\r\n|\n|\r)")
_PDF_FILTER = re.compile(rb"/Filter\s*(\[[^\]]*\]|/[A-Za-z0-9]+)")
_PDF_LENGTH = re.compile(rb"/Length\s+(\d+)(?!\s+\d+\s+R)")
_PDF_IMAGE = re.compile(rb"/Subtype\s*/Image\b")
_PDF_IMAGE_FILTERS = {"DCTDecode", "DCT", "JPXDecode", "CCITTFaxDecode", "CCF", "JBIG2Decode"}


class _NotScanned(Exception):
    pass


def _inflate(raw):
    d = zlib.decompressobj()
    try:
        out = d.decompress(raw, TEXT_LIMIT + 1)
    except zlib.error as e:
        raise _NotScanned(f"FlateDecode stream could not be decoded ({e})") from None
    if len(out) > TEXT_LIMIT or d.unconsumed_tail:
        raise _NotScanned(f"FlateDecode stream decodes to more than {TEXT_LIMIT:,} bytes")
    if not d.eof:
        raise _NotScanned("FlateDecode stream is cut short (truncated or encrypted)")
    return out


def _unhex(raw):
    s = re.sub(rb"\s", b"", raw.split(b">", 1)[0])
    try:
        return binascii.unhexlify(s + b"0" * (len(s) % 2))
    except (binascii.Error, ValueError) as e:
        raise _NotScanned(f"ASCIIHexDecode stream could not be decoded ({e})") from None


def _un85(raw):
    s = raw.strip()
    s = s[2:] if s.startswith(b"<~") else s
    s = s.split(b"~>", 1)[0]
    try:
        return base64.a85decode(re.sub(rb"\s", b"", s))
    except ValueError as e:
        raise _NotScanned(f"ASCII85Decode stream could not be decoded ({e})") from None


_PDF_DECODERS = {"FlateDecode": _inflate, "Fl": _inflate, "ASCIIHexDecode": _unhex, "AHx": _unhex,
                 "ASCII85Decode": _un85, "A85": _un85}


def pdf_streams(data):
    """Yield (offset, decoded bytes | None, why-not) for every stream in a PDF.

    Stdlib only. Image sample data is not decoded (pixels hold no text; the raw
    bytes, where EXIF/XMP would sit, are scanned with the rest of the file).
    A stream with a filter we cannot undo is yielded with decoded=None and the
    reason, so the caller can report it instead of trusting it.
    """
    objs = [m.start() for m in _PDF_OBJ.finditer(data)]
    pos = 0
    while True:
        m = _PDF_STREAM.search(data, pos)
        if not m:
            return
        start = m.end()
        i = bisect.bisect_right(objs, m.start()) - 1
        head = data[objs[i]:m.start()] if i >= 0 else data[max(0, m.start() - 2048):m.start()]
        end = -1
        lm = _PDF_LENGTH.search(head)
        if lm:
            n = int(lm.group(1))
            if data[start + n:start + n + 32].lstrip().startswith(b"endstream"):
                end = start + n
        if end < 0:
            end = data.find(b"endstream", start)
        if end < 0:
            yield m.start(), None, "stream has no endstream (truncated file)"
            return
        pos = end + len(b"endstream")
        fm = _PDF_FILTER.search(head)
        filters = [x.decode("latin-1") for x in re.findall(rb"/([A-Za-z0-9]+)", fm.group(1))] if fm else []
        if not filters or _PDF_IMAGE.search(head):
            continue                                # plain stream: already in the raw scan
        raw = data[start:end]
        try:
            for name in filters:
                if name in _PDF_IMAGE_FILTERS:
                    break
                if name not in _PDF_DECODERS:
                    raise _NotScanned(f"{name} stream: no decoder for this filter")
                raw = _PDF_DECODERS[name](raw)
        except _NotScanned as e:
            yield m.start(), None, str(e)
            continue
        yield m.start(), raw, ""


def _pdf_text_layer(data):
    """The text a reader shows (pypdfium2), which catches fonts whose codes are not plain text."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    try:
        return "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
    finally:
        doc.close()


def _scan_pdf(data, terms, label, **kw):
    """Findings in a PDF's decoded streams and its text layer, keyed 'file.pdf!stream@OFFSET'."""
    out = {}
    for off, decoded, why in pdf_streams(data):
        key = f"{label}!stream@{off}"
        hits = [not_scanned(why)] if decoded is None else scan_text(_as_text(decoded), terms, **kw)
        if hits:
            out[key] = hits
    try:
        text = _pdf_text_layer(data)
    except Exception as e:  # noqa: BLE001 - any failure to read the text layer is a finding
        out[f"{label}!text"] = [not_scanned(f"text layer could not be read ({type(e).__name__}: {e})")]
    else:
        hits = scan_text(text, terms, **kw)
        if hits:
            out[f"{label}!text"] = hits
    return out


def git_publishable(folder):
    """Files git would publish from `folder`: tracked + untracked-but-not-ignored. None if not a repo."""
    import subprocess
    from fieldkit import proc as fkproc
    r = fkproc.run(["git", "-C", str(folder), "ls-files", "-co", "--exclude-standard", "-z"],
                       capture_output=True)
    if r.returncode != 0:
        return None
    return [Path(folder) / f for f in r.stdout.decode("utf-8", "replace").split("\0") if f]


CLEAN_CACHE = "privacy-clean.json"


def _clean_path():
    return settings.state_root() / "state" / CLEAN_CACHE


def _fingerprint(terms, kw):
    """What a clean verdict depends on: the terms, the scanner's own source and the options. Any change forgets all."""
    import hashlib
    h = hashlib.sha256()
    h.update("\0".join(sorted(terms)).encode("utf-8", "replace"))
    h.update(repr(sorted(kw.items())).encode("utf-8", "replace"))
    try:
        h.update(Path(__file__).read_bytes().replace(b"\r\n", b"\n"))
    except OSError:
        h.update(b"?")
    return h.hexdigest()


# 2026-12-24: one file held the answers of one scanner version, and 359 work folders carried 5 versions: each scan by
# another version forgot everything, and the next commit of three files paid 151 s. Now each version has its own file.
VERSIONS_KEPT = 6


def _version_path(fp):
    p = _clean_path()
    return p.with_name(f"{p.stem}-{fp[:16]}{p.suffix}")


def _drop_old_versions():
    """Only the memories written last stay on the disk; a forgotten one costs its next scan its speed, nothing else."""
    p = _clean_path()
    seen = [(s[1], f) for f in p.parent.glob(f"{p.stem}-*{p.suffix}") if (s := _stamp(f))]
    for _, f in sorted(seen, key=lambda x: x[0], reverse=True)[VERSIONS_KEPT:]:
        f.unlink(missing_ok=True)


# P147 (2026-12-21): the cache was keyed by ABSOLUTE path and replaced by every scan, so each new worktree (every
# job) and every scan of another checkout threw it away: a 9-line commit paid a full 140 s scan of 4,564 files.
# Now a second key travels between checkouts: the hash of (path inside the repo, content). Same bytes at the same
# relative path were already proven clean under the same fingerprint, so reading and hashing replaces scanning.
CLEAN_SUMS_MAX = 400_000                              # about 30 MB of JSON at most; oldest dropped first


def _content_key(rel, data):
    import hashlib
    return hashlib.sha256(rel.encode("utf-8", "replace") + b"\0" + data).hexdigest()[:32]


def _load_cache(fp):
    """(files, sums): {file: [size, mtime_ns]} and [content keys] proven clean under this fingerprint."""
    import json
    try:
        data = json.loads(_version_path(fp).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, []
    if not isinstance(data, dict) or data.get("fp") != fp or not isinstance(data.get("files"), dict):
        return {}, []
    sums = data.get("sums")
    return data["files"], (sums if isinstance(sums, list) else [])


def _load_clean(fp):
    """{file: [size, mtime_ns]} of files proven clean under this fingerprint, else {}."""
    return _load_cache(fp)[0]


def _save_clean(fp, files, sums=()):
    """Write the cache. Content keys are MERGED with what is on disk now (another checkout may have written since),
    so parallel scans of different worktrees add to one another instead of erasing each other."""
    import json
    p = _version_path(fp)
    _, old = _load_cache(fp)
    merged = list(dict.fromkeys(list(old) + list(sums)))[-CLEAN_SUMS_MAX:]
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"fp": fp, "files": files, "sums": merged}), encoding="utf-8")
        os.replace(tmp, p)
        _drop_old_versions()
    except OSError:
        pass                                          # a cache that cannot be written only costs the next scan its speed


def _stamp(f):
    try:
        st = f.stat()
    except OSError:
        return None
    return [st.st_size, st.st_mtime_ns]


def scan_path(path, terms=None, git_only=False, examined=None, **kw):
    """Scan a file or folder tree. Returns {file: [findings]} (only files with findings).

    git_only=True scans exactly what git would publish (respects .gitignore);
    it refuses to guess if the folder is not a git repository.

    examined: a list, if given, has the number of files examined appended to it.
    The caller cannot count them itself without repeating the walk, and a
    privacy report that cannot say how many files it read is indistinguishable
    from one that read none (2026-10-13: the count printed was the number of
    PATH ARGUMENTS, so a folder of five files reported "out of 1 file scanned").
    """
    terms = private_terms() if terms is None else terms
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"{path} does not exist: nothing scanned is not the same as nothing found")
    if git_only and path.is_dir():
        files = git_publishable(path)
        if files is None:
            raise ValueError(f"{path} is not a git repository; drop --git to scan every file")
        files = [f for f in files if f.is_file()]
    report = {}
    if not git_only or not path.is_dir():
        if path.is_file():
            files = [path]
        else:
            files = []

            def unreadable_dir(err):                # fail closed: a folder we cannot list is a finding
                report[str(err.filename or path)] = [not_scanned(f"folder unreadable ({err.strerror or err})")]
            for root, dirs, names in os.walk(path, onerror=unreadable_dir):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                files += [Path(root) / n for n in sorted(names) if n not in SKIP_DIRS]
    if examined is not None:
        examined.append(len(files))
    # Incremental (heat emergency, 2026-12-11): a file proven clean and not changed since is not read again. Only
    # folder scans keep the cache; FIELDKIT_PRIVACY_FULL=1 reads everything once more.
    cached = path.is_dir() and not os.environ.get("FIELDKIT_PRIVACY_FULL")
    fp = _fingerprint(terms, kw) if cached else ""
    clean, sums = _load_cache(fp) if cached else ({}, [])
    known = set(sums)
    clean_now, changed, new_sums = {}, False, []
    from . import lowprio
    for f in files:
        lowprio.cool_point("privacy scan")
        key = str(f)
        stamp = _stamp(f) if cached else None
        if stamp is not None and clean.get(key) == stamp:
            clean_now[key] = stamp
            continue
        before = len(report)
        # Archives (handover zips, .docx/.xlsx/.pptx) are compressed: scanning
        # their bytes proves nothing, so scan every member instead.
        try:
            is_zip = f.suffix.lower() in ZIP_LIKE and zipfile.is_zipfile(f)
        except OSError:
            is_zip = False
        if is_zip:
            report.update(_scan_zip(f, terms, **kw))
            continue
        try:
            size = f.stat().st_size
            if size > TEXT_LIMIT:
                hits = _scan_large(f, size, terms, **kw)
                if hits:
                    report[str(f)] = hits
                elif stamp is not None:
                    clean_now[key] = stamp
                    changed = True
                continue
            data = f.read_bytes()
        except OSError as e:
            report[str(f)] = [not_scanned(f"unreadable ({e.strerror or type(e).__name__})")]
            continue
        ckey = _content_key(f.relative_to(path).as_posix(), data) if stamp is not None else None
        if ckey is not None and ckey in known:
            clean_now[key] = stamp
            changed = True
            continue
        hits = scan_text(_as_text(data), terms, **kw)
        hits += profile_findings(f.relative_to(path).as_posix() if path.is_dir() else f.name, data)
        if data[:5] == b"%PDF-" or f.suffix.lower() == ".pdf":
            report.update(_scan_pdf(data, terms, str(f), **kw))
        # names inside the path count too - but only the part inside the scanned
        # folder: the folder's own location (C:\Users\<login>) is not published
        rel = str(f.relative_to(path)) if path.is_dir() else f.name
        if path.is_dir():
            hits = drop_upstream_emails(hits, Path(rel).as_posix(), lambda p: (path / p).is_file())
        for t in terms:
            if term_pattern(t).search(rel.lower()):
                hits.append({"kind": "private-term-in-filename", "line": 0, "excerpt": _mask(t)})
        if hits:
            report[str(f)] = hits
        elif stamp is not None and len(report) == before:
            clean_now[key] = stamp
            changed = True
            new_sums.append(ckey)
    if cached and (changed or len(clean_now) != len(clean)):
        _save_clean(fp, clean_now, new_sums)
    return report


VENDOR_DIR = re.compile(r"^(?:.*/)?vendor/([^/]+)/")


def vendored_crate(rel, exists):
    """The crate folder when `rel` ('/' separated) lies in a cargo-vendored crate, else None. Proven, not guessed:
    the folder must hold .cargo-checksum.json (`exists(path)` answers for the working tree or the pushed commit)."""
    m = VENDOR_DIR.match(str(rel).replace("\\", "/"))
    if not m:
        return None
    crate = str(rel).replace("\\", "/")[:m.end()]
    return crate if exists(crate + ".cargo-checksum.json") else None


def drop_upstream_emails(hits, rel, exists):
    """2026-10-16 (gorilla-size): a vendored crate's manifest names its authors' public addresses. They cannot be
    edited (cargo checks every file's hash) and they are upstream's, published on crates.io already; refusing them
    made every push of a vendored Rust repository impossible. Only EMAIL findings are dropped, only inside a proven
    vendored crate; secrets, user paths, private terms and profile data still fail there."""
    if not hits or vendored_crate(rel, exists) is None:
        return hits
    return [h for h in hits if h.get("kind") != "email"]


def push_files(repo, rng):
    """Files a push publishes: added, copied, modified or renamed in the commit range `rng` (A..B). Fails closed."""
    import subprocess
    from fieldkit import proc as fkproc
    r = fkproc.run(["git", "-C", str(repo), "diff", "--name-only", "-z", "--no-renames", "--diff-filter=ACMR", rng],
                       capture_output=True)
    if r.returncode != 0:
        raise ValueError(f"git could not list the range {rng}: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return [f for f in r.stdout.decode("utf-8", "replace").split("\0") if f]


READ_AT_ONCE = 16 * 1024 * 1024              # bytes of pushed files held at one time: a 2 GB computer checks pushes too
COMMITS_AT_ONCE = 50
# Every form the person's own git settings could change is said here: `diff.noprefix` or `color.ui=always` made the
# check pass with nothing read (Zero, 2026-12-24).
SHOW = ["-c", "core.quotePath=false", "-c", "log.showRoot=true", "-c", "log.showSignature=false", "show",
        "--format=commit %H", "--no-renames", "-p", "--unified=0", "--no-color", "--no-ext-diff", "--no-textconv",
        "--submodule=short", "--src-prefix=a/", "--dst-prefix=b/"]


def _git_bytes(repo, *args, data=None):
    """-> what git printed, or None when it failed."""
    from fieldkit import proc as fkproc
    r = fkproc.run(["git", "-C", str(repo), *args], capture_output=True, input=data)
    return r.stdout if r.returncode == 0 else None


def _read_groups(sized):
    """[(name, bytes)] -> lists of names: together at most READ_AT_ONCE, a bigger file alone."""
    group, held = [], 0
    for name, size in sized:
        if group and held + size > READ_AT_ONCE:
            yield group
            group, held = [], 0
        group.append(name)
        held += size
    if group:
        yield group


def _asked(tip, files):
    return "".join(f"{tip}:{f}\n" for f in files).encode("utf-8", "surrogateescape")


def _cut(out, files):
    """The answer of `git cat-file --batch` for `files`, cut into each one's bytes; None from where it ends early on."""
    at = 0
    for f in files:
        end = out.find(b"\n", at)
        head = out[at:max(end, at)].split()
        size = int(head[2]) if len(head) == 3 and head[1] == b"blob" else -1
        data = out[end + 1:end + 1 + size] if size >= 0 else b""
        at = end + size + 2 if len(data) == size else len(out)
        yield f, data if len(data) == size else None


def _blobs(repo, tip, files):
    """Yield (file, its bytes in commit `tip`, or None when they cannot be read): one git for the sizes and one per
    READ_AT_ONCE bytes. One git per file took 15 s for a push that joins main (187 files, 2026-12-24)."""
    asked = [f for f in files if "\n" not in f]              # git is asked by lines: such a name is never matched to an answer
    said = _git_bytes(repo, "cat-file", "--batch-check=%(objecttype) %(objectsize)", data=_asked(tip, asked)) or b""
    sizes = {f: int(x.split()[1]) for f, x in zip(asked, said.split(b"\n")) if x.startswith(b"blob ")}
    yield from ((f, None) for f in files if f not in sizes)
    for group in _read_groups(sizes.items()):
        yield from _cut(_git_bytes(repo, "cat-file", "--batch", data=_asked(tip, group)) or b"", group)


def push_check(repo, rng, terms=None):
    """-> {"files": n, "report": {path: [findings]}, "profile": [paths with browser profile data]}
    Scans each file AS IT IS IN THE PUSHED COMMIT, not the working copy, so what is checked is exactly what reaches the
    remote. Profile data is matched on the repository path as well."""
    terms = private_terms() if terms is None else terms
    tip = rng.split("..")[-1] or "HEAD"
    files = push_files(repo, rng)
    report = {}
    in_tip = lambda p: _git_bytes(repo, "cat-file", "-e", f"{tip}:{p}") is not None
    for rel, data in _blobs(repo, tip, files):
        if data is None:
            report[rel] = [not_scanned("not readable from the pushed commit")]
            continue
        hits = profile_findings(rel, data)
        hits += scan_text(_as_text(data), terms) if len(data) <= LARGE_LIMIT else [not_scanned("over the size limit")]
        hits = drop_upstream_emails(hits, rel, in_tip)
        if hits:
            report[rel] = hits
    report.update(push_history(repo, rng, terms, seen=report))
    profile = [p for p, h in report.items() if any(x["kind"] in PROFILE_KINDS for x in h)]
    return {"files": len(files), "report": report, "profile": profile}


def _messages(repo, commits, terms):
    """Findings in the messages of `commits`, which are as public as the files. An address in one is a co-author line:
    the identity guard's work."""
    said = _git_bytes(repo, "show", "-s", "--format=%H%x00%B%x00", *commits)
    parts = (said or b"").decode("utf-8", "replace").split("\0")
    told = {parts[i].strip(): parts[i + 1] for i in range(0, len(parts) - 1, 2)}
    out = {}
    for c in commits:
        hits = scan_text(told[c], terms, allow_emails=True) if c in told else [not_scanned("the message was not read")]
        if hits:
            out[f"{c[:9]}:commit message"] = hits
    return out


def _file_named(line, cur):
    """The file a header line names; '' for a file that is gone; `cur` when the line names none."""
    if line.startswith(('+++ b/', '+++ "b/')):
        return line.rstrip("\t").replace('"', "")[6:]
    return "" if line.startswith("+++ /dev/null") else cur


def _added_by(lines):
    """What the patch of one commit adds -> {file: [lines]}, or None when it stands in a form this does not know. What
    a file holds always stands behind a sign, so no line of a file is taken for a header."""
    files, cur, part = {}, None, "commit"
    for line in lines:
        if line.startswith("diff --"):
            cur, part = None, "head"
        elif line.startswith("@@"):
            part = "body"
            if cur is None:
                return None
        elif part == "commit" and line.strip():
            return None
        elif part == "head":
            cur = _file_named(line, cur)
        elif cur and line.startswith("+"):
            files.setdefault(cur, []).append(line[1:])
    return files


def _added_lines(text):
    """The text of `git show -p` for some commits -> {commit: {file: [the lines it adds]}}. A commit that could not be
    understood is left out: the caller reports it as not read."""
    patches = {}
    for line in text.split("\n"):
        if line.startswith("commit "):
            patches[line[7:].strip()] = lines = []
        elif patches:
            lines.append(line)
    read = {c: _added_by(lines) for c, lines in patches.items()}
    return {c: files for c, files in read.items() if files is not None}


def push_history(repo, rng, terms, seen=None):
    """Findings in what EACH commit of the push adds, not only in the last one: a push publishes every commit, so a
    line added in one commit and removed in the next is still public. 2026-10-16: a fake user path added and then
    removed in gorilla-size's history passed the old check, which read only the tip. Keys: '<commit>:<path>'.
    Text lines only (git prints 'Binary files differ' for binaries; the tip check reads binaries)."""
    base, _, tip = rng.partition("..")
    tip = tip or "HEAD"
    kind = (_git_bytes(repo, "cat-file", "-t", base) or b"").strip() if base else b"tree"
    listed = _git_bytes(repo, "rev-list", tip if kind == b"tree" else rng)
    if listed is None:
        return {f"history {rng}": [not_scanned("the commits of the push could not be listed")]}
    seen_keys = {(p, h["kind"], h.get("excerpt")) for p, hs in (seen or {}).items() for h in hs}
    commits, out = listed.decode("ascii", "replace").split(), {}
    for i in range(0, len(commits), COMMITS_AT_ONCE):
        part = commits[i:i + COMMITS_AT_ONCE]
        out.update(_messages(repo, part, terms))
        said = _git_bytes(repo, *SHOW, *part)
        added = _added_lines((said or b"").decode("utf-8", "replace"))
        for c in part:
            if c not in added:
                out[f"{c[:9]}:changes"] = [not_scanned("what this commit adds was not read")]
                continue
            exists = lambda p, c=c: _git_bytes(repo, "cat-file", "-e", f"{c}:{p}") is not None
            for rel, lines in added[c].items():
                hits = profile_findings(rel, b"") + scan_text("\n".join(lines), terms)
                hits = drop_upstream_emails(hits, rel, exists)
                hits = [h for h in hits if (rel, h["kind"], h.get("excerpt")) not in seen_keys]
                if hits:
                    out[f"{c[:9]}:{rel}"] = hits
    return out


PRE_PUSH = """#!/bin/sh
# Installed by: fieldkit privacy install-hook (owner 2026-10-16: nothing private reaches GitHub).
# Every push is scanned AS PUSHED: secrets, personal paths and names, emails, and browser profile data
# (bookmarks, history, cookies, passwords, sessions). Any finding refuses the push.
z=0000000000000000000000000000000000000000
while read lref lsha rref rsha; do
  [ "$lsha" = "$z" ] && continue
  if [ "$rsha" = "$z" ]; then
    # a new branch or tag: only the commits the remote does not have yet. Nothing new (a tag on a pushed commit):
    # nothing to check. A new history: from the EMPTY TREE, so the first commit is checked too (2026-10-16:
    # root..tip left the root commit's 753 files out; a tag on an already-pushed commit re-checked all history)
    [ -z "$(git rev-list "$lsha" --not --remotes | head -n 1)" ] && continue
    base=$(git rev-list --boundary "$lsha" --not --remotes | sed -n 's/^-//p' | head -n 1)
    [ -z "$base" ] && base=$(git hash-object -t tree /dev/null)
    rng="$base..$lsha"
  else
    rng="$rsha..$lsha"
  fi
  {fieldkit} privacy push-check . --range "$rng" || { echo "pre-push: refused, see the findings above"; exit 1; }
  # a patch-set repository: every platform's selection must apply to pristine upstream before the set is published
  # (2026-10-16: the shared 158 set had been proven on Linux only; on Windows 008 and 098 became hand jobs)
  if [ -f config/patch_policy.json ] && [ -d patches ] && \
     [ -n "$(git diff --name-only "$rng" -- patches config/patch_policy.json 2>/dev/null | head -n 1)" ]; then
    {fieldkit} build-harness set-proof patchset=. platform=all || {
      echo "pre-push: refused, the patch set does not apply on every platform (set-proof above)"; exit 1; }
  fi
  # the owner's recorded pref decisions (written by record_decisions.py, the OWNER): an agent changing them to make
  # a check pass is what the record exists to stop (2026-09-26). Same rule as the owner repo's pre-commit hook.
  if [ -n "$(git diff --name-only "$rng" -- decisions/gorilla_decisions.json 2>/dev/null | head -n 1)" ] && \
     [ "$GORILLA_OWNER_APPROVED" != "1" ]; then
    echo "pre-push: refused, decisions/gorilla_decisions.json changed: the owner's record; push with GORILLA_OWNER_APPROVED=1"
    exit 1
  fi
done
exit 0
"""


def install_hook(repo, fieldkit_cmd):
    """Write .git/hooks/pre-push (the repository's own hooks folder, never committed). -> its path."""
    import subprocess
    from fieldkit import proc as fkproc
    r = fkproc.run(["git", "-C", str(repo), "rev-parse", "--git-path", "hooks"], capture_output=True, text=True)
    if r.returncode != 0:
        raise ValueError(f"{repo} is not a git repository")
    hooks = Path(r.stdout.strip())
    hooks = hooks if hooks.is_absolute() else Path(repo) / hooks
    hooks.mkdir(parents=True, exist_ok=True)
    p = hooks / "pre-push"
    if p.exists() and "fieldkit privacy" not in p.read_text(encoding="utf-8", errors="replace"):
        raise ValueError(f"{p} exists and is not ours: merge it by hand")
    # 2026-10-16, Windows: the hook is run by Git's sh, which reads C:\Users\... as C:Users... ("command not found"),
    # so every push was refused. Forward slashes work for Git for Windows' sh and for Windows itself; quoting keeps a
    # path with spaces one word.
    import shlex
    p.write_text(PRE_PUSH.replace("{fieldkit}", shlex.quote(str(fieldkit_cmd).replace("\\", "/"))),
                 encoding="utf-8", newline="\n")
    p.chmod(0o755)
    return p
