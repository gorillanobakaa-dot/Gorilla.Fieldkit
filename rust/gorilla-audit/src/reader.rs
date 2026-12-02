//! convert: read any file as Markdown, std only, offline, no model, no API key (in the spirit of
//! microsoft/markitdown). Text, code, JSON/JSONL, CSV/TSV, HTML/XML, notebooks, docx/xlsx/pptx/epub/odt, zip,
//! PDF text, SQLite (with WAL), image and audio metadata. Captions, speech and YouTube subtitles come only from a
//! local tool already on PATH (whisper, yt-dlp); without one the output says so instead of guessing.

use crate::inflate;
use crate::json::{self, Json};
use crate::proc;
use crate::sqlite::{Db, Val};
use std::fs;
use std::path::Path;
use std::process::Stdio;

const LIMIT: usize = 64 << 20;

pub fn convert(path: &str) -> Result<String, String> {
    if path.starts_with("http://") || path.starts_with("https://") {
        return youtube(path);
    }
    let p = Path::new(path);
    let data = fs::read(p).map_err(|e| format!("{}: {e}", p.display()))?;
    let ext = p.extension().map(|e| e.to_string_lossy().to_lowercase()).unwrap_or_default();
    Ok(format!("# {}\n\n{}", p.display(), bytes(&ext, &data, p)))
}

fn bytes(ext: &str, d: &[u8], p: &Path) -> String {
    if d.starts_with(b"SQLite format 3\0") { return sqlite_md(p); }
    if d.starts_with(b"%PDF") { return pdf(d); }
    if d.starts_with(b"PK\x03\x04") || d.starts_with(b"PK\x05\x06") { return zipped(ext, d); }
    if d.starts_with(b"\xff\xd8") || d.starts_with(b"\x89PNG") || d.starts_with(b"GIF8") || (d.starts_with(b"RIFF") && d.get(8..12) == Some(b"WEBP")) {
        return image(d, p);
    }
    if d.starts_with(b"ID3") || d.starts_with(b"fLaC") || d.starts_with(b"OggS") || (d.starts_with(b"RIFF") && d.get(8..12) == Some(b"WAVE")) || matches!(ext, "mp3" | "m4a" | "wav" | "flac" | "ogg" | "opus") {
        return audio(d, p);
    }
    let Some(t) = text_of(d) else { return strings(d) };
    match ext {
        "json" | "har" => json::parse(&t).map(|j| format!("```json\n{}\n```\n", j.pretty())).unwrap_or_else(|_| fence(&t, "json")),
        "jsonl" | "ndjson" => jsonl(&t, p),
        "ipynb" => notebook(&t),
        "csv" => table(&t, ','),
        "tsv" => table(&t, '\t'),
        "html" | "htm" | "xhtml" => html(&t),
        "xml" | "svg" | "plist" | "xaml" | "csproj" | "props" | "targets" => strip_tags(&t),
        "md" | "markdown" | "txt" | "text" | "log" | "" | "rst" | "org" => t,
        e => fence(&t, e),
    }
}

/// UTF-8, UTF-16 with BOM, or Latin-1 when nearly every byte is printable; None for binary.
fn text_of(d: &[u8]) -> Option<String> {
    if d.starts_with(&[0xff, 0xfe]) || d.starts_with(&[0xfe, 0xff]) {
        let le = d[0] == 0xff;
        let u: Vec<u16> = d[2..].chunks_exact(2).map(|c| if le { u16::from_le_bytes([c[0], c[1]]) } else { u16::from_be_bytes([c[0], c[1]]) }).collect();
        return Some(String::from_utf16_lossy(&u));
    }
    let d = d.strip_prefix(b"\xef\xbb\xbf").unwrap_or(d);
    if d.contains(&0) { return None; }
    if let Ok(s) = std::str::from_utf8(d) { return Some(s.to_string()); }
    let bad = d.iter().filter(|&&b| b < 9 || (b > 13 && b < 32)).count();
    if bad * 100 < d.len().max(1) { Some(d.iter().map(|&b| b as char).collect()) } else { None }
}

fn fence(t: &str, lang: &str) -> String {
    let f = if t.contains("```") { "````" } else { "```" };
    format!("{f}{lang}\n{}\n{f}\n", t.trim_end())
}

fn strings(d: &[u8]) -> String {
    let mut out = Vec::new();
    let mut cur = Vec::new();
    for &b in d {
        if (32..127).contains(&b) || b == b'\t' { cur.push(b) } else {
            if cur.len() >= 6 { out.push(String::from_utf8_lossy(&cur).into_owned()); }
            cur.clear();
        }
        if out.len() > 2000 { break; }
    }
    format!("Binary file, {} bytes; no reader for this format. Printable strings (6+ characters):\n\n{}\n", d.len(), fence(&out.join("\n"), ""))
}

fn cell(s: &str) -> String { s.replace('|', "\\|").replace(['\n', '\r'], " ") }

fn rows_md(rows: &[Vec<String>]) -> String {
    let w = rows.iter().map(|r| r.len()).max().unwrap_or(0);
    if w == 0 { return String::new(); }
    let mut o = String::new();
    for (i, r) in rows.iter().enumerate() {
        let mut r: Vec<String> = r.iter().map(|c| cell(c)).collect();
        r.resize(w, String::new());
        o.push_str(&format!("| {} |\n", r.join(" | ")));
        if i == 0 { o.push_str(&format!("|{}\n", "---|".repeat(w))); }
    }
    o
}

fn table(t: &str, sep: char) -> String {
    let mut rows = Vec::new();
    let (mut row, mut f, mut q) = (Vec::new(), String::new(), false);
    let mut it = t.chars().peekable();
    while let Some(c) = it.next() {
        match c {
            '"' if q && it.peek() == Some(&'"') => { f.push('"'); it.next(); }
            '"' => q = !q,
            c if c == sep && !q => row.push(std::mem::take(&mut f)),
            '\n' if !q => { row.push(std::mem::take(&mut f)); rows.push(std::mem::take(&mut row)); }
            '\r' if !q => {}
            c => f.push(c),
        }
    }
    if !f.is_empty() || !row.is_empty() { row.push(f); rows.push(row); }
    rows_md(&rows)
}

fn entity(s: &str) -> String {
    let mut o = String::with_capacity(s.len());
    let mut rest = s;
    while let Some(i) = rest.find('&') {
        o.push_str(&rest[..i]);
        rest = &rest[i..];
        let end = rest.find(';').filter(|&e| e < 10);
        let rep = end.and_then(|e| {
            let n = &rest[1..e];
            Some(match n {
                "amp" => '&', "lt" => '<', "gt" => '>', "quot" => '"', "apos" => '\'', "nbsp" => ' ',
                _ if n.starts_with("#x") => char::from_u32(u32::from_str_radix(&n[2..], 16).ok()?)?,
                _ if n.starts_with('#') => char::from_u32(n[1..].parse().ok()?)?,
                _ => return None,
            })
        });
        match (rep, end) {
            (Some(c), Some(e)) => { o.push(c); rest = &rest[e + 1..]; }
            _ => { o.push('&'); rest = &rest[1..]; }
        }
    }
    o.push_str(rest);
    o
}

/// Tags out, block tags as line breaks, headings and list items kept as Markdown.
fn html(t: &str) -> String {
    let mut o = String::new();
    let mut i = 0;
    let b = t.as_bytes();
    let mut skip: Option<String> = None;
    while i < b.len() {
        if b[i] == b'<' {
            let Some(e) = t[i..].find('>') else { break };
            let tag = t[i + 1..i + e].trim().to_lowercase();
            let name: String = tag.trim_start_matches('/').chars().take_while(|c| c.is_alphanumeric()).collect();
            i += e + 1;
            if let Some(s) = &skip { if tag.starts_with('/') && &name == s { skip = None; } continue; }
            if !tag.starts_with('/') && matches!(name.as_str(), "script" | "style" | "head" | "noscript") && !tag.ends_with('/') { skip = Some(name); continue; }
            let close = tag.starts_with('/');
            match name.as_str() {
                h if h.len() == 2 && h.starts_with('h') && h.as_bytes()[1].is_ascii_digit() && !close => { o.push_str("\n\n"); o.push_str(&"#".repeat((h.as_bytes()[1] - b'0') as usize)); o.push(' '); }
                "li" if !close => o.push_str("\n- "),
                "br" | "tr" => o.push('\n'),
                "td" | "th" if !close => o.push_str(" | "),
                "p" | "div" | "section" | "article" | "table" | "ul" | "ol" | "pre" | "blockquote" | "h1" | "h2" | "h3" | "h4" | "h5" | "h6" => o.push_str("\n\n"),
                _ => {}
            }
        } else {
            let n = t[i..].find('<').map_or(t.len(), |x| i + x);
            if skip.is_none() { o.push_str(&entity(&t[i..n])); }
            i = n;
        }
    }
    tidy(&o)
}

fn tidy(s: &str) -> String {
    let mut o = String::new();
    let mut blank = 0;
    for l in s.lines() {
        let l = l.split_whitespace().collect::<Vec<_>>().join(" ");
        if l.is_empty() { blank += 1; if blank == 1 { o.push('\n'); } continue; }
        blank = 0;
        o.push_str(&l);
        o.push('\n');
    }
    o.trim().to_string() + "\n"
}

fn strip_tags(t: &str) -> String {
    let mut o = String::new();
    let mut inside = false;
    for c in t.chars() {
        match c { '<' => { inside = true; o.push(' ') } '>' => inside = false, c if !inside => o.push(c), _ => {} }
    }
    tidy(&entity(&o))
}

fn jsonl(t: &str, p: &Path) -> String {
    let first = t.lines().find_map(|l| json::parse(l).ok()).unwrap_or(Json::Null);
    let looks = !first.get("sessionId").is_null() || first.get("type").s() == "session_meta" || !first.get("step_index").is_null();
    if looks {
        if let Some(id) = p.file_stem().map(|s| s.to_string_lossy().into_owned()) {
            let src = if !first.get("step_index").is_null() { "antigravity" } else if first.get("type").s() == "session_meta" { "codex" } else { "claude" };
            let id = if src == "antigravity" { p.ancestors().nth(3).and_then(|a| a.file_name()).map(|n| n.to_string_lossy().into_owned()).unwrap_or(id) } else { id };
            let f = crate::sessions::Found { source: src, id, path: p.to_path_buf() };
            return crate::sessions::markdown(&crate::sessions::export(&f, false));
        }
    }
    let mut o = String::new();
    for (n, l) in t.lines().enumerate().take(2000) {
        match json::parse(l) {
            Ok(j) => o.push_str(&format!("{n}: {}\n", j.dump())),
            Err(_) if l.trim().is_empty() => {}
            Err(e) => o.push_str(&format!("{n}: (not JSON: {e}) {l}\n")),
        }
    }
    fence(&o, "json")
}

fn notebook(t: &str) -> String {
    let Ok(j) = json::parse(t) else { return fence(t, "json") };
    let lang = j.at("metadata.kernelspec.language").s().to_string();
    let src = |c: &Json| match c { Json::Arr(a) => a.iter().map(|x| x.text()).collect::<String>(), o => o.text() };
    let mut o = String::new();
    for c in j.get("cells").arr() {
        match c.get("cell_type").s() {
            "markdown" => o.push_str(&format!("{}\n\n", src(c.get("source")))),
            "code" => {
                o.push_str(&fence(&src(c.get("source")), &lang));
                for out in c.get("outputs").arr() {
                    let t = if !out.get("text").is_null() { src(out.get("text")) } else { src(out.at("data.text/plain")) };
                    if !t.trim().is_empty() { o.push_str(&format!("Output:\n{}", fence(&t, ""))); }
                }
                o.push('\n');
            }
            _ => {}
        }
    }
    o
}

fn attr<'a>(tag: &'a str, k: &str) -> Option<&'a str> {
    let i = tag.find(&format!(" {k}=\""))? + k.len() + 3;
    tag[i..].find('"').map(|e| &tag[i..i + e])
}

/// Walks <tag ...>text</tag> in Office XML: paragraphs break lines, w:t / a:t / t carry text.
fn office_text(x: &str, para: &str, text_tags: &[&str]) -> String {
    let mut o = String::new();
    let mut i = 0;
    while let Some(s) = x[i..].find('<') {
        let s = i + s;
        let Some(e) = x[s..].find('>') else { break };
        let tag = &x[s + 1..s + e];
        i = s + e + 1;
        let name = tag.split(|c: char| c.is_whitespace() || c == '/').next().unwrap_or("");
        if name == format!("/{para}") { o.push('\n'); }
        if name == "w:tab" || name == "a:tab" { o.push('\t'); }
        if name == "w:br" || name == "a:br" { o.push('\n'); }
        if text_tags.contains(&name) && !tag.ends_with('/') {
            if let Some(c) = x[i..].find('<') { o.push_str(&entity(&x[i..i + c])); i += c; }
        }
    }
    o
}

fn zipped(ext: &str, d: &[u8]) -> String {
    let es = match inflate::zip_list(d) { Ok(e) => e, Err(e) => return format!("Cannot read the zip: {e}\n") };
    let get = |n: &str| es.iter().find(|e| e.name == n).and_then(|e| inflate::zip_read(d, e).ok()).map(|b| String::from_utf8_lossy(&b).into_owned());
    let names: Vec<&str> = es.iter().map(|e| e.name.as_str()).collect();
    if names.contains(&"word/document.xml") {
        let mut o = String::new();
        for x in std::iter::once("word/document.xml".to_string()).chain(names.iter().filter(|n| n.starts_with("word/footnotes") || n.starts_with("word/comments")).map(|s| s.to_string())) {
            if let Some(t) = get(&x) { o.push_str(&tidy(&office_text(&t, "w:p", &["w:t"]))); }
        }
        return o;
    }
    if names.contains(&"xl/workbook.xml") { return xlsx(&es, d, &get); }
    if names.iter().any(|n| n.starts_with("ppt/slides/slide")) {
        let mut sl: Vec<&str> = names.iter().copied().filter(|n| n.starts_with("ppt/slides/slide") && n.ends_with(".xml")).collect();
        sl.sort_by_key(|n| n.trim_start_matches("ppt/slides/slide").trim_end_matches(".xml").parse::<u32>().unwrap_or(0));
        let mut o = String::new();
        for (i, s) in sl.iter().enumerate() {
            o.push_str(&format!("## Slide {}\n\n{}\n", i + 1, tidy(&office_text(&get(s).unwrap_or_default(), "a:p", &["a:t"]))));
            let notes = format!("ppt/notesSlides/notesSlide{}.xml", s.trim_start_matches("ppt/slides/slide").trim_end_matches(".xml"));
            if let Some(n) = get(&notes) { o.push_str(&format!("Notes: {}\n", tidy(&office_text(&n, "a:p", &["a:t"])))); }
        }
        return o;
    }
    if names.contains(&"content.xml") && names.contains(&"mimetype") {
        return tidy(&office_text(&get("content.xml").unwrap_or_default(), "text:p", &["text:p", "text:span", "text:h"]));
    }
    if names.contains(&"META-INF/container.xml") || ext == "epub" {
        let mut o = String::new();
        let opf = get("META-INF/container.xml").and_then(|c| c.find("full-path=\"").map(|i| c[i + 11..].split('"').next().unwrap_or("").to_string())).unwrap_or_default();
        let base = opf.rfind('/').map_or(String::new(), |i| opf[..=i].to_string());
        let mut order: Vec<String> = Vec::new();
        if let Some(pkg) = get(&opf) {
            for t in ["dc:title", "dc:creator"] {
                if let Some(i) = pkg.find(&format!("<{t}")) { if let Some(j) = pkg[i..].find('>') { let v = &pkg[i + j + 1..]; o.push_str(&format!("- **{}:** {}\n", &t[3..], entity(v.split('<').next().unwrap_or("")))); } }
            }
            let mut items = std::collections::HashMap::new();
            for it in pkg.split("<item ").skip(1) { if let (Some(id), Some(h)) = (attr(&format!(" {it}"), "id"), attr(&format!(" {it}"), "href")) { items.insert(id.to_string(), h.to_string()); } }
            for r in pkg.split("<itemref ").skip(1) { if let Some(id) = attr(&format!(" {r}"), "idref") { if let Some(h) = items.get(id) { order.push(format!("{base}{h}")); } } }
        }
        if order.is_empty() { order = names.iter().filter(|n| n.ends_with("html") || n.ends_with(".htm")).map(|s| s.to_string()).collect(); }
        for h in order { if let Some(t) = get(&h) { o.push_str(&format!("\n{}", html(&t))); } }
        return o;
    }
    // A plain archive: list it and read every small entry.
    let mut o = format!("Archive, {} entries.\n", es.len());
    let mut budget = 4 << 20;
    for e in &es {
        if e.name.ends_with('/') { continue; }
        o.push_str(&format!("\n## {} ({} bytes)\n\n", e.name, e.usize_));
        if e.usize_ > budget { o.push_str("(not expanded: above the size budget)\n"); continue; }
        match inflate::zip_read(d, e) {
            Ok(b) => {
                budget -= b.len().min(budget);
                let x = Path::new(&e.name).extension().map(|x| x.to_string_lossy().to_lowercase()).unwrap_or_default();
                o.push_str(&bytes(&x, &b, Path::new(&e.name)));
            }
            Err(er) => o.push_str(&format!("({er})\n")),
        }
    }
    o
}

fn xlsx(es: &[inflate::Entry], d: &[u8], get: &dyn Fn(&str) -> Option<String>) -> String {
    let mut shared = Vec::new();
    if let Some(s) = get("xl/sharedStrings.xml") {
        for si in s.split("<si>").skip(1) { shared.push(office_text(&format!("<si>{si}"), "", &["t"])); }
    }
    let wb = get("xl/workbook.xml").unwrap_or_default();
    let names: Vec<String> = wb.split("<sheet ").skip(1).filter_map(|s| attr(&format!(" {s}"), "name").map(entity)).collect();
    let mut sheets: Vec<&inflate::Entry> = es.iter().filter(|e| e.name.starts_with("xl/worksheets/sheet") && e.name.ends_with(".xml")).collect();
    sheets.sort_by_key(|e| e.name.trim_start_matches("xl/worksheets/sheet").trim_end_matches(".xml").parse::<u32>().unwrap_or(0));
    let mut o = String::new();
    for (k, e) in sheets.iter().enumerate() {
        let x = String::from_utf8_lossy(&inflate::zip_read(d, e).unwrap_or_default()).into_owned();
        let mut rows: Vec<Vec<String>> = Vec::new();
        for r in x.split("<row").skip(1).take(5000) {
            let mut row: Vec<String> = Vec::new();
            for c in r.split("<c ").skip(1) {
                let head = c.split('>').next().unwrap_or("");
                let col = attr(&format!(" {head}"), "r").map(|a| a.chars().take_while(|c| c.is_ascii_alphabetic()).fold(0usize, |n, ch| n * 26 + (ch as u8 - b'A' + 1) as usize)).unwrap_or(row.len() + 1);
                let v = c.find("<v>").map(|i| entity(c[i + 3..].split('<').next().unwrap_or(""))).unwrap_or_else(|| office_text(c, "", &["t"]));
                let v = if attr(&format!(" {head}"), "t") == Some("s") { v.parse::<usize>().ok().and_then(|i| shared.get(i).cloned()).unwrap_or(v) } else { v };
                while row.len() + 1 < col { row.push(String::new()); }
                row.push(v);
            }
            rows.push(row);
        }
        o.push_str(&format!("## {}\n\n{}\n", names.get(k).cloned().unwrap_or(format!("Sheet {}", k + 1)), rows_md(&rows)));
    }
    o
}

/// PDF text: every stream, FlateDecode inflated, text from Tj, TJ, ' and " operators.
fn pdf(d: &[u8]) -> String {
    let mut o = String::new();
    let mut i = 0;
    let mut pages = 0;
    let find = |h: &[u8], n: &[u8], from: usize| h.get(from..).and_then(|x| x.windows(n.len()).position(|w| w == n)).map(|p| p + from);
    let mut cursor = 0;
    while let Some(p) = find(d, b"/Type/Page", cursor).or_else(|| find(d, b"/Type /Page", cursor)) { if d.get(p + 10) != Some(&b's') && d.get(p + 11) != Some(&b's') { pages += 1; } cursor = p + 1; }
    while let Some(s) = find(d, b"stream", i) {
        let dict_start = d[..s].windows(2).rposition(|w| w == b"<<").unwrap_or(s);
        let dict = String::from_utf8_lossy(&d[dict_start..s]).into_owned();
        let mut st = s + 6;
        if d.get(st) == Some(&b'\r') { st += 1; }
        if d.get(st) == Some(&b'\n') { st += 1; }
        let Some(e) = find(d, b"endstream", st) else { break };
        i = e + 9;
        if dict.contains("/Image") || dict.contains("/FontFile") || dict.contains("/XRef") { continue; }
        let raw = &d[st..e];
        let body = if dict.contains("FlateDecode") { match inflate::zlib(raw, LIMIT) { Ok(b) => b, Err(_) => continue } } else { raw.to_vec() };
        let t = pdf_ops(&body);
        if !t.trim().is_empty() { o.push_str(&t); o.push('\n'); }
    }
    if o.trim().is_empty() {
        return format!("PDF, {pages} pages; no extractable text (scanned images or unusual font encoding). OCR needs a local tool; none is used.\n");
    }
    format!("PDF, {pages} pages.\n\n{}", tidy(&o))
}

fn pdf_ops(b: &[u8]) -> String {
    let mut o = String::new();
    let mut i = 0;
    let mut line = String::new();
    while i < b.len() {
        match b[i] {
            b'(' => {
                let mut depth = 1;
                i += 1;
                while i < b.len() && depth > 0 {
                    match b[i] {
                        b'\\' => {
                            i += 1;
                            match b.get(i) {
                                Some(b'n') => line.push('\n'), Some(b't') => line.push('\t'), Some(b'r') => {}
                                Some(c) if c.is_ascii_digit() => {
                                    let mut v = 0u32; let mut k = 0;
                                    while k < 3 && b.get(i).map_or(false, |c| (b'0'..=b'7').contains(c)) { v = v * 8 + (b[i] - b'0') as u32; i += 1; k += 1; }
                                    i -= 1;
                                    line.push(char::from_u32(v).unwrap_or(' '));
                                }
                                Some(&c) => line.push(c as char), None => {}
                            }
                        }
                        b'(' => { depth += 1; line.push('('); }
                        b')' => { depth -= 1; if depth > 0 { line.push(')'); } }
                        c => line.push(c as char),
                    }
                    i += 1;
                }
                continue;
            }
            b'T' if b.get(i + 1) == Some(&b'*') => line.push('\n'),
            b'T' if b.get(i + 1) == Some(&b'd') || b.get(i + 1) == Some(&b'D') => { if !line.ends_with('\n') && !line.is_empty() { line.push(' '); } }
            b'E' if b.get(i + 1) == Some(&b'T') => { o.push_str(&line); o.push('\n'); line.clear(); }
            b'-' if b.get(i + 1).map_or(false, |c| c.is_ascii_digit()) => {
                let n: String = b[i + 1..].iter().take_while(|c| c.is_ascii_digit()).map(|&c| c as char).collect();
                if n.parse::<u32>().unwrap_or(0) > 200 && b[..i].iter().rev().find(|c| !c.is_ascii_whitespace()) == Some(&b')') { line.push(' '); }
            }
            _ => {}
        }
        i += 1;
    }
    o.push_str(&line);
    o
}

fn sqlite_md(p: &Path) -> String {
    let db = match Db::open(p) { Ok(d) => d, Err(e) => return format!("SQLite database; cannot open: {e}\n") };
    let mut o = String::from("SQLite database (committed WAL frames included).\n");
    for t in db.tables() {
        let rows = db.select(&t, 20);
        o.push_str(&format!("\n## {}\n\n{}\n\n", t.name, fence(&t.sql, "sql")));
        let mut md = vec![t.cols.clone()];
        for r in &rows {
            md.push(t.cols.iter().map(|c| match r.get(c) {
                Some(Val::Blob(b)) => format!("<blob {} bytes>", b.len()),
                Some(v) => v.text().chars().take(120).collect(),
                None => String::new(),
            }).collect());
        }
        if !t.cols.is_empty() { o.push_str(&format!("First {} rows:\n\n{}", rows.len(), rows_md(&md))); }
    }
    o
}

pub(crate) fn which(tool: &str) -> Option<std::path::PathBuf> {
    let path = std::env::var_os("PATH")?;
    let exts: Vec<String> = if cfg!(windows) { vec![".exe".into(), ".cmd".into(), ".bat".into(), String::new()] } else { vec![String::new()] };
    std::env::split_paths(&path).flat_map(|d| exts.iter().map(move |e| d.join(format!("{tool}{e}")))).find(|p| p.is_file())
}

fn be16(d: &[u8], p: usize, le: bool) -> usize { d.get(p..p + 2).map_or(0, |b| if le { u16::from_le_bytes([b[0], b[1]]) } else { u16::from_be_bytes([b[0], b[1]]) } as usize) }
fn be32(d: &[u8], p: usize, le: bool) -> usize { d.get(p..p + 4).map_or(0, |b| if le { u32::from_le_bytes([b[0], b[1], b[2], b[3]]) } else { u32::from_be_bytes([b[0], b[1], b[2], b[3]]) } as usize) }

fn exif(t: &[u8], o: &mut Vec<(String, String)>) {
    let le = t.starts_with(b"II");
    let names = [(0x010f, "Make"), (0x0110, "Model"), (0x0132, "DateTime"), (0x0131, "Software"), (0x013b, "Artist"), (0x8298, "Copyright"), (0x010e, "Description"), (0x9003, "DateTimeOriginal"), (0xa002, "Width"), (0xa003, "Height"), (0x8825, "GPS")];
    let mut queue = vec![be32(t, 4, le)];
    let mut seen = 0;
    while let Some(ifd) = queue.pop() {
        seen += 1;
        if seen > 4 || ifd == 0 { continue; }
        let n = be16(t, ifd, le);
        for k in 0..n.min(200) {
            let e = ifd + 2 + k * 12;
            let (tag, ty, cnt) = (be16(t, e, le), be16(t, e + 2, le), be32(t, e + 4, le));
            if tag == 0x8769 { queue.push(be32(t, e + 8, le)); continue; }
            let Some((_, nm)) = names.iter().find(|(x, _)| *x == tag) else { continue };
            let v = match ty {
                2 => { let off = if cnt <= 4 { e + 8 } else { be32(t, e + 8, le) }; String::from_utf8_lossy(t.get(off..off + cnt).unwrap_or(b"")).trim_end_matches('\0').to_string() }
                3 => be16(t, e + 8, le).to_string(),
                4 => be32(t, e + 8, le).to_string(),
                _ => "present (location data)".into(),
            };
            o.push((nm.to_string(), v));
        }
    }
}

fn image(d: &[u8], p: &Path) -> String {
    let mut f: Vec<(String, String)> = Vec::new();
    if d.starts_with(b"\x89PNG") {
        f.push(("Format".into(), "PNG".into()));
        f.push(("Size".into(), format!("{} x {}", be32(d, 16, false), be32(d, 20, false))));
        let mut i = 8;
        while i + 8 < d.len() {
            let n = be32(d, i, false);
            let ty = &d[i + 4..i + 8];
            if ty == b"tEXt" || ty == b"iTXt" {
                let c = &d[i + 8..(i + 8 + n).min(d.len())];
                let mut parts = c.splitn(2, |&b| b == 0);
                let k = String::from_utf8_lossy(parts.next().unwrap_or(b"")).into_owned();
                let v = String::from_utf8_lossy(parts.next().unwrap_or(b"")).trim_start_matches('\0').chars().take(500).collect();
                f.push((k, v));
            }
            if ty == b"eXIf" { exif(&d[i + 8..(i + 8 + n).min(d.len())], &mut f); }
            i += 12 + n;
        }
    } else if d.starts_with(b"\xff\xd8") {
        f.push(("Format".into(), "JPEG".into()));
        let mut i = 2;
        while i + 4 < d.len() && d[i] == 0xff {
            let m = d[i + 1];
            let n = be16(d, i + 2, false);
            if m == 0xe1 && d.get(i + 4..i + 10) == Some(b"Exif\0\0") { exif(&d[i + 10..(i + 2 + n).min(d.len())], &mut f); }
            if (0xc0..=0xc3).contains(&m) { f.push(("Size".into(), format!("{} x {}", be16(d, i + 7, false), be16(d, i + 5, false)))); break; }
            if m == 0xfe { f.push(("Comment".into(), String::from_utf8_lossy(&d[i + 4..(i + 2 + n).min(d.len())]).into_owned())); }
            i += 2 + n;
        }
    } else if d.starts_with(b"GIF8") {
        f.push(("Format".into(), "GIF".into()));
        f.push(("Size".into(), format!("{} x {}", be16(d, 6, true), be16(d, 8, true))));
    } else {
        f.push(("Format".into(), "WebP".into()));
    }
    let mut o: String = f.iter().map(|(k, v)| format!("- **{k}:** {v}\n")).collect();
    o.push_str(&local_tool_note(p, "caption", &["llava-cli", "llama-mtmd-cli"]));
    o
}

fn id3_text(b: &[u8]) -> String {
    match b.first() {
        Some(1) | Some(2) => { let u: Vec<u16> = b[1..].chunks_exact(2).map(|c| u16::from_le_bytes([c[0], c[1]])).collect(); String::from_utf16_lossy(&u).trim_start_matches('\u{feff}').trim_end_matches('\0').to_string() }
        Some(_) => String::from_utf8_lossy(&b[1..]).trim_end_matches('\0').to_string(),
        None => String::new(),
    }
}

fn audio(d: &[u8], p: &Path) -> String {
    let mut f: Vec<(String, String)> = Vec::new();
    if d.starts_with(b"ID3") {
        let size = d[6..10].iter().fold(0usize, |n, &b| (n << 7) | (b & 0x7f) as usize);
        let names = [("TIT2", "Title"), ("TPE1", "Artist"), ("TALB", "Album"), ("TYER", "Year"), ("TDRC", "Year"), ("TCON", "Genre"), ("COMM", "Comment"), ("TLEN", "Length ms")];
        let mut i = 10;
        while i + 10 < (10 + size).min(d.len()) {
            let id = String::from_utf8_lossy(&d[i..i + 4]).into_owned();
            let n = be32(d, i + 4, false);
            if n == 0 || !id.chars().all(|c| c.is_ascii_alphanumeric()) { break; }
            if let Some((_, nm)) = names.iter().find(|(x, _)| *x == id) { f.push((nm.to_string(), id3_text(d.get(i + 10..i + 10 + n).unwrap_or(b"")))); }
            i += 10 + n;
        }
    } else if d.starts_with(b"RIFF") {
        f.push(("Format".into(), format!("WAV, {} channels, {} Hz", be16(d, 22, true), be32(d, 24, true))));
        let rate = be32(d, 28, true);
        if rate > 0 { f.push(("Length".into(), format!("{:.1} s", d.len() as f64 / rate as f64))); }
    } else if d.starts_with(b"fLaC") {
        f.push(("Format".into(), "FLAC".into()));
    }
    let mut o: String = f.iter().map(|(k, v)| format!("- **{k}:** {v}\n")).collect();
    o.push_str(&format!("- **Bytes:** {}\n", d.len()));
    o.push_str(&local_tool_note(p, "transcript", &["whisper-cli", "whisper", "main"]));
    o
}

/// Runs a local model tool only when one is installed; never downloads one, never calls a service.
fn local_tool_note(p: &Path, what: &str, tools: &[&str]) -> String {
    if what == "transcript" {
        if let Some(t) = tools.iter().filter(|t| **t != "main").find_map(|t| which(t)) {
            let out = proc::command(&t).arg("-f").arg(p).arg("-nt").stdin(Stdio::null()).output();
            if let Ok(o) = out { if o.status.success() { return format!("\n## Transcript ({})\n\n{}\n", t.display(), String::from_utf8_lossy(&o.stdout).trim()); } }
            return format!("\n- **Transcript:** {} is installed but failed on this file\n", t.display());
        }
    }
    format!("\n- **{}:** NOT built here: needs a local model tool ({}) on PATH; none found, nothing was sent anywhere; install it with `ga deps plan` then `ga deps install PLAN_ID`\n", what, tools.join(" or "))
}

fn youtube(url: &str) -> Result<String, String> {
    let yt = url.contains("youtube.com/") || url.contains("youtu.be/");
    if !yt { return Err("convert reads local files; the only URLs it takes are YouTube links (subtitles through a local yt-dlp)".into()); }
    let Some(tool) = which("yt-dlp") else {
        return Ok(format!("# {url}\n\nNOT built here: YouTube subtitles need yt-dlp on PATH; none found. Install it: `ga deps plan` then `ga deps install PLAN_ID`.\n"));
    };
    let dir = std::env::temp_dir().join(format!("ga-yt-{}", std::process::id()));
    let _ = fs::create_dir_all(&dir);
    let o = proc::command(&tool).args(["--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", "en.*,ro.*", "--sub-format", "vtt", "--print", "title", "--no-simulate", "-o"])
        .arg(dir.join("s.%(ext)s")).arg(url).stdin(Stdio::null()).output().map_err(|e| e.to_string())?;
    let title = String::from_utf8_lossy(&o.stdout).trim().to_string();
    let mut md = format!("# {title}\n\n- **URL:** {url}\n- **Read with:** {}\n\n", tool.display());
    let mut got = false;
    for e in fs::read_dir(&dir).into_iter().flatten().flatten() {
        let t = fs::read_to_string(e.path()).unwrap_or_default();
        let mut last = String::new();
        for l in t.lines() {
            let l = strip_tags(l).trim().to_string();
            if l.is_empty() || l.contains("-->") || l == "WEBVTT" || l.starts_with("Kind:") || l.starts_with("Language:") || l == last { continue; }
            md.push_str(&l); md.push('\n'); last = l; got = true;
        }
        let _ = fs::remove_file(e.path());
    }
    let _ = fs::remove_dir(&dir);
    if !got { md.push_str("No subtitles were available for this video.\n"); }
    Ok(md)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn csv_html_text() {
        assert_eq!(table("a,b\n1,\"x,y\"\n", ','), "| a | b |\n|---|---|\n| 1 | x,y |\n");
        assert!(html("<h2>T</h2><p>a &amp; b</p><script>x</script>").contains("## T\n\na & b"));
        assert_eq!(text_of(b"\xff\xfeh\0i\0").unwrap(), "hi");
        assert!(text_of(b"\0\x01\x02").is_none());
    }
}
