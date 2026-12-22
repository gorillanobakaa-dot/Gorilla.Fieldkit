//! G17.29 wave 5 round 3, `harvest discover`: the walk of fieldkit/harvest/discover.py in Rust, std only. It finds the
//! stores coding agents leave (SQLite header, .jsonl, .jsonl.zst, .pb, .db-wal, LevelDB folders, whatever an agent YAML
//! claims), never follows links, never opens a secret file, and PRINTS the answer. It writes nothing: keeping
//! discovery.json (discover.save / run) stays in `fieldkit harvest discover`. The agent YAML files are the Python
//! package's own (embedded at build time); `--agents DIR` reads another folder.

use std::collections::{BTreeMap, BTreeSet, HashSet};
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};

use crate::json::{self, Json};

pub const HELP2: &str = "  harvest discover [--home DIR] [--root DIR]... [--agents DIR] [--previous FILE] [--local FILE]   every agent store on this computer (JSON), nothing written\n\
  harvest state-dir [--root DIR]                    the folder where `fieldkit harvest discover` keeps discovery.json\n";

const EMBED: &[(&str, &str)] = &[
    ("agy", include_str!("../../../fieldkit/harvest/agents/agy.yaml")),
    ("antigravity", include_str!("../../../fieldkit/harvest/agents/antigravity.yaml")),
    ("bob", include_str!("../../../fieldkit/harvest/agents/bob.yaml")),
    ("claude", include_str!("../../../fieldkit/harvest/agents/claude.yaml")),
    ("codex", include_str!("../../../fieldkit/harvest/agents/codex.yaml")),
    ("copilot", include_str!("../../../fieldkit/harvest/agents/copilot.yaml")),
    ("fieldkit", include_str!("../../../fieldkit/harvest/agents/fieldkit.yaml")),
    ("gemini", include_str!("../../../fieldkit/harvest/agents/gemini.yaml")),
    ("gorilla-opencode", include_str!("../../../fieldkit/harvest/agents/gorilla-opencode.yaml")),
    ("kiro", include_str!("../../../fieldkit/harvest/agents/kiro.yaml")),
    ("opencode", include_str!("../../../fieldkit/harvest/agents/opencode.yaml")),
    ("qwen", include_str!("../../../fieldkit/harvest/agents/qwen.yaml")),
];

const SKIP_DIRS: &[&str] = &["node_modules", ".git", "__pycache__", "cache", "code cache", "gpucache", "blob_storage",
    "site-packages", ".venv", "venv", "$recycle.bin", "windowsapps", "go-build"];
const SECRET_DIRS: &[&str] = &["local storage", "network", "session storage", "cookies", "identities", "keychain", ".ssh", ".gnupg"];
const HINTS: &[&str] = &["brain", "scratch", "sessions", "conversations", "projects", "tmp"];
const SQLITE_EXT: &[&str] = &[".db", ".sqlite", ".sqlite3", ".vscdb"];
const CLOUD: u32 = 0x0040_0000 | 0x0004_0000;
const REPARSE: u32 = 0x400;

// ---------- the glob words, as agents.py ----------

fn nt() -> bool { cfg!(windows) }
fn kind() -> &'static str { if cfg!(windows) { "windows" } else if cfg!(target_os = "macos") { "macos" } else { "linux" } }
fn posix(p: &str) -> String { p.replace('\\', "/").trim_end_matches('/').to_string() }
fn env(k: &str) -> Option<String> { std::env::var(k).ok().filter(|v| !v.is_empty()) }

/// agents.places(home): `home` given -> nothing from the environment.
fn places(home: Option<&str>) -> BTreeMap<&'static str, String> {
    let real = home.is_none();
    let h = home.map(String::from).or_else(|| env("USERPROFILE").filter(|_| nt()).or_else(|| env("HOME"))).unwrap_or_default();
    let e = |n: &str| if real { env(n) } else { None };
    let (appdata, local, temp, scratch);
    if kind() == "windows" {
        appdata = e("APPDATA").unwrap_or(format!("{h}/AppData/Roaming"));
        local = e("LOCALAPPDATA").unwrap_or(format!("{h}/AppData/Local"));
        temp = e("TEMP").unwrap_or(format!("{local}/Temp"));
        scratch = if real { "C:/fk-scratch".to_string() } else { format!("{h}/fk-scratch") };
    } else {
        let sub = if kind() == "macos" { "Library/Application Support" } else { ".config" };
        appdata = e("XDG_CONFIG_HOME").unwrap_or(format!("{h}/{sub}"));
        local = e("XDG_DATA_HOME").unwrap_or(format!("{h}/.local/share"));
        temp = if real { env("TMPDIR").or_else(|| env("TEMP")).or_else(|| env("TMP")).unwrap_or("/tmp".into()) } else { format!("{h}/tmp") };
        scratch = format!("{h}/.cache/fieldkit-scratch");
    }
    let xdg = e("XDG_DATA_HOME").unwrap_or(format!("{h}/.local/share"));
    let mut m = BTreeMap::new();
    for (k, v) in [("home", h), ("appdata", appdata), ("localappdata", local), ("temp", temp), ("xdg_data", xdg), ("fk_scratch", scratch)] {
        m.insert(k, posix(&v));
    }
    m
}

fn expand(glob: &str, t: &BTreeMap<&'static str, String>) -> String {
    let mut out = String::new();
    let cs: Vec<char> = glob.chars().collect();
    let mut i = 0;
    while i < cs.len() {
        if cs[i] == '{' {
            if let Some(j) = cs[i + 1..].iter().position(|&c| c == '}') {
                let w: String = cs[i + 1..i + 1 + j].iter().collect();
                if !w.is_empty() && w.chars().all(|c| c.is_alphanumeric() || c == '_') {
                    out.push_str(t.get(w.as_str()).map(String::as_str).unwrap_or(""));
                    i += j + 2;
                    continue;
                }
            }
        }
        out.push(cs[i]);
        i += 1;
    }
    out
}

// ---------- agents.regex(): a glob as a matcher over a posix path ----------

#[derive(Clone, Debug, PartialEq)]
enum Tok { Deep, Any, Star, One, Lit(char) }

struct Glob { toks: Vec<Tok> }

fn fold(c: char) -> char { if nt() { c.to_lowercase().next().unwrap_or(c) } else { c } }

impl Glob {
    fn new(g: &str) -> Glob {
        let cs: Vec<char> = g.chars().collect();
        let (mut toks, mut i) = (vec![], 0);
        while i < cs.len() {
            if cs[i] == '*' && cs.get(i + 1) == Some(&'*') && cs.get(i + 2) == Some(&'/') { toks.push(Tok::Deep); i += 3; }
            else if cs[i] == '*' && cs.get(i + 1) == Some(&'*') { toks.push(Tok::Any); i += 2; }
            else if cs[i] == '*' { toks.push(Tok::Star); i += 1; }
            else if cs[i] == '?' { toks.push(Tok::One); i += 1; }
            else { toks.push(Tok::Lit(fold(cs[i]))); i += 1; }
        }
        Glob { toks }
    }
    /// re.match(path): anchored at both ends (the pattern ends with \Z).
    fn matches(&self, path: &str) -> bool {
        let p: Vec<char> = path.chars().collect();
        let mut memo = HashSet::new();
        self.go(0, &p, 0, &mut memo)
    }
    fn go(&self, t: usize, p: &[char], i: usize, memo: &mut HashSet<(usize, usize)>) -> bool {
        if !memo.insert((t, i)) { return false; }                 // this state already failed
        if t == self.toks.len() { return i == p.len(); }
        match &self.toks[t] {
            Tok::Lit(c) => i < p.len() && fold(p[i]) == *c && self.go(t + 1, p, i + 1, memo),
            Tok::One => i < p.len() && p[i] != '/' && self.go(t + 1, p, i + 1, memo),
            Tok::Star => { let mut j = i; loop { if self.go(t + 1, p, j, memo) { return true; } if j < p.len() && p[j] != '/' { j += 1; } else { return false; } } }
            Tok::Any => (i..=p.len()).any(|j| self.go(t + 1, p, j, memo)),
            // (?:.*/)?  none, or anything ending in a slash
            Tok::Deep => {
                if self.go(t + 1, p, i, memo) { return true; }
                (i..p.len()).any(|j| p[j] == '/' && self.go(t + 1, p, j + 1, memo))
            }
        }
    }
}

/// agents.fixed_base(): the deepest folder of an expanded glob that has no wildcard.
fn fixed_base(g: &str) -> String {
    let head = g.split(|c| c == '*' || c == '?').next().unwrap_or("");
    match head.rfind('/') { Some(i) => head[..i].to_string(), None => head.to_string() }
}

struct Store { agent: String, format: String, kind: String, glob: Glob, base: String, base_key: String, tail: String }

fn key(p: &str) -> String { if nt() { p.to_lowercase() } else { p.to_string() } }
fn normcase(p: &str) -> String { if nt() { p.to_lowercase().replace('/', "\\") } else { p.to_string() } }

/// One agent file: `id:`, `stores:` of `- {format: F, kind: K, glob: "G", only: windows}` lines, `deny:` of quoted globs.
/// (agents.load() reads full YAML; these files use only this shape, and anything else is an error that names the file.)
fn parse_agent(name: &str, text: &str) -> Result<Json, (u8, String)> {
    let bad = |m: &str| (1u8, format!("{name}: {m}"));
    let (mut id, mut stores, mut deny, mut sect) = (String::new(), vec![], vec![], "");
    for raw in text.lines() {
        let l = raw.trim_end();
        if l.trim().is_empty() || l.trim_start().starts_with('#') { continue; }
        if let Some(v) = l.strip_prefix("id:") { id = v.trim().trim_matches('"').to_string(); sect = ""; }
        else if l.starts_with("name:") { sect = ""; }
        else if l.starts_with("stores:") { sect = "stores"; }
        else if l.starts_with("deny:") { sect = "deny"; }
        else if let Some(v) = l.trim_start().strip_prefix("- ") {
            let v = v.trim();
            if sect == "deny" { deny.push(Json::Str(v.trim_matches('"').to_string())); }
            else if sect == "stores" && v.starts_with('{') && v.ends_with('}') {
                let (mut kv, mut cur, mut inq) = (vec![], String::new(), false);
                for c in v[1..v.len() - 1].chars() {
                    if c == '"' { inq = !inq; }
                    if c == ',' && !inq { kv.push(std::mem::take(&mut cur)); } else { cur.push(c); }
                }
                kv.push(cur);
                let mut o = vec![];
                for p in kv { let (k, x) = p.split_once(':').ok_or_else(|| bad("a store line needs key: value"))?; o.push((k.trim().to_string(), Json::Str(x.trim().trim_matches('"').to_string()))); }
                stores.push(Json::Obj(o));
            } else { return Err(bad("a list line it cannot read")); }
        } else { return Err(bad("a line it cannot read")); }
    }
    if id.is_empty() || stores.is_empty() { return Err(bad("needs id and stores")); }
    Ok(Json::Obj(vec![("id".into(), Json::Str(id)), ("stores".into(), Json::Arr(stores)), ("deny".into(), Json::Arr(deny))]))
}

fn load_agents(dir: Option<&str>) -> Result<Vec<Json>, (u8, String)> {
    let mut texts: Vec<(String, String)> = vec![];
    match dir {
        Some(d) => {
            let mut fs_: Vec<PathBuf> = fs::read_dir(d).map_err(|e| (1, format!("{d}: {e}")))?.filter_map(|e| e.ok()).map(|e| e.path())
                .filter(|p| p.extension().map(|x| x == "yaml").unwrap_or(false)).collect();
            fs_.sort();
            for f in fs_ { texts.push((f.display().to_string(), fs::read_to_string(&f).unwrap_or_default())); }
        }
        None => for (n, t) in EMBED { texts.push((n.to_string(), t.to_string())); },
    }
    texts.iter().map(|(n, t)| parse_agent(n, t)).collect()
}

fn compile(agents: &[Json], home: Option<&str>) -> (Vec<Store>, Vec<Glob>) {
    let t = places(home);
    let (mut stores, mut deny) = (vec![], vec![]);
    for a in agents {
        for s in a.get("stores").arr() {
            if let Some(o) = s.get("only").str() { if !o.is_empty() && o != kind() { continue; } }
            let raw = s.get("glob").s();
            let g = expand(raw, &t);
            let base = fixed_base(&g);
            // discover.index(): the literal text after the last wildcard of the UNEXPANDED glob, and after its last "}"
            let after = raw.rsplit(|c| c == '*' || c == '?').next().unwrap_or("");
            let tail = after.rsplit('}').next().unwrap_or("").to_string();
            stores.push(Store { agent: a.get("id").s().to_string(), format: s.get("format").s().to_string(),
                kind: if s.get("kind").is_null() { "unknown".into() } else { s.get("kind").s().to_string() },
                glob: Glob::new(&g), base_key: key(&format!("{base}/")), base, tail: key(&tail) });
        }
        for g in a.get("deny").arr() { deny.push(Glob::new(&expand(g.s(), &t))); }
    }
    (stores, deny)
}

// ---------- the walk ----------

fn skip_dir(name: &str, path: &str) -> bool {
    let low = name.to_lowercase();
    SKIP_DIRS.contains(&low.as_str()) || SECRET_DIRS.contains(&low.as_str()) || low.starts_with("onedrive") || path.ends_with("/state/harvest")
}

/// discover.is_secret(): the name looks like credentials, keys or login data.
fn is_secret(name: &str) -> bool {
    let low = name.to_lowercase();
    let words = ["auth", "oauth", "token", "tokens", "credential", "credentials", "secret", "secrets", "cookie", "cookies", "password", "passwords", "account", "accounts"];
    let cs: Vec<char> = low.chars().collect();
    let sep = |c: char| c == '.' || c == '_' || c == '-';
    for w in words {
        let wl = w.chars().count();
        let mut i = 0;
        while i + wl <= cs.len() {
            if cs[i..i + wl].iter().collect::<String>() == w && (i == 0 || sep(cs[i - 1])) && (i + wl == cs.len() || sep(cs[i + wl])) { return true; }
            i += 1;
        }
    }
    if low == ".env" || low.starts_with(".env.") { return true; }
    for e in [".key", ".pem", ".pfx", ".p12", ".kdbx"] { if low.ends_with(e) { return true; } }
    low.starts_with("id_rsa") || low.starts_with("id_ed25519") || low.starts_with("login data")
}

fn marked(name: &str) -> bool {
    let l = name.to_lowercase();
    [".jsonl", ".jsonl.zst", ".pb", ".pbtxt", ".db-wal", ".sqlite-wal", ".db", ".sqlite", ".sqlite3", ".vscdb"].iter().any(|e| l.ends_with(e))
}

fn head(p: &str, n: usize) -> Vec<u8> {
    let mut b = vec![0u8; n];
    match fs::File::open(p).and_then(|mut f| { let k = f.read(&mut b)?; b.truncate(k); Ok(()) }) { Ok(_) => b, Err(_) => vec![] }
}

fn under_hint(path: &str) -> bool {
    let parts: Vec<&str> = path.split('/').collect();
    parts[..parts.len().saturating_sub(1)].iter().any(|p| HINTS.contains(p))
}

fn marker(path: &str) -> &'static str {
    let low = path.to_lowercase();
    if low.ends_with(".jsonl.zst") { return if head(path, 4) == [0x28, 0xb5, 0x2f, 0xfd] { "jsonl.zst" } else { "" }; }
    if low.ends_with(".jsonl") { return "jsonl"; }
    if low.ends_with(".pb") || low.ends_with(".pbtxt") { return "protobuf"; }
    if low.ends_with(".db-wal") || low.ends_with(".sqlite-wal") { return "sqlite-wal"; }
    let last = low.rsplit('/').next().unwrap_or("");
    if SQLITE_EXT.iter().any(|e| low.ends_with(e)) || (!last.contains('.') && under_hint(&low)) {
        return if head(path, 16) == b"SQLite format 3\0" { "sqlite" } else { "" };
    }
    ""
}

type FileRow = (String, u64, i128);

#[cfg(windows)]
fn attrs(m: &fs::Metadata) -> u32 { use std::os::windows::fs::MetadataExt; m.file_attributes() }
#[cfg(not(windows))]
fn attrs(_: &fs::Metadata) -> u32 { 0 }

/// discover.scan_dir(): (subfolders, files, is a LevelDB store). Errors leave it empty.
fn scan_dir(path: &str) -> (Vec<String>, Vec<FileRow>, bool) {
    let (mut dirs, mut files, mut names) = (vec![], vec![], BTreeSet::new());
    let Ok(rd) = fs::read_dir(path) else { return (vec![], vec![], false) };
    for e in rd.flatten() {
        let Ok(ft) = e.file_type() else { continue };
        let Ok(name) = e.file_name().into_string() else { continue };
        let Ok(m) = fs::symlink_metadata(e.path()) else { continue };
        if ft.is_symlink() || attrs(&m) & REPARSE != 0 { continue; }
        let full = format!("{path}/{name}");
        if ft.is_dir() { if !skip_dir(&name, &full) { dirs.push(full); } continue; }
        if !ft.is_file() || attrs(&m) & CLOUD != 0 { continue; }
        let ns = m.modified().ok().map(|t| match t.duration_since(std::time::UNIX_EPOCH) { Ok(d) => d.as_nanos() as i128, Err(e) => -(e.duration().as_nanos() as i128) }).unwrap_or(0);
        names.insert(name.clone());
        files.push((full, m.len(), ns));
    }
    let ldb = names.contains("CURRENT") && names.iter().any(|n| n.starts_with("MANIFEST-"));
    (dirs, files, ldb)
}

fn outermost(roots: &[String]) -> Vec<String> {
    let mut norm: Vec<String> = roots.iter().filter(|r| !r.is_empty() && Path::new(r.as_str()).is_dir()).map(|r| posix(r)).collect::<BTreeSet<_>>().into_iter().collect();
    norm.sort_by_key(|r| r.chars().count());
    let mut kept: Vec<String> = vec![];
    for r in norm {
        let nr = normcase(&r);
        let sep = if nt() { "\\" } else { "/" };
        if !kept.iter().any(|k| { let nk = normcase(k); nr.starts_with(&format!("{nk}{sep}")) || nr == nk }) { kept.push(r); }
    }
    kept
}

fn expandvars(s: &str) -> String {
    let mut out = String::new();
    let cs: Vec<char> = s.chars().collect();
    let mut i = 0;
    while i < cs.len() {
        let c = cs[i];
        if c == '$' && i + 1 < cs.len() {
            let (name, adv) = if cs[i + 1] == '{' {
                match cs[i + 2..].iter().position(|&x| x == '}') { Some(j) => (cs[i + 2..i + 2 + j].iter().collect::<String>(), j + 3), None => (String::new(), 0) }
            } else {
                let n: String = cs[i + 1..].iter().take_while(|x| x.is_alphanumeric() || **x == '_').collect();
                let l = n.chars().count();
                (n, l + 1)
            };
            if adv > 0 && !name.is_empty() { if let Some(v) = std::env::var(&name).ok() { out.push_str(&v); i += adv; continue; } }
        } else if c == '%' && nt() {
            if let Some(j) = cs[i + 1..].iter().position(|&x| x == '%') {
                let name: String = cs[i + 1..i + 1 + j].iter().collect();
                if let Ok(v) = std::env::var(&name) { out.push_str(&v); i += j + 2; continue; }
            }
        }
        out.push(c);
        i += 1;
    }
    out
}

fn expanduser(s: &str) -> String {
    if s == "~" || s.starts_with("~/") || s.starts_with("~\\") {
        let h = if nt() { env("USERPROFILE").or_else(|| env("HOME")) } else { env("HOME") };
        if let Some(h) = h { return format!("{h}{}", &s[1..]); }
    }
    s.to_string()
}

/// discover.extra_roots(): `harvest: {roots: [...]}` of fieldkit.local.json.
fn extra_roots(local: Option<&Path>) -> Vec<String> {
    let f = match local { Some(p) => Some(p.to_path_buf()), None => std::env::current_dir().ok().and_then(|c| crate::handoff_w5c::find_local_json(&c, &[])) };
    let Some(f) = f else { return vec![] };
    let Some(j) = fs::read(&f).ok().and_then(|b| json::parse(&crate::handoff_w5b::decode_ignore(&b)).ok()) else { return vec![] };
    j.get("harvest").get("roots").arr().iter().map(|r| expandvars(&expanduser(&r.text()))).collect()
}

struct Found { agent: String, format: String, kind: String, marker: String, path: String, size: u64, mtime: i128 }

fn row_json(r: &Found) -> String {
    format!("{{\"agent\": {}, \"format\": {}, \"kind\": {}, \"marker\": {}, \"path\": {}, \"size\": {}, \"mtime\": {}}}",
        q(&r.agent), q(&r.format), q(&r.kind), q(&r.marker), q(&r.path), r.size, r.mtime)
}
fn q(s: &str) -> String { Json::Str(s.to_string()).dump() }

/// discover.discover() + run()'s `new`: the result as JSON text (python's json.dumps spacing).
pub fn discover(home: Option<&str>, roots: Option<Vec<String>>, agents_dir: Option<&str>, previous: Option<&Json>, local: Option<&Path>) -> Result<String, (u8, String)> {
    let started = std::time::Instant::now();
    let (stores, deny) = compile(&load_agents(agents_dir)?, home);
    let mut wanted = match roots {
        Some(r) => r,
        None => {
            let t = places(home);
            let mut r = vec![t["home"].clone(), t["temp"].clone()];
            r.extend(stores.iter().map(|s| s.base.clone()));
            if home.is_none() { r.extend(extra_roots(local)); }
            r
        }
    };
    wanted.retain(|r| !r.is_empty());
    let top = outermost(&wanted);
    let hidden: Vec<String> = wanted.iter().filter(|r| Path::new(r.as_str()).is_dir() && posix(r).split('/').any(|p| skip_dir(p, ""))).map(|r| posix(r)).collect();
    let mut known: BTreeMap<String, (f64, f64, String)> = BTreeMap::new();
    let mut prior: BTreeSet<(String, u64, u64)> = BTreeSet::new();
    if let Some(p) = previous {
        for k in ["stores", "unclaimed"] {
            for e in p.get(k).arr() {
                known.insert(e.get("path").s().to_string(), (e.get("size").num().unwrap_or(-1.0), e.get("mtime").num().unwrap_or(-1.0), e.get("marker").s().to_string()));
            }
        }
        for e in p.get("stores").arr() { prior.insert((e.get("path").s().to_string(), e.get("size").num().unwrap_or(0.0).to_bits(), e.get("mtime").num().unwrap_or(0.0).to_bits())); }
    }
    let (mut found, mut unclaimed, mut denied): (Vec<Found>, Vec<Found>, u64) = (vec![], vec![], 0);
    let mut seen: HashSet<String> = HashSet::new();
    let mut pending: Vec<String> = vec![];
    for r in top.iter().chain(hidden.iter()) { let d = posix(r); if seen.insert(normcase(&d)) { pending.push(d); } }
    while let Some(folder) = pending.pop() {
        let (dirs, files, ldb) = scan_dir(&folder);
        for d in dirs { if seen.insert(normcase(&d)) { pending.push(d); } }
        if ldb && !deny.iter().any(|g| g.matches(&folder)) {
            unclaimed.push(Found { agent: "".into(), format: "leveldb".into(), kind: "database".into(), marker: "leveldb".into(), path: folder.clone(),
                size: files.iter().map(|f| f.1).sum(), mtime: files.iter().map(|f| f.2).max().unwrap_or(0) });
        }
        if files.is_empty() { continue; }
        let fold_ = files[0].0.rsplit_once('/').map(|x| x.0.to_string()).unwrap_or_default();
        if fold_.to_lowercase().ends_with("/fieldkit/harvest") && Path::new(&fold_).join("agents").is_dir() { continue; }   // the program's own folder
        let fk = key(&format!("{fold_}/"));
        let claims: Vec<&Store> = stores.iter().filter(|s| fk.starts_with(&s.base_key) || s.base_key.starts_with(&fk)).collect();
        let hinted = under_hint(&format!("{fold_}/x").to_lowercase());
        for (path, size, mtime) in files {
            let name = path.rsplit('/').next().unwrap_or("").to_string();
            let mut claim: Option<&Store> = None;
            if !claims.is_empty() {
                let low = key(&path);
                claim = claims.iter().find(|c| low.ends_with(&c.tail) && c.glob.matches(&path)).copied();
            }
            if claim.is_none() && !(marked(&name) || (hinted && !name.contains('.'))) { continue; }
            if is_secret(&name) || deny.iter().any(|g| g.matches(&path)) { denied += 1; continue; }
            let mark: String = match known.get(&path) {
                Some((s, m, mk)) if *s == size as f64 && *m == mtime as f64 => mk.clone(),
                _ if claim.map(|c| matches!(c.kind.as_str(), "scratch" | "output" | "notes")).unwrap_or(false) => String::new(),
                _ => marker(&path).to_string(),
            };
            let mut row = Found { agent: "".into(), format: mark.clone(), kind: "unknown".into(), marker: mark.clone(), path, size, mtime };
            if let Some(c) = claim {
                row.agent = c.agent.clone(); row.format = c.format.clone(); row.kind = c.kind.clone();
                found.push(row);
            } else if !mark.is_empty() && !ldb { unclaimed.push(row); }
        }
    }
    found.sort_by(|a, b| a.path.cmp(&b.path));
    unclaimed.sort_by(|a, b| a.path.cmp(&b.path));
    let new = found.iter().filter(|r| !prior.contains(&(r.path.clone(), (r.size as f64).to_bits(), (r.mtime as f64).to_bits()))).count();
    let list = |v: &Vec<Found>| format!("[{}]", v.iter().map(row_json).collect::<Vec<_>>().join(", "));
    let tops = format!("[{}]", top.iter().map(|r| q(r)).collect::<Vec<_>>().join(", "));
    Ok(format!("{{\"stores\": {}, \"unclaimed\": {}, \"denied\": {}, \"roots\": {}, \"seconds\": {:.1}, \"new\": {}}}", list(&found), list(&unclaimed), denied, tops, started.elapsed().as_secs_f64(), new))
}

fn flag(a: &[String], n: &str) -> Option<String> { a.iter().position(|x| x == n).and_then(|i| a.get(i + 1).cloned()) }

pub fn try_run(args: &[String]) -> Option<Result<u8, (u8, String)>> {
    if args.first().map(String::as_str) != Some("harvest") { return None; }
    let verb = args.get(1)?.as_str();
    let a = &args[2..];
    match verb {
        "discover" => {
            let roots: Vec<String> = a.iter().enumerate().filter(|(i, x)| x.as_str() == "--root" && a.get(i + 1).is_some()).map(|(i, _)| a[i + 1].clone()).collect();
            let prev = flag(a, "--previous").and_then(|f| fs::read(&f).ok()).and_then(|b| json::parse(&crate::handoff_w5b::decode_ignore(&b)).ok());
            let r = discover(flag(a, "--home").as_deref(), if roots.is_empty() { None } else { Some(roots) }, flag(a, "--agents").as_deref(), prev.as_ref(), flag(a, "--local").as_deref().map(Path::new));
            Some(match r { Ok(t) => { println!("{t}"); Ok(0) } Err(e) => Err(e) })
        }
        "roots" => {
            let (stores, _) = compile(&match load_agents(flag(a, "--agents").as_deref()) { Ok(x) => x, Err(e) => return Some(Err(e)) }, None);
            let t = places(None);
            let mut d = vec![t["home"].clone(), t["temp"].clone()];
            d.extend(stores.iter().map(|s| s.base.clone()));
            let extra = extra_roots(flag(a, "--local").as_deref().map(Path::new));
            d.extend(extra.iter().cloned());
            let l = |v: &Vec<String>| Json::Arr(v.iter().map(|x| Json::Str(x.clone())).collect());
            println!("{}", Json::Obj(vec![("default".into(), l(&d)), ("extra".into(), l(&extra))]).dump());
            Some(Ok(0))
        }
        "pieces" => Some(pieces(a)),
        "index-doc" => Some(crate::harvest_w5c::run(a)),
        "summary" => Some((|| {
            let f = a.first().ok_or((2u8, "harvest summary DISCOVERY.json".to_string()))?;
            let j = fs::read(f).ok().and_then(|b| json::parse(&crate::handoff_w5b::decode_ignore(&b)).ok()).ok_or((1u8, format!("{f}: not readable")))?;
            println!("{}", summary(&j));
            Ok(0)
        })()),
        "state-dir" => {
            let root = flag(a, "--root").map(PathBuf::from).or_else(|| std::env::current_dir().ok()).unwrap_or_default();
            println!("{}", crate::roundup_w5b::out_dir(&root).parent().map(|p| p.join("harvest")).unwrap_or_default().display());
            Some(Ok(0))
        }
        _ => None,
    }
}

/// One piece of discover.py at a time, so each can be compared with its Python twin.
fn pieces(a: &[String]) -> Result<u8, (u8, String)> {
    let mode = a.first().map(String::as_str).unwrap_or("");
    let rest = &a[1.min(a.len())..];
    let bools = |v: Vec<bool>| Json::Arr(v.into_iter().map(Json::Bool).collect()).dump();
    let strs = |v: Vec<String>| Json::Arr(v.into_iter().map(Json::Str).collect()).dump();
    let out = match mode {
        "--is-secret" => bools(rest.iter().map(|n| is_secret(n)).collect()),
        "--marker" => strs(rest.iter().map(|p| marker(p).to_string()).collect()),
        "--skip-dir" => bools(rest.iter().map(|x| { let (n, p) = x.split_once('=').unwrap_or((x, "")); skip_dir(n, p) }).collect()),
        "--under-hint" => bools(rest.iter().map(|p| under_hint(&p.to_lowercase())).collect()),
        "--outermost" => strs(outermost(rest)),
        "--scan-dir" => {
            let (d, f, l) = scan_dir(&posix(rest.first().map(String::as_str).unwrap_or(".")));
            let files = Json::Arr(f.iter().map(|(p, s, m)| Json::Arr(vec![Json::Str(p.clone()), Json::Num(*s as f64), Json::Num(*m as f64)])).collect());
            // sizes and nanosecond times as exact integers, not floats
            let mut t = String::from("{\"dirs\": ");
            t.push_str(&Json::Arr(d.into_iter().map(Json::Str).collect()).dump());
            t.push_str(", \"files\": [");
            t.push_str(&f.iter().map(|(p, s, m)| format!("[{}, {}, {}]", q(p), s, m)).collect::<Vec<_>>().join(", "));
            t.push_str(&format!("], \"leveldb\": {}}}", l));
            let _ = files;
            t
        }
        "--glob" => { let g = Glob::new(rest.first().map(String::as_str).unwrap_or("")); bools(rest.iter().skip(1).map(|p| g.matches(p)).collect()) }
        _ => return Err((2, "harvest pieces: --is-secret|--marker|--skip-dir|--under-hint|--outermost|--scan-dir|--glob".into())),
    };
    println!("{out}");
    Ok(0)
}

/// discover.summary(): {agent: {format: [count, bytes]}}, unclaimed stores under "unclaimed".
pub fn summary(result: &Json) -> String {
    let mut out: BTreeMap<String, BTreeMap<String, (u64, f64)>> = BTreeMap::new();
    for k in ["stores", "unclaimed"] {
        for r in result.get(k).arr() {
            let agent = if r.get("agent").s().is_empty() { "unclaimed" } else { r.get("agent").s() };
            let c = out.entry(agent.to_string()).or_default().entry(r.get("format").s().to_string()).or_insert((0, 0.0));
            c.0 += 1;
            c.1 += r.get("size").num().unwrap_or(0.0);
        }
    }
    format!("{{{}}}", out.iter().map(|(a, f)| format!("{}: {{{}}}", q(a), f.iter().map(|(k, (n, b))| format!("{}: [{}, {}]", q(k), n, *b as u64)).collect::<Vec<_>>().join(", "))).collect::<Vec<_>>().join(", "))
}
