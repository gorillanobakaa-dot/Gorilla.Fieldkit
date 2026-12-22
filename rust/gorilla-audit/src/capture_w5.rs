//! G17.29 wave 5 round 3, `capture`: the READ side of the zero-loss capture store (fieldkit/capture/store.py), std only:
//! `capture verify | ledger | status | find`. It replays the journal (sealed gzip segments first, then journal.jsonl),
//! checks the hash chain, and answers as the Python verbs do. It never writes: the repair of a crash (`Store.recover`,
//! run first by the Python verbs) stays in Python, and these verbs say so when it is due.
//! Numbers are kept as the text the journal holds (Python wrote them), so the hashes come out the same.

use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

#[path = "capture_w5b.rs"]
mod w5b;

pub const HELP: &str = "gorilla-audit capture: read the capture store, no model, no network, writes nothing\n\
  capture verify [--dir D] [--json]               replay the journal and check its hash chain (exit 3 on a problem)\n\
  capture ledger [--dir D] [--json] [--strict|--closed]   every item with its state; what is lost, unaccounted, stuck, outstanding\n\
  capture status [--dir D] [--json]               the store, its last capture, the hooks installed, its size against the budget\n\
  (ledger and status also take --peer: not built yet, exit 2)\n\
  capture requests | corrections [--strict] [--top N] | coverage [--strict] | workflow list|show ID|offer WORDS...   [--json]\n\
  capture clean --list | --list-apps [--json]       the AI app profiles, with their aliases\n\
  capture find WORDS... [--dir D] [--json]        the items whose text holds every word\n\
  The store is $FIELDKIT_CAPTURE_DIR or --dir D. A crash left behind (events with no item, a dead worker) is repaired by\n\
  `fieldkit capture status` (Python); these verbs report it and write nothing.\n";

const GENESIS: &str = "0000000000000000000000000000000000000000000000000000000000000000";
const STUCK_AFTER: f64 = 3600.0;
const BUDGET: &str = include_str!("../../../fieldkit/capture/budget.yaml");

// ---------- a JSON value that keeps the number text ----------

#[derive(Clone, Debug, PartialEq)]
pub enum V { Null, Bool(bool), Num(String), Str(String), Arr(Vec<V>), Obj(Vec<(String, V)>) }

impl V {
    fn get(&self, k: &str) -> Option<&V> { if let V::Obj(o) = self { o.iter().find(|(a, _)| a == k).map(|(_, v)| v) } else { None } }
    fn s(&self) -> Option<&str> { if let V::Str(x) = self { Some(x) } else { None } }
    fn truthy(&self) -> bool { match self { V::Null => false, V::Bool(b) => *b, V::Num(n) => n.parse::<f64>().map(|x| x != 0.0).unwrap_or(true), V::Str(x) => !x.is_empty(), V::Arr(a) => !a.is_empty(), V::Obj(o) => !o.is_empty() } }
    /// dict item assignment: replaces in place (keeps the position) or appends
    fn set(&mut self, k: &str, v: V) {
        if let V::Obj(o) = self { if let Some(e) = o.iter_mut().find(|(a, _)| a == k) { e.1 = v; } else { o.push((k.to_string(), v)); } }
    }
    fn int(n: i64) -> V { V::Num(n.to_string()) }
    /// Python str(x) of a scalar (the text lines of the verbs)
    fn py(&self) -> String {
        match self { V::Null => "None".into(), V::Bool(b) => if *b { "True".into() } else { "False".into() }, V::Num(n) => n.clone(), V::Str(x) => x.clone(),
            V::Arr(a) => format!("[{}]", a.iter().map(|x| x.repr()).collect::<Vec<_>>().join(", ")),
            V::Obj(o) => format!("{{{}}}", o.iter().map(|(k, v)| format!("{}: {}", V::Str(k.clone()).repr(), v.repr())).collect::<Vec<_>>().join(", ")) }
    }
    fn repr(&self) -> String { match self { V::Str(x) => format!("'{}'", x.replace('\\', "\\\\").replace('\'', "\\'").replace('\n', "\\n")), o => o.py() } }
}

struct Parser<'a> { b: &'a [u8], i: usize }

impl<'a> Parser<'a> {
    fn ws(&mut self) { while self.i < self.b.len() && matches!(self.b[self.i], b' ' | b'\t' | b'\n' | b'\r') { self.i += 1; } }
    fn val(&mut self, depth: usize) -> Option<V> {
        if depth > 200 { return None; }
        self.ws();
        match *self.b.get(self.i)? {
            b'{' => {
                self.i += 1; let mut o: Vec<(String, V)> = vec![];
                self.ws();
                if self.b.get(self.i) == Some(&b'}') { self.i += 1; return Some(V::Obj(o)); }
                loop {
                    self.ws();
                    let k = match self.val(depth + 1)? { V::Str(k) => k, _ => return None };
                    self.ws();
                    if self.b.get(self.i) != Some(&b':') { return None; }
                    self.i += 1;
                    let v = self.val(depth + 1)?;
                    if let Some(e) = o.iter_mut().find(|(a, _)| *a == k) { e.1 = v; } else { o.push((k, v)); }   // json.loads: the last duplicate wins
                    self.ws();
                    match self.b.get(self.i)? { b',' => self.i += 1, b'}' => { self.i += 1; return Some(V::Obj(o)); } _ => return None }
                }
            }
            b'[' => {
                self.i += 1; let mut a = vec![];
                self.ws();
                if self.b.get(self.i) == Some(&b']') { self.i += 1; return Some(V::Arr(a)); }
                loop {
                    a.push(self.val(depth + 1)?);
                    self.ws();
                    match self.b.get(self.i)? { b',' => self.i += 1, b']' => { self.i += 1; return Some(V::Arr(a)); } _ => return None }
                }
            }
            b'"' => self.string().map(V::Str),
            b't' => self.lit("true", V::Bool(true)),
            b'f' => self.lit("false", V::Bool(false)),
            b'n' => self.lit("null", V::Null),
            b'-' | b'0'..=b'9' => {
                let st = self.i;
                if self.b[self.i] == b'-' { self.i += 1; }
                let d0 = self.i;
                while self.i < self.b.len() && self.b[self.i].is_ascii_digit() { self.i += 1; }
                if self.i == d0 || (self.b[d0] == b'0' && self.i - d0 > 1) { return None; }
                if self.b.get(self.i) == Some(&b'.') { self.i += 1; let f0 = self.i; while self.i < self.b.len() && self.b[self.i].is_ascii_digit() { self.i += 1; } if self.i == f0 { return None; } }
                if matches!(self.b.get(self.i), Some(b'e') | Some(b'E')) {
                    self.i += 1;
                    if matches!(self.b.get(self.i), Some(b'+') | Some(b'-')) { self.i += 1; }
                    let e0 = self.i; while self.i < self.b.len() && self.b[self.i].is_ascii_digit() { self.i += 1; } if self.i == e0 { return None; }
                }
                Some(V::Num(String::from_utf8_lossy(&self.b[st..self.i]).to_string()))
            }
            _ => None,
        }
    }
    fn lit(&mut self, w: &str, v: V) -> Option<V> { if self.b[self.i..].starts_with(w.as_bytes()) { self.i += w.len(); Some(v) } else { None } }
    fn string(&mut self) -> Option<String> {
        self.i += 1; let mut out = String::new();
        loop {
            let c = *self.b.get(self.i)?;
            match c {
                b'"' => { self.i += 1; return Some(out); }
                b'\\' => {
                    self.i += 1;
                    match *self.b.get(self.i)? {
                        b'"' => out.push('"'), b'\\' => out.push('\\'), b'/' => out.push('/'), b'b' => out.push('\u{8}'), b'f' => out.push('\u{c}'),
                        b'n' => out.push('\n'), b'r' => out.push('\r'), b't' => out.push('\t'),
                        b'u' => {
                            let h = |p: &Parser, at: usize| -> Option<u32> { std::str::from_utf8(p.b.get(at..at + 4)?).ok().and_then(|x| u32::from_str_radix(x, 16).ok()) };
                            let mut cp = h(self, self.i + 1)?; self.i += 4;
                            if (0xd800..0xdc00).contains(&cp) && self.b.get(self.i + 1) == Some(&b'\\') && self.b.get(self.i + 2) == Some(&b'u') {
                                if let Some(lo) = h(self, self.i + 3) { if (0xdc00..0xe000).contains(&lo) { cp = 0x10000 + ((cp - 0xd800) << 10) + (lo - 0xdc00); self.i += 6; } }
                            }
                            out.push(char::from_u32(cp).unwrap_or('\u{fffd}'));
                        }
                        _ => return None,
                    }
                    self.i += 1;
                }
                c if c < 0x20 => return None,
                _ => {
                    let st = self.i;
                    while self.i < self.b.len() && self.b[self.i] != b'"' && self.b[self.i] != b'\\' && self.b[self.i] >= 0x20 { self.i += 1; }
                    out.push_str(&String::from_utf8_lossy(&self.b[st..self.i]));
                }
            }
        }
    }
}

pub fn parse(b: &[u8]) -> Option<V> {
    let b = b.strip_prefix(&[0xef, 0xbb, 0xbf][..]).unwrap_or(b);
    let mut p = Parser { b, i: 0 };
    let v = p.val(0)?;
    p.ws();
    if p.i == p.b.len() { Some(v) } else { None }
}

fn esc(s: &str, out: &mut String) {
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""), '\\' => out.push_str("\\\\"), '\n' => out.push_str("\\n"), '\r' => out.push_str("\\r"), '\t' => out.push_str("\\t"),
            '\u{8}' => out.push_str("\\b"), '\u{c}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
}

/// store.canon(): json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False)
pub fn canon(v: &V) -> String {
    let mut o = String::new();
    fn w(v: &V, o: &mut String) {
        match v {
            V::Null => o.push_str("null"), V::Bool(b) => o.push_str(if *b { "true" } else { "false" }), V::Num(n) => o.push_str(n), V::Str(s) => esc(s, o),
            V::Arr(a) => { o.push('['); for (i, x) in a.iter().enumerate() { if i > 0 { o.push(','); } w(x, o); } o.push(']'); }
            V::Obj(m) => {
                let mut k: Vec<&(String, V)> = m.iter().collect();
                k.sort_by(|a, b| a.0.cmp(&b.0));
                o.push('{');
                for (i, (key, x)) in k.iter().enumerate() { if i > 0 { o.push(','); } esc(key, o); o.push(':'); w(x, o); }
                o.push('}');
            }
        }
    }
    w(v, &mut o);
    o
}

/// json.dumps(indent=1, ensure_ascii=False)
pub fn dumps1(v: &V) -> String {
    fn w(v: &V, o: &mut String, l: usize) {
        let pad = |o: &mut String, n: usize| { o.push('\n'); o.push_str(&" ".repeat(n)); };
        match v {
            V::Null => o.push_str("null"), V::Bool(b) => o.push_str(if *b { "true" } else { "false" }), V::Num(n) => o.push_str(n), V::Str(s) => esc(s, o),
            V::Arr(a) => { if a.is_empty() { o.push_str("[]"); return; } o.push('['); for (i, x) in a.iter().enumerate() { if i > 0 { o.push(','); } pad(o, l + 1); w(x, o, l + 1); } pad(o, l); o.push(']'); }
            V::Obj(m) => { if m.is_empty() { o.push_str("{}"); return; } o.push('{'); for (i, (k, x)) in m.iter().enumerate() { if i > 0 { o.push(','); } pad(o, l + 1); esc(k, o); o.push_str(": "); w(x, o, l + 1); } pad(o, l); o.push('}'); }
        }
    }
    let mut o = String::new();
    w(v, &mut o, 0);
    o
}

fn obj(v: Vec<(&str, V)>) -> V { V::Obj(v.into_iter().map(|(k, x)| (k.to_string(), x)).collect()) }
fn st(x: &str) -> V { V::Str(x.to_string()) }
fn strs(v: &[String]) -> V { V::Arr(v.iter().map(|x| st(x)).collect()) }

// ---------- an insertion-ordered map (Python dict) ----------

#[derive(Clone)]
struct OMap<T> { keys: Vec<String>, vals: HashMap<String, T> }
impl<T> Default for OMap<T> { fn default() -> Self { OMap { keys: vec![], vals: HashMap::new() } } }
impl<T> OMap<T> {
    fn new() -> Self { OMap { keys: vec![], vals: HashMap::new() } }
    fn put(&mut self, k: &str, v: T) { if !self.vals.contains_key(k) { self.keys.push(k.to_string()); } self.vals.insert(k.to_string(), v); }
    fn get(&self, k: &str) -> Option<&T> { self.vals.get(k) }
    fn get_mut(&mut self, k: &str) -> Option<&mut T> { self.vals.get_mut(k) }
    fn len(&self) -> usize { self.keys.len() }
    fn iter(&self) -> impl Iterator<Item = (&String, &T)> { self.keys.iter().map(move |k| (k, &self.vals[k])) }
}

// ---------- the journal ----------

#[derive(Default)]
pub struct State {
    pub seq: i64, pub last_ts: Option<String>,
    items: OMap<V>, by_hash: HashMap<String, String>, counts: HashMap<String, i64>, occ: HashMap<String, Vec<V>>,
    state: HashMap<String, (String, V, V, V)>, links: HashMap<String, String>, fixes: HashMap<String, Vec<String>>,
    events: OMap<Option<String>>, dups: i64, errors: i64,
}

fn gunzip(b: &[u8]) -> Result<Vec<u8>, String> {
    if b.len() < 18 || b[0] != 0x1f || b[1] != 0x8b || b[2] != 8 { return Err("not a gzip file".into()); }
    let flg = b[3];
    let mut i = 10;
    if flg & 4 != 0 { let n = b[i] as usize | (b[i + 1] as usize) << 8; i += 2 + n; }
    for bit in [8u8, 16] { if flg & bit != 0 { while i < b.len() && b[i] != 0 { i += 1; } i += 1; } }
    if flg & 2 != 0 { i += 2; }
    crate::inflate::inflate(b.get(i..b.len().saturating_sub(8)).ok_or("short gzip")?, 1 << 31)
}

/// store._lines(): every complete line, (entry or None, end offset); segments first.
fn lines(root: &Path) -> Vec<Option<V>> {
    let mut out = vec![];
    let mut segs: Vec<PathBuf> = fs::read_dir(root.join("segments")).map(|r| r.flatten().map(|e| e.path()).filter(|p| { let n = p.file_name().map(|x| x.to_string_lossy().to_string()).unwrap_or_default(); n.starts_with("seg-") && n.ends_with(".jsonl.gz") }).collect()).unwrap_or_default();
    segs.sort();
    for s in segs {
        if let Ok(raw) = fs::read(&s) { if let Ok(b) = gunzip(&raw) { for l in b.split_inclusive(|c| *c == b'\n') { out.push(parse(l)); } } }
    }
    if let Ok(b) = fs::read(root.join("journal.jsonl")) {
        for l in b.split_inclusive(|c| *c == b'\n') { if !l.ends_with(b"\n") { break; } out.push(parse(l)); }
    }
    out
}

fn fold(s: &mut State, e: &V) {
    let t = e.get("type").and_then(|x| x.s()).unwrap_or("");
    let d = e.get("data").cloned().unwrap_or(V::Null);
    s.seq = e.get("seq").and_then(|x| if let V::Num(n) = x { n.parse().ok() } else { None }).unwrap_or(0);
    s.last_ts = e.get("ts").and_then(|x| x.s()).map(String::from);
    let ts = e.get("ts").cloned().unwrap_or(V::Null);
    let gs = |k: &str| d.get(k).and_then(|x| x.s()).unwrap_or("").to_string();
    match t {
        "event" => s.events.put(&gs("id"), None),
        "item" => {
            let iid = gs("id");
            s.items.put(&iid, d.clone());
            s.by_hash.insert(gs("chash"), iid.clone());
            s.counts.insert(iid.clone(), 1);
            let stt = d.get("state").and_then(|x| x.s()).unwrap_or("raw").to_string();
            s.state.insert(iid.clone(), (stt, ts, V::Null, V::Null));
            if d.get("event").map(|x| x.truthy()).unwrap_or(false) { s.events.put(&gs("event"), Some(iid.clone())); }
        }
        "dup" => {
            let iid = gs("item");
            s.dups += 1;
            *s.counts.entry(iid.clone()).or_insert(1) += 1;
            let occ = s.occ.entry(iid.clone()).or_default();
            occ.push(obj(vec![("ts", ts), ("session", d.get("session").cloned().unwrap_or(V::Null)), ("agent", d.get("agent").cloned().unwrap_or(V::Null)), ("exit_code", d.get("exit_code").cloned().unwrap_or(V::Null))]));
            if occ.len() > 20 { let n = occ.len() - 20; occ.drain(..n); }
            if d.get("event").map(|x| x.truthy()).unwrap_or(false) { s.events.put(&gs("event"), Some(iid)); }
        }
        "state" => { s.state.insert(gs("item"), (gs("state"), ts, d.get("evidence").cloned().unwrap_or(V::Null), d.get("error").cloned().unwrap_or(V::Null))); }
        "link" => { s.links.insert(gs("failed"), gs("fixed")); s.fixes.entry(gs("fixed")).or_default().push(gs("failed")); }
        "error" => s.errors += 1,
        _ => {}
    }
}

fn sha(text: &str) -> String { crate::run::sha256(text.as_bytes()) }

/// Store.replay(): the folded state and every problem found.
pub fn replay(root: &Path) -> (State, Vec<String>) {
    let (mut s, mut problems, mut prev, mut n) = (State::default(), vec![], GENESIS.to_string(), 0);
    for e in lines(root) {
        n += 1;
        let Some(e) = e else { problems.push(format!("line {n}: not JSON")); continue };
        let seq = e.get("seq");
        let seq_txt = seq.map(|x| x.py()).unwrap_or("None".into());
        if seq != Some(&V::int(s.seq + 1)) { problems.push(format!("line {n}: seq {seq_txt} follows {}", s.seq)); }
        if e.get("prev").and_then(|x| x.s()) != Some(prev.as_str()) { problems.push(format!("seq {seq_txt}: prev hash does not match the entry before it (chain broken)")); }
        let body = obj(["seq", "ts", "type", "data"].iter().map(|k| (*k, e.get(k).cloned().unwrap_or(V::Null))).collect());
        let want = sha(&format!("{}{}", e.get("prev").and_then(|x| x.s()).unwrap_or(""), canon(&body)));
        if e.get("hash").and_then(|x| x.s()) != Some(want.as_str()) { problems.push(format!("seq {seq_txt}: hash does not match its content (entry altered)")); }
        if let Some(h) = e.get("hash").and_then(|x| x.s()) { prev = h.to_string(); }
        fold(&mut s, &e);
    }
    (s, problems)
}

fn blob_refs(d: &V) -> Vec<String> {
    if let V::Obj(o) = d { o.iter().filter_map(|(_, v)| v.get("blob").and_then(|b| b.s()).map(String::from)).collect() } else { vec![] }
}

pub fn verify(root: &Path) -> (Vec<String>, V) {
    let (s, mut problems) = replay(root);
    let mut seen: HashMap<String, String> = HashMap::new();
    for (iid, d) in s.items.iter() {
        let h = d.get("chash").and_then(|x| x.s()).unwrap_or("None").to_string();
        if let Some(o) = seen.get(&h) { problems.push(format!("duplicate content kept as two items: {o} and {iid}")); }
        seen.insert(h, iid.clone());
    }
    let ids: Vec<String> = lines(root).into_iter().flatten().filter(|e| e.get("type").and_then(|x| x.s()) == Some("item")).map(|e| e.get("data").and_then(|d| d.get("id")).map(|x| x.py()).unwrap_or_default()).collect();
    let uniq: std::collections::HashSet<&String> = ids.iter().collect();
    if ids.len() != uniq.len() { problems.push("an item id appears twice in the journal".into()); }
    for (iid, d) in s.items.iter() {
        for b in blob_refs(d) {
            let p = root.join("blobs").join(&b);
            if !p.is_file() { problems.push(format!("{iid}: blob {} is missing", b.chars().take(12).collect::<String>())); }
            else if fs::read(&p).map(|x| crate::run::sha256(&x)).unwrap_or_default() != b { problems.push(format!("{iid}: blob {} does not match its hash", b.chars().take(12).collect::<String>())); }
        }
    }
    for (eid, r) in s.events.iter() { if r.is_none() { problems.push(format!("event {eid} has no item (a crash before parsing; `capture status` recovers it)")); } }
    let torn = fs::metadata(root.join("journal.torn")).map(|m| m.len() as i64).unwrap_or(0);
    let info = obj(vec![("entries", V::int(s.seq)), ("items", V::int(s.items.len() as i64)), ("deduplicated", V::int(s.dups)), ("events", V::int(s.events.len() as i64)), ("torn_bytes_kept", V::int(torn))]);
    (problems, info)
}

fn now_secs() -> f64 { std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0) }

/// store._age(): seconds since an ISO time with a zone; 0 for a missing, naive or unreadable one.
fn age(ts: &V) -> f64 {
    let Some(t) = ts.s() else { return 0.0 };
    let tail = t.rsplit(|c| c == 'T' || c == ' ').next().unwrap_or("");
    if !(t.ends_with('Z') || tail.contains('+') || tail.contains('-')) { return 0.0; }
    crate::roundup_w5b::iso_secs(t).map(|x| now_secs() - x).unwrap_or(0.0)
}

pub fn ledger(root: &Path) -> V {
    let (s, _) = replay(root);
    let (mut items, mut outstanding, mut lost, mut unaccounted, mut stuck) = (vec![], vec![], vec![], vec![], vec![]);
    for (iid, d) in s.items.iter() {
        let (state, ts, ev, _err) = s.state.get(iid).cloned().map(|(a, b, c, e)| (Some(a), b, c, e)).unwrap_or((None, V::Null, V::Null, V::Null));
        let g = |k: &str| d.get(k).cloned().unwrap_or(V::Null);
        items.push(obj(vec![("id", st(iid)), ("kind", g("kind")), ("state", state.as_deref().map(st).unwrap_or(V::Null)), ("count", V::int(*s.counts.get(iid).unwrap_or(&1))),
            ("agent", g("agent")), ("session", g("session")), ("timestamp", g("timestamp")), ("evidence", ev.clone())]));
        let sn = state.as_deref().unwrap_or("");
        if sn == "raw" || sn == "processing" { outstanding.push(iid.clone()); }
        if sn == "processing" && age(&ts) > STUCK_AFTER { stuck.push(iid.clone()); }
        if matches!(sn, "tool" | "procedure" | "promoted") && !ev.truthy() { unaccounted.push(iid.clone()); }
        if blob_refs(d).iter().any(|b| !root.join("blobs").join(b).is_file()) { lost.push(iid.clone()); }
    }
    for (e, r) in s.events.iter() { if r.is_none() { unaccounted.push(e.clone()); } }
    obj(vec![("items", V::Arr(items)), ("hook_events_total", V::int(s.events.len() as i64)), ("deduplicated", V::int(s.dups)), ("outstanding", strs(&outstanding)),
        ("lost", strs(&lost)), ("unaccounted", strs(&unaccounted)), ("stuck", strs(&stuck)), ("errors", V::int(s.errors))])
}

// ---------- the verbs ----------

fn root_of(a: &[String]) -> PathBuf {
    if let Some(i) = a.iter().position(|x| x == "--dir") { if let Some(d) = a.get(i + 1) { return PathBuf::from(d); } }
    if let Some(d) = std::env::var("FIELDKIT_CAPTURE_DIR").ok().filter(|d| !d.is_empty()) { return PathBuf::from(d); }
    let cwd = std::env::current_dir().unwrap_or_default();
    crate::roundup_w5b::out_dir(&cwd).parent().map(|p| p.join("capture")).unwrap_or_default()
}

fn emit(json: bool, data: &V, lines: &[String]) {
    if json { println!("{}", dumps1(data)); } else {
        for l in lines { println!("{l}"); }
        println!("NEXT: {}", data.get("next").map(|x| x.py()).unwrap_or("nothing to do".into()));
    }
}

fn with_next(d: V, next: &str) -> V { let mut d = d; d.set("next", st(next)); d }

fn recovery_due(root: &Path) -> Option<String> {
    let (s, _) = replay(root);
    let orphans = s.events.iter().filter(|(_, r)| r.is_none()).count();
    let dead = s.state.values().filter(|(a, ts, _, _)| a == "processing" && age(ts) > STUCK_AFTER).count();
    if orphans + dead > 0 { Some(format!("{orphans} event(s) with no item and {dead} dead worker(s): `fieldkit capture status` (Python) repairs them first")) } else { None }
}

pub const AGENT_FILES: [(&str, &str); 3] = [("claude", "~/.claude/settings.json"), ("gemini", "~/.gemini/settings.json"), ("opencode", "~/.config/gorilla-opencode/config.json")];

fn home() -> String { std::env::var("USERPROFILE").ok().filter(|_| cfg!(windows)).or_else(|| std::env::var("HOME").ok()).unwrap_or_default() }

fn hook_installed(f: &str) -> bool {
    let p = f.replacen('~', &home(), 1);
    fs::read(&p).map(|b| String::from_utf8_lossy(&b).contains("capture hook")).unwrap_or(false)
}

/// cli.store_size(root): what the store weighs against budget.yaml hot_bytes.
pub fn store_size(root: &Path) -> V {
    let sz = |p: PathBuf| fs::metadata(p).map(|m| m.len() as i64).unwrap_or(0);
    let hot = sz(root.join("journal.jsonl")) + sz(root.join("index.json"));
    let sealed: i64 = fs::read_dir(root.join("segments")).map(|r| r.flatten().filter(|e| e.file_name().to_string_lossy().ends_with(".gz")).map(|e| e.metadata().map(|m| m.len() as i64).unwrap_or(0)).sum()).unwrap_or(0);
    let budget = crate::yaml::parse(BUDGET).ok().and_then(|j| j.get("hot_bytes").str().and_then(|x| x.parse::<i64>().ok())).unwrap_or(0);
    let torn = match fs::read_to_string(root.join("spool.bad.count")).ok().and_then(|t| t.trim().parse::<i64>().ok()) {
        Some(n) => n,
        None => fs::read(root.join("spool.bad")).map(|b| b.split_inclusive(|c| *c == b'\n').count() as i64).unwrap_or(0),
    };
    obj(vec![("hot_bytes", V::int(hot)), ("hot_budget", V::int(budget)), ("over", V::Bool(budget != 0 && hot > budget)), ("sealed_bytes", V::int(sealed)), ("torn_rows", V::int(torn))])
}

fn num(v: &V, k: &str) -> i64 { v.get(k).and_then(|x| if let V::Num(n) = x { n.parse().ok() } else { None }).unwrap_or(0) }

fn list(v: &V, k: &str) -> Vec<String> { if let Some(V::Arr(a)) = v.get(k) { a.iter().map(|x| x.py()).collect() } else { vec![] } }

pub fn try_run(args: &[String]) -> Option<Result<u8, (u8, String)>> {
    if args.len() > 1 && args[0] == "help" && args[1] == "capture" { print!("{HELP}"); return Some(Ok(0)); }
    if args.first().map(String::as_str) != Some("capture") { return None; }
    let verb = args.get(1)?.as_str();
    if matches!(verb, "-h" | "--help") { print!("{HELP}"); return Some(Ok(0)); }
    if verb == "clean" && matches!(args.get(2).map(String::as_str), Some("--list" | "--list-apps" | "apps")) { return Some(Ok(w5b::clean_list(args[3..].iter().any(|x| x == "--json")))); }
    if matches!(verb, "requests" | "corrections" | "coverage" | "workflow") { return w5b::run(verb, &args[2..]); }
    if !matches!(verb, "verify" | "ledger" | "status" | "find") { return None; }
    let a = &args[2..];
    // cli._not_built(): the same words, exit 2 (the other computer's store is not read yet)
    if matches!(verb, "ledger" | "status") && a.iter().any(|x| x == "--peer") {
        return Some(Err((2, format!("NOT BUILT YET: {verb} --peer belongs to a later job of goal harvest-automatic"))));
    }
    let root = root_of(a);
    let json = a.iter().any(|x| x == "--json");
    if verb != "find" || !a.is_empty() { if !root.is_dir() && verb != "find" { return Some(Err((1, format!("{}: no capture store here", root.display())))); } }
    Some(Ok(match verb {
        "verify" => {
            let (problems, info) = verify(&root);
            let ok = problems.is_empty();
            let mut d = info.clone();
            d.set("ok", V::Bool(ok));
            d.set("problems", strs(&problems));
            d.set("next", st(if ok { "nothing to do" } else { "do not edit the journal; restore state/capture/ from `fieldkit backup`" }));
            let mut lines = vec![format!("journal: {} entries, {} items, {} repeats, {} torn bytes kept", num(&info, "entries"), num(&info, "items"), num(&info, "deduplicated"), num(&info, "torn_bytes_kept"))];
            lines.extend(problems.iter().map(|p| format!("PROBLEM {p}")));
            lines.push(format!("verify: {}", if ok { "chain intact, no duplicate item, every version kept".to_string() } else { format!("{} problem(s)", problems.len()) }));
            emit(json, &d, &lines);
            if ok { 0 } else { 3 }
        }
        "ledger" => {
            let (strict, closed) = (a.iter().any(|x| x == "--strict"), a.iter().any(|x| x == "--closed"));
            let led = ledger(&root);
            let (lostv, unacc, stuckv, outs) = (list(&led, "lost"), list(&led, "unaccounted"), list(&led, "stuck"), list(&led, "outstanding"));
            let mut bad = lostv.len() + unacc.len() + stuckv.len();
            if closed { bad += outs.len(); }
            let mut next = if bad > 0 { "fix what is listed in lost / unaccounted / stuck".to_string() } else if !outs.is_empty() { format!("{} item(s) wait for a worker", outs.len()) } else { "nothing to do".to_string() };
            let n_items = if let Some(V::Arr(i)) = led.get("items") { i.len() } else { 0 };
            let mut lines = vec![format!("{} items, {} hook events, {} repeats counted, {} outstanding", n_items, num(&led, "hook_events_total"), num(&led, "deduplicated"), outs.len())];
            if bad > 0 && closed && !outs.is_empty() && lostv.is_empty() && unacc.is_empty() && stuckv.is_empty() { next = "`fieldkit capture classify --apply` gives every open item a final state with evidence".into(); }
            for (k, v) in [("LOST", &lostv), ("UNACCOUNTED", &unacc), ("STUCK", &stuckv)] { lines.extend(v.iter().map(|i| format!("{k}: {i}"))); }
            let d = with_next(led, &next);
            emit(json, &d, &lines);
            if (strict || closed) && bad > 0 { 3 } else { 0 }
        }
        "status" => {
            if let Some(why) = recovery_due(&root) { return Some(Err((3, format!("capture status: {why}")))); }
            let (s, _) = replay(&root);
            let mut hooks = vec![];
            for (agent, f) in AGENT_FILES { hooks.push((agent.to_string(), V::Bool(hook_installed(f)))); }
            let size = store_size(&root);
            let any = hooks.iter().any(|(_, v)| *v == V::Bool(true));
            let mut nxt = if any { "nothing to do".to_string() } else { "no agent hook runs `fieldkit capture hook` yet".to_string() };
            let over = size.get("over") == Some(&V::Bool(true));
            if over {
                nxt = format!("the live store is {} MiB, past its budget of {} MiB (fieldkit/capture/budget.yaml hot_bytes): the journal index grows without end (P140)", num(&size, "hot_bytes") / 1048576, num(&size, "hot_budget") / 1048576);
            }
            let last = s.last_ts.clone();
            let d = obj(vec![("store", st(&root.display().to_string())), ("last_capture", last.as_deref().map(st).unwrap_or(V::Null)), ("items", V::int(s.items.len() as i64)), ("hook_events", V::int(s.events.len() as i64)),
                ("hooks_installed", V::Obj(hooks.clone())), ("recovered", obj(vec![("events_recovered", V::int(0)), ("requeued", V::int(0))])), ("size", size.clone()), ("next", st(&nxt))]);
            let mut lines = vec![format!("store {}", root.display()), format!("last capture: {}; {} items, {} hook events", last.as_deref().unwrap_or("never"), s.items.len(), s.events.len())];
            lines.extend(hooks.iter().map(|(k, v)| format!("hook {k}: {}", if *v == V::Bool(true) { "installed" } else { "NOT installed" })));
            lines.push(format!("size: live {} of {} MiB{}, sealed segments {} MiB, {} torn spool row(s) kept in spool.bad", num(&size, "hot_bytes") / 1048576, num(&size, "hot_budget") / 1048576,
                if over { " (OVER BUDGET)" } else { "" }, num(&size, "sealed_bytes") / 1048576, num(&size, "torn_rows")));
            emit(json, &d, &lines);
            0
        }
        _ => {
            if let Some(why) = recovery_due(&root) { return Some(Err((3, format!("capture find: {why}")))); }
            let words: Vec<String> = { let mut w = vec![]; let mut i = 0; while i < a.len() { match a[i].as_str() { "--dir" => i += 1, "--json" => {} x => w.push(x.to_lowercase()) } i += 1; } w };
            let (s, _) = replay(&root);
            let mut recs: Vec<V> = vec![];
            for (iid, d) in s.items.iter() {
                let hay = canon(d).to_lowercase();
                if words.iter().all(|w| hay.contains(w.as_str())) { recs.push(view(&s, iid, d)); }
            }
            if json { println!("{}", dumps1(&V::Arr(recs.clone()))); } else {
                for r in &recs {
                    let g = |k: &str| r.get(k).map(|x| x.py()).unwrap_or("None".into());
                    let cmd = match r.get("command") { Some(c) if c.truthy() => c.py(), _ => String::new() };
                    println!("{} {} {} x{} exit={} {} {}", g("id"), g("state"), g("kind"), g("count"), g("exit_code"), g("timestamp"), cmd.chars().take(100).collect::<String>());
                }
                println!("{} record(s)\nNEXT: `fieldkit capture find WORDS --json` for the full context", recs.len());
            }
            0
        }
    }))
}

// ---------- episodes.clean_request (the part `view` needs) ----------

fn first_line(text: &str) -> String {
    for l in crate::harvest_w5c::py_lines(text) {
        let t = l.trim().trim_start_matches('#').trim().to_string();
        if !t.is_empty() { return t.chars().take(200).collect(); }
    }
    String::new()
}

/// re.sub(r"</?[A-Za-z][^>]*>", "\n", s)
fn strip_tags(s: &str) -> String {
    let c: Vec<char> = s.chars().collect();
    let (mut o, mut i) = (String::new(), 0);
    while i < c.len() {
        if c[i] == '<' {
            let j = if c.get(i + 1) == Some(&'/') { i + 2 } else { i + 1 };
            if c.get(j).map(|x| x.is_ascii_alphabetic()).unwrap_or(false) {
                if let Some(k) = c[j..].iter().position(|x| *x == '>') { o.push('\n'); i = j + k + 1; continue; }
            }
        }
        o.push(c[i]);
        i += 1;
    }
    o
}

fn starts_ci(s: &str, p: &str) -> Option<usize> {
    let sc: Vec<char> = s.chars().collect(); let pc: Vec<char> = p.chars().collect();
    if sc.len() < pc.len() { return None; }
    if sc.iter().zip(&pc).all(|(a, b)| a.to_lowercase().eq(b.to_lowercase())) { Some(pc.len()) } else { None }
}

fn retry(fl: &str) -> bool {
    let low = fl.to_lowercase();
    for w in ["try again", "continue", "yes", "ok", "okay", "go on", "proceed", "do it"] {
        if let Some(rest) = low.strip_prefix(w) { if rest.chars().all(|c| matches!(c, '.' | '!' | ' ')) { return true; } }
    }
    false
}

fn brief(fl: &str) -> bool {
    for p in ["you are ", "background (", "repo:", "task:", "title yourself"] { if starts_ci(fl, p).is_some() { return true; } }
    let c: Vec<char> = fl.chars().collect();
    if starts_ci(fl, "round ").is_some() && c.get(6).map(|x| x.is_ascii_digit()).unwrap_or(false) { return true; }
    if starts_ci(fl, "read ").is_some() && c.get(5).map(|x| x.is_ascii_alphabetic()).unwrap_or(false) && c.get(6) == Some(&':') && matches!(c.get(7), Some('\\') | Some('/')) { return true; }
    false
}

pub fn clean_request(problem: &V) -> (String, String) {
    let text = match problem { V::Null => String::new(), V::Str(x) => x.trim().to_string(), o => o.py().trim().to_string() };
    if text.is_empty() { return (String::new(), "none".into()); }
    if let Some(n) = starts_ci(&text, "another claude session sent a message") {
        let rest: String = text.chars().skip(n).collect();
        let rest = rest.strip_prefix(':').unwrap_or(&rest).trim_start_matches(|c: char| c.is_whitespace()).to_string();
        let body = first_line(&strip_tags(&rest));
        return if body.is_empty() { (String::new(), "noise:cross-session".into()) } else { (body, "cross-session".into()) };
    }
    let low = text.to_lowercase();
    if low.starts_with("tool loaded") { return (String::new(), "noise:tool-loaded".into()); }
    if low.starts_with("[request interrupted") { return (String::new(), "noise:interrupted".into()); }
    if low.starts_with("caveat:") { return (String::new(), "noise:caveat".into()); }
    if low.starts_with("this session is being continued") { return (String::new(), "noise:continuation".into()); }
    if low.starts_with("left in ") || low.starts_with("seen in ") { return (String::new(), "scan-note".into()); }
    if text.starts_with('<') {
        let body = first_line(&strip_tags(&text));
        return if body.is_empty() { (String::new(), "noise:markup".into()) } else { (body, "user".into()) };
    }
    let fl = first_line(&text);
    if retry(&fl) { return (String::new(), "noise:retry".into()); }
    let src = if brief(&fl) { "brief" } else { "user" };
    (fl, src.into())
}

/// Store.view(st, iid)
fn view(s: &State, iid: &str, item: &V) -> V {
    let mut d = item.clone();
    if let V::Obj(o) = &mut d { o.retain(|(k, _)| k != "chash"); }
    let (req, src) = clean_request(item.get("problem").unwrap_or(&V::Null));
    d.set("request", st(&req));
    d.set("request_source", st(&src));
    let (state, ts, ev, err) = s.state.get(iid).cloned().map(|(a, b, c, e)| (st(&a), b, c, e)).unwrap_or((V::Null, V::Null, V::Null, V::Null));
    d.set("state", state); d.set("state_ts", ts); d.set("evidence", ev); d.set("error", err);
    d.set("count", V::int(*s.counts.get(iid).unwrap_or(&1)));
    d.set("occurrences", V::Arr(s.occ.get(iid).cloned().unwrap_or_default()));
    d.set("corrected_by", s.links.get(iid).map(|x| st(x)).unwrap_or(V::Null));
    d.set("fixes", V::Arr(s.fixes.get(iid).map(|f| f.iter().map(|x| st(x)).collect()).unwrap_or_default()));
    d
}
