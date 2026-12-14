"""CV export and the job-board parser check (G14.22, lesson 2026-11-09: Indeed said "Unable to read this file").

Job boards read a CV with a parser, not with eyes. The layout that failed was tab-aligned dates and "|" separators; a
plain layout (own line for dates, no tabs, no pipes, no tables or text boxes) read fine, as a PDF with a text layer.

  export(spec, out_pdf)  a CV spec (office create "docx" shape: title, blocks heading/paragraph/bullets) -> plain,
                         tightened DOCX (A4, small margins, Calibri) -> PDF by LibreOffice -> ats() on the result
  ats(path)              .docx or .pdf: -> {ok, problems, warnings, info}; a problem is something the parser failed on
"""
import re
from pathlib import Path

PIPE = re.compile(r"\S\s\|\s\S")


def _docx_text_parts(path):
    import zipfile
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        body = z.read("word/document.xml").decode("utf-8", "replace")
        extra = {n: z.read(n).decode("utf-8", "replace") for n in names
                 if re.match(r"word/(header|footer)\d*\.xml$", n)}
    return body, extra


def ats(path):
    path = Path(path)
    problems, warnings, info = [], [], {}
    ext = path.suffix.lower()
    if ext == ".docx":
        body, extra = _docx_text_parts(path)
        paras = re.findall(r"<w:p[ >].*?</w:p>", body, flags=re.S)
        tabs = sum(1 for p in paras if "<w:tab/>" in p and re.search(r"<w:t[ >]", p))
        text = "\n".join("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)) for p in paras)
        info.update(paragraphs=len(paras), chars=len(text))
        if tabs:
            problems.append(f"{tabs} paragraph(s) use a tab to align text (dates on the right): a parser reads them as one jumbled line; put the date on its own line")
        if "<w:txbxContent" in body:
            problems.append("text boxes: a parser skips their text; use normal paragraphs")
        if "<w:tbl>" in body or "<w:tbl " in body:
            warnings.append("a table: some parsers read it cell by cell in the wrong order; prefer plain paragraphs")
        if any(re.search(r"<w:t[ >]", x) for x in extra.values()):
            warnings.append("text in a header or footer: many parsers drop it; keep name and contact in the body")
        if not text.strip():
            problems.append("no text in the document body")
    elif ext == ".pdf":
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(str(path))
        text = "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
        info.update(pages=len(doc), chars=len(text.strip()))
        doc.close()
        if len(text.strip()) < 50:
            problems.append("no text layer (a scan or an image): a parser reads nothing; export from the Word file")
        if info["pages"] > 3:
            warnings.append(f"{info['pages']} pages: most CVs that parse well run 1 to 2 pages")
    else:
        raise ValueError(f"{path.name}: give a .docx or .pdf")
    pipes = sum(1 for ln in text.splitlines() if PIPE.search(ln))
    if pipes:
        problems.append(f"{pipes} line(s) use \" | \" as a separator (the layout Indeed refused); write them as separate lines")
    return {"ok": not problems, "file": str(path), "problems": problems, "warnings": warnings, "info": info,
            "next": "upload the PDF" if not problems else "fix the layout, then: fieldkit cv ats FILE"}


def build_docx(spec, out, pt=10.5):
    import docx
    from docx.shared import Cm, Pt
    d = docx.Document()
    for s in d.sections:
        s.page_width, s.page_height = Cm(21.0), Cm(29.7)
        s.left_margin = s.right_margin = Cm(1.8)
        s.top_margin = s.bottom_margin = Cm(1.5)
    st = d.styles
    for name in ("Normal", "List Bullet", "Title", "Heading 1", "Heading 2"):
        f = st[name].font
        f.name = "Calibri"
        f.size = Pt(pt + {"Title": 8, "Heading 1": 2, "Heading 2": 1}.get(name, 0))
        pf = st[name].paragraph_format
        pf.space_before = Pt(6 if name.startswith("Heading") else 0)
        pf.space_after = Pt(2)
        pf.line_spacing = 1.0
    if spec.get("title"):
        d.add_heading(spec["title"], level=0)
    for b in spec.get("blocks", []):
        if "heading" in b:
            d.add_heading(b["heading"], level=int(b.get("level", 1)))
        elif "paragraph" in b:
            d.add_paragraph(b["paragraph"])
        elif "bullets" in b:
            for x in b["bullets"]:
                d.add_paragraph(x, style="List Bullet")
    d.core_properties.author = spec.get("author", "")
    d.core_properties.last_modified_by = ""
    d.save(str(out))
    return Path(out)


def export(spec_path, out_pdf, pt=10.5):
    """-> {ok, docx, pdf, ats, pages, next}; raises LookupError when LibreOffice is missing."""
    import shutil
    import tempfile
    from ..office import render
    from .profile import load_yaml
    spec = load_yaml(spec_path)
    out_pdf = Path(out_pdf)
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    docx_path = out_pdf.with_suffix(".docx")
    build_docx(spec, docx_path, pt)
    with tempfile.TemporaryDirectory() as tmp:
        made = render.to_pdf(docx_path, tmp)
        shutil.copy2(made, out_pdf)
    r = ats(out_pdf)
    d = ats(docx_path)
    problems = d["problems"] + r["problems"]
    return {"ok": not problems, "docx": str(docx_path), "pdf": str(out_pdf), "pages": r["info"].get("pages"),
            "problems": problems, "warnings": d["warnings"] + r["warnings"],
            "next": f"upload {out_pdf}" if not problems else "fix the spec, then: fieldkit cv export SPEC OUT.pdf"}
