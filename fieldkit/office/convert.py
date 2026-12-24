"""Deterministic local MarkItDown-equivalent document converter (0 API keys, 100% offline for local files).

Supports:
- Zero-dependency Python stdlib core:
  - Plain text (`.txt`, `.md`, `.markdown`, `.log`, `.cfg`, `.ini`, `.toml`, `.yaml`, `.yml`, `.rst`, code files)
  - `.json` / `.jsonl` including a dedicated Gorilla OpenCode raw export decoder (`messages[].parts`, strips
    opaque `thought_signature` blobs, preserves every message and `tool_call` <-> `tool_result` pair with counts)
  - `.csv` / `.tsv` -> Markdown tables
  - `.html` / `.htm` -> Markdown headings, links, lists, tables, code blocks, paragraphs (strips `<script>`/`<style>`)
  - `.xml` / `.rss` / `.atom` -> structured Markdown outline/feed entries
  - `.eml` -> RFC822 headers + plain/HTML body + attachment inventory
  - `.ipynb` -> Markdown cells + fenced code cells + cell outputs
  - `.epub` -> OPF spine walk + HTML-to-Markdown chapters
  - `.zip` -> bounded recursive conversion of archive members (zip-slip & size guarded)
  - `.docx` / `.xlsx` / `.pptx` -> rich `fieldkit.office.read` converters with stdlib ZIP+XML fallback when optional
    packages are absent
- Office, PDF & binary formats (local libraries, plus isolated `~/.gorilla-opencode/tools/markitdown` site-packages):
  - `.pdf` -> `pdftotext` / `pypdfium2` / `pdfminer` + automatic local OCR fallback on scanned pages
  - `.xls` -> `xlrd`
  - `.msg` -> `olefile` (with CFB UTF-16LE/ASCII stream fallback)
- Media (100% local, zero cloud APIs):
  - Images (`.png`, `.jpg`, `.jpeg`, `.webp`, `.tiff`, `.tif`, `.bmp`, `.gif`) -> EXIF metadata + local OCR (`image.ocr`)
  - Audio (`.mp3`, `.wav`, `.m4a`, `.ogg`, `.flac`) -> local header info + offline `whisper` / `faster-whisper` when
    installed under `~/.gorilla-opencode/models/`
- Token economy:
  - Writes complete converted Markdown to `--out` or `~/.gorilla-opencode/cache/converted/<stem>-<sha12>.md`
  - Supports `--lines START:END` (1-based inclusive) and `--summary-only` so agents inspect metadata and exact line
    slices without flooding context windows.
"""
from __future__ import annotations

import csv
import email
from email import policy as email_policy
import hashlib
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import wave
import xml.etree.ElementTree as ET
import zipfile

from fieldkit import proc as fkproc
from . import read as office_read

TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".log", ".cfg", ".ini", ".conf", ".toml", ".yaml", ".yml",
    ".rst", ".env.example", ".py", ".go", ".js", ".ts", ".tsx", ".jsx", ".sh", ".ps1", ".sql", ".c", ".h", ".cpp", ".rs",
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif", ".bmp", ".gif"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".flac"}
MAX_ZIP_BYTES = 64 * 1024 * 1024
MAX_ZIP_FILES = 200


class ConvertError(Exception):
    """Raised when an input cannot be converted locally."""


def _inject_isolated_site_packages() -> Path | None:
    """Attach `~/.gorilla-opencode/tools/markitdown` site-packages if present (keeps Go binary `CGO_ENABLED=0`)."""
    root = Path(os.environ.get("GORILLA_OPENCODE_HOME") or (Path.home() / ".gorilla-opencode")) / "tools" / "markitdown"
    if not root.is_dir():
        return None
    candidates = [
        root / "Lib" / "site-packages",
        root / "site-packages",
        *sorted(root.glob("lib/python*/site-packages")),
    ]
    for sp in candidates:
        if sp.is_dir():
            s = str(sp)
            if s not in sys.path:
                sys.path.insert(0, s)
            return sp
    return None


def default_cache_dir() -> Path:
    base = Path(os.environ.get("GORILLA_OPENCODE_HOME") or (Path.home() / ".gorilla-opencode"))
    d = base / "cache" / "converted"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for blk in iter(lambda: fh.read(1 << 16), b""):
            h.update(blk)
    return h.hexdigest()


def _md_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    norm = [[str(c).replace("\r", " ").replace("\n", " ").replace("|", "\\|").strip() for c in r] + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(norm[0]) + " |", "|" + "---|" * width]
    lines += ["| " + " | ".join(r) + " |" for r in norm[1:]]
    return "\n".join(lines)


class _HTMLToMarkdown(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._skip = 0
        self._href: str | None = None
        self._link_buf: list[str] = []
        self._in_pre = False
        self._in_code = False
        self._list_stack: list[str] = []
        self._ol_index: list[int] = []
        self._in_table = False
        self._table_rows: list[list[str]] = []
        self._cur_row: list[str] | None = None
        self._cur_cell: list[str] | None = None

    def _emit(self, s: str) -> None:
        if self._skip > 0:
            return
        if self._cur_cell is not None:
            self._cur_cell.append(s)
        elif self._href is not None:
            self._link_buf.append(s)
        else:
            self.out.append(s)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = dict(attrs)
        if t in ("script", "style", "noscript", "template"):
            self._skip += 1
            return
        if self._skip > 0:
            return
        if t in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._emit(f"\n\n{'#' * int(t[1])} ")
        elif t in ("p", "div", "section", "article", "header", "footer", "blockquote"):
            self._emit("\n\n" + ("> " if t == "blockquote" else ""))
        elif t == "br":
            self._emit("\n")
        elif t == "hr":
            self._emit("\n\n---\n\n")
        elif t in ("strong", "b"):
            self._emit("**")
        elif t in ("em", "i"):
            self._emit("*")
        elif t == "pre":
            self._in_pre = True
            self._emit("\n\n```\n")
        elif t == "code" and not self._in_pre:
            self._in_code = True
            self._emit("`")
        elif t == "a":
            self._href = attr_map.get("href") or ""
            self._link_buf = []
        elif t == "img":
            alt = (attr_map.get("alt") or "image").strip()
            src = (attr_map.get("src") or "").strip()
            if src:
                self._emit(f"![{alt}]({src})")
        elif t == "ul":
            self._list_stack.append("ul")
        elif t == "ol":
            self._list_stack.append("ol")
            self._ol_index.append(0)
        elif t == "li":
            indent = "  " * max(0, len(self._list_stack) - 1)
            if self._list_stack and self._list_stack[-1] == "ol":
                self._ol_index[-1] += 1
                self._emit(f"\n{indent}{self._ol_index[-1]}. ")
            else:
                self._emit(f"\n{indent}- ")
        elif t == "table":
            self._in_table = True
            self._table_rows = []
        elif t == "tr" and self._in_table:
            self._cur_row = []
        elif t in ("td", "th") and self._cur_row is not None:
            self._cur_cell = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "template"):
            self._skip = max(0, self._skip - 1)
            return
        if self._skip > 0:
            return
        if t in ("h1", "h2", "h3", "h4", "h5", "h6", "p"):
            self._emit("\n\n")
        elif t in ("strong", "b"):
            self._emit("**")
        elif t in ("em", "i"):
            self._emit("*")
        elif t == "pre":
            self._in_pre = False
            self._emit("\n```\n\n")
        elif t == "code" and self._in_code:
            self._in_code = False
            self._emit("`")
        elif t == "a" and self._href is not None:
            label = "".join(self._link_buf).strip() or self._href
            href = self._href
            self._href = None
            self._link_buf = []
            self._emit(f"[{label}]({href})" if href else label)
        elif t == "ul" and self._list_stack:
            self._list_stack.pop()
            self._emit("\n")
        elif t == "ol" and self._list_stack:
            self._list_stack.pop()
            if self._ol_index:
                self._ol_index.pop()
            self._emit("\n")
        elif t in ("td", "th") and self._cur_row is not None and self._cur_cell is not None:
            self._cur_row.append("".join(self._cur_cell).strip())
            self._cur_cell = None
        elif t == "tr" and self._cur_row is not None:
            if any(self._cur_row):
                self._table_rows.append(self._cur_row)
            self._cur_row = None
        elif t == "table" and self._in_table:
            self._in_table = False
            if self._table_rows:
                self.out.append("\n\n" + _md_table(self._table_rows) + "\n\n")
            self._table_rows = []

    def handle_data(self, data: str) -> None:
        if self._skip > 0:
            return
        if self._in_pre:
            self._emit(data)
        else:
            collapsed = re.sub(r"[ \t\r\n]+", " ", data)
            if collapsed:
                self._emit(collapsed)

    def markdown(self) -> str:
        raw = "".join(self.out)
        lines = [ln.rstrip() for ln in raw.splitlines()]
        cleaned = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
        return cleaned


def html_to_markdown(html_text: str) -> str:
    parser = _HTMLToMarkdown()
    parser.feed(html_text)
    parser.close()
    return parser.markdown()


def _strip_thought_signatures(obj):
    """Recursively strip opaque `thought_signature` / `thoughtSignature` blobs while preserving all content."""
    if isinstance(obj, dict):
        return {
            k: _strip_thought_signatures(v)
            for k, v in obj.items()
            if k not in ("thought_signature", "thoughtSignature")
        }
    if isinstance(obj, list):
        return [_strip_thought_signatures(x) for x in obj]
    return obj


def _is_gorilla_session_export(data) -> bool:
    if not isinstance(data, dict):
        return False
    msgs = data.get("messages")
    if not isinstance(msgs, list) or not msgs:
        return False
    first = msgs[0]
    return isinstance(first, dict) and ("parts" in first or "role" in first)


def _convert_gorilla_json(data: dict) -> tuple[str, dict]:
    """Dedicated Gorilla OpenCode JSON session decoder: strips `thought_signature`, preserves every message & tool pair."""
    session_meta = data.get("session") if isinstance(data.get("session"), dict) else data
    sid = session_meta.get("id") or data.get("session_id") or "unknown"
    title = session_meta.get("title") or data.get("title") or "Gorilla OpenCode Session"
    msgs = data.get("messages") or []

    tool_calls: dict[str, dict] = {}
    tool_results: dict[str, dict] = {}
    blocks: list[str] = [
        f"# {title}",
        "",
        f"- **Session ID:** `{sid}`",
    ]
    if session_meta.get("started_in") or data.get("cwd"):
        blocks.append(f"- **Workspace:** `{session_meta.get('started_in') or data.get('cwd')}`")

    msg_blocks: list[str] = []
    for idx, msg in enumerate(msgs, 1):
        if not isinstance(msg, dict):
            continue
        role = str(msg.get("role") or "unknown")
        model = str(msg.get("model") or "")
        ts = msg.get("created_at") or msg.get("CreatedAt") or ""
        hdr = f"## [{idx}] {role.upper()}"
        if model:
            hdr += f" (`{model}`)"
        if ts:
            hdr += f" — `{ts}`"
        parts_out: list[str] = [hdr, ""]
        raw_parts = msg.get("parts")
        if isinstance(raw_parts, str):
            try:
                raw_parts = json.loads(raw_parts)
            except ValueError:
                raw_parts = [{"type": "text", "data": {"text": raw_parts}}]
        if not isinstance(raw_parts, list):
            if msg.get("content"):
                parts_out.append(str(msg["content"]))
        else:
            for part in raw_parts:
                part = _strip_thought_signatures(part)
                if not isinstance(part, dict):
                    parts_out.append(str(part))
                    continue
                ptype = str(part.get("type") or "part")
                pdata = part.get("data") if "data" in part else part
                if ptype == "text":
                    txt = pdata.get("text") if isinstance(pdata, dict) else pdata
                    if txt is None and isinstance(pdata, dict):
                        txt = pdata.get("Text", "")
                    parts_out.append(str(txt or ""))
                elif ptype in ("reasoning", "thinking"):
                    rtxt = pdata.get("thinking") if isinstance(pdata, dict) else pdata
                    if not rtxt and isinstance(pdata, dict):
                        rtxt = pdata.get("text") or ""
                    if str(rtxt or "").strip():
                        parts_out.append(f"<details><summary>Reasoning</summary>\n\n{str(rtxt).strip()}\n\n</details>")
                elif ptype in ("tool_call", "tool-call", "function_call"):
                    d = pdata if isinstance(pdata, dict) else {}
                    tc_id = str(d.get("id") or d.get("ID") or d.get("tool_call_id") or f"call-{len(tool_calls)+1}")
                    tname = str(d.get("name") or d.get("Name") or "?")
                    tinput = d.get("input") if "input" in d else d.get("Input", d.get("arguments", ""))
                    tool_calls[tc_id] = {"name": tname, "msg": idx}
                    inp_str = tinput if isinstance(tinput, str) else json.dumps(tinput, ensure_ascii=False)
                    parts_out.append(f"### Tool Call `{tname}` (`id={tc_id}`)\n```json\n{inp_str}\n```")
                elif ptype in ("tool_result", "tool-result", "function_call_output"):
                    d = pdata if isinstance(pdata, dict) else {}
                    tc_id = str(d.get("tool_call_id") or d.get("ToolCallID") or d.get("id") or f"res-{len(tool_results)+1}")
                    tname = str(d.get("name") or d.get("Name") or tool_calls.get(tc_id, {}).get("name") or "?")
                    is_err = bool(d.get("is_error") or d.get("IsError"))
                    content = str(d.get("content") if "content" in d else d.get("Content", ""))
                    tool_results[tc_id] = {"name": tname, "is_error": is_err, "msg": idx}
                    status_tag = "ERROR" if is_err else "OK"
                    parts_out.append(f"### Tool Result `{tname}` (`id={tc_id}`, {status_tag})\n```text\n{content}\n```")
                elif ptype == "finish":
                    d = pdata if isinstance(pdata, dict) else {}
                    reason = d.get("reason") or d.get("Reason") or ""
                    err_m = d.get("error") or d.get("Error") or d.get("message") or ""
                    line = f"_Finish: `{reason}`" + (f" — {err_m}_" if err_m else "_")
                    parts_out.append(line)
                else:
                    parts_out.append(f"### {ptype}\n```json\n{json.dumps(pdata, ensure_ascii=False, indent=2)}\n```")
        msg_blocks.append("\n\n".join(x for x in parts_out if x != ""))

    paired = len(set(tool_calls) & set(tool_results))
    blocks.append(f"- **Messages:** `{len(msgs)}` | **Tool Calls:** `{len(tool_calls)}` | **Tool Results:** `{len(tool_results)}` | **Paired Calls:** `{paired}`")
    blocks.append("")
    blocks.extend(msg_blocks)
    stats = {
        "messages_count": len(msgs),
        "tool_calls_count": len(tool_calls),
        "tool_results_count": len(tool_results),
        "tool_pairs_count": paired,
        "unmatched_tool_calls": sorted(set(tool_calls) - set(tool_results)),
    }
    return "\n\n".join(blocks).strip() + "\n", stats


def _convert_json_file(path: Path) -> tuple[str, dict]:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    if path.suffix.lower() == ".jsonl":
        rows = []
        for i, ln in enumerate(raw.splitlines(), 1):
            if not ln.strip():
                continue
            try:
                obj = _strip_thought_signatures(json.loads(ln))
                rows.append(f"## Record {i}\n```json\n{json.dumps(obj, ensure_ascii=False, indent=2)}\n```")
            except ValueError:
                rows.append(f"## Record {i} (raw)\n```text\n{ln}\n```")
        return f"# {path.name} ({len(rows)} JSONL records)\n\n" + "\n\n".join(rows) + "\n", {"records": len(rows)}

    data = json.loads(raw)
    if _is_gorilla_session_export(data):
        return _convert_gorilla_json(data)
    cleaned = _strip_thought_signatures(data)
    if isinstance(cleaned, list) and cleaned and all(isinstance(r, dict) for r in cleaned[:20]) and len(cleaned) <= 500:
        keys = list(dict.fromkeys(k for r in cleaned[:50] for k in r.keys()))
        if 1 <= len(keys) <= 12:
            table_rows = [keys] + [[json.dumps(r.get(k), ensure_ascii=False) if isinstance(r.get(k), (dict, list)) else str(r.get(k, "")) for k in keys] for r in cleaned]
            return f"# {path.name}\n\n" + _md_table(table_rows) + "\n", {"rows": len(cleaned)}
    return f"# {path.name}\n\n```json\n{json.dumps(cleaned, ensure_ascii=False, indent=2)}\n```\n", {}


def _convert_csv(path: Path, delimiter: str = ",") -> str:
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
        reader = csv.reader(fh, delimiter=delimiter)
        rows = [row for row in reader if any(c.strip() for c in row)]
    return f"# {path.name}\n\n" + (_md_table(rows) if rows else "(empty)") + "\n"


def _convert_xml(path: Path) -> str:
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    root = ET.fromstring(raw)
    lines = [f"# {path.name} (`<{root.tag.rsplit('}', 1)[-1]}>`)", ""]

    def walk(el: ET.Element, depth: int = 0) -> None:
        tag = el.tag.rsplit("}", 1)[-1]
        txt = (el.text or "").strip()
        attrs = " ".join(f"{k}={v!r}" for k, v in el.attrib.items())
        prefix = "  " * min(depth, 6) + "- "
        head = f"**{tag}**" + (f" ({attrs})" if attrs else "")
        if txt:
            lines.append(f"{prefix}{head}: {txt}")
        elif attrs or list(el):
            lines.append(f"{prefix}{head}")
        for ch in el:
            walk(ch, depth + 1)

    walk(root)
    return "\n".join(lines) + "\n"


def _convert_eml(path: Path) -> str:
    with path.open("rb") as fh:
        msg = email.message_from_binary_file(fh, policy=email_policy.default)
    lines = [
        f"# {msg.get('Subject') or path.name}",
        "",
        f"- **From:** {msg.get('From', '')}",
        f"- **To:** {msg.get('To', '')}",
        f"- **Date:** {msg.get('Date', '')}",
    ]
    if msg.get("Cc"):
        lines.append(f"- **Cc:** {msg.get('Cc')}")
    lines.append("")
    body_md = ""
    attachments: list[str] = []
    if msg.is_multipart():
        html_fallback = ""
        for part in msg.walk():
            disp = part.get_content_disposition()
            ctype = part.get_content_type()
            if disp == "attachment" or part.get_filename():
                attachments.append(f"- `{part.get_filename() or 'attachment'}` ({ctype})")
                continue
            if ctype == "text/plain" and not body_md:
                body_md = part.get_content().strip()
            elif ctype == "text/html" and not html_fallback:
                html_fallback = html_to_markdown(part.get_content())
        body_md = body_md or html_fallback
    else:
        ctype = msg.get_content_type()
        content = msg.get_content()
        body_md = html_to_markdown(content) if ctype == "text/html" else str(content).strip()
    lines.append(body_md or "(empty body)")
    if attachments:
        lines.extend(["", "## Attachments", *attachments])
    return "\n".join(lines) + "\n"


def _convert_ipynb(path: Path) -> str:
    nb = json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))
    lang = ((nb.get("metadata") or {}).get("kernelspec") or {}).get("language") or "python"
    blocks = [f"# {path.name}", ""]
    for idx, cell in enumerate(nb.get("cells") or [], 1):
        ctype = cell.get("cell_type", "")
        src = cell.get("source") or ""
        if isinstance(src, list):
            src = "".join(src)
        src = str(src).rstrip()
        if ctype == "markdown":
            blocks.append(src)
        elif ctype == "code":
            blocks.append(f"```{lang}\n{src}\n```")
            outs = []
            for out in cell.get("outputs") or []:
                if "text" in out:
                    t = "".join(out["text"]) if isinstance(out["text"], list) else str(out["text"])
                    outs.append(t.rstrip())
                elif isinstance(out.get("data"), dict) and "text/plain" in out["data"]:
                    tp = out["data"]["text/plain"]
                    outs.append(("".join(tp) if isinstance(tp, list) else str(tp)).rstrip())
                elif out.get("output_type") == "error":
                    outs.append(f"{out.get('ename', 'Error')}: {out.get('evalue', '')}")
            if outs:
                blocks.append("Output:\n```text\n" + "\n".join(outs) + "\n```")
        else:
            blocks.append(f"## Cell {idx} ({ctype})\n```text\n{src}\n```")
    return "\n\n".join(b for b in blocks if b) + "\n"


def _convert_epub(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        html_items: list[str] = []
        if "META-INF/container.xml" in names:
            cont = ET.fromstring(zf.read("META-INF/container.xml"))
            rf = cont.find(".//{*}rootfile")
            opf_path = rf.attrib.get("full-path", "") if rf is not None else ""
            if opf_path and opf_path in names:
                opf_dir = Path(opf_path).parent
                opf = ET.fromstring(zf.read(opf_path))
                manifest = {
                    it.attrib.get("id"): it.attrib.get("href", "")
                    for it in opf.findall(".//{*}manifest/{*}item")
                }
                for ref in opf.findall(".//{*}spine/{*}itemref"):
                    href = manifest.get(ref.attrib.get("idref", ""), "")
                    if href:
                        full = (opf_dir / href).as_posix().lstrip("./")
                        if full in names:
                            html_items.append(full)
        if not html_items:
            html_items = sorted(n for n in names if n.lower().endswith((".xhtml", ".html", ".htm")))
        chapters = [f"# {path.name}"]
        for item in html_items:
            md = html_to_markdown(zf.read(item).decode("utf-8", "replace"))
            if md.strip():
                chapters.append(md)
        return "\n\n---\n\n".join(chapters) + "\n"


def _docx_stdlib_fallback(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    paras = []
    for p in root.findall(".//{*}body/{*}p"):
        txt = "".join(t.text or "" for t in p.findall(".//{*}t")).strip()
        if txt:
            paras.append(txt)
    return "\n\n".join(paras)


def _xlsx_stdlib_fallback(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sroot.findall(".//{*}si"):
                shared.append("".join(t.text or "" for t in si.findall(".//{*}t")))
        sheets = sorted(n for n in zf.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
        out = []
        for sname in sheets:
            wroot = ET.fromstring(zf.read(sname))
            rows = []
            for r in wroot.findall(".//{*}sheetData/{*}row"):
                vals = []
                for c in r.findall("{*}c"):
                    t = c.attrib.get("t", "")
                    v_el = c.find("{*}v")
                    raw = v_el.text if v_el is not None and v_el.text is not None else ""
                    if t == "s" and raw.isdigit() and int(raw) < len(shared):
                        vals.append(shared[int(raw)])
                    else:
                        vals.append(raw)
                if any(x.strip() for x in vals):
                    rows.append(vals)
            out.append(f"## {Path(sname).stem}\n\n" + (_md_table(rows) if rows else "(empty)"))
        return "\n\n".join(out)


def _pptx_stdlib_fallback(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        slides = sorted(n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n))
        out = []
        for i, sname in enumerate(slides, 1):
            sroot = ET.fromstring(zf.read(sname))
            txts = [t.text.strip() for t in sroot.findall(".//{*}t") if t.text and t.text.strip()]
            out.append(f"## Slide {i}\n\n" + "\n".join(f"- {x}" for x in txts))
        return "\n\n".join(out)


def _convert_office_or_pdf(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".docx", ".xlsx", ".xlsm", ".pptx"):
        try:
            return office_read.read(path) + "\n"
        except ImportError:
            if ext == ".docx":
                return _docx_stdlib_fallback(path) + "\n"
            if ext in (".xlsx", ".xlsm"):
                return _xlsx_stdlib_fallback(path) + "\n"
            if ext == ".pptx":
                return _pptx_stdlib_fallback(path) + "\n"
            raise
    if ext == ".xls":
        import xlrd  # type: ignore[import-not-found]

        book = xlrd.open_workbook(str(path))
        out = []
        for sh in book.sheets():
            rows = [[str(sh.cell_value(r, c)) for c in range(sh.ncols)] for r in range(sh.nrows)]
            rows = [r for r in rows if any(x.strip() for x in r)]
            out.append(f"## {sh.name}\n\n" + (_md_table(rows) if rows else "(empty)"))
        return "\n\n".join(out) + "\n"
    if ext == ".msg":
        try:
            import olefile  # type: ignore[import-not-found]

            with olefile.OleFileIO(str(path)) as ole:
                def _stream_text(code: str) -> str:
                    u = f"__substg1.0_{code}001F"
                    a = f"__substg1.0_{code}001E"
                    if ole.exists(u):
                        return ole.openstream(u).read().decode("utf-16-le", "replace").rstrip("\x00")
                    if ole.exists(a):
                        return ole.openstream(a).read().decode("cp1252", "replace").rstrip("\x00")
                    return ""

                subj = _stream_text("0037") or path.name
                sender = _stream_text("0C1A")
                to = _stream_text("0E04")
                body = _stream_text("1000")
                return f"# {subj}\n\n- **From:** {sender}\n- **To:** {to}\n\n{body}\n"
        except ImportError:
            raw = path.read_bytes()
            utf16 = [s.decode("utf-16-le", "replace") for s in re.findall(b"(?:[ -~]\x00){8,}", raw)]
            return f"# {path.name}\n\n" + "\n\n".join(utf16[:50]) + "\n"
    if ext == ".pdf":
        text = ""
        try:
            text = office_read.read(path)
        except Exception:  # noqa: BLE001
            try:
                from pdfminer.high_level import extract_text  # type: ignore[import-not-found]

                text = extract_text(str(path))
            except Exception:  # noqa: BLE001
                text = ""
        if text.strip():
            return f"# {path.name}\n\n{text.strip()}\n"
        # Scanned PDF fallback -> render pages via pypdfium2 + local OCR
        try:
            import pypdfium2 as pdfium
            from ..image import ocr as img_ocr

            doc = pdfium.PdfDocument(str(path))
            ocr_pages = [f"# {path.name} (OCR)"]
            try:
                for idx in range(min(len(doc), 50)):
                    bmp = doc[idx].render(scale=2.0).to_pil()
                    fd, tmp_png = tempfile.mkstemp(prefix="fk-pdf-ocr-", suffix=".png")
                    os.close(fd)
                    try:
                        bmp.save(tmp_png, format="PNG")
                        res = img_ocr.read(tmp_png)
                        ocr_pages.append(f"## Page {idx + 1}\n\n{res.get('text', '').strip()}")
                    finally:
                        Path(tmp_png).unlink(missing_ok=True)
            finally:
                doc.close()
            return "\n\n".join(ocr_pages) + "\n"
        except Exception as exc:  # noqa: BLE001
            raise ConvertError(f"PDF contained no extractable text and local OCR fallback failed: {exc}") from exc
    raise ConvertError(f"unsupported Office/PDF extension: {ext}")


def _convert_image(path: Path) -> str:
    from ..image import ocr as img_ocr

    lines = [f"# {path.name}", ""]
    try:
        from PIL import Image, ExifTags

        im = Image.open(path)
        lines.append(f"- **Format:** `{im.format}` | **Dimensions:** `{im.width}x{im.height}` | **Mode:** `{im.mode}`")
        exif = im.getexif()
        if exif:
            for tag_id, val in list(exif.items())[:20]:
                tname = ExifTags.TAGS.get(tag_id, str(tag_id))
                if isinstance(val, (str, int, float)) and str(val).strip():
                    lines.append(f"- **EXIF {tname}:** `{str(val)[:200]}`")
    except Exception:  # noqa: BLE001
        pass
    try:
        res = img_ocr.read(str(path))
        lines.extend(["", "## OCR Text", "", res.get("text", "").strip() or "(no text detected)"])
    except Exception as exc:  # noqa: BLE001
        lines.extend(["", "## OCR Text", "", f"(OCR unavailable: {exc})"])
    return "\n".join(lines) + "\n"


def _convert_audio(path: Path) -> str:
    lines = [f"# {path.name}", ""]
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as wf:
                dur = wf.getnframes() / float(wf.getframerate() or 1)
                lines.append(
                    f"- **Channels:** `{wf.getnchannels()}` | **Sample Rate:** `{wf.getframerate()} Hz` | **Duration:** `{dur:.2f}s`"
                )
        except wave.Error:
            pass
    # Strictly offline transcription: faster-whisper or whisper.cpp using local weights under ~/.gorilla-opencode/models
    models_root = Path(os.environ.get("GORILLA_OPENCODE_HOME") or (Path.home() / ".gorilla-opencode")) / "models"
    transcript = ""
    try:
        from faster_whisper import WhisperModel  # type: ignore[import-not-found]

        local_dirs = sorted(models_root.glob("*whisper*")) if models_root.is_dir() else []
        if local_dirs:
            model = WhisperModel(str(local_dirs[0]), device="cpu", local_files_only=True)
            segs, _ = model.transcribe(str(path))
            transcript = "\n".join(s.text.strip() for s in segs if s.text.strip())
    except Exception:  # noqa: BLE001
        pass
    if not transcript:
        whisper_exe = next((p for p in ("whisper-cli", "whisper-cpp") if fkproc.shutil.which(p)), None)
        gguf_bins = sorted(models_root.glob("ggml-*.bin")) if models_root.is_dir() else []
        if whisper_exe and gguf_bins:
            r = fkproc.run([whisper_exe, "-m", str(gguf_bins[0]), "-f", str(path), "-nt"], capture_output=True, text=True,
                           timeout=300, moving=True)
            if r.returncode == 0:
                transcript = (r.stdout or "").strip()
    lines.extend([
        "",
        "## Transcript",
        "",
        transcript or "(no local Whisper model installed under ~/.gorilla-opencode/models; cloud APIs are disabled by design)",
    ])
    return "\n".join(lines) + "\n"


def _convert_zip(path: Path, _depth: int = 0) -> str:
    if _depth > 2:
        return f"# {path.name}\n\n(nested archive depth limit reached)\n"
    sections = [f"# Archive `{path.name}`", ""]
    total_bytes = 0
    with zipfile.ZipFile(path) as zf:
        infos = zf.infolist()[:MAX_ZIP_FILES]
        sections.append(f"- **Entries:** `{len(zf.infolist())}`")
        sections.append("")
        with tempfile.TemporaryDirectory(prefix="fk-zip-conv-") as tmp:
            tmp_dir = Path(tmp)
            for idx, info in enumerate(infos, 1):
                if info.is_dir():
                    continue
                safe_name = Path(info.filename).name
                if not safe_name or info.file_size > MAX_ZIP_BYTES or (total_bytes + info.file_size) > MAX_ZIP_BYTES:
                    sections.append(f"## `{info.filename}` (skipped: {info.file_size:,} bytes)")
                    continue
                total_bytes += info.file_size
                dst = tmp_dir / f"{idx}-{safe_name}"
                dst.write_bytes(zf.read(info))
                try:
                    sub_md, _ = convert_to_markdown(dst, _zip_depth=_depth + 1)
                    sections.append(f"## Entry `{info.filename}`\n\n{sub_md.strip()}")
                except Exception:  # noqa: BLE001
                    sections.append(f"## Entry `{info.filename}` ({info.file_size:,} bytes, binary)")
    return "\n\n---\n\n".join(sections) + "\n"


def convert_to_markdown(path: str | Path, *, _zip_depth: int = 0) -> tuple[str, dict]:
    """Convert any supported local file into clean Markdown + metadata stats, 100% offline with 0 API keys."""
    _inject_isolated_site_packages()
    p = Path(path)
    if not p.is_file():
        raise ConvertError(f"file does not exist: {p}")
    ext = p.suffix.lower()
    stats: dict = {"format": ext.lstrip(".") or "text"}

    if ext in (".json", ".jsonl"):
        md, extra = _convert_json_file(p)
        stats.update(extra)
        return md, stats
    if ext == ".csv":
        return _convert_csv(p, ","), stats
    if ext == ".tsv":
        return _convert_csv(p, "\t"), stats
    if ext in (".html", ".htm", ".xhtml"):
        raw = p.read_text(encoding="utf-8-sig", errors="replace")
        return html_to_markdown(raw) + "\n", stats
    if ext in (".xml", ".rss", ".atom", ".svg"):
        return _convert_xml(p), stats
    if ext == ".eml":
        return _convert_eml(p), stats
    if ext == ".ipynb":
        return _convert_ipynb(p), stats
    if ext == ".epub":
        return _convert_epub(p), stats
    if ext == ".zip":
        return _convert_zip(p, _depth=_zip_depth), stats
    if ext in (".docx", ".xlsx", ".xlsm", ".xls", ".pptx", ".pdf", ".msg"):
        return _convert_office_or_pdf(p), stats
    if ext in IMAGE_EXTS:
        return _convert_image(p), stats
    if ext in AUDIO_EXTS:
        return _convert_audio(p), stats
    if ext in TEXT_EXTS or not ext:
        raw = p.read_text(encoding="utf-8-sig", errors="replace")
        return raw if raw.endswith("\n") else raw + "\n", stats

    # Unknown extension: inspect bytes; decode UTF-8 text cleanly, refuse opaque binary
    sample = p.read_bytes()[:8192]
    if b"\x00" in sample:
        raise ConvertError(f"unsupported binary format: {ext or p.name}")
    raw = p.read_text(encoding="utf-8-sig", errors="replace")
    return raw if raw.endswith("\n") else raw + "\n", stats


def parse_line_range(spec: str | None, total_lines: int) -> tuple[int, int]:
    """Parse `START:END` (1-based inclusive) into clamped `(start, end)`."""
    if not spec:
        return 1, total_lines
    m = re.fullmatch(r"\s*(\d+)\s*:\s*(\d+)?\s*", str(spec))
    if not m:
        raise ConvertError(f"invalid --lines range {spec!r}; expected START:END (1-based, e.g. 1:120)")
    start = max(1, int(m.group(1)))
    end = int(m.group(2)) if m.group(2) else total_lines
    if end < start:
        raise ConvertError(f"invalid --lines range {spec!r}: end < start")
    return min(start, max(1, total_lines)), min(end, total_lines)


def convert_file(
    path: str | Path,
    *,
    out_path: str | Path | None = None,
    cache_dir: str | Path | None = None,
    lines_spec: str | None = None,
    summary_only: bool = False,
) -> dict:
    """Convert `path` to Markdown on disk and return token-economical metadata + requested slice."""
    src = Path(path)
    if not src.is_file():
        raise ConvertError(f"file does not exist: {src}")
    src_sha = _sha256_file(src)
    md, stats = convert_to_markdown(src)
    md_bytes = md.encode("utf-8")
    md_sha = _sha256_bytes(md_bytes)
    all_lines = md.splitlines()
    total_lines = len(all_lines)

    if out_path:
        dest = Path(out_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        cdir = Path(cache_dir) if cache_dir else default_cache_dir()
        cdir.mkdir(parents=True, exist_ok=True)
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", src.stem).strip("_")[:60] or "doc"
        dest = cdir / f"{safe_stem}-{src_sha[:12]}.md"
    dest.write_bytes(md_bytes)

    s_line, e_line = parse_line_range(lines_spec, total_lines)
    sliced_text = "\n".join(all_lines[s_line - 1 : e_line]) if total_lines > 0 else ""
    preview = "\n".join(all_lines[:20])

    result = {
        "ok": True,
        "source": str(src),
        "source_sha256": src_sha,
        "output_path": str(dest),
        "output_sha256": md_sha,
        "format": stats.get("format", ""),
        "bytes": len(md_bytes),
        "total_lines": total_lines,
        "line_range": f"{s_line}:{e_line}" if lines_spec else f"1:{total_lines}",
        **{k: v for k, v in stats.items() if k != "format"},
    }
    if summary_only:
        result["preview"] = preview
    else:
        result["text"] = sliced_text
    return result
