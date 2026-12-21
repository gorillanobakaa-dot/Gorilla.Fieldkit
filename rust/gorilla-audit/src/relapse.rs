//! `relapse`: which mistakes came back after they were known, promised away or called fixed. Reads session logs of
//! any size (feed.rs), names failures by the plain-text rules in relapse.rules, writes its findings with file and
//! line. No model, no network. It counts what the log shows; it cannot show intent, and says where it is unsure.

use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs::{self, File};
use std::hash::{Hash, Hasher};
use std::io::{BufWriter, Write};
use std::path::{Path, PathBuf};

use crate::feed::{self, Ev, Kind, Source};
use crate::json::{self, Json};
use crate::redact::redact;

const RULES: &str = include_str!("relapse.rules");
/// A part for a helper stays under this, so one read of its tool shows all of it.
const BATCH: usize = 56 * 1024;

// ---------- rules ----------

#[derive(Debug, PartialEq, Clone, Copy)]
pub enum Where { Err, Any, Owner }

pub struct Rule { id: String, area: String, who: String, at: Where, topics: Vec<String> }

struct Needle { rule: usize, text: Vec<u8>, also: Option<Vec<u8>>, start: bool }

pub struct Rules { pub rules: Vec<Rule>, needles: Vec<Needle>, by: Vec<Vec<u16>>, slot: Vec<u16> }

impl Rules {
    pub fn parse(text: &str) -> Result<Rules, String> {
        let mut r = Rules { rules: vec![], needles: vec![], by: vec![vec![]], slot: vec![0; 1 << 16] };
        for (i, l) in text.lines().enumerate() {
            if l.trim().is_empty() || l.starts_with('#') { continue; }
            let f: Vec<&str> = l.split('|').collect();
            let [id, area, who, at, find, topic] = f[..] else { return Err(format!("rules line {}: six fields, not {}", i + 1, f.len())) };
            let at = match at.trim() { "err" => Where::Err, "any" => Where::Any, "owner" => Where::Owner, x => return Err(format!("rules line {}: {x}: use err, any or owner", i + 1)) };
            let id = id.trim().to_string();
            if r.rules.iter().any(|x| x.id == id) { return Err(format!("rules line {}: {id} is there twice", i + 1)); }
            for n in find.split(';') {
                // "_" stands for a space that counts at the end of a text.
                let n = n.trim().replace('_', " ");
                let (start, n) = n.strip_prefix('^').map_or((false, n.as_str()), |x| (true, x));
                let (a, b) = n.split_once('+').map_or((n, None), |(a, b)| (a, Some(b.as_bytes().to_vec())));
                if a.trim().len() < 3 { return Err(format!("rules line {}: {a:?} is too short to look for", i + 1)); }
                r.needles.push(Needle { rule: r.rules.len(), text: a.as_bytes().to_vec(), also: b, start });
            }
            let topics = topic.split(';').map(|t| t.trim().to_lowercase()).filter(|t| !t.is_empty()).collect();
            r.rules.push(Rule { id, area: area.trim().into(), who: who.trim().into(), at, topics });
        }
        for (i, n) in r.needles.iter().enumerate() {
            let k = u16::from_le_bytes([n.text[0], n.text[1]]) as usize;
            if r.slot[k] == 0 { r.slot[k] = r.by.len() as u16; r.by.push(vec![]); }
            r.by[r.slot[k] as usize].push(i as u16);
        }
        Ok(r)
    }

    /// The first rule for a line already in lower case, and where in the line it matched. One pass over the line.
    fn find(&self, low: &[u8], ok: impl Fn(Where) -> bool) -> Option<(usize, usize)> {
        let mut best: Option<(usize, usize)> = None;
        for i in 0..low.len().saturating_sub(1) {
            let s = self.slot[u16::from_le_bytes([low[i], low[i + 1]]) as usize];
            if s == 0 { continue; }
            for &k in &self.by[s as usize] {
                let n = &self.needles[k as usize];
                if best.map_or(true, |b| n.rule < b.0) && ok(self.rules[n.rule].at) && low[i..].starts_with(&n.text)
                    && (!n.start || low[..i].iter().all(|c| *c == b' ')) && n.also.as_ref().map_or(true, |a| has(low, a)) {
                    best = Some((n.rule, i));
                }
            }
        }
        best
    }
}

fn has(h: &[u8], n: &[u8]) -> bool { !n.is_empty() && h.windows(n.len()).any(|w| w == n) }

// ---------- small tools ----------

fn hash<T: Hash>(x: T) -> u64 {
    let mut h = std::collections::hash_map::DefaultHasher::new();
    x.hash(&mut h);
    h.finish()
}

/// Seconds since 1970 of an RFC 3339 time in UTC; 0 when there is none.
pub fn secs(t: &str) -> i64 {
    let n = |a: usize, b: usize| t.get(a..b).and_then(|x| x.parse::<i64>().ok());
    let (Some(y), Some(m), Some(d), Some(h), Some(mi)) = (n(0, 4), n(5, 7), n(8, 10), n(11, 13), n(14, 16)) else { return 0 };
    let s = n(17, 19).unwrap_or(0); // a stamp of ours has no seconds
    let (y, m2) = if m <= 2 { (y - 1, m + 9) } else { (y, m - 3) };
    let era = y.div_euclid(400);
    let yoe = y - era * 400;
    let days = era * 146097 + yoe * 365 + yoe / 4 - yoe / 100 + (153 * m2 + 2) / 5 + d - 1 - 719468;
    days * 86400 + h * 3600 + mi * 60 + s
}

pub fn stamp(s: i64) -> String {
    if s == 0 { return "-".into(); }
    let (d, r) = (s.div_euclid(86400) + 719468, s.rem_euclid(86400));
    let era = d.div_euclid(146097);
    let doe = d - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    format!("{:04}-{:02}-{:02}T{:02}:{:02}Z", yoe + era * 400 + i64::from(m <= 2), m, doy - (153 * mp + 2) / 5 + 1, r / 3600, r % 3600 / 60)
}

/// A time with an offset (git's) as a stamp in UTC.
pub fn utc(t: &str) -> Option<String> {
    let s = secs(t);
    let off = match t.get(19..)? {
        "Z" => 0,
        o => {
            let (h, m) = (o.get(1..3)?.parse::<i64>().ok()?, o.get(4..6)?.parse::<i64>().ok()?);
            (h * 3600 + m * 60) * if o.starts_with('-') { -1 } else { 1 }
        }
    };
    (s != 0).then(|| stamp(s - off))
}

fn clip(s: &str, n: usize) -> String {
    let t: String = s.chars().take(n).map(|c| if c == '\t' || c == '\n' || c == '\r' { ' ' } else { c }).collect();
    if s.chars().nth(n).is_some() { t + "..." } else { t }
}

fn clip_lines(s: &str, n: usize) -> String {
    let t: String = s.chars().take(n).collect();
    if t.len() < s.len() { format!("{t} [...{} more characters]", s.chars().count() - n) } else { t }
}

/// The text around byte `at`, clean of secrets, on one line.
fn around(s: &str, at: usize) -> String {
    let mut a = at.saturating_sub(60).min(s.len());
    while !s.is_char_boundary(a) { a -= 1; }
    clip(&redact(&clip(&s[a..], 300)).0, 220)
}

/// The reason without what changes from one time to the next (the grouping of `fieldkit refusals`, in Rust):
/// commit heads, job ids, numbers and paths are taken out.
pub fn key_of(s: &str) -> String {
    let mut out = String::new();
    for w in s.to_lowercase().split_whitespace() {
        let core = w.trim_matches(|c: char| !c.is_alphanumeric());
        if core.starts_with("t-20") { out.push_str("ID "); continue; }
        if (7..=40).contains(&core.len()) && core.bytes().all(|c| c.is_ascii_hexdigit()) && core.bytes().any(|c| c.is_ascii_digit()) { out.push_str("H "); continue; }
        if w.matches(['/', '\\']).count() >= 2 { out.push_str("PATH "); continue; }
        let mut num = false;
        for c in w.chars() {
            if c.is_ascii_digit() { if !num { out.push('N'); } num = true; } else { num = false; out.push(c); }
        }
        out.push(' ');
    }
    out.trim().chars().take(100).collect()
}

/// The pull requests a line names: #12, PR 12, pull/12.
pub fn prs(l: &str) -> Vec<u32> {
    let b = l.as_bytes();
    let mut v: Vec<u32> = Vec::new();
    for i in 1..b.len() {
        if !b[i].is_ascii_digit() || b[i - 1].is_ascii_digit() { continue; }
        let low = b[i.saturating_sub(6)..i].to_ascii_lowercase();
        if !(b[i - 1] == b'#' || low.ends_with(b"pull/") || low.ends_with(b"pr ")) { continue; }
        let n = b[i..].iter().take_while(|c| c.is_ascii_digit()).count();
        if n > 6 { continue; }
        let x = l[i..i + n].parse().unwrap_or(0);
        if x > 0 && !v.contains(&x) { v.push(x); }
    }
    v
}

fn words(low: &str) -> HashSet<u64> {
    low.split(|c: char| !c.is_alphanumeric()).filter(|w| w.chars().count() > 3).map(hash).collect()
}

const SHOWS: &[&str] = &["cat ", "sed -n", "head ", "tail ", "grep ", "rg ", "git show", "git diff", "git grep", "git log", "ls", "wc ", "find ", "fk man", "fk what"];
const SHOWS_IN: &[&str] = &["fieldkit tools", "fieldkit man", "fieldkit cards show", "fieldkit what", "--help"];

/// A command that only shows a file or a change: what it prints is a quotation, not something that happened.
fn shows(tool: &str, input: &str) -> bool {
    if ["Read", "Grep", "Glob", "Write", "Edit", "WebFetch", "WebSearch", "Agent", "read", "grep", "glob"].contains(&tool) { return true; }
    let cmd = json::parse(input).ok().map_or_else(|| input.to_string(), |j| j.get("command").text());
    let parts: Vec<&str> = cmd.split(['\n', ';']).flat_map(|x| x.split("&&")).map(str::trim)
        .filter(|x| !x.is_empty() && !x.starts_with("cd ") && !x.starts_with("echo") && !x.starts_with('#') && !x.contains("=\"")).collect();
    !parts.is_empty() && parts.iter().all(|p| SHOWS.iter().any(|s| p.starts_with(s)) || SHOWS_IN.iter().any(|s| p.contains(s)))
}

// ---------- promises ----------

const FUTURE: &[&str] = &["i'll ", "i’ll ", "i will ", "i'm going to ", "i am going to ", "we'll ", "i'm fixing ", "i'm adding ", "îl repar", "o repar", "le repar", "repar acum", "voi ", "o să ", "am să ", "urmează să "];
const NEVER: &[&str] = &["never again", "won't happen again", "will not happen again", "can't happen again", "cannot happen again", "nu se mai repet", "nu se va mai", "nu se mai întâmpl", "nu se mai poate întâmpla", "să nu se mai", "să nu se repete"];
const WEAK: &[&str] = &["from now on", "can no longer", "de acum", "nu mai poate", "nu se mai"];
const JOB: &[&str] = &["started a job", "starting a job", "starting one job", "started one job", "queued a job", "a job that", "the job will", "am pornit un job", "am pus la coadă", "pornit jobul", "un job care", "jobul care"];
const REMEDY: &[&str] = &["fix", "repair", "hook", "guard", "loop", "a check", "a test", "a rule", "barrier", "signature", "prevent", "automat", "stop this", "make sure", "correct", "repar", "paznic", "paz", "bucl", "regul", "un test", "o verific", "barier", "corect", "împiedic", "oprească", "rezolv"];
const DONE: &[&str] = &["is fixed", "are fixed", "fixed and", "i fixed", "i've fixed", "now fixed", "is repaired", "i repaired", "am reparat", "e reparat", "sunt reparate", "reparat acum", "rezolvat"];

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Said { Promise, Never, Job, Done }

/// Words that turn "fixed" into "still to fix", "when it is fixed" or "half fixed".
const UNDONE: &[&str] = &["not ", "nu e", "nu s", "de reparat", "de rezolvat", "fie reparat", "fie rezolvat", "trebuie", "trebuia",
    "nerezolvat", "nereparat", "neither", "not yet", "nu încă", "încă nu", "jum\u{103}tate", "half", "until", "to be fixed", "needs", "must be", "c\u{e2}nd e", "c\u{e2}nd va", "p\u{e2}n\u{103}", "dac\u{103}", "if "];

/// What a sentence of the agent says about a remedy: promised, "never again", handed to a job, or called done.
pub fn said(low: &str) -> Option<Said> {
    let any = |v: &[&str]| v.iter().any(|x| low.contains(x));
    if low.len() < 12 || low.ends_with('?') { return None; }
    if any(NEVER) { return Some(Said::Never); }
    if !any(REMEDY) { return None; }
    if any(WEAK) { return Some(Said::Never); }
    if any(JOB) { return Some(Said::Job); }
    if FUTURE.iter().any(|x| low.starts_with(x) || low.contains(&format!(" {x}"))) { return Some(Said::Promise); }
    (any(DONE) && !any(UNDONE)).then_some(Said::Done)
}

fn sentences(t: &str) -> Vec<(usize, &str)> {
    let mut v = Vec::new();
    for (n, l) in t.lines().enumerate() {
        let (b, mut a) = (l.as_bytes(), 0);
        for i in 0..b.len() {
            if matches!(b[i], b'.' | b'!' | b'?') && b.get(i + 1) == Some(&b' ') {
                v.push((n, l[a..=i].trim()));
                a = i + 1;
            }
        }
        v.push((n, l[a..].trim()));
    }
    v.retain(|x| !x.1.is_empty());
    v
}

// ---------- the count ----------

struct Hit { rule: usize, t: i64, line: u64, call: u64, new: bool, src: usize, what: u32 }

/// The first and the last time one concrete failure was seen: (time, source, line, the words around it).
type Seen2 = ((i64, usize, u64, String), (i64, usize, u64, String));

struct Word { said: Said, t: i64, src: usize, line: u64, rule: Option<(usize, bool)>, text: String }

struct Owner { t: i64, src: usize, line: u64, text: String, bag: HashSet<u64> }

#[derive(Default)]
struct Pr { red: u32, flips: u32, conflict: u32, merged: bool, closed: bool, first: i64, last: i64, state: u8 }

#[derive(Default)]
struct Hook { runs: u64, cancelled: u64, late: u64, ms: u64, bytes: u64, refused: u64 }

struct Call { msg: u64, shows: bool, input: u64, name: String, head: String, id: String, t: i64, src: usize, line: u64 }

/// What came of one tool call, in the words of the ledger (results.tsv). Every call ends in one of these.
const OUTCOMES: [&str; 6] = ["ok", "failed", "refused by a guard", "declined", "timed out", "no result in the log"];

/// The outcome of one tool result, and its exit code when the text gives one.
fn outcome(err: bool, text: &str) -> (&'static str, String) {
    let head = clip(text, 400).to_lowercase();
    let code = head.find("exit code ").map(|i| head[i + 10..].chars().take_while(|c| c.is_ascii_digit() || *c == '-').collect::<String>()).unwrap_or_default();
    let o = if head.contains("did not complete within") || head.contains("timed out after") { "timed out" }
        else if !err { "ok" }
        else if head.starts_with("pretooluse:") || head.contains("hook error") { "refused by a guard" }
        else if head.contains("doesn't want to take this action") || head.contains("user rejected") || head.contains("user declined") { "declined" }
        else { "failed" };
    (o, code)
}

/// One cell of a ledger row: no tab, no line break, the secrets taken out, at most N characters.
fn cell(x: &str, n: usize) -> String { clip(&redact(&clip(x, n + 200)).0, n).replace(['\t', '\n', '\r'], " ") }

struct Gap { t: i64, len: i64, src: usize, line: u64, before: &'static str }

/// What one line said about a pull request: 1 red, 2 green, 3 conflict, 4 merged, 5 closed.
struct Seen { pr: u32, t: i64, what: u8 }

/// One start of a job, from the table of jobs in an export.
struct Start { id: String, brief: String, title: String, state: String, empty: bool }

/// What a job writes when it found its work done already, or could do none of it.
const EMPTY: &[&str] = &["no code change", "no new code", "no code left", "nothing left", "nothing to do", "no change needed", "already done",
    "already merged", "already fixed", "i changed nothing"];

struct Failed { again: u32, error: String, src: usize, line: u64 }

struct State<'r> {
    rules: &'r Rules,
    seen: HashSet<u64>,
    hits: Vec<Hit>,
    firsts: HashSet<u64>,
    sample: HashMap<usize, Vec<String>>,
    /// The concrete failures ("test tests/x.py::y", a conflict in a file, an error line): one name each, by number.
    whats: Vec<String>,
    what_ix: HashMap<String, u32>,
    ends: HashMap<u32, Seen2>,
    words: Vec<Word>,
    owner: Vec<Owner>,
    states: Vec<Seen>,
    hooks: BTreeMap<String, Hook>,
    calls: HashMap<u64, Call>,
    tools: BTreeMap<String, (u64, u64)>,
    failed: HashMap<u64, Failed>,
    usage: HashMap<u64, (String, [u64; 5])>,
    /// The ledger: every call (calls.tsv) and every result (results.tsv), written as they are read.
    ledger: BufWriter<File>,
    results: BufWriter<File>,
    msg_ids: HashMap<u64, String>,
    /// For each exact command: how many times it was run, and how many of those failed.
    runs: HashMap<u64, (u32, u32)>,
    outcomes: BTreeMap<&'static str, u64>,
    answered: HashSet<u64>,
    results_without_a_call: u64,
    timed_err: u64,
    /// For each file: entries counted, entries already read from another file, token counts.
    per_src: BTreeMap<usize, [u64; 3]>,
    unknown: HashMap<String, (u32, usize, u64)>,
    unknown_lost: u64,
    errors: u64,
    unruled_errors: u64,
    compactions: u64,
    jobs: Vec<Start>,
    /// When anything happened in any session, to find the hours in which nothing did.
    alive: Vec<(i64, usize, u64, Kind)>,
    last: i64,
    recent: Option<(usize, i64)>,
    from: i64,
    to: i64,
    n: u64,
    tsv: BufWriter<File>,
    text: BufWriter<File>,
    marks: u64,
    io: Option<String>,
}

impl State<'_> {
    fn note(&mut self, r: std::io::Result<()>) { if let Err(e) = r { self.io.get_or_insert(e.to_string()); } }

    fn say(&mut self, src: usize, line: u64, when: &str, who: &str, body: &str) {
        self.marks += 1;
        // A line of the text that looks like a mark would be counted as one.
        let b = redact(body).0.replace("\n@@ ", "\n @@ ");
        let b = b.strip_prefix("@@ ").map_or(b.clone(), |x| format!(" @@ {x}"));
        let r = write!(self.text, "\n@@ {src}:{line} {when} {who}\n{}\n", b.trim_end());
        self.note(r);
    }

    fn take(&mut self, src: usize, e: Ev) {
        let t = secs(e.when);
        if e.kind == Kind::Usage {
            self.per_src.entry(src).or_default()[2] += 1;
            self.msg_ids.entry(hash(e.id)).or_insert_with(|| e.id.to_string());
            // The log repeats a message once per block; the highest count is the whole one.
            let u = self.usage.entry(hash(e.id)).or_insert_with(|| (e.name.to_string(), [0; 5]));
            for i in 0..5 { u.1[i] = u.1[i].max(e.usage[i]); }
            return;
        }
        // The same entry stands in an export, its log, a zip of both, and the log of the session that went on from it.
        let same = match e.kind {
            Kind::Log => 0,
            Kind::Job => hash(("job", e.text.get(..40))),
            Kind::Call | Kind::Result if !e.id.is_empty() => hash((e.kind as u8, e.id)),
            _ if t != 0 => hash((e.kind as u8, e.when, e.name, e.text.trim())),
            _ => 0,
        };
        if same != 0 && !self.seen.insert(same) {
            self.per_src.entry(src).or_default()[1] += 1;
            // An export names no message; its log does, and the message has the cost.
            if e.kind == Kind::Call && !e.msg.is_empty() { if let Some(c) = self.calls.get_mut(&hash(e.id)) { c.msg = hash(e.msg); } }
            return;
        }
        self.n += 1;
        self.per_src.entry(src).or_default()[0] += 1;
        if t != 0 {
            if self.from == 0 || t < self.from { self.from = t; }
            self.to = self.to.max(t);
            if !matches!(e.kind, Kind::Log | Kind::Hook | Kind::Thinking | Kind::Job) {
                self.alive.push((t, src, e.line, e.kind));
                self.last = t;
            }
        }
        let t = if t == 0 { self.last } else { t };
        match e.kind {
            Kind::Usage | Kind::Thinking => {}
            Kind::Job => self.job(e.text),
            Kind::Call => {
                self.tools.entry(e.name.into()).or_default().0 += 1;
                let input = hash((e.name, e.text));
                if let Some(f) = self.failed.get_mut(&input) { f.again += 1; }
                let run = self.runs.entry(input).or_default();
                run.0 += 1;
                let (attempt, failed_before) = *run;
                let cmd = json::parse(e.text).ok().map(|j| j.get("command").text()).filter(|c| !c.is_empty()).unwrap_or_else(|| e.text.to_string());
                let r = writeln!(self.ledger, "{}\t{}\t{src}:{}\t{}\t{attempt}\t{failed_before}\t{}", cell(e.id, 80), stamp(t), e.line, cell(e.name, 80), cell(&cmd, 300));
                self.note(r);
                self.calls.insert(hash(e.id), Call { msg: hash(e.msg), shows: shows(e.name, e.text), input, name: e.name.into(), head: head_of(e.name, e.text),
                    id: e.id.to_string(), t, src, line: e.line });
                self.say(src, e.line, e.when, &format!("CALL {}", e.name), &clip(e.text, 170));
            }
            Kind::Result => self.result(src, t, &e),
            Kind::Log => self.lines(src, t, &e, 0, true, false),
            Kind::Hook => {
                let h = self.hooks.entry(e.name.into()).or_default();
                h.ms += e.usage[0];
                h.late += e.usage[1];
                match e.msg {
                    "hook_cancelled" => h.cancelled += 1,
                    "hook_success" => h.runs += 1,
                    "hook_additional_context" => h.bytes += e.text.len() as u64,
                    _ => {}
                }
            }
            Kind::Compact => {
                self.compactions += 1;
                self.say(src, e.line, e.when, "COMPACTION", "(the conversation was summarized here)");
            }
            Kind::Assistant => {
                for (n, s) in sentences(e.text) {
                    let l = s.to_lowercase();
                    let Some(w) = said(&l) else { continue };
                    let topic = self.rules.rules.iter().position(|r| r.topics.iter().any(|x| l.contains(x.as_str())));
                    let near = self.recent.filter(|r| t - r.1 < 3600).map(|r| r.0);
                    let rule = topic.map(|x| (x, true)).or(near.map(|x| (x, false)));
                    self.words.push(Word { said: w, t, src, line: e.line + n as u64, rule, text: clip(&redact(&clip(s, 400)).0, 300) });
                }
                self.say(src, e.line, e.when, "AGENT", e.text);
            }
            Kind::User => self.user(src, t, e),
        }
    }

    /// `| id | state | title | brief | pull request | verdict | note |`
    fn job(&mut self, l: &str) {
        let l = l.replace("\\|", "/");
        let c: Vec<&str> = l.trim().trim_matches('|').split('|').map(str::trim).collect();
        if c.len() < 4 { return; }
        let note = c.last().unwrap_or(&"").to_lowercase();
        let brief = if c[3].is_empty() { "-" } else { c[3] };
        self.jobs.push(Start { id: c[0].into(), state: c[1].into(), title: clip(&redact(c[2]).0, 120), brief: redact(brief).0, empty: EMPTY.iter().any(|x| note.contains(x)) });
    }

    fn user(&mut self, src: usize, t: i64, e: Ev) {
        let x = e.text.trim_start();
        if x.starts_with("[Request interrupted") { self.say(src, e.line, e.when, "OWNER STOPPED IT", x); return; }
        if x.is_empty() || ["This session is being continued", "Caveat:", "[SYSTEM"].iter().any(|s| x.starts_with(s)) { return; }
        if x.starts_with('<') && !x.starts_with("<!-- reply") && !x.starts_with("<pasted") {
            // Not typed by a person: a background task or the app. Its summary says what ended and how.
            if let Some(s) = x.split("<summary>").nth(1).and_then(|s| s.split("</summary>").next()) {
                self.say(src, e.line, e.when, "EVENT", s);
                self.lines(src, t, &Ev { text: s, ..e }, 0, true, false);
            }
            return;
        }
        let l = x.to_lowercase();
        if let Some((r, at)) = self.rules.find(l.as_bytes(), |w| w == Where::Owner) { self.hit(r, src, t, e.line, 0, x, at, ""); }
        self.owner.push(Owner { t, src, line: e.line, text: clip(&redact(&clip(x, 900)).0, 600), bag: words(&l) });
        self.say(src, e.line, e.when, "OWNER", &clip_lines(x, 4000));
    }

    fn result(&mut self, src: usize, t: i64, e: &Ev) {
        let k = hash(e.id);
        let (quoted, name, input) = self.calls.get(&k).map_or((false, String::new(), 0), |c| (c.shows, c.name.clone(), c.input));
        if e.err {
            self.errors += 1;
            self.tools.entry(name.clone()).or_default().1 += 1;
            self.failed.entry(input).or_insert_with(|| Failed { again: 0, error: clip(&redact(&clip(e.text, 300)).0, 160), src, line: e.line });
            if let Some(h) = e.text.strip_prefix("PreToolUse:").and_then(|x| x.split(' ').next()) {
                self.hooks.entry(format!("PreToolUse:{h}")).or_default().refused += 1;
            }
        }
        let before = self.hits.len();
        self.lines(src, t, e, k, !quoted, e.err);
        let mut ids: Vec<&str> = self.hits[before..].iter().map(|h| self.rules.rules[h.rule].id.as_str()).collect();
        ids.sort();
        // For the reader: the start, and the first line a rule knows.
        let mut body = clip_lines(e.text, if e.err { 600 } else if ids.is_empty() { 110 } else { 220 });
        // The ledger: one row for each result, whatever a rule knows about it.
        let (o, code) = outcome(e.err, e.text);
        *self.outcomes.entry(o).or_default() += 1;
        if e.err && o == "timed out" { self.timed_err += 1; }
        if e.err { if let Some(r) = self.runs.get_mut(&input) { r.1 += 1; } }
        if !self.answered.insert(k) || !self.calls.contains_key(&k) { self.results_without_a_call += 1; }
        let r = writeln!(self.results, "{}\t{}\t{src}:{}\t{}\t{o}\t{code}\t{}\t{}", cell(e.id, 80), stamp(t), e.line, cell(&name, 80), ids.join(" "), cell(e.text, 300));
        self.note(r);
        if ids.is_empty() {
            if e.err { self.unruled_errors += 1; }
        } else {
            body.push_str(&format!("\n[known failures here: {}]", ids.join(", ")));
            if let Some(l) = e.text.lines().nth((self.hits[before].line - e.line) as usize) { body.push_str(&format!("\n[line] {}", clip(l, 300))); }
        }
        self.say(src, e.line, e.when, if e.err { "RESULT ERROR" } else { "RESULT" }, &body);
    }

    /// Looks at each line of a text; a rule counts once per text.
    fn lines(&mut self, src: usize, t: i64, e: &Ev, call: u64, any: bool, err: bool) {
        if !any && !err { return; }
        let mut done: Vec<usize> = Vec::new();
        for (i, l) in e.text.lines().enumerate() {
            if l.len() < 4 { continue; }
            let lw = l.to_ascii_lowercase();
            if any { self.state(&lw, t); }
            let at = if call == 0 { e.line } else { e.line + i as u64 };
            if let Some((r, p)) = self.rules.find(lw.as_bytes(), |w| (w == Where::Any && any) || (w == Where::Err && err)) {
                if !done.contains(&r) {
                    done.push(r);
                    let head = self.calls.get(&call).map_or("", |c| c.head.as_str());
                    let what = what_of(&self.rules.rules[r], l, e.text, head);
                    self.hit(r, src, t, at, call, l, p, &what);
                }
            } else if l.len() < 400 && ["failed", "error", "refused", "fatal", "fail:"].iter().any(|x| lw.contains(x)) && !["0 failed", "no error", "0 error"].iter().any(|x| lw.contains(x)) {
                let k = key_of(l);
                if let Some(u) = self.unknown.get_mut(&k) { u.0 += 1 }
                else if self.unknown.len() < 50_000 { self.unknown.insert(k, (1, src, at)); }
                else { self.unknown_lost += 1 }
            }
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn hit(&mut self, rule: usize, src: usize, t: i64, line: u64, call: u64, text: &str, at: usize, what_name: &str) {
        // Looking at the same red pull request ten times is one failure, not ten.
        let p = prs(text);
        let what = match (self.rules.rules[rule].at, &p[..]) {
            (Where::Any, [one]) => hash((rule, "pr", one)),
            // A command of the agent that fails is a failure each time, though it says the same words.
            (Where::Any, _) if self.rules.rules[rule].area != "tool" || call == 0 => hash((rule, text.trim())),
            _ => hash((rule, src, line, call)),
        };
        let new = self.firsts.insert(what);
        // One line can match two rules (a crash and bad JSON): the concrete failure is one row whatever named it.
        let what_name = if what_name.is_empty() { self.rules.rules[rule].id.as_str() } else { what_name };
        let w = match self.what_ix.get(what_name) { Some(i) => *i, None => {
            self.whats.push(what_name.to_string());
            let i = (self.whats.len() - 1) as u32;
            self.what_ix.insert(what_name.to_string(), i);
            i
        } };
        self.hits.push(Hit { rule, t, line, call, new, src, what: w });
        if self.rules.rules[rule].area != "owner" { self.recent = Some((rule, t)); }
        let shown = around(text, at);
        if new {
            let me = (t, src, line, shown.clone());
            let e = self.ends.entry(w).or_insert_with(|| (me.clone(), me.clone()));
            if t < e.0 .0 { e.0 = me.clone(); }
            if t >= e.1 .0 { e.1 = me; }
        }
        let v = self.sample.entry(rule).or_default();
        if new && v.len() < 5 { v.push(format!("{src}:{line} {shown}")); }
        // The last column names the concrete failure, the same name as its row in worklist.tsv: a pivot table counts by it.
        let r = writeln!(self.tsv, "{}\t{src}:{line}\t{}\t{}\t{shown}\t{}", stamp(t), self.rules.rules[rule].id, if new { "new" } else { "seen before" },
            redact(what_name).0.replace(['\t', '\n'], " "));
        self.note(r);
    }

    /// Red, green, merged or closed, from a line that names exactly one pull request.
    fn state(&mut self, l: &str, t: i64) {
        if !(l.contains('#') || l.contains("pr ") || l.contains("pull/")) { return; }
        let [n] = prs(l)[..] else { return };
        let w = |x: &str| l.split(|c: char| !c.is_alphanumeric()).any(|y| y == x);
        let what = if w("merged") && !l.contains("not merged") { 4 } else if w("closed") { 5 } else if l.contains("conflict") { 3 }
            else if w("red") || w("fail") || w("failed") || w("failure") { 1 } else if w("green") || w("success") || w("passed") { 2 } else { 0 };
        self.states.push(Seen { pr: n, t, what });
    }
}

/// The life of each pull request, in the order of time whatever the order the files were read in.
fn lives(st: &mut State) -> BTreeMap<u32, Pr> {
    st.states.sort_by_key(|s| s.t);
    let mut all: BTreeMap<u32, Pr> = BTreeMap::new();
    for s in &st.states {
        let p = all.entry(s.pr).or_default();
        if s.t != 0 { if p.first == 0 { p.first = s.t; } p.last = s.t; }
        let now = match s.what { 4 => { p.merged = true; continue } 5 => { p.closed = true; continue } 0 => continue, 3 => { p.conflict += 1; 1 } x => x };
        if now == p.state { continue; }
        if now == 1 { p.red += 1; }
        if p.state == 2 && now == 1 { p.flips += 1; }
        p.state = now;
    }
    all
}

/// The stretches of 30 minutes and more in which no session read here did anything.
fn silences(st: &mut State) -> Vec<Gap> {
    st.alive.sort_by_key(|a| a.0);
    let name = |k: Kind| match k { Kind::Call => "a command still running", Kind::Result => "a command's answer", Kind::Assistant => "the agent's message", Kind::User => "a message to the agent", _ => "a compaction" };
    let mut v: Vec<Gap> = st.alive.windows(2).filter(|w| w[1].0 - w[0].0 >= 1800).map(|w| Gap { t: w[0].0, len: w[1].0 - w[0].0, src: w[1].1, line: w[1].2, before: name(w[0].3) }).collect();
    v.sort_by_key(|g| -g.len);
    v
}

// ---------- the report ----------

/// US dollars of one message, from Fieldkit's price table (fieldkit/tokens/prices.json); None: no price for the model.
fn price(prices: &Json, model: &str, u: &[u64; 5]) -> Option<f64> {
    let Json::Obj(v) = prices.at("providers.anthropic.models") else { return None };
    let j = &v.iter().find(|(k, _)| model == k || model.strip_prefix(k.as_str()).is_some_and(|r| r.starts_with("-20")))?.1;
    let one = j.arr().last()?;
    let over = one.get("over");
    let p = if !over.is_null() && (u[0] + u[2] + u[3] + u[4]) as f64 > over.get("prompt_tokens").num()? { over } else { one };
    let mut sum = 0.0;
    for (k, n) in ["input", "output", "cache_read", "cache_write_5m", "cache_write_1h"].iter().zip(u) { sum += p.get(k).num()? * *n as f64 / 1e6; }
    Some(sum)
}

fn s(x: impl Into<String>) -> Json { Json::Str(x.into()) }
fn n(x: impl TryInto<i64>) -> Json { Json::Num(x.try_into().unwrap_or(i64::MAX) as f64) }
fn usd(x: f64) -> Json { Json::Num((x * 100.0).round() / 100.0) }
fn obj(v: Vec<(&str, Json)>) -> Json { Json::Obj(v.into_iter().map(|(k, x)| (k.to_string(), x)).collect()) }
fn list<T>(v: impl IntoIterator<Item = T>, f: impl FnMut(T) -> Json) -> Json { Json::Arr(v.into_iter().map(f).collect()) }

pub struct Ask { pub paths: Vec<PathBuf>, pub out: PathBuf, pub rules: Option<PathBuf>, pub prices: Option<PathBuf>, pub parts: usize }

fn text_of(p: &Path) -> Result<String, String> { fs::read_to_string(p).map_err(|e| format!("{}: {e}", p.display())) }

pub fn load_rules(p: Option<&Path>) -> Result<Rules, String> {
    match p { Some(p) => Rules::parse(&text_of(p)?), None => Rules::parse(RULES) }
}

/// Reads everything, writes the findings into `out` and returns the report.
pub fn scan(a: &Ask) -> Result<Json, String> {
    let rules = load_rules(a.rules.as_deref())?;
    let prices = match &a.prices { Some(p) => json::parse(&text_of(p)?)?, None => Json::Null };
    fs::create_dir_all(&a.out).map_err(|e| e.to_string())?;
    let file = |n: &str| File::create(a.out.join(n)).map(BufWriter::new).map_err(|e| format!("{n}: {e}"));
    let mut st = State {
        rules: &rules, seen: HashSet::new(), hits: vec![], firsts: HashSet::new(), sample: HashMap::new(), whats: vec![], what_ix: HashMap::new(), ends: HashMap::new(), words: vec![], owner: vec![],
        states: vec![], hooks: BTreeMap::new(), calls: HashMap::new(), tools: BTreeMap::new(), failed: HashMap::new(), usage: HashMap::new(),
        unknown: HashMap::new(), unknown_lost: 0, errors: 0, unruled_errors: 0, compactions: 0, jobs: vec![], alive: vec![], last: 0, recent: None,
        from: 0, to: 0, n: 0, tsv: file("failures.tsv")?, text: file("reading.txt")?, marks: 0, io: None,
        ledger: file("calls.tsv")?, results: file("results.tsv")?, msg_ids: HashMap::new(), runs: HashMap::new(), outcomes: BTreeMap::new(),
        answered: HashSet::new(), results_without_a_call: 0, timed_err: 0, per_src: BTreeMap::new(),
    };
    let r = writeln!(st.ledger, "call_id\ttime\tsource:line\ttool\tattempt\tfailed_before\tcommand")
        .and_then(|_| writeln!(st.results, "call_id\ttime\tsource:line\ttool\toutcome\texit_code\tfailures_named\ttext"));
    st.note(r);
    let r = writeln!(st.tsv, "time\tsource:line\trule\tnew\ttext\twhat");
    st.note(r);
    let mut sources: Vec<Source> = Vec::new();
    for p in feed::files(&a.paths) {
        (st.last, st.recent) = (0, None);
        feed::read(&p, &mut sources, &mut |src, e| st.take(src, e));
    }
    // A call with no result in any file is in the ledger too: the log stops, or the result was never written.
    let mut open: Vec<&Call> = st.calls.iter().filter(|(k, _)| !st.answered.contains(k)).map(|(_, c)| c).collect();
    open.sort_by_key(|c| (c.src, c.line));
    let mut rows = String::new();
    for c in &open {
        rows += &format!("{}\t{}\t{}:{}\t{}\tno result in the log\t\t\t\n", cell(&c.id, 80), stamp(c.t), c.src, c.line, cell(&c.name, 80));
    }
    let gone = open.len() as u64;
    if gone > 0 { *st.outcomes.entry("no result in the log").or_default() += gone; }
    let r = st.results.write_all(rows.as_bytes()).and_then(|_| st.tsv.flush()).and_then(|_| st.text.flush()).and_then(|_| st.ledger.flush()).and_then(|_| st.results.flush());
    st.note(r);
    if let Some(e) = &st.io { return Err(format!("cannot write the findings: {e}")); }
    st.hits.sort_by_key(|h| h.t);
    let (prs, gaps) = (lives(&mut st), silences(&mut st));
    let j = report(&st, &sources, &prices, &prs, &gaps);
    write_tables(&st, &a.out).map_err(|e| e.to_string())?;
    write_money(&st, &prices, &a.out).map_err(|e| e.to_string())?;
    write_work(&st, &sources, &a.out).map_err(|e| e.to_string())?;
    fs::write(a.out.join("relapse.json"), j.pretty()).map_err(|e| e.to_string())?;
    fs::write(a.out.join("relapse.md"), human(&j)).map_err(|e| e.to_string())?;
    if a.parts > 0 { split(&a.out, a.parts)?; }
    Ok(j)
}

fn failure(st: &State, r: usize, cost: &HashMap<u64, f64>) -> Option<(usize, Json)> {
    let rule = &st.rules.rules[r];
    let all: Vec<&Hit> = st.hits.iter().filter(|h| h.rule == r).collect();
    let new: Vec<&Hit> = all.iter().copied().filter(|h| h.new).collect();
    let first = new.first()?;
    let after = |t: Option<i64>| t.map_or(0, |t| new.iter().filter(|h| h.t > t).count());
    let of = |k: &[Said]| st.words.iter().filter(|w| k.contains(&w.said) && w.rule == Some((r, true)) && w.t >= first.t).map(|w| w.t).collect::<Vec<_>>();
    let (promised, done) = (of(&[Said::Promise, Said::Never, Said::Job]), of(&[Said::Done]));
    let msgs: HashSet<u64> = new.iter().filter(|h| h.call != 0).filter_map(|h| st.calls.get(&h.call)).map(|c| c.msg).collect();
    // One trouble shows in many different lines; hits closer than 30 minutes are one episode.
    let episodes = 1 + all.windows(2).filter(|w| w[1].t - w[0].t >= 1800).count();
    let days: HashSet<i64> = new.iter().map(|h| h.t / 86400).collect();
    Some((new.len(), obj(vec![
        ("rule", s(&rule.id)), ("area", s(&rule.area)), ("look_first_at", s(&rule.who)),
        ("distinct", n(new.len())), ("seen", n(all.len())), ("episodes", n(episodes)), ("days", n(days.len())),
        ("first", s(stamp(first.t))), ("last", s(stamp(new[new.len() - 1].t))),
        ("promises", n(promised.len())), ("after_first_promise", n(after(promised.iter().min().copied()))),
        ("called_fixed", n(done.len())), ("after_called_fixed", n(after(done.iter().min().copied()))),
        ("usd_of_the_failing_calls", usd(msgs.iter().filter_map(|m| cost.get(m)).sum())),
        ("samples", list(st.sample.get(&r).into_iter().flatten(), s)),
    ])))
}

fn report(st: &State, sources: &[Source], prices: &Json, prs: &BTreeMap<u32, Pr>, gaps: &[Gap]) -> Json {
    let cost: HashMap<u64, f64> = st.usage.iter().filter_map(|(k, (m, u))| Some((*k, price(prices, m, u)?))).collect();
    let mut tokens = [0u64; 5];
    for (_, u) in st.usage.values() { for i in 0..5 { tokens[i] += u[i]; } }
    let mut fam: Vec<(usize, Json)> = (0..st.rules.rules.len()).filter_map(|r| failure(st, r, &cost)).collect();
    let work = worklist(st, sources);
    fam.sort_by(|a, b| b.0.cmp(&a.0));
    let mut again: Vec<&Failed> = st.failed.values().filter(|f| f.again > 0).collect();
    again.sort_by(|a, b| b.again.cmp(&a.again).then(a.error.cmp(&b.error)));
    let mut unk: Vec<_> = st.unknown.iter().filter(|(_, v)| v.0 > 1).collect();
    unk.sort_by(|a, b| b.1 .0.cmp(&a.1 .0).then(a.0.cmp(b.0)));
    let count = |k: Said| n(st.words.iter().filter(|w| w.said == k).count());
    let mut worst: Vec<_> = prs.iter().filter(|(_, p)| p.red > 1 || p.conflict > 0).collect();
    worst.sort_by_key(|(k, p)| (std::cmp::Reverse(p.red + p.conflict), **k));
    obj(vec![
        ("schema", s("gorilla-audit/relapse/1")),
        ("period", obj(vec![("from", s(stamp(st.from))), ("to", s(stamp(st.to)))])),
        ("sources", list(sources.iter().enumerate(), |(i, x)| obj(vec![("n", n(i)), ("name", s(redact(&x.name).0)), ("how", s(x.how)), ("bytes", n(x.bytes)),
            ("lines", n(x.lines)), ("events", n(x.events)), ("unreadable_lines", n(x.bad)), ("cut_lines", n(x.cut)), ("note", s(&x.note))]))),
        ("events", n(st.n)), ("calls", n(st.calls.len())), ("errors", n(st.errors)), ("errors_no_rule_knows", n(st.unruled_errors)),
        ("ledger", ledger(st, sources)),
        ("failures", Json::Arr(fam.into_iter().map(|x| x.1).collect())),
        ("worklist", Json::Arr(work.iter().take(WORK_SHOWN).map(|x| x.1.clone()).collect())),
        ("worklist_items", n(work.len())),
        ("worklist_came_back", n(work.iter().filter(|x| x.0 >= 1_000_000).count())),
        ("worklist_came_back_after_a_promise_for_the_kind", n(work.iter().filter(|x| x.1.get("came_back_after_a_promise_for_the_kind").num().unwrap_or(0.0) > 0.0).count())),
        ("promises", obj(vec![("to_fix", count(Said::Promise)), ("never_again", count(Said::Never)), ("handed_to_a_job", count(Said::Job)), ("called_fixed", count(Said::Done))])),
        ("pull_requests", obj(vec![
            ("named", n(prs.len())), ("merged", n(prs.values().filter(|p| p.merged).count())),
            ("closed", n(prs.values().filter(|p| p.closed && !p.merged).count())), ("red_twice_or_conflicted", n(worst.len())),
            ("worst", list(worst.iter().take(40), |(k, p)| obj(vec![("pr", n(**k)), ("times_red", n(p.red)), ("green_then_red", n(p.flips)), ("conflict_lines", n(p.conflict)),
                ("merged", Json::Bool(p.merged)), ("first", s(stamp(p.first))), ("last", s(stamp(p.last)))]))),
        ])),
        ("same_command_again_after_it_failed", list(again.iter().take(40), |f| obj(vec![("times", n(f.again)), ("at", s(format!("{}:{}", f.src, f.line))), ("error", s(&f.error))]))),
        ("hooks", list(&st.hooks, |(k, h)| obj(vec![("hook", s(k)), ("ran", n(h.runs)), ("cancelled", n(h.cancelled)), ("ran_out_of_time", n(h.late)), ("minutes_waited", n(h.ms / 60_000)), ("refused", n(h.refused)), ("text_added_bytes", n(h.bytes))]))),
        ("tools", list(&st.tools, |(k, v)| obj(vec![("tool", s(k)), ("calls", n(v.0)), ("errors", n(v.1))]))),
        ("silence_over_30_min", obj(vec![
            ("times", n(gaps.len())), ("hours", Json::Num((gaps.iter().map(|g| g.len).sum::<i64>() as f64 / 360.0).round() / 10.0)),
            ("longest", list(gaps.iter().take(20), |g| obj(vec![("from", s(stamp(g.t))), ("minutes", n(g.len / 60)), ("after", s(g.before)), ("at", s(format!("{}:{}", g.src, g.line)))]))),
        ])),
        ("jobs", jobs(st)),
        ("compactions", n(st.compactions)),
        ("owner_messages", n(st.owner.len())),
        ("usage", obj(vec![("messages", n(st.usage.len())), ("input", n(tokens[0])), ("output", n(tokens[1])), ("cache_read", n(tokens[2])), ("cache_write", n(tokens[3] + tokens[4])),
            ("usd_at_list_price", usd(cost.values().sum())), ("messages_without_a_price", n(st.usage.len() - cost.len()))])),
        ("failing_lines_no_rule_knows", list(unk.iter().take(60), |(k, v)| obj(vec![("times", n(v.0)), ("at", s(format!("{}:{}", v.1, v.2))), ("text", s(redact(k).0))]))),
        ("failing_lines_not_kept", n(st.unknown_lost)),
        ("reading_marks", n(st.marks)),
    ])
}

/// messages.tsv: every message of the model with its tokens and its price; call_messages.tsv: which message made which call.
fn write_money(st: &State, prices: &Json, out: &Path) -> std::io::Result<()> {
    let mut f = BufWriter::new(File::create(out.join("messages.tsv"))?);
    writeln!(f, "message_id\tmodel\tinput\toutput\tcache_read\tcache_write_5m\tcache_write_1h\tusd")?;
    let mut v: Vec<(&u64, &(String, [u64; 5]))> = st.usage.iter().collect();
    v.sort_by(|a, b| st.msg_ids.get(a.0).cmp(&st.msg_ids.get(b.0)));
    for (k, (m, u)) in v {
        let p = price(prices, m, u).map_or(String::new(), |x| format!("{x:.6}"));
        writeln!(f, "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{p}", cell(st.msg_ids.get(k).map_or("", |s| s.as_str()), 80), cell(m, 60), u[0], u[1], u[2], u[3], u[4])?;
    }
    f.flush()?;
    let mut f = BufWriter::new(File::create(out.join("call_messages.tsv"))?);
    writeln!(f, "call_id\tmessage_id")?;
    let mut c: Vec<&Call> = st.calls.values().collect();
    c.sort_by_key(|c| (c.src, c.line));
    for c in c { writeln!(f, "{}\t{}", cell(&c.id, 80), st.msg_ids.get(&c.msg).map_or("", |s| s.as_str()))?; }
    f.flush()
}

/// The proof that nothing was left out: every count of the ledger against the count it must equal.
fn ledger(st: &State, sources: &[Source]) -> Json {
    let rows: u64 = st.outcomes.values().sum();
    let fails: u64 = ["failed", "refused by a guard", "declined"].iter().map(|o| st.outcomes.get(o).copied().unwrap_or(0)).sum::<u64>() + st.timed_err;
    let read: u64 = sources.iter().map(|x| x.events).sum();
    let per: [u64; 3] = st.per_src.values().fold([0; 3], |a, x| [a[0] + x[0], a[1] + x[1], a[2] + x[2]]);
    let checks = [
        ("every entry the files hold is counted once, or named as a copy of one already read", read, per[0] + per[1] + per[2]),
        ("every call has one row in results.tsv", st.calls.len() as u64 + st.results_without_a_call, rows),
        ("every result the app marked as an error is in the ledger", st.errors, fails),
    ];
    let bad: Vec<&str> = checks.iter().filter(|c| c.1 != c.2).map(|c| c.0).collect();
    obj(vec![
        ("calls", n(st.calls.len())), ("results", n(rows - st.outcomes.get("no result in the log").copied().unwrap_or(0))),
        ("outcomes", Json::Obj(OUTCOMES.iter().map(|o| (o.to_string(), n(st.outcomes.get(o).copied().unwrap_or(0)))).collect())),
        ("results_without_a_call", n(st.results_without_a_call)),
        ("errors_marked_by_the_app", n(st.errors)),
        ("commands_run_again_after_they_failed", n(st.runs.values().filter(|r| r.1 > 0 && r.0 > 1).count())),
        ("entries_in_the_files", n(read)), ("entries_counted", n(per[0])), ("entries_already_read_from_another_file", n(per[1])), ("token_counts", n(per[2])),
        ("checks", list(checks.iter(), |c| obj(vec![("check", s(c.0)), ("expected", n(c.1)), ("found", n(c.2)), ("ok", Json::Bool(c.1 == c.2))]))),
        ("verdict", s(if bad.is_empty() { "PASS: every entry is accounted for" } else { "FAIL: the counts do not add up" })),
    ])
}

fn write_tables(st: &State, out: &Path) -> std::io::Result<()> {
    let mut f = BufWriter::new(File::create(out.join("promises.tsv"))?);
    writeln!(f, "time\tsource:line\tkind\tabout\thow_linked\tfailures_of_that_rule_after_it\ttext")?;
    let mut v: Vec<&Word> = st.words.iter().collect();
    v.sort_by_key(|w| w.t);
    for w in v {
        let (id, how, after) = w.rule.map_or(("-", "-", 0), |(r, topic)| {
            let after = st.hits.iter().filter(|h| h.rule == r && h.new && h.t > w.t).count();
            (st.rules.rules[r].id.as_str(), if topic { "its words" } else { "the failure before it (a guess)" }, after)
        });
        writeln!(f, "{}\t{}:{}\t{:?}\t{id}\t{how}\t{after}\t{}", stamp(w.t), w.src, w.line, w.said, w.text)?;
    }
    f.flush()?;
    let mut f = BufWriter::new(File::create(out.join("owner.tsv"))?);
    writeln!(f, "time\tsource:line\tsaid_before_at\ttext")?;
    for (i, o) in st.owner.iter().enumerate() {
        // The last 3,000 messages are enough to see a repeated order, and keep this from growing with the square.
        let before = st.owner[i.saturating_sub(3000)..i].iter().find(|p| {
            let both = p.bag.intersection(&o.bag).count();
            both >= 5 && both * 2 >= p.bag.len().min(o.bag.len()) && both * 4 >= p.bag.len().max(o.bag.len())
        });
        writeln!(f, "{}\t{}:{}\t{}\t{}", stamp(o.t), o.src, o.line, before.map_or("-".into(), |p| format!("{}:{}", p.src, p.line)), o.text)?;
    }
    f.flush()
}

/// `T-20261214-081702-x` started at 2026-12-14T08:17Z.
fn started(id: &str) -> String {
    let g = |a: usize, b: usize| id.get(a..b).unwrap_or("-");
    format!("{}-{}-{}T{}:{}Z", g(2, 6), g(6, 8), g(8, 10), g(11, 13), g(13, 15))
}

/// The jobs of the export: which brief was started again, and how often a job found nothing left to do.
fn jobs(st: &State) -> Json {
    let mut by: BTreeMap<&str, Vec<&Start>> = BTreeMap::new();
    let mut states: BTreeMap<&str, usize> = BTreeMap::new();
    for x in &st.jobs {
        by.entry(&x.brief).or_default().push(x);
        *states.entry(&x.state).or_default() += 1;
    }
    by.remove("-");
    let mut v: Vec<(&str, Vec<&Start>)> = by.into_iter().filter(|x| x.1.len() > 1).collect();
    for x in &mut v { x.1.sort_by(|a, b| a.id.cmp(&b.id)); }
    v.sort_by(|a, b| b.1.len().cmp(&a.1.len()).then(a.0.cmp(b.0)));
    obj(vec![
        ("started", n(st.jobs.len())),
        ("states", obj(states.iter().map(|(k, x)| (*k, n(*x))).collect())),
        ("said_nothing_left", n(st.jobs.iter().filter(|x| x.empty).count())),
        ("extra_starts", n(v.iter().map(|x| x.1.len() - 1).sum::<usize>())),
        ("past_two_starts", n(v.iter().map(|x| x.1.len().saturating_sub(2)).sum::<usize>())),
        ("started_again", list(v.iter().take(60), |(b, x)| obj(vec![
            ("brief", s(*b)), ("title", s(&x[0].title)), ("starts", n(x.len())), ("said_nothing_left", n(x.iter().filter(|y| y.empty).count())),
            ("first", s(started(&x[0].id))), ("last", s(started(&x[x.len() - 1].id)))]))),
    ])
}

fn human(j: &Json) -> String {
    let g = |j: &Json, k: &str| j.at(k).text();
    let row = |j: &Json, k: &[&str]| format!("| {} |\n", k.iter().map(|k| g(j, k).replace('|', "/")).collect::<Vec<_>>().join(" | "));
    let mut t = String::from("# Relapse: what kept going wrong\n\nCounted by `gorilla-audit relapse`, no model. `Distinct` counts one red pull request once, however often it was looked at; hits less than 30 minutes apart are one `Episode`. \"Look first at\" is the rule's hint, not a verdict.\n\n");
    t += &format!("{} to {}. {} events, {} tool calls, {} marked as errors. List price of the calls: ${}.\n\n", g(j, "period.from"), g(j, "period.to"), g(j, "events"), g(j, "calls"), g(j, "errors"), g(j, "usage.usd_at_list_price"));
    t += "| Failure | Area | Look first at | Distinct | Episodes | Days | Promises | Came back after the first promise | Called fixed | Came back after that |\n|---|---|---|--:|--:|--:|--:|--:|--:|--:|\n";
    for f in j.get("failures").arr() { t += &row(f, &["rule", "area", "look_first_at", "distinct", "episodes", "days", "promises", "after_first_promise", "called_fixed", "after_called_fixed"]); }
    if j.at("jobs.started").num().unwrap_or(0.0) > 0.0 {
        t += &format!("\n## Jobs started again\n\n{} jobs; {} were one more start of the same brief; {} say themselves that nothing was left to do.\n\n| Brief | Starts | Said nothing was left | First | Last |\n|---|--:|--:|---|---|\n", g(j, "jobs.started"), g(j, "jobs.extra_starts"), g(j, "jobs.said_nothing_left"));
        for x in j.at("jobs.started_again").arr().iter().take(20) { t += &row(x, &["brief", "starts", "said_nothing_left", "first", "last"]); }
    }
    let came = j.get("failures").arr().iter().filter(|f| f.at("after_called_fixed").num().unwrap_or(0.0) > 0.0).count();
    let third = j.get("same_command_again_after_it_failed").arr().iter().filter(|f| f.at("times").num().unwrap_or(0.0) >= 3.0).count();
    t += &format!("\n## Against the Zero Sabotage Protocol\n\nIts target for each line is 0. Silence is a gap in the log, not proof that nothing ran.\n\n| What the protocol forbids | Counted here |\n|---|--:|\n| A job started a third time or more | {} |\n| The same command run again 3 times or more after it failed | {} |\n| Kinds of failure that came back after they were called fixed | {} |\n| Silence of 30 minutes or more | {} |\n", g(j, "jobs.past_two_starts"), third, came, g(j, "silence_over_30_min.times"));
    t += "\n## What was read\n\n| # | Source | How | Lines | Events | Note |\n|--:|---|---|--:|--:|---|\n";
    for x in j.get("sources").arr() { t += &row(x, &["n", "name", "how", "lines", "events", "note"]); }
    t
}

// ---------- the work list: one row for each concrete failure ----------

/// How many rows of the work list relapse.json carries; worklist.tsv has all of them.
const WORK_SHOWN: usize = 300;

/// The concrete thing that failed, named the same way every time: the test, the file in conflict, the error of a
/// crash, else the line without what changes from one time to the next. The owner's own words are one row a rule.
pub fn what_of(rule: &Rule, l: &str, text: &str, head: &str) -> String {
    if rule.area == "owner" { return String::new(); }
    // A refusal says why; the command that was refused is what the agent has to stop typing.
    if (rule.id.starts_with("router-") || rule.id.starts_with("gate-") || rule.id == "tool-usage") && !head.is_empty() {
        return format!("{}: {head}", rule.id);
    }
    let cut = |w: &str| w.split('[').next().unwrap_or(w).trim_matches(|c: char| !c.is_alphanumeric() && c != '_').replace('\\', "/");
    if let Some(t) = l.split(|c: char| c.is_whitespace() || "'\",()".contains(c)).find(|w| w.contains("::") && w.contains("test")) {
        return format!("test {}", cut(t));
    }
    if let Some(i) = l.find("Merge conflict in ") { return format!("conflict in {}", l[i + 18..].trim().replace('\\', "/")); }
    if rule.id.contains("traceback") {
        let crash = text.lines().rev().map(str::trim).find(|x| {
            let h = x.split(':').next().unwrap_or("");
            x.contains(':') && !h.contains(' ') && (h.ends_with("Error") || h.ends_with("Exception") || h.ends_with("Interrupt"))
        });
        if let Some(x) = crash { return key_of(x); }
    }
    // A plain log starts each line with its time; the time is not part of what failed.
    let l = l.trim();
    let s = crate::feed::stamp_in(l);
    let l = match l.find(s) { Some(i) if !s.is_empty() && i <= 2 => l[i + s.len()..].trim_start_matches(|c: char| "Z]):,.- ".contains(c) || c.is_ascii_digit()), _ => l };
    key_of(l)
}

/// The start of a command, the same each time it is typed: `fieldkit task show 12` is `fieldkit task show N`.
fn head_of(tool: &str, input: &str) -> String {
    let Some(cmd) = json::parse(input).ok().map(|j| j.get("command").text()).filter(|c| !c.is_empty()) else { return tool.to_string() };
    let part = cmd.split(['\n', ';', '|']).flat_map(|x| x.split("&&")).map(str::trim)
        .find(|x| !x.is_empty() && !x.starts_with("cd ") && !x.starts_with("export ") && !x.starts_with('#') && !x.split_whitespace().all(|w| w.contains('=')))
        .unwrap_or("");
    // `timeout 60 fieldkit x 2>&1` is `fieldkit x`: the wrapper, its number and the redirection change nothing.
    // `A=1 fieldkit x` runs `fieldkit x`: the settings in front are not the command.
    let words: Vec<&str> = part.split_whitespace().skip_while(|w| w.contains('=') && !w.starts_with('-'))
        .filter(|w| !w.starts_with('-') && !["python", "python3", "py", "timeout", "time", "env"].contains(w) && !w.contains(['<', '>']) && !w.bytes().all(|c| c.is_ascii_digit()))
        .take(3).collect();
    key_of(&words.join(" "))
}

/// Words too common to tie a promise to one failure.
const COMMON: &[&str] = &["error", "errors", "failed", "failure", "fails", "assert", "assertionerror", "tests", "python", "fieldkit", "traceback",
    "recent", "should", "could", "which", "there", "their", "about", "after", "before", "where", "while", "still", "first", "every", "other",
    "being", "github", "command", "check", "checks", "branch", "merge", "status", "conflict", "content", "refused", "router", "shard", "latest",
    "ubuntu", "windows", "runner", "process", "exit", "code", "found", "named", "nothing", "because", "would", "these", "those", "since"];

/// Parts of a link that every pull request shares.
const OWNERS: &[&str] = &["gorillanobakaa", "github.com", "http", "fix/main", "-latest", "pretooluse:"];

/// The words of a concrete failure that would name it in a sentence: identifiers count alone, plain words in pairs.
fn names_of(what: &str) -> (Vec<String>, Vec<String>) {
    let (mut ids, mut plain) = (Vec::new(), Vec::new());
    for w in what.split(|c: char| !(c.is_alphanumeric() || "_.-/:".contains(c))) {
        let w = w.trim_matches(|c: char| !c.is_alphanumeric());
        if w.chars().count() < 5 || w.chars().any(|c| c.is_uppercase()) { continue; } // ID, H, PATH, N stand for what changes
        let low = w.to_lowercase();
        if COMMON.contains(&low.as_str()) { continue; }
        // An owner, a repository or an address stands in every link to a pull request: it names no failure.
        if OWNERS.iter().any(|o| low.contains(o)) { continue; }
        if low.contains(['_', '.', '/', ':']) || low.contains('-') {
            // A sentence names the test, not its whole path: `test_one` for tests/test_a.py::test_one.
            for part in low.split(['/', ':', '.']).filter(|p| p.contains('_') && p.len() >= 8 && *p != low) { ids.push(part.to_string()); }
            ids.push(low.clone());
        }
        for p in low.split(|c: char| !c.is_alphanumeric()).filter(|p| p.len() >= 5 && !COMMON.contains(p)) { plain.push(p.to_string()); }
    }
    plain.sort();
    plain.dedup();
    (ids, plain)
}

/// Does this sentence name that failure? An identifier of it, or two of its plain words.
fn names(low: &str, n: &(Vec<String>, Vec<String>)) -> bool {
    n.0.iter().any(|x| low.contains(x.as_str())) || n.1.iter().filter(|x| low.contains(x.as_str())).count() >= 2
}

/// One row for each concrete failure seen in more than one place, worst first: called fixed and came back, then
/// promised and came back, then promised, then the most often seen. Each row carries its proof (where in the log).
fn worklist(st: &State, sources: &[Source]) -> Vec<(i64, Json)> {
    let mut by: HashMap<u32, Vec<&Hit>> = HashMap::new();
    for h in st.hits.iter().filter(|h| h.new) { by.entry(h.what).or_default().push(h); }
    // The words of each sentence without its links: an address names a pull request, not what it repaired.
    let said: Vec<(String, &Word)> = st.words.iter().map(|w| {
        let low = w.text.to_lowercase();
        (low.split_whitespace().filter(|x| !OWNERS.iter().any(|o| x.contains(o))).collect::<Vec<_>>().join(" "), w)
    }).collect();
    let mut v: Vec<(i64, Json)> = Vec::new();
    for (w, mut hs) in by {
        // Two rules on one line are one failure there.
        let mut at: HashSet<(usize, u64)> = HashSet::new();
        hs.retain(|h| at.insert((h.src, h.line)));
        if hs.len() < 2 { continue; }
        let rule = &st.rules.rules[hs[0].rule];
        let mut kinds: Vec<&str> = hs.iter().map(|h| st.rules.rules[h.rule].id.as_str()).collect();
        kinds.sort();
        kinds.dedup();
        let what = if st.whats[w as usize] == rule.id { "" } else { st.whats[w as usize].as_str() };
        let Some(((t0, s0, l0, x0), (t1, s1, l1, x1))) = st.ends.get(&w) else { continue };
        let named = names_of(what);
        let mut told: Vec<&Word> = if rule.area == "owner" { vec![] } else {
            said.iter().filter(|(low, x)| x.t >= *t0 && names(low, &named)).map(|x| x.1).collect()
        };
        told.sort_by_key(|x| x.t);
        let after = |k: &[Said]| told.iter().find(|x| k.contains(&x.said)).map_or(0, |p| hs.iter().filter(|h| h.t > p.t).count());
        let (back_promise, back_fixed) = (after(&[Said::Promise, Said::Never, Said::Job]), after(&[Said::Done]));
        // A promise about this kind of failure in general (its topic words), that does not name this one.
        let rules: HashSet<usize> = hs.iter().map(|h| h.rule).collect();
        let general: Vec<&Word> = st.words.iter().filter(|x| x.t >= *t0 && x.said != Said::Done && x.rule.is_some_and(|(r, topic)| topic && rules.contains(&r))).collect();
        let back_general = general.iter().map(|x| x.t).min().map_or(0, |t| hs.iter().filter(|h| h.t > t).count());
        let mut per: BTreeMap<usize, usize> = BTreeMap::new();
        for h in &hs { *per.entry(h.src).or_default() += 1; }
        let mut per: Vec<(usize, usize)> = per.into_iter().collect();
        per.sort_by(|a, b| b.1.cmp(&a.1));
        let days: HashSet<i64> = hs.iter().map(|h| h.t / 86400).collect();
        let name = |i: usize| sources.get(i).map_or("-".to_string(), |x| redact(&x.name).0);
        let rank = (back_fixed as i64) * 1_000_000_000 + (back_promise as i64) * 1_000_000 + (back_general.min(999) as i64) * 1_000 + hs.len().min(999) as i64;
        v.push((rank, obj(vec![
            ("kind", s(&rule.id)), ("kinds", list(kinds, s)), ("area", s(&rule.area)), ("look_first_at", s(&rule.who)),
            ("what", s(if what.is_empty() { rule.id.clone() } else { redact(what).0 })),
            ("times", n(hs.len())), ("days", n(days.len())),
            ("first", s(stamp(*t0))), ("first_at", s(format!("{s0}:{l0}"))), ("first_words", s(x0)),
            ("last", s(stamp(*t1))), ("last_at", s(format!("{s1}:{l1}"))), ("last_words", s(x1)),
            // A file read, not a session: one session can stand in an export and in its own log (counted once).
            ("files", list(per.iter().take(6), |(i, k)| obj(vec![("source", n(*i)), ("name", s(name(*i))), ("times", n(*k))]))),
            ("files_count", n(per.len())),
            ("promises", n(told.iter().filter(|x| x.said != Said::Done).count())),
            ("came_back_after_a_promise", n(back_promise)),
            ("called_fixed", n(told.iter().filter(|x| x.said == Said::Done).count())),
            ("came_back_after_fixed", n(back_fixed)),
            ("promises_for_the_kind", n(general.len())),
            ("came_back_after_a_promise_for_the_kind", n(back_general)),
            ("said", list(told.iter().take(4), |x| obj(vec![("kind", s(format!("{:?}", x.said))), ("time", s(stamp(x.t))), ("at", s(format!("{}:{}", x.src, x.line))), ("words", s(&x.text))]))),
        ])));
    }
    v.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.1.get("what").s().cmp(b.1.get("what").s())));
    v
}

fn write_work(st: &State, sources: &[Source], out: &Path) -> std::io::Result<()> {
    let mut f = BufWriter::new(File::create(out.join("worklist.tsv"))?);
    // Every field of a row, in the order of relapse.json; `fk relapse export` turns it into a CSV file for a spreadsheet.
    const COLS: [&str; 20] = ["kind", "area", "look_first_at", "what", "times", "days", "files_count", "first", "first_at", "last", "last_at",
        "promises", "came_back_after_a_promise", "called_fixed", "came_back_after_fixed", "promises_for_the_kind",
        "came_back_after_a_promise_for_the_kind", "first_words", "last_words", "kinds"];
    writeln!(f, "{}", COLS.join("\t"))?;
    for (_, j) in worklist(st, sources) {
        let g = |k: &str| match j.get(k) { Json::Arr(v) => v.iter().map(|x| x.text()).collect::<Vec<_>>().join(" "), x => x.text() }.replace(['\t', '\n', '\r'], " ");
        writeln!(f, "{}", COLS.map(g).join("\t"))?;
    }
    f.flush()
}

// ---------- the work of the helpers ----------

/// Cuts reading.txt into parts for `parts` helpers, each part into batches one read can show. Nothing is left out:
/// the marks of all batches together are the marks of reading.txt.
pub fn split(dir: &Path, parts: usize) -> Result<usize, String> {
    let all = text_of(&dir.join("reading.txt"))?;
    let per = all.len() / parts + 1;
    let mut files: Vec<(usize, usize, String)> = Vec::new(); // part, batch, text
    let (mut part, mut batch, mut used, mut cur) = (1, 1, 0usize, String::new());
    for piece in pieces(&all) {
        if !cur.is_empty() && cur.len() + piece.len() > BATCH {
            used += cur.len();
            files.push((part, batch, std::mem::take(&mut cur)));
            batch += 1;
            if used >= per && part < parts { (part, batch, used) = (part + 1, 1, 0); }
        }
        cur.push_str(piece);
    }
    if !cur.is_empty() { files.push((part, batch, cur)); }
    let mut list = String::from("part\tbatch\tmarks\tlast_mark\tbytes\n");
    let mut last = String::from("-");
    for (p, b, text) in &files {
        let d = dir.join("parts").join(format!("{p:02}"));
        fs::create_dir_all(&d).and_then(|_| fs::write(d.join(format!("b{b:02}.txt")), text)).map_err(|e| e.to_string())?;
        let m: Vec<&str> = text.lines().filter_map(mark).collect();
        if let Some(x) = m.last() { last = x.to_string(); }
        list += &format!("{p:02}\tb{b:02}\t{}\t{last}\t{}\n", m.len(), text.len());
    }
    fs::create_dir_all(dir.join("findings")).and_then(|_| fs::write(dir.join("parts.tsv"), list)).map_err(|e| e.to_string())?;
    Ok(files.len())
}

/// The entries of reading.txt; one longer than a batch is cut at a line end, else at a character.
fn pieces(all: &str) -> Vec<&str> {
    let (mut v, mut a) = (Vec::new(), 0);
    while a < all.len() {
        let next = a + all[a..].chars().next().map_or(1, char::len_utf8);
        let mut z = all[next..].find("\n@@ ").map_or(all.len(), |i| next + i);
        if z - a > BATCH {
            z = a + BATCH;
            while !all.is_char_boundary(z) { z -= 1; }
            z = all[next..z].rfind('\n').map_or(z, |i| next + i);
        }
        v.push(&all[a..z]);
        a = z;
    }
    v
}

/// The `source:line` of an entry's head line.
fn mark(l: &str) -> Option<&str> {
    let m = l.strip_prefix("@@ ")?.split(' ').next()?;
    let (a, b) = m.split_once(':')?;
    (!a.is_empty() && !b.is_empty() && a.bytes().chain(b.bytes()).all(|c| c.is_ascii_digit())).then_some(m)
}

fn flat(x: &str) -> String { x.split_whitespace().collect::<Vec<_>>().join(" ").to_lowercase() }

/// Markdown marks around a word are not part of the words a helper quotes.
fn unmarked(x: &str) -> String { flat(&x.replace(['*', '`'], "")) }

/// Holds every helper to its text: each batch has a findings file that names the batch's last mark, and each finding
/// quotes words that stand in that batch. Returns the count of good findings and what is wrong.
pub fn check(dir: &Path) -> Result<(usize, Vec<String>), String> {
    let list = text_of(&dir.join("parts.tsv")).map_err(|e| format!("{e}; run relapse scan with --parts first"))?;
    let (mut good, mut bad, mut kept) = (0, Vec::new(), String::from("part\tbatch\tkind\tsource:line\tquote\tnote\n"));
    for l in list.lines().skip(1) {
        let f: Vec<&str> = l.split('\t').collect();
        let [p, b, _, last, _] = f[..] else { continue };
        let name = format!("{p}-{b}.tsv");
        let Ok(got) = fs::read(dir.join("findings").join(&name)) else { bad.push(format!("{name}: missing")); continue };
        let got = String::from_utf8_lossy(&got).into_owned();
        let text = text_of(&dir.join("parts").join(p).join(format!("{b}.txt")))?;
        let (plain, marks) = (unmarked(&text), text.lines().filter_map(mark).collect::<HashSet<_>>());
        if !got.lines().any(|x| x.trim() == format!("READ {last}")) { bad.push(format!("{name}: does not end with READ {last}")); }
        for (i, r) in got.lines().enumerate().filter(|(_, r)| !r.trim().is_empty() && !r.starts_with("READ ")) {
            let c: Vec<&str> = r.split('\t').collect();
            if c.len() != 4 { bad.push(format!("{name} line {}: four fields, not {}", i + 1, c.len())); continue; }
            let q = unmarked(c[2].trim().trim_matches('"'));
            if !marks.contains(c[1].trim()) { bad.push(format!("{name} line {}: {} is not in this batch", i + 1, c[1])); }
            else if q.chars().count() < 8 || !plain.contains(&q) { bad.push(format!("{name} line {}: the quote is not in this batch", i + 1)); }
            else { good += 1; kept += &format!("{p}\t{b}\t{r}\n"); }
        }
    }
    fs::write(dir.join("findings.tsv"), kept).map_err(|e| e.to_string())?;
    Ok((good, bad))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_rules_load_and_the_first_one_wins() {
        let r = load_rules(None).unwrap();
        let id = |l: &str, w: Where| r.find(l.to_lowercase().as_bytes(), |x| x == w).map(|x| r.rules[x.0].id.clone());
        assert_eq!(id("TOOL ROUTER: no such fieldkit command (unknown-fieldkit-command)", Where::Err).as_deref(), Some("router-unknown-command"));
        assert_eq!(id("#12 x RED: not proven", Where::Any).as_deref(), Some("ci-cause-unproven"));
        assert_eq!(id("shard (windows-latest, 2)\tfail\t3m", Where::Any).as_deref(), Some("ci-shard-fail"));
        assert_eq!(id("red       coverage", Where::Any).as_deref(), Some("ci-shard-fail"));
        assert_eq!(id("all good, nothing failed here", Where::Any), None);
        assert!(Rules::parse("a | b").is_err() && Rules::parse("a|b|c|any|xyz|\na|b|c|any|xyz|").is_err());
    }

    #[test]
    fn promises_are_told_from_plans_and_questions() {
        assert_eq!(said("i'll add a hook for this."), Some(Said::Promise));
        assert_eq!(said("ca să nu se mai repete."), Some(Said::Never));
        assert_eq!(said("de acum scriu mai scurt."), None);
        assert_eq!(said("am pornit un job care repară procedura."), Some(Said::Job));
        assert_eq!(said("main is fixed and green."), Some(Said::Done));
        assert_eq!(said("main is not fixed yet."), None);
        assert_eq!(said("the faults will only be picked up when it is restarted, so neither is fixed yet."), None);
        assert_eq!(utc("2026-12-20T16:49:08+02:00").as_deref(), Some("2026-12-20T14:49Z"));
        assert_eq!(stamp(secs("2026-12-20T14:49Z")), "2026-12-20T14:49Z");
        assert_eq!(said("main stays red until the speed check is fixed."), None);
        assert_eq!(said("1105 e ro\u{219}u \u{219}i trebuie reparat."), None);
        assert_eq!(said("intr\u{103} \u{ee}n registru ca defect de reparat."), None);
        assert_eq!(said("i'll look at it later."), None);
        assert_eq!(said("shall i fix it, or will you do it?"), None);
    }

    #[test]
    fn times_keys_and_numbers() {
        assert_eq!(stamp(secs("2026-12-18T10:29:31.201Z")), "2026-12-18T10:29Z");
        assert_eq!(secs("1970-01-02T00:00:01Z"), 86401);
        assert_eq!(secs(""), 0);
        assert_eq!(key_of("head moved (a1b2c3d4 -> 99aabb11) in 12 s"), key_of("head moved (ffee0011 -> 1234567) in 7 s"));
        assert_eq!(key_of("WARNING: main is RED at 3f2a9c1 (tests)"), key_of("WARNING: main is RED at c51e6a0 (tests)"));
        assert_eq!(prs("PR 12 and #13, pull/12, x9"), [12, 13]);
        assert_eq!(head_of("Bash", r#"{"command":"cd C:/x && python -m fieldkit task show 12 --json"}"#), "fieldkit task show");
        assert_eq!(head_of("Bash", r#"{"command":"A=1 fieldkit zero anchor add-job T-20261219-1 x"}"#), "fieldkit zero anchor");
        assert_eq!(head_of("mcp__x__archive_session", "{}"), "mcp__x__archive_session");
        assert_eq!(head_of("Bash", r#"{"command":"timeout 60 fieldkit master 2>&1 | tail"}"#), "fieldkit master");
    }

    /// (time, what, text): "say", "owner", "run" (a command and its error), "out" (its answer), "cat" (a file shown).
    fn log_of(v: &[(&str, &str, &str)]) -> String {
        let mut o = String::new();
        for (i, (t, w, x)) in v.iter().enumerate() {
            let time = s(format!("2026-12-{t}:00Z"));
            let entry = |ty: &str, m: Vec<(&str, Json)>| obj(vec![("type", s(ty)), ("timestamp", time.clone()), ("message", obj(m))]).dump() + "\n";
            match *w {
                "say" => o += &entry("assistant", vec![("id", s(format!("m{i}"))), ("content", Json::Arr(vec![obj(vec![("type", s("text")), ("text", s(*x))])]))]),
                "owner" => o += &entry("user", vec![("content", s(*x))]),
                _ => {
                    let cmd = obj(vec![("command", s(if *w == "cat" { "cat notes.md" } else { "fk go" }))]);
                    let call = obj(vec![("type", s("tool_use")), ("id", s(format!("c{i}"))), ("name", s("Bash")), ("input", cmd)]);
                    o += &entry("assistant", vec![("id", s(format!("m{i}"))), ("model", s("m")), ("usage", obj(vec![("input_tokens", n(1_000_000))])), ("content", Json::Arr(vec![call]))]);
                    let back = obj(vec![("type", s("tool_result")), ("tool_use_id", s(format!("c{i}"))), ("is_error", Json::Bool(*w == "run")), ("content", s(*x))]);
                    o += &entry("user", vec![("content", Json::Arr(vec![back]))]);
                }
            }
        }
        o
    }

    fn scan_of(name: &str, text: &str) -> (PathBuf, Json) {
        let d = std::env::temp_dir().join(format!("relapse-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        fs::write(d.join("a.jsonl"), text).unwrap();
        fs::write(d.join("b.jsonl"), text).unwrap(); // the same log twice must not count twice
        fs::write(d.join("p.json"), r#"{"providers":{"anthropic":{"models":{"m":[{"input":4,"output":20,"cache_read":0.2,"cache_write_5m":5,"cache_write_1h":8}]}}}}"#).unwrap();
        let j = scan(&Ask { paths: vec![d.join("a.jsonl"), d.join("b.jsonl")], out: d.join("out"), rules: None, prices: Some(d.join("p.json")), parts: 2 }).unwrap();
        (d, j)
    }

    #[test]
    fn a_failure_that_comes_back_after_a_promise_is_counted() {
        let refused = "PreToolUse:Bash hook error: TOOL ROUTER: refused (git-push-by-hand).";
        let (d, j) = scan_of("back", &log_of(&[
            ("18T10:00", "run", refused),
            ("18T10:01", "say", "I'll add a check so git push by hand stops."),
            ("18T10:02", "run", refused),
            ("19T10:03", "run", refused),
            ("19T10:04", "out", "#77 repo RED: not proven"),
            ("19T10:05", "out", "#77 repo RED: not proven"),
            ("19T10:06", "cat", "main is red since #5"),
            ("19T12:00", "owner", "You stopped again. Why?"),
        ]));
        let f = |id: &str| j.get("failures").arr().iter().find(|x| x.get("rule").s() == id).cloned().unwrap_or(Json::Null);
        let num = |j: &Json, k: &str| j.at(k).num().unwrap_or(-1.0) as i64;
        let p = f("router-push-by-hand");
        assert_eq!([num(&p, "distinct"), num(&p, "promises"), num(&p, "after_first_promise"), num(&p, "days"), num(&p, "usd_of_the_failing_calls")], [3, 1, 2, 2, 12], "{}", p.dump());
        assert_eq!([num(&f("ci-cause-unproven"), "distinct"), num(&f("ci-cause-unproven"), "seen")], [1, 2]);
        assert!(f("main-red").is_null(), "a file that is only shown is not a failure");
        assert_eq!(num(&f("owner-stopped"), "distinct"), 1);
        assert_eq!(num(&j, "silence_over_30_min.times"), 2);
        assert_eq!(num(&j.get("same_command_again_after_it_failed").arr()[0], "times"), 4);
        fs::remove_dir_all(d).unwrap();
    }

    #[test]
    fn the_work_list_names_each_concrete_failure_and_its_proof() {
        // owner, 2026-12-20: "a test failed" is no work a model can do; tests/test_a.py::test_one is
        let refused = "PreToolUse:Bash hook error: TOOL ROUTER: refused (git-push-by-hand).";
        let (d, j) = scan_of("work", &log_of(&[
            ("18T10:00", "out", "FAILED tests/test_a.py::test_one - AssertionError: 1 != 2"),
            ("18T10:01", "say", "test_one is fixed and merged."),
            ("18T11:00", "out", "FAILED tests/test_a.py::test_one - AssertionError: 3 != 4"),
            ("18T12:00", "out", "FAILED tests/test_b.py::test_two - AssertionError: 5 != 6"),
            ("19T12:00", "out", "FAILED tests/test_a.py::test_one - AssertionError: 7 != 8"),
            ("19T13:00", "run", refused),
            ("19T14:00", "run", refused),
        ]));
        let w = j.get("worklist").arr();
        let row = |what: &str| w.iter().find(|x| x.get("what").s() == what).cloned().unwrap_or(Json::Null);
        let num = |j: &Json, k: &str| j.at(k).num().unwrap_or(-1.0) as i64;
        let one = row("test tests/test_a.py::test_one");
        assert_eq!([num(&one, "times"), num(&one, "days"), num(&one, "called_fixed"), num(&one, "came_back_after_fixed")], [3, 2, 1, 2], "{}", j.get("worklist").dump());
        assert_eq!(one.get("said").arr()[0].get("words").s(), "test_one is fixed and merged.");
        assert!(one.get("first_at").s().contains(':') && one.get("last_words").s().contains("7 != 8"));
        assert!(row("test tests/test_b.py::test_two").is_null(), "seen once is no work list row");
        assert_eq!(num(&row("router-push-by-hand: fk go"), "times"), 2, "a refusal names the command that was refused");
        assert_eq!(w[0].get("what").s(), "test tests/test_a.py::test_one", "called fixed and came back goes first");
        assert_eq!(num(&j, "worklist_came_back"), 1);
        assert!(fs::read_to_string(d.join("out").join("worklist.tsv")).unwrap().lines().count() == 3);
        fs::remove_dir_all(d).unwrap();
    }

    #[test]
    fn the_ledger_holds_every_call_its_outcome_its_retries_and_its_price_and_proves_the_sum() {
        let refused = "PreToolUse:Bash hook error: TOOL ROUTER: push by hand refused";
        let (d, j) = scan_of("ledger", &log_of(&[
            ("18T10:00", "run", refused),
            ("18T10:01", "run", refused),
            ("18T10:02", "out", "all fine"),
            ("18T10:03", "run", "Exit code 2\nboom"),
            ("18T10:04", "cat", "Command did not complete within its 120s timeout"),
        ]));
        let num = |j: &Json, k: &str| j.at(k).num().unwrap_or(-1.0) as i64;
        let l = j.get("ledger");
        assert_eq!(l.get("verdict").s(), "PASS: every entry is accounted for", "{}", l.dump());
        assert!(l.get("checks").arr().iter().all(|c| c.get("ok") == &Json::Bool(true)));
        let o = |k: &str| num(l.get("outcomes"), k);
        assert_eq!([o("refused by a guard"), o("failed"), o("ok"), o("timed out")], [2, 1, 1, 1], "{}", l.dump());
        assert!(num(&l, "entries_already_read_from_another_file") > 0, "the copy of the log is named, not counted twice");
        let out = d.join("out");
        let calls: Vec<Vec<String>> = fs::read_to_string(out.join("calls.tsv")).unwrap().lines().skip(1).map(|x| x.split('\t').map(String::from).collect()).collect();
        assert_eq!(calls.len(), 5, "one row for every call, the copy not again");
        // `fk go` ran 4 times (the 3rd one ended ok): the 4th run had 2 failures before it
        let go: Vec<&Vec<String>> = calls.iter().filter(|c| c[6] == "fk go").collect();
        assert_eq!((go[3][4].as_str(), go[3][5].as_str()), ("4", "2"), "{calls:?}");
        let res = fs::read_to_string(out.join("results.tsv")).unwrap();
        assert!(res.lines().any(|x| x.contains("\tfailed\t2\t")), "the exit code is its own column: {res}");
        let money = fs::read_to_string(out.join("messages.tsv")).unwrap();
        assert!(money.lines().nth(1).unwrap().ends_with("\t4.000000"), "1 M input tokens at $4: {money}");
        assert_eq!(fs::read_to_string(out.join("call_messages.tsv")).unwrap().lines().count(), 6);
    }

    #[test]
    fn plain_markdown_and_text_are_read_line_by_line_with_their_times() {
        let d = std::env::temp_dir().join(format!("relapse-plain-{}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        let crash = "2026-12-20 10:01 Traceback (most recent call last):\nValueError: x\n2026-12-21 11:02 Traceback (most recent call last):\n";
        fs::write(d.join("notes.md"), format!("# Notes\n\n{crash}")).unwrap();
        fs::write(d.join("log.txt"), crash).unwrap();
        let j = scan(&Ask { paths: vec![d.join("notes.md"), d.join("log.txt")], out: d.join("out"), rules: None, prices: None, parts: 2 }).unwrap();
        assert!(j.get("sources").arr()[0].get("note").s().contains("plain log"), "{}", j.get("sources").dump());
        let tsv = fs::read_to_string(d.join("out").join("failures.tsv")).unwrap();
        let rows: Vec<Vec<&str>> = tsv.lines().map(|l| l.split('\t').collect()).collect();
        assert_eq!(rows[0].last(), Some(&"what"), "every occurrence names what failed");
        assert!(rows[1..].iter().any(|r| r[0].starts_with("2026-12-21T11:02")), "the time comes from the line: {tsv}");
        assert!(rows[1..].iter().all(|r| r[5].starts_with("traceback")), "the time is not part of what failed: {tsv}");
        let work = fs::read_to_string(d.join("out").join("worklist.tsv")).unwrap();
        assert_eq!(work.lines().next().unwrap().split('\t').count(), 20, "every field of a row, for a spreadsheet");
    }

    #[test]
    fn helpers_are_held_to_their_text() {
        let long: Vec<(String, String)> = (0..300).map(|i| (format!("18T{:02}:{:02}", i / 60, i % 60), format!("note {i} {}", "word ".repeat(100)))).collect();
        let v: Vec<(&str, &str, &str)> = long.iter().map(|(t, x)| (t.as_str(), "say", x.as_str())).collect();
        let (d, j) = scan_of("held", &log_of(&v));
        let out = d.join("out");
        let list = fs::read_to_string(out.join("parts.tsv")).unwrap();
        let rows: Vec<Vec<&str>> = list.lines().skip(1).map(|l| l.split('\t').collect()).collect();
        let marks: f64 = rows.iter().map(|r| r[2].parse::<f64>().unwrap()).sum();
        assert_eq!(Some(marks), j.get("reading_marks").num(), "no entry is left out");
        assert!(rows.len() > 1 && rows.last().unwrap()[0] == "02");
        assert_eq!(check(&out).unwrap().1.len(), rows.len(), "nothing written yet");
        let put = |r: &[&str], quote: &str, end: &str| fs::write(out.join("findings").join(format!("{}-{}.tsv", r[0], r[1])), format!("repeat\t{}\t{quote}\tx\nREAD {end}\n", r[3])).unwrap();
        for r in &rows { put(r, "word word word", r[3]); }
        assert_eq!(check(&out).unwrap(), (rows.len(), vec![]));
        put(&rows[0], "never written there", "0:1");
        assert_eq!(check(&out).unwrap().1.len(), 2, "an invented quote and an unread end are both caught");
        fs::remove_dir_all(d).unwrap();
    }
}
