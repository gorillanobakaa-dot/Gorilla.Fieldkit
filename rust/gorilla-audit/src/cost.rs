//! One reader for every agent's sessions: what each message cost, which role spent it, what other model mixes would
//! have cost, and one scorecard per model and week. Every agent is one YAML file (`adapters/`): where it keeps its
//! sessions on each system and where the model, the tokens, the message id and the time are in a line. A store that
//! cannot be read is named in every output ("not read: WHY"), never skipped silently. No model, no network, std only.
//!
//! Each message is counted once: the key is message id + request id, across all files (a resumed session, a copied
//! log and the desktop app's own copy repeat the same messages; a streamed message repeats with growing counts, so
//! the largest count of each kind wins). Prices come only from Fieldkit's price table.

use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs::{self, File};
use std::hash::{Hash, Hasher};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Mutex;

use crate::json::{self, Json};
use crate::{host, relapse, yaml};

const ADAPTERS: &[(&str, &str)] = &[
    ("claude-code", include_str!("../adapters/claude-code.yaml")),
    ("claude-desktop", include_str!("../adapters/claude-desktop.yaml")),
    ("codex", include_str!("../adapters/codex.yaml")),
    ("antigravity", include_str!("../adapters/antigravity.yaml")),
    ("agy", include_str!("../adapters/agy.yaml")),
    ("gemini", include_str!("../adapters/gemini.yaml")),
    ("gorilla-opencode", include_str!("../adapters/gorilla-opencode.yaml")),
    ("kiro", include_str!("../adapters/kiro.yaml")),
    ("ibm-bob", include_str!("../adapters/ibm-bob.yaml")),
    ("copilot", include_str!("../adapters/copilot.yaml")),
    ("cursor", include_str!("../adapters/cursor.yaml")),
    ("chatgpt", include_str!("../adapters/chatgpt.yaml")),
];
const MIXES: &str = include_str!("../mixes.yaml");
const BLOCKS: &str = include_str!("../blocks.yaml");
const MAX_LINE: usize = 32 * 1024 * 1024;
const KEYS: [&str; 5] = ["input", "output", "cache_read", "cache_write_5m", "cache_write_1h"];

pub struct Ask {
    pub out: PathBuf,
    /// First and last day (days since 1970), both included.
    pub from: i64,
    pub to: i64,
    pub prices: Option<PathBuf>,
    pub adapters: Option<PathBuf>,
    pub home: Option<PathBuf>,
    pub mixes: bool,
    pub jobs: Option<usize>,
}

// ---------- adapters ----------

pub struct Adapter {
    id: String,
    label: String,
    family: String,
    format: String,
    roots: Vec<String>,
    exts: Vec<String>,
    depth: usize,
    not_read: String,
    tools_claude: bool,
    helper_path: Vec<String>,
    worker_cwd: Vec<String>,
    worker_entry: Vec<String>,
    read: Json,
}

fn strings(j: &Json) -> Vec<String> {
    j.arr().iter().map(|x| x.s().to_string()).collect()
}

fn adapter(text: &str, os: &str) -> Result<Adapter, String> {
    let j = yaml::parse(text)?;
    let id = j.get("agent").s().to_string();
    if id.is_empty() {
        return Err("no `agent:` line".into());
    }
    let format = j.get("format").s().to_string();
    if !["jsonl", "sqlite", "json"].contains(&format.as_str()) {
        return Err(format!("format `{format}`: use jsonl, sqlite or json"));
    }
    let not_read = j.get("not_read").s().to_string();
    if format == "jsonl" && not_read.is_empty() && j.at("read.output").s().is_empty() && j.at("read.input").s().is_empty() {
        return Err("a jsonl adapter needs `read.input` or `read.output` (or `not_read: WHY`)".into());
    }
    Ok(Adapter {
        label: j.get("label").s().to_string(), family: j.get("family").s().to_string(), format,
        roots: strings(j.at("roots").get(os)), exts: strings(j.get("ext")), depth: j.get("depth").s().parse().unwrap_or(4), not_read,
        tools_claude: j.get("tools").s() == "claude", helper_path: strings(j.get("helper_path")),
        worker_cwd: strings(j.get("worker_cwd")), worker_entry: strings(j.get("worker_entrypoint")),
        read: j.get("read").clone(), id,
    })
}

fn os_name() -> &'static str {
    if cfg!(windows) { "windows" } else if cfg!(target_os = "macos") { "macos" } else { "linux" }
}

/// The adapters: the ones inside the program, or every `*.yaml` of a folder (a new agent is one new file).
pub fn load_adapters(dir: Option<&Path>) -> Result<Vec<Adapter>, String> {
    let mut texts: Vec<(String, String)> = Vec::new();
    match dir {
        None => texts.extend(ADAPTERS.iter().map(|(n, t)| (n.to_string(), t.to_string()))),
        Some(d) => {
            let mut names: Vec<PathBuf> = fs::read_dir(d).map_err(|e| format!("{}: {e}", d.display()))?.flatten().map(|e| e.path())
                .filter(|p| p.extension().is_some_and(|x| x == "yaml")).collect();
            names.sort();
            for p in names {
                texts.push((p.display().to_string(), fs::read_to_string(&p).map_err(|e| format!("{}: {e}", p.display()))?));
            }
        }
    }
    texts.iter().map(|(n, t)| adapter(t, os_name()).map_err(|e| format!("adapter {n}: {e}"))).collect()
}

fn home_of(a: &Ask) -> PathBuf {
    a.home.clone().unwrap_or_else(crate::sessions::home)
}

fn expand(p: &str, a: &Ask) -> PathBuf {
    let home = home_of(a);
    let mut s = p.to_string();
    for (var, under) in [("%APPDATA%", "AppData/Roaming"), ("%LOCALAPPDATA%", "AppData/Local")] {
        if s.contains(var) {
            let real = if a.home.is_some() { home.join(under).display().to_string() } else { std::env::var(var.trim_matches('%')).unwrap_or_default() };
            s = s.replace(var, &real);
        }
    }
    match s.strip_prefix("~/") { Some(r) => home.join(r), None => PathBuf::from(s) }
}

struct File1 { path: PathBuf, size: u64, day: i64 }

fn collect(dir: &Path, depth: usize, exts: &[String], out: &mut Vec<File1>) {
    let Ok(rd) = fs::read_dir(dir) else { return };
    for e in rd.flatten() {
        let p = e.path();
        let Ok(t) = e.file_type() else { continue };
        if t.is_dir() {
            if depth > 0 { collect(&p, depth - 1, exts, out); }
        } else if t.is_file() && p.extension().is_some_and(|x| exts.iter().any(|w| x.eq_ignore_ascii_case(w))) {
            let m = e.metadata().ok();
            let day = m.as_ref().and_then(|m| m.modified().ok()).and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok()).map_or(0, |d| d.as_secs() as i64 / 86400);
            out.push(File1 { size: m.map_or(0, |m| m.len()), path: p, day });
        }
    }
}

// ---------- prices ----------

fn price_of(prices: &Json, model: &str, u: &[u64; 5], fast: bool, day: i64) -> Option<f64> {
    let model = model.split('[').next().unwrap_or(model);
    let Json::Obj(providers) = prices.get("providers") else { return None };
    let strip: Vec<&str> = prices.get("suffixes_stripped").arr().iter().map(|x| x.s()).collect();
    let trimmed = strip.iter().find_map(|s| model.strip_suffix(s)).unwrap_or(model);
    let one = [model, trimmed].iter().find_map(|name| {
        providers.iter().find_map(|(_, p)| match p.get("models") {
            Json::Obj(v) => v.iter().find(|(k, _)| *name == k || name.strip_prefix(k.as_str()).is_some_and(|r| r.starts_with("-20"))).and_then(|(_, j)| dated(j.arr(), day)),
            _ => None,
        })
    })?;
    let over = one.get("over");
    let prompt = (u[0] + u[2] + u[3] + u[4]) as f64;
    let mut table = [0.0; 5];
    let tier = !over.is_null() && prompt > over.get("prompt_tokens").num()?;
    for (i, k) in KEYS.iter().enumerate() {
        table[i] = if tier {
            match over.get(k).num() { Some(x) => x, None if k.starts_with("cache_write") => over.get("input").num()?, None => one.get(k).num().or_else(|| base_default(one, k))? }
        } else {
            one.get(k).num().or_else(|| base_default(one, k))?
        };
    }
    if fast {
        let f = one.get("fast");
        if f.is_null() { return None; }
        let factor = f.get("input").num()? / one.get("input").num()?;
        for (i, k) in KEYS.iter().enumerate() { table[i] = f.get(k).num().unwrap_or(table[i] * factor); }
    }
    Some(table.iter().zip(u).map(|(p, n)| p * *n as f64 / 1e6).sum())
}

/// The most an unpriced message could cost (the rule of session_cost.upper_bound): its tokens at the dearest row (highest
/// output price) of the provider's own table, or of the whole file when the agent has no table. A missing cache price is
/// the row's input price. Nothing is typed here: every number comes from prices.json.
fn upper_bound(prices: &Json, agent: &str, model: &str, u: &[u64; 5]) -> f64 {
    let Json::Obj(providers) = prices.get("providers") else { return 0.0 };
    let want = match agent {
        "claude-code" | "claude-desktop" => Some("anthropic"),
        "codex" | "chatgpt" => Some("openai"),
        "antigravity" | "agy" => Some(if model.starts_with("claude") { "google-cloud-claude" } else { "gemini-api" }),
        _ => None,
    };
    let mut tables: Vec<&Json> = providers.iter().filter(|(k, _)| want.is_none_or(|w| w == k.as_str())).map(|(_, p)| p).collect();
    if tables.is_empty() { tables = providers.iter().map(|(_, p)| p).collect(); }
    let mut best: Option<&Json> = None;
    for t in tables {
        if let Json::Obj(ms) = t.get("models") {
            for (_, rows) in ms {
                for e in rows.arr() {
                    if best.is_none_or(|b| e.get("output").num().unwrap_or(0.0) > b.get("output").num().unwrap_or(0.0)) { best = Some(e); }
                }
            }
        }
    }
    let Some(row) = best else { return 0.0 };
    let over = row.get("over");
    let prompt = (u[0] + u[2] + u[3] + u[4]) as f64;
    let tier = !over.is_null() && over.get("prompt_tokens").num().is_some_and(|x| prompt > x);
    let mut sum = 0.0;
    for (i, k) in KEYS.iter().enumerate() {
        let from = |j: &Json| j.get(k).num().or_else(|| if k.starts_with("cache_write") { j.get("input").num() } else { None });
        let rate = if tier { from(over).or_else(|| if k.starts_with("cache_write") { over.get("input").num() } else { row.get(k).num() }).or_else(|| from(row)) } else { from(row) };
        sum += rate.unwrap_or(0.0) * u[i] as f64 / 1e6;
    }
    sum
}

/// A price nobody wrote down for a kind of token: a cache write is billed as plain input (the rule of session_cost.py).
fn base_default(one: &Json, k: &str) -> Option<f64> {
    if k.starts_with("cache_write") { one.get("input").num() } else { None }
}

/// The entry whose `from`/`to` dates (inclusive, UTC) hold the day; the last one when none does.
fn dated(list: &[Json], day: i64) -> Option<&Json> {
    let at = |j: &Json, k: &str| j.get(k).str().map(|d| relapse::secs(&format!("{d}T00:00:00Z")) / 86400);
    list.iter().find(|j| at(j, "from").map_or(true, |f| day >= f) && at(j, "to").map_or(true, |t| day <= t)).or_else(|| list.last())
}

// ---------- block patterns ----------

pub struct Blocks { items: Vec<(String, Vec<String>, String)> }

impl Blocks {
    pub fn parse(text: &str) -> Result<Blocks, String> {
        let j = yaml::parse(text)?;
        let Json::Obj(ps) = j.get("patterns") else { return Err("no `patterns:`".into()) };
        let mut items = Vec::new();
        for (id, p) in ps {
            let m: Vec<String> = strings(p.get("match")).into_iter().map(|x| x.to_lowercase()).collect();
            if m.is_empty() { return Err(format!("pattern {id}: no `match`")); }
            if p.get("example").s().is_empty() { return Err(format!("pattern {id}: no `example` (a test needs it)")); }
            items.push((id.clone(), m, p.get("example").s().to_string()));
        }
        Ok(Blocks { items })
    }
    /// The id of the first pattern the failure text matches: the harness blocked it. None: the model's own failure.
    pub fn classify(&self, text: &str) -> Option<&str> {
        let low = text.to_lowercase();
        self.items.iter().find(|(_, m, _)| m.iter().any(|x| low.contains(x.as_str()))).map(|(id, _, _)| id.as_str())
    }
}

// ---------- reading one file ----------

struct Raw { key: u64, model: String, day: i64, tok: [u64; 5], fast: bool }

#[derive(Default)]
struct Out {
    role: &'static str,
    session: String,
    raws: Vec<Raw>,
    calls: Vec<(u64, String, i64)>,
    failures: Vec<(u64, bool)>,
    prs: Vec<u32>,
    merged: Vec<u32>,
    lines: u64,
    bad: u64,
    cut: u64,
    error: Option<String>,
}

fn hash<T: Hash>(x: T) -> u64 {
    let mut h = std::collections::hash_map::DefaultHasher::new();
    x.hash(&mut h);
    h.finish()
}

/// One line at a time, never more than MAX_LINE kept: the rest of a longer line is dropped and counted.
fn each_line(p: &Path, f: &mut dyn FnMut(u64, &str), cut: &mut u64) -> std::io::Result<()> {
    let mut r = BufReader::with_capacity(1 << 20, File::open(p)?);
    let (mut buf, mut n) = (Vec::new(), 0u64);
    loop {
        buf.clear();
        let mut over = false;
        let mut any = false;
        loop {
            let chunk = r.fill_buf()?;
            if chunk.is_empty() { break; }
            any = true;
            let (take, done) = match chunk.iter().position(|&b| b == b'\n') { Some(i) => (i + 1, true), None => (chunk.len(), false) };
            let room = MAX_LINE.saturating_sub(buf.len());
            if take > room { over = true; }
            buf.extend_from_slice(&chunk[..take.min(room)]);
            r.consume(take);
            if done { break; }
        }
        if !any { return Ok(()); }
        n += 1;
        if over { *cut += 1; }
        while matches!(buf.last(), Some(b'\n' | b'\r')) { buf.pop(); }
        if !buf.is_empty() { f(n, &String::from_utf8_lossy(&buf)); }
    }
}

fn pulls(l: &str, prs: &mut Vec<u32>, merged: &mut Vec<u32>) {
    let word = l.to_ascii_lowercase().contains("merged");
    let mut rest = l;
    while let Some(p) = rest.find("pull/") {
        rest = &rest[p + 5..];
        let d: String = rest.chars().take_while(char::is_ascii_digit).collect();
        if let Ok(n) = d.parse::<u32>() {
            if n > 0 && d.len() <= 6 { prs.push(n); if word { merged.push(n); } }
        }
    }
}

fn holds(j: &Json, cond: &str) -> bool {
    cond.split_once('=').is_some_and(|(path, v)| j.at(path).s() == v)
}

fn scan_file(a: &Adapter, f: &File1, blocks: &Blocks, from: i64, to: i64) -> Out {
    let path = f.path.display().to_string().replace('\\', "/");
    let mut out = Out { role: "orchestrator", ..Default::default() };
    let stem = f.path.file_stem().map(|s| s.to_string_lossy().into_owned()).unwrap_or_default();
    out.session = match path.split("/subagents/").next().filter(|_| path.contains("/subagents/")) {
        Some(parent) => parent.rsplit('/').next().unwrap_or("").to_string(),
        None => stem,
    };
    let helper = a.helper_path.iter().any(|h| path.contains(h.as_str()));
    let rd = &a.read;
    let p = |k: &str| rd.get(k).s().to_string();
    let (time, model_p, id_p, req_p, speed_p) = (p("time"), p("model"), p("id"), p("request"), p("speed"));
    let (inp, outp, cr, cw, cw1) = (p("input"), p("output"), p("cache_read"), p("cache_write"), p("cache_write_1h"));
    let (usage_when, model_when) = (p("usage_when"), p("model_when"));
    let (cum, incl) = (p("cumulative") == "true", p("input_includes_cache_read") == "true");
    let needle = format!("\"{}\"", outp.rsplit('.').next().filter(|s| !s.is_empty()).unwrap_or(inp.rsplit('.').next().unwrap_or("-")));
    let (mut sticky, mut cwd, mut entry) = (String::new(), String::new(), String::new());
    let mut prev = [0u64; 5];
    let mut cut = 0;
    let (cwd_p, entry_p) = (p("cwd"), p("entrypoint"));
    let r = each_line(&f.path, &mut |n, l| {
        out.lines += 1;
        if l.contains("pull/") { pulls(l, &mut out.prs, &mut out.merged); }
        let want_meta = (cwd.is_empty() && !cwd_p.is_empty() && l.contains("\"cwd\"")) || (entry.is_empty() && !entry_p.is_empty() && l.contains("\"entrypoint\""));
        let want = l.contains(&needle) || want_meta || (a.tools_claude && (l.contains("\"tool_use\"") || l.contains("\"tool_result\""))) || (!model_when.is_empty() && l.contains("turn_context"));
        if !want { return; }
        let Ok(j) = json::parse(l) else { out.bad += 1; return };
        if cwd.is_empty() { cwd = j.at(&cwd_p).s().replace('\\', "/"); }
        if entry.is_empty() { entry = j.at(&entry_p).s().to_string(); }
        let when = j.at(&time).s();
        let day = match relapse::secs(when) { 0 => f.day, s => s.div_euclid(86400) };
        let in_window = (from..=to).contains(&day);
        if !model_when.is_empty() && holds(&j, &model_when) {
            let m = j.at(&model_p).s();
            if !m.is_empty() { sticky = m.to_string(); }
        }
        let num = |q: &str| if q.is_empty() { 0 } else { j.at(q).num().unwrap_or(0.0) as u64 };
        let usage = if usage_when.is_empty() { !j.at(&outp).is_null() || !j.at(&inp).is_null() } else { holds(&j, &usage_when) };
        let mut model = j.at(&model_p).s().to_string();
        if model.is_empty() { model = sticky.clone(); }
        if usage && !model.starts_with('<') && in_window {
            let (mut i, o, r, w, h) = (num(&inp), num(&outp), num(&cr), num(&cw), num(&cw1));
            if incl { i = i.saturating_sub(r); }
            let mut tok = [i, o, r, w.saturating_sub(h), h];
            let key = if cum {
                let d = [0, 1, 2, 3, 4].map(|k| tok[k].saturating_sub(prev[k]));
                prev = tok;
                tok = d;
                hash((&path, n))
            } else if id_p.is_empty() || j.at(&id_p).s().is_empty() {
                hash((&path, n))
            } else {
                hash((j.at(&id_p).s(), j.at(&req_p).s()))
            };
            if tok.iter().any(|x| *x > 0) {
                out.raws.push(Raw { key, model: model.clone(), day, tok, fast: !speed_p.is_empty() && j.at(&speed_p).s() == "fast" });
            }
        }
        if a.tools_claude {
            for part in j.get("message").get("content").arr() {
                match part.get("type").s() {
                    "tool_use" if in_window => out.calls.push((hash(part.get("id").s()), model.clone(), day)),
                    "tool_result" if part.get("is_error") == &Json::Bool(true) => {
                        let text = match part.get("content") { Json::Arr(v) => v.iter().map(|x| x.get("text").text()).collect::<Vec<_>>().join("\n"), o => o.text() };
                        out.failures.push((hash(part.get("tool_use_id").s()), blocks.classify(&text).is_some()));
                    }
                    _ => {}
                }
            }
        }
    }, &mut cut);
    out.cut = cut;
    if let Err(e) = r { out.error = Some(e.to_string()); }
    out.role = if helper { "helper" }
        else if a.worker_cwd.iter().any(|w| cwd.contains(w.as_str())) || a.worker_entry.iter().any(|w| *w == entry) { "worker" }
        else { "orchestrator" };
    out.prs.sort_unstable();
    out.prs.dedup();
    out.merged.sort_unstable();
    out.merged.dedup();
    out
}

// ---------- the whole scan ----------

pub struct Msg { agent: usize, model: String, day: i64, session: usize, role: &'static str, tok: [u64; 5], fast: bool }

pub struct Store { id: String, label: String, status: String, files: usize, bytes: u64 }

struct Session { agent: usize, name: String, prs: Vec<u32>, merged: Vec<u32> }

pub struct Scan {
    msgs: Vec<Msg>,
    sessions: Vec<Session>,
    stores: Vec<Store>,
    agents: Vec<Adapter>,
    /// call id -> (model, day); failures: call id -> blocked
    calls: HashMap<u64, (String, i64)>,
    failures: HashMap<u64, bool>,
    duplicates: u64,
    lines: u64,
    bad: u64,
    cut: u64,
    skipped_old: u64,
    errors: Vec<String>,
    readers: (usize, String),
    prices: Json,
    blocks: Blocks,
}

pub fn scan(a: &Ask) -> Result<Scan, String> {
    let agents = load_adapters(a.adapters.as_deref())?;
    let blocks = Blocks::parse(BLOCKS)?;
    let prices = match &a.prices {
        Some(p) => json::parse(&fs::read_to_string(p).map_err(|e| format!("{}: {e}", p.display()))?)?,
        None => return Err("no price table: pass --prices FILE (Fieldkit's fieldkit/tokens/prices.json); without it every dollar would be a guess".into()),
    };
    let mut stores = Vec::new();
    let mut todo: Vec<(usize, File1)> = Vec::new();
    let mut skipped_old = 0;
    for (ai, ad) in agents.iter().enumerate() {
        let mut files = Vec::new();
        let mut any_root = false;
        for r in &ad.roots {
            let root = expand(r, a);
            if root.is_dir() { any_root = true; collect(&root, ad.depth, &ad.exts, &mut files); }
        }
        let bytes = files.iter().map(|f| f.size).sum();
        let status = if !any_root { "not on this machine".to_string() }
            else if !ad.not_read.is_empty() { format!("not read: {}", ad.not_read) }
            else if ad.format != "jsonl" { format!("not read: the {} format has no reader yet", ad.format) }
            else { "read".to_string() };
        stores.push(Store { id: ad.id.clone(), label: ad.label.clone(), status: status.clone(), files: files.len(), bytes });
        if status == "read" {
            files.sort_by(|x, y| x.path.cmp(&y.path));
            for f in files {
                if f.day < a.from { skipped_old += 1; } else { todo.push((ai, f)); }
            }
        }
    }
    let readers = match a.jobs { Some(n) => (n.max(1), "--jobs".to_string()), None => host::readers() };
    let results: Vec<Mutex<Option<Out>>> = todo.iter().map(|_| Mutex::new(None)).collect();
    let next = AtomicUsize::new(0);
    std::thread::scope(|s| {
        for _ in 0..readers.0.min(todo.len()).max(1) {
            s.spawn(|| loop {
                let i = next.fetch_add(1, Ordering::Relaxed);
                let Some((ai, f)) = todo.get(i) else { break };
                *results[i].lock().unwrap() = Some(scan_file(&agents[*ai], f, &blocks, a.from, a.to));
            });
        }
    });
    let mut sc = Scan { msgs: vec![], sessions: vec![], stores, agents, calls: HashMap::new(), failures: HashMap::new(), duplicates: 0, lines: 0, bad: 0, cut: 0,
        skipped_old, errors: vec![], readers, prices, blocks };
    let mut index: HashMap<u64, usize> = HashMap::new();
    let mut sess: HashMap<(usize, String), usize> = HashMap::new();
    for ((ai, f), cell) in todo.iter().zip(results) {
        let o = cell.into_inner().unwrap().unwrap_or_default();
        sc.lines += o.lines;
        sc.bad += o.bad;
        sc.cut += o.cut;
        if let Some(e) = o.error { sc.errors.push(format!("{}: {e}", f.path.display())); }
        let si = *sess.entry((*ai, o.session.clone())).or_insert_with(|| { sc.sessions.push(Session { agent: *ai, name: o.session.clone(), prs: vec![], merged: vec![] }); sc.sessions.len() - 1 });
        sc.sessions[si].prs.extend(&o.prs);
        sc.sessions[si].merged.extend(&o.merged);
        for r in o.raws {
            match index.get(&r.key) {
                Some(&k) => {
                    sc.duplicates += 1;
                    let m = &mut sc.msgs[k];
                    for t in 0..5 { m.tok[t] = m.tok[t].max(r.tok[t]); }
                    m.fast |= r.fast;
                }
                None => {
                    index.insert(r.key, sc.msgs.len());
                    sc.msgs.push(Msg { agent: *ai, model: r.model, day: r.day, session: si, role: o.role, tok: r.tok, fast: r.fast });
                }
            }
        }
        for (id, model, day) in o.calls { sc.calls.entry(id).or_insert((model, day)); }
        for (id, blocked) in o.failures { let e = sc.failures.entry(id).or_insert(blocked); *e = *e && blocked; }
    }
    for s in &mut sc.sessions { s.prs.sort_unstable(); s.prs.dedup(); s.merged.sort_unstable(); s.merged.dedup(); }
    Ok(sc)
}

// ---------- the numbers ----------

fn date(day: i64) -> String { relapse::stamp(day * 86400)[..10].to_string() }

fn week_of(day: i64) -> String { date(day - (day + 3).rem_euclid(7)) }

fn usd(x: f64) -> Json { Json::Num((x * 100.0).round() / 100.0) }
fn num(x: u64) -> Json { Json::Num(x as f64) }
fn st(x: impl Into<String>) -> Json { Json::Str(x.into()) }
fn obj(v: Vec<(&str, Json)>) -> Json { Json::Obj(v.into_iter().map(|(k, x)| (k.to_string(), x)).collect()) }
fn money(x: f64) -> String {
    let s = format!("{:.2}", x);
    let (whole, frac) = s.split_once('.').unwrap_or((&s, "00"));
    let mut g = String::new();
    for (i, c) in whole.chars().rev().enumerate() { if i > 0 && i % 3 == 0 { g.push(','); } g.push(c); }
    format!("${}.{frac}", g.chars().rev().collect::<String>())
}

#[derive(Default, Clone)]
struct Sum { msgs: u64, tok: [u64; 5], usd: f64, unpriced_msgs: u64, at_most: f64 }

impl Sum {
    fn add(&mut self, m: &Msg, price: Option<f64>, bound: f64) {
        self.msgs += 1;
        for i in 0..5 { self.tok[i] += m.tok[i]; }
        match price { Some(p) => { self.usd += p; self.at_most += p; } None => { self.unpriced_msgs += 1; self.at_most += bound; } }
    }
    fn json(&self, name: &str, key: &str) -> Json {
        obj(vec![(key, st(name)), ("messages", num(self.msgs)), ("input", num(self.tok[0])), ("output", num(self.tok[1])), ("cache_read", num(self.tok[2])),
            ("cache_write", num(self.tok[3] + self.tok[4])), ("usd", usd(self.usd)), ("usd_at_most", usd(self.at_most)), ("messages_without_a_price", num(self.unpriced_msgs))])
    }
}

fn tokens_text(t: &[u64; 5]) -> String { format!("{} in, {} out, {} cache read, {} cache write", t[0], t[1], t[2], t[3] + t[4]) }

struct Totals {
    all: Sum,
    agent: BTreeMap<String, Sum>,
    model: BTreeMap<(String, String), Sum>,
    day: BTreeMap<i64, Sum>,
    role: BTreeMap<&'static str, Sum>,
    session: BTreeMap<(usize, &'static str), Sum>,
    rows: BTreeMap<(String, String, i64, usize, &'static str), Sum>,
}

fn totals(sc: &Scan) -> Totals {
    let mut t = Totals { all: Sum::default(), agent: BTreeMap::new(), model: BTreeMap::new(), day: BTreeMap::new(), role: BTreeMap::new(), session: BTreeMap::new(), rows: BTreeMap::new() };
    for m in &sc.msgs {
        let p = price_of(&sc.prices, &m.model, &m.tok, m.fast, m.day);
        let agent = sc.agents[m.agent].id.clone();
        let b = if p.is_none() { upper_bound(&sc.prices, &agent, &m.model, &m.tok) } else { 0.0 };
        t.all.add(m, p, b);
        t.agent.entry(agent.clone()).or_default().add(m, p, b);
        t.model.entry((agent.clone(), m.model.clone())).or_default().add(m, p, b);
        t.day.entry(m.day).or_default().add(m, p, b);
        t.role.entry(m.role).or_default().add(m, p, b);
        t.session.entry((m.session, m.role)).or_default().add(m, p, b);
        t.rows.entry((agent, m.model.clone(), m.day, m.session, m.role)).or_default().add(m, p, b);
    }
    t
}

fn stores_json(sc: &Scan) -> Json {
    Json::Arr(sc.stores.iter().map(|s| obj(vec![("agent", st(&s.id)), ("name", st(&s.label)), ("status", st(&s.status)), ("files", num(s.files as u64)), ("bytes", num(s.bytes))])).collect())
}

// ---------- the mixes ----------

struct MixResult { id: String, label: String, note: String, total: f64, linked: f64, by_role: BTreeMap<&'static str, f64>, missing: BTreeSet2 }
type BTreeSet2 = std::collections::BTreeSet<String>;

fn mixes(sc: &Scan) -> Result<(Vec<MixResult>, f64, f64), String> {
    let y = yaml::parse(MIXES)?;
    let mut defs: Vec<(String, String, [String; 3], String, f64)> = Vec::new(); // id, label, orchestrator/worker/helper, advisor, share
    if let Json::Obj(v) = y.get("mixes") {
        for (id, m) in v {
            let g = |k: &str| m.get(k).s().to_string();
            defs.push((id.clone(), g("label"), [g("orchestrator"), g("worker"), g("helper")], g("advisor"), g("advisor_share").parse().unwrap_or(0.0)));
        }
    }
    for model in strings(y.get("alone")) {
        defs.push((format!("{model}-alone"), format!("{model} alone"), [model.clone(), model.clone(), model.clone()], String::new(), 0.0));
    }
    let mut res: Vec<MixResult> = defs.iter().map(|d| MixResult { id: d.0.clone(), label: d.1.clone(), note: if d.3.is_empty() { String::new() } else { format!("assumption: the advisor does {:.0}% of the orchestrator's work", d.4 * 100.0) },
        total: 0.0, linked: 0.0, by_role: BTreeMap::new(), missing: Default::default() }).collect();
    let (mut actual, mut actual_linked) = (0.0, 0.0);
    for m in sc.msgs.iter().filter(|m| sc.agents[m.agent].family == "claude") {
        let linked = !sc.sessions[m.session].merged.is_empty();
        if let Some(p) = price_of(&sc.prices, &m.model, &m.tok, m.fast, m.day) { actual += p; if linked { actual_linked += p; } }
        for (r, d) in res.iter_mut().zip(&defs) {
            let model = match m.role { "worker" => &d.2[1], "helper" => &d.2[2], _ => &d.2[0] };
            let one = |name: &str, r: &mut MixResult| { let p = price_of(&sc.prices, name, &m.tok, false, m.day); if p.is_none() { r.missing.insert(name.to_string()); } p.unwrap_or(0.0) };
            let mut p = one(model, r);
            if m.role == "orchestrator" && !d.3.is_empty() { p = p * (1.0 - d.4) + one(&d.3, r) * d.4; }
            r.total += p;
            if linked { r.linked += p; }
            *r.by_role.entry(m.role).or_default() += p;
        }
    }
    Ok((res, actual, actual_linked))
}

fn merged_all(sc: &Scan) -> Vec<u32> {
    let mut v: Vec<u32> = sc.sessions.iter().flat_map(|s| s.merged.iter().copied()).collect();
    v.sort_unstable();
    v.dedup();
    v
}

// ---------- writing ----------

fn cell(x: &str) -> String {
    let safe = if x.starts_with(['=', '+', '-', '@', '\t', '\r']) { format!("'{x}") } else { x.to_string() };
    if safe.contains([',', '"', '\n', '\r']) { format!("\"{}\"", safe.replace('"', "\"\"")) } else { safe }
}

fn csv(head: &[&str], rows: &[Vec<String>]) -> String {
    let mut s = String::from("\u{feff}");
    s += &head.join(",");
    s += "\r\n";
    for r in rows { s += &r.iter().map(|c| cell(c)).collect::<Vec<_>>().join(","); s += "\r\n"; }
    s
}

fn write(a: &Ask, name: &str, text: &str) -> Result<(), String> {
    fs::create_dir_all(&a.out).map_err(|e| e.to_string())?;
    File::create(a.out.join(name)).and_then(|mut f| f.write_all(text.as_bytes())).map_err(|e| format!("{name}: {e}"))
}

fn header(a: &Ask, sc: &Scan) -> String {
    let mut h = format!("Window: {} to {} (UTC days). Reader: {} ({}).\n", date(a.from), date(a.to), sc.readers.0, sc.readers.1);
    h += &format!("{} messages counted once; {} repeats of the same message dropped; {} lines read; {} files older than the window skipped.\n", sc.msgs.len(), sc.duplicates, sc.lines, sc.skipped_old);
    if sc.bad + sc.cut > 0 { h += &format!("{} lines were not valid JSON and {} were over 32 MB (cut): counted here, not lost silently.\n", sc.bad, sc.cut); }
    for e in &sc.errors { h += &format!("not read whole: {e}\n"); }
    h
}

fn stores_md(sc: &Scan) -> String {
    let mut s = String::from("\n## Where each agent keeps its sessions\n\n| Agent | Status | Files | MB |\n|---|---|--:|--:|\n");
    for x in &sc.stores { s += &format!("| {} | {} | {} | {} |\n", x.label, x.status, x.files, x.bytes / 1_000_000); }
    s
}

pub fn cost(a: &Ask) -> Result<String, String> {
    let sc = scan(a)?;
    let t = totals(&sc);
    let ids: Vec<u32> = merged_all(&sc);
    let unpriced: Vec<(&(String, String), &Sum)> = t.model.iter().filter(|(_, s)| s.unpriced_msgs > 0).collect();
    let mut j = vec![
        ("schema", st("gorilla-audit/cost/1")), ("from", st(date(a.from))), ("to", st(date(a.to))),
        ("usd", usd(t.all.usd)), ("usd_at_most", usd(t.all.at_most)), ("messages", num(t.all.msgs)), ("duplicates_dropped", num(sc.duplicates)), ("lines", num(sc.lines)),
        ("reader", obj(vec![("threads", num(sc.readers.0 as u64)), ("why", st(&sc.readers.1))])),
        ("stores", stores_json(&sc)),
        ("by_agent", Json::Arr(t.agent.iter().map(|(k, v)| v.json(k, "agent")).collect())),
        ("by_model", Json::Arr(t.model.iter().map(|((ag, m), v)| { let mut o = v.json(m, "model"); if let Json::Obj(x) = &mut o { x.insert(0, ("agent".into(), st(ag))); if v.unpriced_msgs > 0 { x.push(("price".into(), st("NO PRICE"))); } } o }).collect())),
        ("by_day", Json::Arr(t.day.iter().map(|(d, v)| v.json(&date(*d), "day")).collect())),
        ("by_role", Json::Arr(t.role.iter().map(|(r, v)| v.json(r, "role")).collect())),
    ];
    let mut top: Vec<(&(usize, &str), &Sum)> = t.session.iter().collect();
    top.sort_by(|x, y| y.1.usd.partial_cmp(&x.1.usd).unwrap_or(std::cmp::Ordering::Equal));
    j.push(("top_sessions", Json::Arr(top.iter().take(20).map(|((s, r), v)| { let mut o = v.json(&sc.sessions[*s].name, "session"); if let Json::Obj(x) = &mut o { x.push(("role".into(), st(*r))); x.push(("agent".into(), st(&sc.agents[sc.sessions[*s].agent].id))); } o }).collect())));
    j.push(("without_a_price", Json::Arr(unpriced.iter().map(|((ag, m), v)| obj(vec![("agent", st(ag)), ("model", st(m)), ("price", st("NO PRICE")), ("messages", num(v.msgs)), ("input", num(v.tok[0])), ("output", num(v.tok[1])), ("cache_read", num(v.tok[2])), ("cache_write", num(v.tok[3] + v.tok[4]))])).collect())));
    let mut md = format!("# What the sessions cost\n\n{}\n**Total: {}** at list price.\n", header(a, &sc), money(t.all.usd));
    if !unpriced.is_empty() { md += &format!("{} messages have NO PRICE (their tokens are listed below, never counted as $0). Counted at most, the total is {}.\n", unpriced.iter().map(|x| x.1.msgs).sum::<u64>(), money(t.all.at_most)); }
    md += "\n## Per agent\n\n| Agent | Messages | USD |\n|---|--:|--:|\n";
    for (k, v) in &t.agent { md += &format!("| {k} | {} | {} |\n", v.msgs, money(v.usd)); }
    md += "\n## Per model\n\n| Agent | Model | Messages | Tokens | USD |\n|---|---|--:|---|--:|\n";
    for ((ag, m), v) in &t.model { md += &format!("| {ag} | {m} | {} | {} | {} |\n", v.msgs, tokens_text(&v.tok), if v.unpriced_msgs > 0 { format!("NO PRICE ({} messages){}", v.unpriced_msgs, if v.usd > 0.0 { format!(" + {}", money(v.usd)) } else { String::new() }) } else { money(v.usd) }); }
    md += "\n## Per role (counted from the logs)\n\n| Role | Messages | USD |\n|---|--:|--:|\n";
    for (k, v) in &t.role { md += &format!("| {k} | {} | {} |\n", v.msgs, money(v.usd)); }
    md += "\n## Per day\n\n| Day | Messages | USD |\n|---|--:|--:|\n";
    for (k, v) in &t.day { md += &format!("| {} | {} | {} |\n", date(*k), v.msgs, money(v.usd)); }
    md += "\n## The 20 dearest sessions\n\n| Session | Role | Agent | USD |\n|---|---|---|--:|\n";
    for ((s, r), v) in top.iter().take(20) { md += &format!("| {} | {r} | {} | {} |\n", sc.sessions[*s].name, sc.agents[sc.sessions[*s].agent].id, money(v.usd)); }
    md += &stores_md(&sc);
    if a.mixes {
        let (res, actual, actual_linked) = mixes(&sc)?;
        let n = ids.len();
        let linked_sessions = sc.sessions.iter().filter(|s| !s.merged.is_empty()).count();
        let none = sc.sessions.len() - sc.sessions.iter().filter(|s| !s.prs.is_empty()).count();
        let per = |x: f64| if n == 0 { "NOT KNOWN".to_string() } else { money(x / n as f64) };
        md += &format!("\n## The same tokens, other model mixes (Claude Code and Claude Desktop)\n\nMerged pull requests named in the sessions: {n}; sessions that name one: {linked_sessions}; sessions that name no pull request: {none} (their share is NOT KNOWN: it is counted in the total, never in the cost per merged PR).\nCost per merged PR = the cost of the sessions that name a merged PR, divided by those PRs.\n\n| Mix | Total | Per merged PR | Note |\n|---|--:|--:|---|\n| what was used | {} | {} | |\n", money(actual), per(actual_linked));
        let mut mj = vec![obj(vec![("mix", st("actual")), ("usd", usd(actual)), ("usd_per_merged_pr", if n == 0 { st("NOT KNOWN") } else { usd(actual_linked / n as f64) })])];
        for r in &res {
            let note = if r.missing.is_empty() { r.note.clone() } else { format!("NO PRICE for {}: counted as $0 here", r.missing.iter().cloned().collect::<Vec<_>>().join(", ")) };
            md += &format!("| {} | {} | {} | {note} |\n", r.label, money(r.total), per(r.linked));
            mj.push(obj(vec![("mix", st(&r.id)), ("label", st(&r.label)), ("usd", usd(r.total)), ("usd_per_merged_pr", if n == 0 { st("NOT KNOWN") } else { usd(r.linked / n as f64) }),
                ("by_role", obj(r.by_role.iter().map(|(k, v)| (*k, usd(*v))).collect())), ("note", st(note))]));
        }
        j.push(("mixes", Json::Arr(mj)));
        j.push(("merged_prs", num(n as u64)));
        md += "\nA mix re-prices every message at standard speed with the same tokens: a cheaper model may need more turns, so read this as a bound, not a promise.\n";
    }
    let json_text = obj(j).pretty();
    let rows: Vec<Vec<String>> = t.rows.iter().map(|((ag, m, d, s, r), v)| {
        let mut row = vec![ag.clone(), m.clone(), date(*d), sc.sessions[*s].name.clone(), r.to_string(), v.msgs.to_string()];
        row.extend(v.tok.iter().map(u64::to_string));
        row.push(if v.unpriced_msgs > 0 { "NO PRICE".into() } else { format!("{:.4}", v.usd) });
        row.push(if v.unpriced_msgs > 0 { "no price for this model".into() } else { String::new() });
        row
    }).collect();
    write(a, "cost.csv", &csv(&["agent", "model", "day", "session", "role", "messages", "input", "output", "cache_read", "cache_write_5m", "cache_write_1h", "usd", "note"], &rows))?;
    write(a, "cost.json", &json_text)?;
    write(a, "cost.md", &md)?;
    let mut short = format!("{}\nTotal {} for {} messages", header(a, &sc).trim_end(), money(t.all.usd), t.all.msgs);
    if !unpriced.is_empty() { short += &format!(" (at most {} counting models with no price)", money(t.all.at_most)); }
    for (k, v) in &t.agent { short += &format!("\n  {k}: {}", money(v.usd)); }
    for ((_, m), v) in &t.model { short += &format!("\n    {m}: {}", if v.unpriced_msgs > 0 { format!("NO PRICE ({} messages)", v.msgs) } else { money(v.usd) }); }
    for x in sc.stores.iter().filter(|s| s.status.starts_with("not read")) { short += &format!("\n  {}: {}", x.label, x.status); }
    short += &format!("\nwritten: {}\nNEXT: read {}", ["cost.md", "cost.json", "cost.csv"].map(|n| a.out.join(n).display().to_string()).join(", "), a.out.join("cost.md").display());
    Ok(short)
}

// ---------- the model scorecard ----------

#[derive(Default)]
struct Card { msgs: u64, out: u64, calls: u64, blocked: u64, own: u64, worker_msgs: u64, worker_sessions: HashSet<usize> }

pub fn models(a: &Ask) -> Result<String, String> {
    let sc = scan(a)?;
    let mut cards: BTreeMap<(String, String), Card> = BTreeMap::new();
    for m in &sc.msgs {
        let c = cards.entry((m.model.clone(), week_of(m.day))).or_default();
        c.msgs += 1;
        c.out += m.tok[1];
        if m.role == "worker" { c.worker_msgs += 1; c.worker_sessions.insert(m.session); }
    }
    for (id, (model, day)) in &sc.calls {
        let c = cards.entry((model.clone(), week_of(*day))).or_default();
        c.calls += 1;
        match sc.failures.get(id) { Some(true) => c.blocked += 1, Some(false) => c.own += 1, None => {} }
    }
    let merged = merged_all(&sc).len() as u64;
    let days = (a.to - a.from + 1).max(1) as f64;
    let pct = |n: u64, d: u64| if d == 0 { "-".to_string() } else { format!("{:.1}%", n as f64 * 100.0 / d as f64) };
    let per = |n: u64, d: u64| if d == 0 { "-".to_string() } else { format!("{:.0}", n as f64 / d as f64) };
    let mut md = format!("# Model scorecard\n\n{}\nFailures are split: blocked by our own harness (hook, guard, tool router, refusal: the patterns are in blocks.yaml) and the model's own. They are never one mixed error rate.\n\n| Model | Week of | Messages | Output tokens per message | Tool calls | Blocked by our harness | The model's own failures | Turns per worker job |\n|---|---|--:|--:|--:|--:|--:|--:|\n", header(a, &sc));
    let mut rows = Vec::new();
    let mut jr = Vec::new();
    for ((model, week), c) in &cards {
        if c.msgs == 0 && c.calls == 0 { continue; }
        md += &format!("| {model} | {week} | {} | {} | {} | {} ({}) | {} ({}) | {} |\n", c.msgs, per(c.out, c.msgs), c.calls, c.blocked, pct(c.blocked, c.calls), c.own, pct(c.own, c.calls), per(c.worker_msgs, c.worker_sessions.len() as u64));
        rows.push(vec![model.clone(), week.clone(), c.msgs.to_string(), c.out.to_string(), per(c.out, c.msgs), c.calls.to_string(), c.blocked.to_string(), c.own.to_string(), c.worker_msgs.to_string(), c.worker_sessions.len().to_string()]);
        jr.push(obj(vec![("model", st(model)), ("week", st(week)), ("messages", num(c.msgs)), ("output_tokens", num(c.out)), ("tool_calls", num(c.calls)), ("blocked_by_harness", num(c.blocked)),
            ("own_failures", num(c.own)), ("worker_messages", num(c.worker_msgs)), ("worker_sessions", num(c.worker_sessions.len() as u64))]));
    }
    let not_known = ["broken promises: counted by `fk relapse` (the scan), not by this table", "cost per merged PR: `fk cost.mixes` (needs the sessions to name the PR)"];
    md += &format!("\nMerged pull requests named in the sessions: {merged}, {:.1} a day over the window.\n\nNOT KNOWN here: {}\n", merged as f64 / days, not_known.join("; "));
    md += &stores_md(&sc);
    let j = obj(vec![("schema", st("gorilla-audit/models/1")), ("from", st(date(a.from))), ("to", st(date(a.to))), ("cards", Json::Arr(jr)),
        ("merged_prs", num(merged)), ("merges_per_day", usd(merged as f64 / days)), ("not_known", Json::Arr(not_known.iter().map(|x| st(*x)).collect())), ("stores", stores_json(&sc))]);
    write(a, "models.csv", &csv(&["model", "week", "messages", "output_tokens", "output_per_message", "tool_calls", "blocked_by_harness", "own_failures", "worker_messages", "worker_sessions"], &rows))?;
    write(a, "models.json", &j.pretty())?;
    write(a, "models.md", &md)?;
    Ok(format!("{} model-weeks written\nNEXT: read {}", cards.len(), a.out.join("models.md").display()))
}

// ---------- keeping the logs ----------

/// Copies every session file of every readable store into `dest` (never deletes), so the evidence outlives an agent's own cleanup.
pub fn archive(a: &Ask, dest: &Path) -> Result<String, String> {
    let agents = load_adapters(a.adapters.as_deref())?;
    let (mut copied, mut same, mut failed) = (0u64, 0u64, Vec::new());
    for ad in &agents {
        for (ri, r) in ad.roots.iter().enumerate() {
            let root = expand(r, a);
            let mut files = Vec::new();
            collect(&root, ad.depth, &ad.exts, &mut files);
            for f in files {
                let rel = f.path.strip_prefix(&root).unwrap_or(&f.path);
                let to = dest.join(&ad.id).join(ri.to_string()).join(rel);
                if fs::metadata(&to).is_ok_and(|m| m.len() >= f.size) { same += 1; continue; }
                let r = to.parent().map_or(Ok(()), fs::create_dir_all).and_then(|()| fs::copy(&f.path, &to).map(|_| ()));
                match r { Ok(()) => copied += 1, Err(e) => failed.push(format!("{}: {e}", f.path.display())) }
            }
        }
    }
    let mut s = format!("{copied} files copied, {same} already kept, {} not copied\n", failed.len());
    for x in failed.iter().take(20) { s += &format!("not copied: {x}\n"); }
    Ok(s + &format!("NEXT: the logs are in {}", dest.display()))
}

// ---------- tests ----------

#[cfg(test)]
mod tests {
    use super::*;

    const PRICES: &str = r#"{"suffixes_stripped":["-low"],"providers":{"anthropic":{"models":{
      "m-big":[{"input":10,"output":50,"cache_read":1,"cache_write_5m":12,"cache_write_1h":20,"fast":{"input":20,"output":100}}],
      "m-small":[{"input":1,"output":5,"cache_read":0.1,"cache_write_5m":1.25,"cache_write_1h":2,"over":{"prompt_tokens":1000,"input":2,"output":10}}]}}}}"#;
    const MIXES_TEST: &str = "mixes:\n  t:\n    label: x\n    orchestrator: m-big\n    worker: m-small\n    helper: m-small\n";

    fn line(id: &str, req: &str, model: &str, input: u64, output: u64, ts: &str) -> String {
        format!("{{\"type\":\"assistant\",\"timestamp\":\"{ts}\",\"cwd\":\"C:/p\",\"requestId\":\"{req}\",\"message\":{{\"id\":\"{id}\",\"model\":\"{model}\",\"usage\":{{\"input_tokens\":{input},\"output_tokens\":{output},\"cache_read_input_tokens\":0,\"cache_creation_input_tokens\":0}},\"content\":[]}}}}\n")
    }

    fn fixture(name: &str) -> (PathBuf, Ask) {
        let home = std::env::temp_dir().join(format!("ga-cost-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&home);
        let proj = home.join(".claude/projects/p");
        fs::create_dir_all(proj.join("s1/subagents")).unwrap();
        // the same message in two files and a streamed repeat with a smaller count: counted once, the largest count wins
        fs::write(proj.join("s1.jsonl"), line("a", "r1", "m-big", 1_000_000, 100_000, "2026-12-10T10:00:00Z") + &line("a", "r1", "m-big", 1_000_000, 50_000, "2026-12-10T10:00:01Z")
            + &line("b", "r2", "m-small", 500, 100, "2026-12-11T10:00:00Z") + &line("old", "r9", "m-big", 1, 1, "2026-11-01T10:00:00Z")).unwrap();
        fs::write(proj.join("s2.jsonl"), line("a", "r1", "m-big", 1_000_000, 100_000, "2026-12-10T10:00:00Z") + &line("c", "r3", "no-such-model", 7, 3, "2026-12-12T10:00:00Z")).unwrap();
        fs::write(proj.join("s1/subagents/agent-x.jsonl"), line("h", "r4", "m-small", 2_000, 100, "2026-12-12T11:00:00Z")).unwrap();
        let prices = home.join("prices.json");
        fs::write(&prices, PRICES).unwrap();
        let ask = Ask { out: home.join("out"), from: relapse::secs("2026-12-10T00:00:00Z") / 86400, to: relapse::secs("2026-12-20T00:00:00Z") / 86400, prices: Some(prices),
            adapters: None, home: Some(home.clone()), mixes: true, jobs: Some(1) };
        (home, ask)
    }

    fn store<'a>(s: &'a Scan, id: &str) -> &'a Store { s.stores.iter().find(|x| x.id == id).unwrap() }

    #[test]
    fn a_message_in_two_files_is_counted_once_and_the_largest_count_wins() {
        let (home, ask) = fixture("dup");
        let sc = scan(&ask).unwrap();
        assert_eq!(sc.msgs.len(), 4, "a, b, c, h (the old one is outside the window)");
        assert!(sc.duplicates >= 2);
        let big = sc.msgs.iter().find(|m| m.model == "m-big").unwrap();
        assert_eq!(big.tok[1], 100_000);
        let t = totals(&sc);
        // m-big: 1e6 in * 10 + 1e5 out * 50 = 10 + 5 = $15; m-small b: 500*1 + 100*5 = $0.001; h over 1000 prompt tokens: 2000*2 + 100*10 = $0.005
        assert!((t.all.usd - 15.006).abs() < 1e-9, "{}", t.all.usd);
        let _ = fs::remove_dir_all(home);
    }

    #[test]
    fn a_model_with_no_price_shows_no_price_and_never_zero_dollars() {
        let (home, ask) = fixture("noprice");
        let out = cost(&ask).unwrap();
        assert!(out.contains("no-such-model: NO PRICE (1 messages)"), "{out}");
        let csv = fs::read_to_string(ask.out.join("cost.csv")).unwrap();
        assert!(csv.starts_with('\u{feff}') && csv.contains("no-such-model,2026-12-12") && csv.contains("NO PRICE"));
        let json = fs::read_to_string(ask.out.join("cost.json")).unwrap();
        assert!(json.contains("\"without_a_price\"") && json.contains("NO PRICE"));
        let _ = fs::remove_dir_all(home);
    }

    #[test]
    fn a_message_with_no_price_counts_at_the_dearest_row_of_the_table() {
        let (home, ask) = fixture("atmost");
        let sc = scan(&ask).unwrap();
        let t = totals(&sc);
        // no-such-model: 7 in, 3 out at m-big (output 50, input 10) = 220 per million
        assert!((t.all.at_most - t.all.usd - 220.0 / 1e6).abs() < 1e-12, "{} {}", t.all.at_most, t.all.usd);
        let _ = fs::remove_dir_all(home);
    }

    #[test]
    fn roles_are_counted_from_where_the_log_lives() {
        let (home, ask) = fixture("roles");
        let sc = scan(&ask).unwrap();
        let t = totals(&sc);
        assert_eq!(t.role.get("helper").map(|s| s.msgs), Some(1));
        assert_eq!(t.role.get("orchestrator").map(|s| s.msgs), Some(3));
        assert_eq!(sc.sessions.iter().filter(|s| s.name == "s1").count(), 1, "the helper log belongs to its session");
        let _ = fs::remove_dir_all(home);
    }

    #[test]
    fn a_store_that_cannot_be_read_is_named_in_the_output() {
        let (home, ask) = fixture("stores");
        fs::create_dir_all(home.join(".kiro/sessions")).unwrap();
        fs::write(home.join(".kiro/sessions/x.json"), "{}").unwrap();
        let sc = scan(&ask).unwrap();
        assert!(store(&sc, "kiro").status.starts_with("not read: "), "{}", store(&sc, "kiro").status);
        assert_eq!(store(&sc, "cursor").status, "not on this machine");
        assert_eq!(store(&sc, "claude-code").status, "read");
        let out = cost(&ask).unwrap();
        assert!(out.contains("Kiro: not read: "), "{out}");
        assert!(fs::read_to_string(ask.out.join("cost.md")).unwrap().contains("not read: "));
        let _ = fs::remove_dir_all(home);
    }

    #[test]
    fn a_mix_reprices_each_role_with_the_roles_model() {
        let (home, ask) = fixture("mix");
        let sc = scan(&ask).unwrap();
        let _ = MIXES_TEST;
        // the real mixes.yaml names real models the fixture does not price: they are named, never priced as $0 silently
        let (res, _, _) = mixes(&sc).unwrap();
        assert!(res.iter().any(|r| r.id == "claude-opus-5-5-alone" && !r.missing.is_empty()));
        // with the fixture's own mix: orchestrator m-big, helper m-small
        let y = yaml::parse(MIXES_TEST).unwrap();
        assert_eq!(y.at("mixes.t.worker").s(), "m-small");
        let helper = sc.msgs.iter().find(|m| m.role == "helper").unwrap();
        let as_big = price_of(&sc.prices, "m-big", &helper.tok, false, helper.day).unwrap();
        let as_small = price_of(&sc.prices, &helper.model, &helper.tok, false, helper.day).unwrap();
        assert!(as_big > as_small * 4.0, "{as_big} {as_small}");
        let _ = fs::remove_dir_all(home);
    }

    #[test]
    fn the_over_tier_and_fast_mode_use_the_tables_numbers() {
        let p = json::parse(PRICES).unwrap();
        assert!((price_of(&p, "m-small", &[2000, 100, 0, 0, 0], false, 0).unwrap() - 0.005).abs() < 1e-12);
        assert!((price_of(&p, "m-small", &[500, 100, 0, 0, 0], false, 0).unwrap() - 0.001).abs() < 1e-12);
        assert!((price_of(&p, "m-big", &[1_000_000, 0, 0, 0, 0], true, 0).unwrap() - 20.0).abs() < 1e-9);
        assert!(price_of(&p, "m-small", &[1, 1, 0, 0, 0], true, 0).is_none(), "no fast price: not priced");
        assert!(price_of(&p, "m-big-low", &[1_000_000, 0, 0, 0, 0], false, 0).is_some(), "an effort suffix is priced as the public model");
        assert!(price_of(&p, "nope", &[1, 1, 0, 0, 0], false, 0).is_none());
    }

    #[test]
    fn a_dated_price_and_a_missing_cache_write_price_follow_the_tables_rules() {
        let p = json::parse(r#"{"providers":{"x":{"models":{"g":[{"to":"2027-01-11","input":1,"output":2,"cache_read":0.5},{"from":"2027-01-12","input":10,"output":20,"cache_read":5}]}}}}"#).unwrap();
        let day = |d: &str| relapse::secs(&format!("{d}T00:00:00Z")) / 86400;
        assert!((price_of(&p, "g", &[1_000_000, 0, 0, 1_000_000, 0], false, day("2026-12-20")).unwrap() - 2.0).abs() < 1e-9, "old price; the cache write costs as input");
        assert!((price_of(&p, "g", &[1_000_000, 0, 0, 0, 0], false, day("2027-02-01")).unwrap() - 10.0).abs() < 1e-9, "the later price");
    }

    #[test]
    fn every_block_pattern_catches_its_own_example_and_nothing_else_does() {
        let b = Blocks::parse(BLOCKS).unwrap();
        for (id, _, example) in &b.items {
            assert_eq!(b.classify(example), Some(id.as_str()), "pattern {id} misses its example");
        }
        assert_eq!(b.classify("FileNotFoundError: no such file"), None);
        assert_eq!(b.classify("Exit code 1\nassert 2 == 3"), None);
    }

    #[test]
    fn the_scorecard_splits_harness_blocks_from_the_models_own_failures() {
        let home = std::env::temp_dir().join(format!("ga-cost-card-{}", std::process::id()));
        let _ = fs::remove_dir_all(&home);
        let proj = home.join(".claude/projects/p");
        fs::create_dir_all(&proj).unwrap();
        let call = |i: &str| format!("{{\"type\":\"assistant\",\"timestamp\":\"2026-12-10T10:00:00Z\",\"message\":{{\"id\":\"m{i}\",\"model\":\"m-big\",\"usage\":{{\"input_tokens\":1,\"output_tokens\":1}},\"content\":[{{\"type\":\"tool_use\",\"id\":\"t{i}\",\"name\":\"Bash\"}}]}}}}\n");
        let result = |i: &str, text: &str| format!("{{\"type\":\"user\",\"timestamp\":\"2026-12-10T10:00:01Z\",\"message\":{{\"content\":[{{\"type\":\"tool_result\",\"tool_use_id\":\"t{i}\",\"is_error\":true,\"content\":\"{text}\"}}]}}}}\n");
        fs::write(proj.join("s.jsonl"), call("1") + &call("2") + &call("3") + &result("1", "PreToolUse:Bash hook blocking error") + &result("2", "No such file") ).unwrap();
        fs::write(home.join("prices.json"), PRICES).unwrap();
        let ask = Ask { out: home.join("out"), from: relapse::secs("2026-12-10T00:00:00Z") / 86400, to: relapse::secs("2026-12-10T00:00:00Z") / 86400, prices: Some(home.join("prices.json")),
            adapters: None, home: Some(home.clone()), mixes: false, jobs: Some(1) };
        models(&ask).unwrap();
        let j = json::parse(&fs::read_to_string(ask.out.join("models.json")).unwrap()).unwrap();
        let c = &j.get("cards").arr()[0];
        assert_eq!((c.get("tool_calls").num(), c.get("blocked_by_harness").num(), c.get("own_failures").num()), (Some(3.0), Some(1.0), Some(1.0)));
        assert!(fs::read_to_string(ask.out.join("models.md")).unwrap().contains("NOT KNOWN here"));
        let _ = fs::remove_dir_all(home);
    }

    #[test]
    fn a_new_agent_is_one_new_file_and_a_bad_adapter_is_named() {
        let (home, mut ask) = fixture("adapters");
        let dir = home.join("my-adapters");
        fs::create_dir_all(&dir).unwrap();
        fs::write(dir.join("a.yaml"), "agent: tiny\nlabel: Tiny\nfamily: other\nformat: jsonl\nroots:\n  windows: [\"~/tiny\"]\n  linux: [\"~/tiny\"]\n  macos: [\"~/tiny\"]\next: [jsonl]\ndepth: 1\nread:\n  time: at\n  model: m\n  id: id\n  input: i\n  output: o\n").unwrap();
        fs::create_dir_all(home.join("tiny")).unwrap();
        fs::write(home.join("tiny/x.jsonl"), "{\"at\":\"2026-12-10T10:00:00Z\",\"m\":\"m-small\",\"id\":\"1\",\"i\":10,\"o\":20}\n").unwrap();
        ask.adapters = Some(dir.clone());
        let sc = scan(&ask).unwrap();
        assert_eq!((sc.msgs.len(), sc.msgs[0].tok[1]), (1, 20));
        fs::write(dir.join("b.yaml"), "agent: broken\nformat: jsonl\n").unwrap();
        let e = load_adapters(Some(&dir)).err().unwrap();
        assert!(e.contains("b.yaml") && e.contains("read.input"), "{e}");
        let _ = fs::remove_dir_all(home);
    }

    #[test]
    fn codex_running_totals_become_one_message_each() {
        let (home, ask) = fixture("codex");
        let d = home.join(".codex/sessions/2026/12/10");
        fs::create_dir_all(&d).unwrap();
        let tc = |ts: &str, i: u64, c: u64, o: u64| format!("{{\"timestamp\":\"{ts}\",\"type\":\"event_msg\",\"payload\":{{\"type\":\"token_count\",\"info\":{{\"total_token_usage\":{{\"input_tokens\":{i},\"cached_input_tokens\":{c},\"output_tokens\":{o}}}}}}}}}\n");
        fs::write(d.join("r.jsonl"), "{\"timestamp\":\"2026-12-10T09:00:00Z\",\"type\":\"turn_context\",\"payload\":{\"model\":\"m-small\"}}\n".to_string()
            + &tc("2026-12-10T09:01:00Z", 100, 40, 10) + &tc("2026-12-10T09:02:00Z", 250, 100, 30)).unwrap();
        let sc = scan(&ask).unwrap();
        let codex: Vec<&Msg> = sc.msgs.iter().filter(|m| sc.agents[m.agent].id == "codex").collect();
        assert_eq!(codex.len(), 2);
        assert_eq!((codex[0].tok[0], codex[0].tok[2], codex[0].tok[1]), (60, 40, 10), "input without the cached part");
        assert_eq!((codex[1].tok[0], codex[1].tok[2], codex[1].tok[1]), (90, 60, 20), "the difference from the first");
        let _ = fs::remove_dir_all(home);
    }

    #[test]
    fn the_archive_keeps_a_copy_and_copies_only_what_is_new_or_longer() {
        let (home, ask) = fixture("archive");
        let dest = home.join("kept");
        let first = archive(&ask, &dest).unwrap();
        assert!(first.contains("3 files copied"), "{first}");
        let again = archive(&ask, &dest).unwrap();
        assert!(again.contains("0 files copied, 3 already kept"), "{again}");
        let _ = fs::remove_dir_all(home);
    }

    #[test]
    fn csv_cells_cannot_start_a_formula() {
        assert_eq!(cell("=SUM(A1)"), "'=SUM(A1)");
        assert_eq!(cell("a,b"), "\"a,b\"");
        assert_eq!(week_of(relapse::secs("2026-12-21T00:00:00Z") / 86400), "2026-12-21");
        assert_eq!(week_of(relapse::secs("2026-12-20T00:00:00Z") / 86400), "2026-12-14");
    }
}
