//! Reads what coding agents leave behind (session logs, exports, databases, notes, zips) as one stream of events,
//! std only. Nothing is held whole: a line, a page or a message at a time, so 1 GB costs no more memory than 1 MB.

use std::collections::HashSet;
use std::fs::{self, File};
use std::io::Read;
use std::path::{Path, PathBuf};

use crate::inflate;
use crate::json::{self, Json};
use crate::sqlite::{proto_strings, Db, Val};

/// The longest line kept. The rest of a longer one is dropped and counted, never silently.
pub const MAX_LINE: usize = 32 * 1024 * 1024;

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Kind { User, Assistant, Thinking, Call, Result, Hook, Usage, Compact, Log, Job }

pub struct Ev<'a> {
    pub kind: Kind,
    /// As written in the log (RFC 3339), or empty.
    pub when: &'a str,
    /// The tool, the hook or the model.
    pub name: &'a str,
    /// The call's id (Call, Result), the message id (Usage, Assistant, Call).
    pub id: &'a str,
    pub msg: &'a str,
    pub text: &'a str,
    pub err: bool,
    pub line: u64,
    /// Usage: input, output, cache read, cache write 5 min, cache write 1 h. Hook: milliseconds, 1 when it ran out of time.
    pub usage: [u64; 5],
}

#[derive(Default)]
pub struct Source { pub name: String, pub bytes: u64, pub lines: u64, pub events: u64, pub bad: u64, pub cut: u64, pub how: &'static str, pub note: String }

type Sink<'s> = &'s mut dyn FnMut(usize, Ev);

/// Every readable file under `paths`, in name order. Links are not followed.
pub fn files(paths: &[PathBuf]) -> Vec<PathBuf> {
    let mut out = Vec::new();
    let mut todo: Vec<PathBuf> = paths.iter().rev().cloned().collect();
    while let Some(p) = todo.pop() {
        let Ok(m) = fs::symlink_metadata(&p) else { out.push(p); continue };
        if m.is_dir() {
            let mut v: Vec<_> = fs::read_dir(&p).map(|d| d.flatten().map(|e| e.path()).collect()).unwrap_or_default();
            v.sort();
            todo.extend(v.into_iter().rev().filter(|x| x.file_name().map_or(true, |n| !crate::SKIP_DIRS.contains(&n.to_string_lossy().as_ref()))));
        } else if m.is_file() {
            out.push(p);
        }
    }
    let mut seen = HashSet::new();
    out.retain(|p| seen.insert(p.clone()));
    out
}

/// Splits pieces of any size into lines.
struct Lines { buf: Vec<u8>, n: u64, cut: u64, over: bool }

impl Lines {
    fn new() -> Self { Lines { buf: Vec::new(), n: 0, cut: 0, over: false } }
    fn push(&mut self, mut d: &[u8], f: &mut dyn FnMut(u64, &str)) {
        while let Some(i) = d.iter().position(|&b| b == b'\n') {
            if self.buf.is_empty() && !self.over {
                self.n += 1;
                f(self.n, &String::from_utf8_lossy(d[..i].strip_suffix(b"\r").unwrap_or(&d[..i])));
            } else {
                self.add(&d[..i]);
                self.end(f);
            }
            d = &d[i + 1..];
        }
        self.add(d);
    }
    fn add(&mut self, d: &[u8]) {
        let room = MAX_LINE - self.buf.len();
        if d.len() > room { self.over = true; }
        self.buf.extend_from_slice(&d[..d.len().min(room)]);
    }
    fn end(&mut self, f: &mut dyn FnMut(u64, &str)) {
        if self.buf.is_empty() && !self.over { self.n += 1; f(self.n, ""); return; }
        self.n += 1;
        if self.over { self.cut += 1; }
        f(self.n, &String::from_utf8_lossy(self.buf.strip_suffix(b"\r").unwrap_or(&self.buf)));
        self.buf.clear();
        self.over = false;
    }
    fn finish(&mut self, f: &mut dyn FnMut(u64, &str)) {
        if !self.buf.is_empty() || self.over { self.end(f); }
    }
}

#[derive(PartialEq, Clone, Copy)]
enum Shape { Jsonl, Md, Text }

/// How far into a Markdown file the first message head of a session export is looked for.
const PEEK: u64 = 4 << 20;

fn shape(name: &str) -> Option<Shape> {
    let n = name.to_ascii_lowercase();
    let ext = n.rsplit(['/', '\\']).next().and_then(|f| f.rsplit_once('.')).map_or("", |x| x.1);
    match ext {
        "jsonl" | "ndjson" => Some(Shape::Jsonl),
        "md" | "markdown" => Some(Shape::Md),
        "png" | "jpg" | "jpeg" | "gif" | "webp" | "ico" | "exe" | "dll" | "pdf" | "mp3" | "mp4" | "wav" | "gz" | "7z" | "zst" | "pyc" | "bin" | "dat" => None,
        _ => Some(Shape::Text),
    }
}

/// Reads one file. `sources` grows by one entry per file, and one per entry of a zip.
pub fn read(p: &Path, sources: &mut Vec<Source>, sink: Sink) {
    let name = p.file_name().map_or_else(|| p.display().to_string(), |n| n.to_string_lossy().into_owned());
    let bytes = fs::metadata(p).map_or(0, |m| m.len());
    let i = sources.len();
    sources.push(Source { name: name.clone(), bytes, how: "read", ..Default::default() });
    let mut head = [0u8; 16];
    let got = File::open(p).and_then(|mut f| f.read(&mut head));
    let fail = |s: &mut Source, e: String| { s.how = "NOT READ"; s.note = e; };
    if let Err(e) = got { return fail(&mut sources[i], e.to_string()); }
    let low = name.to_ascii_lowercase();
    if low.ends_with("-wal") || low.ends_with("-shm") || low.ends_with(".wal") && p.with_extension("").is_file() {
        sources[i].how = "with its database";
        return;
    }
    if head.starts_with(b"SQLite format 3") {
        if let Err(e) = database(p, i, &mut sources[i], sink) { fail(&mut sources[i], e); }
        return;
    }
    if head.starts_with(b"PK\x03\x04") {
        sources[i].how = "zip";
        let mut f = match File::open(p) { Ok(f) => f, Err(e) => return fail(&mut sources[i], e.to_string()) };
        let es = match inflate::zip_list_file(&mut f) { Ok(v) => v, Err(e) => return fail(&mut sources[i], e) };
        for e in es.iter().filter(|e| !e.name.ends_with('/')) {
            let k = sources.len();
            sources.push(Source { name: format!("{name}!{}", e.name), bytes: e.usize_ as u64, how: "read", ..Default::default() });
            let Some(sh) = shape(&e.name) else { sources[k].how = "skipped"; sources[k].note = "not text".into(); continue };
            let mut r = Reader::new(sh, k);
            let end = inflate::zip_stream(&mut f, e, &mut |d| r.piece(d, sink));
            r.done(&mut sources[k], sink);
            if let Err(e) = end { sources[k].how = "READ IN PART"; sources[k].note = e; }
        }
        return;
    }
    let Some(mut sh) = shape(&name) else { sources[i].how = "skipped"; sources[i].note = "not text".into(); return };
    let mut f = match File::open(p) { Ok(f) => f, Err(e) => return fail(&mut sources[i], e.to_string()) };
    // A Markdown file that is no session export (a report, notes, a log pasted in) is read line by line, as text:
    // the export's message heads (`### [time] role`) come in its first pages or not at all.
    let mut peek = Vec::new();
    if sh == Shape::Md {
        if let Err(e) = f.by_ref().take(PEEK).read_to_end(&mut peek) { return fail(&mut sources[i], e.to_string()); }
        if !peek.starts_with(b"### [") && !own_export(&peek) && !peek.windows(6).any(|w| w == b"\n### [") {
            sh = Shape::Text;
            sources[i].note = "Markdown without a session in it: read line by line, as a plain log".into();
        }
    }
    let mut r = Reader::new(sh, i);
    if !peek.is_empty() {
        if peek.contains(&0) { sources[i].how = "skipped"; sources[i].note = "binary".into(); return; }
        r.piece(&peek, sink);
    }
    let mut buf = vec![0u8; 1 << 18];
    let mut first = true;
    let mut end = None;
    loop {
        match f.read(&mut buf) {
            Ok(0) => break,
            Ok(n) => {
                if first && peek.is_empty() && buf[..n].contains(&0) { sources[i].how = "skipped"; sources[i].note = "binary".into(); return; }
                first = false;
                r.piece(&buf[..n], sink);
            }
            Err(e) => { end = Some(e.to_string()); break; }
        }
    }
    r.done(&mut sources[i], sink);
    if let Some(e) = end { sources[i].how = "READ IN PART"; sources[i].note = e; }
}

struct Reader { shape: Shape, src: usize, lines: Lines, md: Md, events: u64, bad: u64 }

impl Reader {
    fn new(shape: Shape, src: usize) -> Self { Reader { shape, src, lines: Lines::new(), md: Md::default(), events: 0, bad: 0 } }
    fn piece(&mut self, d: &[u8], sink: Sink) {
        let Reader { shape, src, lines, md, events, bad } = self;
        lines.push(d, &mut |n, l| one(*shape, *src, n, l, md, events, bad, sink));
    }
    fn done(&mut self, s: &mut Source, sink: Sink) {
        let Reader { shape, src, lines, md, events, bad } = self;
        lines.finish(&mut |n, l| one(*shape, *src, n, l, md, events, bad, sink));
        if *shape == Shape::Md { md.flush(&mut |e| { *events += 1; sink(*src, e) }); }
        if md.own && !md.tools { s.note = "only what was said: no command and no failure is in this export; read the session's own log for those".into(); }
        (s.lines, s.events, s.bad, s.cut) = (lines.n, *events, *bad, lines.cut);
    }
}

#[allow(clippy::too_many_arguments)]
fn one(shape: Shape, src: usize, n: u64, l: &str, md: &mut Md, events: &mut u64, bad: &mut u64, sink: Sink) {
    let mut f = |e: Ev| { *events += 1; sink(src, e) };
    match shape {
        Shape::Text => if !l.trim().is_empty() { f(log(n, stamp_in(l), l)) },
        Shape::Md => md.line(n, l, &mut f),
        Shape::Jsonl => {
            if l.trim().is_empty() { return; }
            match json::parse(l.trim()) {
                Ok(j) => entry(&j, n, &mut f),
                Err(_) => { *bad += 1; f(log(n, "", l)) }
            }
        }
    }
}

/// The first time written in a line of a plain log (`2026-12-21T00:02:23.16Z`, `2026-12-21 00:02:23`), or "".
/// A server log of 100 MB has no session around it: its own times are the only clock.
pub fn stamp_in(l: &str) -> &str {
    let b = l.as_bytes();
    let d = |i: usize| b.get(i).is_some_and(u8::is_ascii_digit);
    for i in 0..b.len().min(200).saturating_sub(15) {
        if d(i) && d(i + 1) && d(i + 2) && d(i + 3) && b[i + 4] == b'-' && d(i + 5) && d(i + 6) && b[i + 7] == b'-' && d(i + 8) && d(i + 9)
            && matches!(b[i + 10], b'T' | b' ') && d(i + 11) && d(i + 12) && b[i + 13] == b':' && d(i + 14) && d(i + 15)
            && (i == 0 || !b[i - 1].is_ascii_digit()) {
            let end = if b.get(i + 16) == Some(&b':') && d(i + 17) && d(i + 18) { i + 19 } else { i + 16 };
            return &l[i..end];
        }
    }
    ""
}

fn log<'a>(line: u64, when: &'a str, text: &'a str) -> Ev<'a> {
    Ev { kind: Kind::Log, when, name: "", id: "", msg: "", text, err: false, line, usage: [0; 5] }
}

fn content(c: &Json) -> String {
    match c {
        Json::Arr(a) => a.iter().map(|x| match x.get("type").s() { "text" => x.get("text").text(), "image" => "[image]".into(), _ => x.dump() }).collect::<Vec<_>>().join("\n"),
        o => o.text(),
    }
}

/// One entry of a session log: Claude Code's shape, or Codex's; from any other, its texts as log lines.
fn entry(j: &Json, line: u64, f: &mut dyn FnMut(Ev)) {
    let when = j.get("timestamp").s();
    let ty = j.get("type").s();
    let base = Ev { kind: Kind::Log, when, name: "", id: "", msg: "", text: "", err: false, line, usage: [0; 5] };
    let m = j.get("message");
    if (ty == "user" || ty == "assistant") && !m.is_null() {
        let mid = m.get("id").s();
        let u = m.get("usage");
        if !u.is_null() && !mid.is_empty() {
            let n = |k: &str| u.at(k).num().unwrap_or(0.0) as u64;
            let w = n("cache_creation_input_tokens");
            let h = n("cache_creation.ephemeral_1h_input_tokens");
            f(Ev { kind: Kind::Usage, name: m.get("model").s(), id: mid, msg: mid, usage: [n("input_tokens"), n("output_tokens"), n("cache_read_input_tokens"), w.saturating_sub(h), h], ..base });
        }
        let compact = matches!(j.get("isCompactSummary"), Json::Bool(true));
        let meta = matches!(j.get("isMeta"), Json::Bool(true));
        let said = if compact { Kind::Compact } else if meta { return } else if ty == "user" { Kind::User } else { Kind::Assistant };
        let c = m.get("content");
        if let Some(t) = c.str() { f(Ev { kind: said, msg: mid, text: t, ..base }); return; }
        for p in c.arr() {
            match p.get("type").s() {
                "text" => f(Ev { kind: said, msg: mid, text: p.get("text").s(), ..base }),
                "thinking" => f(Ev { kind: Kind::Thinking, msg: mid, text: p.get("thinking").s(), ..base }),
                "tool_use" => f(Ev { kind: Kind::Call, name: p.get("name").s(), id: p.get("id").s(), msg: mid, text: &p.get("input").dump(), ..base }),
                "tool_result" => f(Ev { kind: Kind::Result, id: p.get("tool_use_id").s(), text: &content(p.get("content")), err: matches!(p.get("is_error"), Json::Bool(true)), ..base }),
                _ => {}
            }
        }
        return;
    }
    if ty == "attachment" {
        let a = j.get("attachment");
        let t = a.get("type").s();
        if t.starts_with("hook_") {
            let text = match a.get("content") { Json::Null => a.get("stdout").text(), c => content(c) };
            let took = a.get("durationMs").num().unwrap_or(0.0) as u64;
            let late = u64::from(matches!(a.get("timedOut"), Json::Bool(true)));
            f(Ev { kind: Kind::Hook, name: a.get("hookName").s(), id: a.get("toolUseID").s(), msg: t, text: &text, err: t == "hook_cancelled" || t.contains("error"), usage: [took, late, 0, 0, 0], ..base });
        }
        return;
    }
    let p = j.get("payload");
    if ty == "response_item" && !p.is_null() {
        let id = p.get("call_id").s();
        match p.get("type").s() {
            "message" => {
                let t = p.get("content").arr().iter().map(|x| x.get("text").s()).collect::<Vec<_>>().join("\n");
                f(Ev { kind: if p.get("role").s() == "user" { Kind::User } else { Kind::Assistant }, text: &t, ..base });
            }
            "function_call" | "custom_tool_call" => {
                let a = if p.get("arguments").is_null() { p.get("input") } else { p.get("arguments") };
                f(Ev { kind: Kind::Call, name: p.get("name").s(), id, text: &a.text(), ..base })
            }
            "function_call_output" | "custom_tool_call_output" => f(Ev { kind: Kind::Result, id, text: &content(p.get("output")), ..base }),
            _ => {}
        }
        return;
    }
    // Bookkeeping entries of Claude Code repeat what the messages already say.
    if !j.get("sessionId").is_null() || ty.starts_with("api-request") || ty == "call-started" || ty.starts_with("file-history") { return; }
    strings(j, &mut |t| for l in t.lines() { f(log(line, when, l)) });
}

fn strings(j: &Json, f: &mut dyn FnMut(&str)) {
    match j {
        Json::Str(s) if s.len() > 3 => f(s),
        Json::Arr(a) => a.iter().for_each(|x| strings(x, f)),
        Json::Obj(o) => o.iter().for_each(|(_, x)| strings(x, f)),
        _ => {}
    }
}

/// The Markdown export of a session (`### [time] ROLE`, tool calls and results between ~~~~~~ fences). Markdown that
/// is no export gives nothing: a document that describes failures is not a failure.
#[derive(Default)]
struct Md { role: String, when: String, what: u8, name: String, id: String, err: bool, fence: bool, own: bool, tools: bool, start: u64, buf: String }

/// The export `fieldkit session` writes says so in its third line: `Session: AGENT / ID`.
fn own_export(peek: &[u8]) -> bool {
    let mut l = peek.split(|&b| b == b'\n');
    l.next().is_some_and(|x| x.starts_with(b"# ")) && l.nth(1).is_some_and(|x| x.starts_with(b"Session: "))
}

/// A message head of that export, `## role [kind] TIME` ([text] is left out) -> (role, kind, time). Every line a
/// person or a program said is indented there, so a line that starts with ## is never part of a message.
fn own_head(l: &str) -> Option<(&str, &str, &str)> {
    let (role, rest) = l.strip_prefix("## ")?.split_once(' ')?;
    let (kind, when) = rest.strip_prefix('[').and_then(|x| x.split_once("] ")).unwrap_or(("text", rest));
    (["user", "assistant", "tool"].contains(&role) && when.starts_with("20") && !when.contains(' ')).then_some((role, kind, when))
}

const T: u8 = 0; // plain text of the role; 1 thinking, 2 call, 3 result, 4 the JSON of an event

impl Md {
    fn line(&mut self, n: u64, l: &str, f: &mut dyn FnMut(Ev)) {
        if self.fence {
            if l == "~~~~~~" { self.fence = false; self.flush(f); self.what = T; } else { self.keep(n, l); }
            return;
        }
        if let Some((role, kind, when)) = own_head(l) {
            self.flush(f);
            (self.own, self.when, self.role) = (true, when.into(), role.to_ascii_uppercase());
            self.tools |= kind.starts_with("tool_");
            self.what = match kind { "thinking" => 1, "tool_call" => 2, "tool_result" => 3, "text" => T, _ => 4 };
            return;
        }
        if self.own {
            let l = l.strip_prefix("    ").unwrap_or(l);
            // A call is written as `NAME {json}`: the name goes to its own field.
            match l.split_once(' ') {
                Some((name, rest)) if self.what == 2 && self.buf.is_empty() => { self.name = name.into(); self.keep(n, rest) }
                _ => self.keep(n, l),
            }
            return;
        }
        if let Some(h) = l.strip_prefix("### [") {
            if let Some((when, role)) = h.split_once("] ") {
                if when.is_empty() || when.starts_with("20") {
                    self.flush(f);
                    (self.when, self.role, self.what) = (when.into(), role.into(), if role.starts_with("EVENT") { 4 } else { T });
                    return;
                }
            }
        }
        // The export's own headings end a transcript; what follows is an appendix, nobody's message.
        if ["(main transcript: ", "# 5. Sub-agent transcripts", "# Sub-agent ", "# 6. Appendix: saved tool outputs"].iter().any(|h| l.starts_with(h)) { self.flush(f); self.role.clear(); }
        if self.role.is_empty() {
            // The export lists every job it started in a table before the transcript.
            if l.starts_with("| T-20") { f(Ev { kind: Kind::Job, ..log(n, "", l) }); }
            return;
        }
        if l.starts_with("~~~~~~") { self.fence = true; return; }
        let id = |l: &str, at: &str| l.split_once(at).map_or(String::new(), |x| x.1.trim_end_matches(':').trim_end_matches(')').into());
        if l == "**Thinking:**" { self.flush(f); self.what = 1; return; }
        if let Some(r) = l.strip_prefix("**Tool call `") {
            self.flush(f);
            (self.what, self.name, self.id) = (2, r.split('`').next().unwrap_or("").into(), id(l, "(id "));
            return;
        }
        if l.starts_with("**Tool result") {
            self.flush(f);
            (self.what, self.err, self.id) = (3, l.starts_with("**Tool result ERROR**"), id(l, "(for "));
            return;
        }
        if self.what == T { self.keep(n, l); }
    }
    fn keep(&mut self, n: u64, l: &str) {
        if self.buf.is_empty() { if l.is_empty() { return; } self.start = n; }
        if self.buf.len() + l.len() < MAX_LINE { self.buf.push_str(l); self.buf.push('\n'); }
    }
    fn flush(&mut self, f: &mut dyn FnMut(Ev)) {
        if self.buf.is_empty() { return; }
        let text = std::mem::take(&mut self.buf);
        let text = text.trim_end();
        let base = Ev { kind: Kind::Log, when: &self.when, name: "", id: "", msg: "", text, err: false, line: self.start, usage: [0; 5] };
        let user = self.role.starts_with("USER");
        match self.what {
            1 => f(Ev { kind: Kind::Thinking, ..base }),
            2 => f(Ev { kind: Kind::Call, name: &self.name, id: &self.id, text: &json::parse(text).map_or_else(|_| text.into(), |j| j.dump()), ..base }),
            3 => f(Ev { kind: Kind::Result, id: &self.id, err: self.err, ..base }),
            4 => if let Ok(mut j) = json::parse(text) {
                if let Json::Obj(o) = &mut j { if !o.iter().any(|(k, _)| k == "timestamp") { o.push(("timestamp".into(), Json::Str(self.when.clone()))); } }
                if j.get("type").s() == "attachment" { entry(&j, self.start, f) }
            },
            _ if self.role.contains("COMPACTION SUMMARY") => f(Ev { kind: Kind::Compact, ..base }),
            _ if self.role.contains("- meta") => {}
            _ if user => f(Ev { kind: Kind::User, ..base }),
            _ if self.role.starts_with("ASSISTANT") => f(Ev { kind: Kind::Assistant, ..base }),
            _ => {}
        }
    }
}

/// Every text of a database, its -wal file included. A row number stands for the line.
fn database(p: &Path, src: usize, s: &mut Source, sink: Sink) -> Result<(), String> {
    let db = Db::open(p)?;
    s.how = "database";
    for t in db.tables() {
        if t.name.starts_with("sqlite_") { continue; }
        db.each(t.root, &mut |_, row| {
            s.lines += 1;
            let n = s.lines;
            let mut f = |e: Ev| { s.events += 1; sink(src, e) };
            for v in &row {
                match v {
                    Val::Text(x) if x.starts_with('{') => match json::parse(x) {
                        Ok(j) if j.get("type").s() == "tool" => opencode(&j, n, &mut f),
                        Ok(j) if j.get("type").s() == "text" => f(Ev { kind: Kind::Assistant, text: j.get("text").s(), ..log(n, "", "") }),
                        Ok(j) => entry(&j, n, &mut f),
                        Err(_) => x.lines().for_each(|l| f(log(n, "", l))),
                    },
                    Val::Text(x) if x.len() > 3 => x.lines().for_each(|l| f(log(n, "", l))),
                    Val::Blob(b) => {
                        let mut v = Vec::new();
                        proto_strings(b, 0, &mut v);
                        v.iter().flat_map(|x| x.lines()).for_each(|l| f(log(n, "", l)));
                    }
                    _ => {}
                }
            }
            true
        });
    }
    Ok(())
}

/// A tool part of Gorilla OpenCode: the call and its result in one row.
fn opencode(j: &Json, n: u64, f: &mut dyn FnMut(Ev)) {
    let (id, st) = (j.get("callID").s(), j.get("state"));
    f(Ev { kind: Kind::Call, name: j.get("tool").s(), id, text: &st.get("input").dump(), ..log(n, "", "") });
    let err = st.get("status").s() == "error";
    let text = if err { st.get("error").text() } else { st.get("output").text() };
    if !text.is_empty() { f(Ev { kind: Kind::Result, id, err, text: &text, ..log(n, "", "") }); }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn all(shape: Shape, text: &str, piece: usize) -> Vec<(Kind, String, String, bool, u64)> {
        let mut v = Vec::new();
        let mut s = Source::default();
        let mut r = Reader::new(shape, 0);
        let mut sink = |_: usize, e: Ev| v.push((e.kind, e.id.to_string(), e.text.to_string(), e.err, e.line));
        for d in text.as_bytes().chunks(piece) { r.piece(d, &mut sink); }
        r.done(&mut s, &mut sink);
        v
    }

    #[test]
    fn our_own_export_is_a_session() {
        let md = "# Title\n\nSession: claude / 1\n\n## user 2026-12-22T10:50:26+00:00\n\n    do it\n    ## assistant 2026-01-01\n\n## assistant [thinking] 2026-12-22T10:50:27+00:00\n\n    hm\n\n## tool [tool_call] 2026-12-22T10:50:28+00:00\n\n    Bash {\n      \"command\": \"ls\"\n    }\n\n## tool [tool_result] 2026-12-22T10:50:29+00:00\n\n    fatal: x\n\n## assistant 2026-12-22T10:50:30+00:00\n\n    done\n";
        assert!(own_export(md.as_bytes()) && !own_export(b"# Title\n\n## user 2026\n"));
        let (mut m, mut got) = (Md::default(), Vec::new());
        let mut f = |e: Ev| got.push(format!("{} {} {} {}", e.kind as u8, e.when, e.name, e.text));
        md.lines().zip(1..).for_each(|(l, n)| m.line(n, l, &mut f));
        m.flush(&mut f);
        assert!(m.own && m.tools);
        let k = |k: Kind, t: &str, name: &str, text: &str| format!("{} 2026-12-22T10:50:{t}+00:00 {name} {text}", k as u8);
        assert_eq!(got, [k(Kind::User, "26", "", "do it\n## assistant 2026-01-01"), k(Kind::Thinking, "27", "", "hm"),
            k(Kind::Call, "28", "Bash", &json::parse("{\"command\":\"ls\"}").unwrap().dump()), k(Kind::Result, "29", "", "fatal: x"),
            k(Kind::Assistant, "30", "", "done")]);
    }

    #[test]
    fn an_export_and_its_log_say_the_same() {
        let md = "# Plan\nmain is red\n### [2026-12-18T10:00:00Z] ASSISTANT (m)\n\nI'll fix it.\n\n**Tool call `Bash`** (id t1):\n\n~~~~~~json\n{\n \"command\": \"ls\"\n}\n~~~~~~\n\n### [2026-12-18T10:00:01Z] USER\n\n**Tool result ERROR** (for t1):\n\n~~~~~~\nfatal: x\n### [not a head\n~~~~~~\n\n# 6. Appendix: saved tool outputs (1)\n\nfatal: nobody said this\n";
        let jl = "{\"type\":\"assistant\",\"timestamp\":\"2026-12-18T10:00:00Z\",\"message\":{\"content\":[{\"type\":\"text\",\"text\":\"I'll fix it.\"},{\"type\":\"tool_use\",\"id\":\"t1\",\"name\":\"Bash\",\"input\":{\"command\":\"ls\"}}]}}\n{\"type\":\"user\",\"timestamp\":\"2026-12-18T10:00:01Z\",\"message\":{\"content\":[{\"type\":\"tool_result\",\"tool_use_id\":\"t1\",\"is_error\":true,\"content\":\"fatal: x\\n### [not a head\"}]}}";
        let cut = |v: Vec<(Kind, String, String, bool, u64)>| v.into_iter().map(|x| (x.0, x.1, x.2, x.3)).collect::<Vec<_>>();
        let (a, b) = (all(Shape::Md, md, 7), all(Shape::Jsonl, jl, 1000));
        assert_eq!(a[2].4, 20, "the line of the result itself");
        assert_eq!(cut(a), cut(b));
    }

    #[test]
    fn a_plain_log_line_keeps_its_own_time() {
        assert_eq!(stamp_in("2026-12-20 10:01 Traceback"), "2026-12-20 10:01");
        assert_eq!(stamp_in("[2026-12-20T10:01:59Z] error"), "2026-12-20T10:01:59");
        assert_eq!(stamp_in("build 12026-12-20 10:01"), "", "a longer number is not a date");
        assert_eq!(stamp_in("no time here"), "");
    }

    #[test]
    fn lines_survive_any_cut_and_a_bad_one_is_still_read() {
        for piece in [1, 3, 64] {
            assert_eq!(all(Shape::Text, "a ș\r\n\nb", piece).iter().map(|x| (x.2.as_str(), x.4)).collect::<Vec<_>>(), [("a ș", 1), ("b", 3)]);
        }
        assert_eq!(all(Shape::Jsonl, "{broken rate limit exceeded", 5)[0].0, Kind::Log);
    }
}
