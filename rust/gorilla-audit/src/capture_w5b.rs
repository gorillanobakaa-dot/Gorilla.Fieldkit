//! G17.29 wave 5 round 4, `capture`: the last READ verbs, a child of capture_w5 (it uses the journal reader there):
//! `capture requests | corrections | coverage | workflow list|show|offer`. Same words, same JSON, same exit codes as
//! fieldkit/capture/cli.py. Nothing is written. A verb whose answer needs something this reader does not have (a paired
//! computer to ask, the recipes folder) returns None and Python answers.

use super::*;
use std::collections::BTreeMap;

const CORRECTIONS: &str = include_str!("../../../fieldkit/capture/corrections.yaml");
const TRIGGERS: &str = include_str!("../../../fieldkit/capture/report_triggers.yaml");

// first match wins, in this order (fieldkit/capture/distill.py INTENTS; a test compares the two)
const INTENTS: &[(&str, &[&str])] = &[
    ("release", &["release", "publish", "tag ", "gh-release", "ship ", "version bump", "changelog"]),
    ("build", &["build", "compile", "emerge", "package", "firefox", "kernel", "installer", "msi", "deb ", "nfpm"]),
    ("test", &["test", "pytest", "mutate", "coverage", "lint", "verify", "check"]),
    ("debug", &["fix", "bug", "error", "fail", "broken", "crash", "why ", "not working", "debug", "repair", "regress"]),
    ("sync", &["sync", "pull", "push", "merge", "pr ", "pull request", "branch", "rebase", "commit", "git "]),
    ("cleanup", &["clean", "delete", "remove", "recycle", "disk", "space", "archive", "prune", "uninstall"]),
    ("research", &["research", "find", "search", "look up", "compare", "explain", "what is", "how do", "investigate", "audit"]),
    ("documents", &["doc", "readme", "report", "cv", "docx", "pdf", "write up", "sitrep", "plan", "page", "brief"]),
];

fn intent_of(text: &str) -> Option<&'static str> {
    let low = format!(" {} ", text.to_lowercase());
    INTENTS.iter().find(|(_, w)| w.iter().any(|x| low.contains(x))).map(|(k, _)| *k)
}

fn most_common(c: &[(String, i64)]) -> Vec<(String, i64)> {
    let mut v = c.to_vec();
    v.sort_by(|a, b| b.1.cmp(&a.1)); // stable: ties keep the order they were first counted, like Counter.most_common
    v
}

fn bump(c: &mut Vec<(String, i64)>, k: &str) {
    if let Some(e) = c.iter_mut().find(|(a, _)| a == k) { e.1 += 1; } else { c.push((k.to_string(), 1)); }
}

fn counter_obj(c: &[(String, i64)]) -> V { V::Obj(c.iter().map(|(k, n)| (k.clone(), V::int(*n))).collect()) }

// ---------- requests ----------

fn requests(s: &State, json: bool) -> u8 {
    let mut src: Vec<(String, i64)> = vec![];
    let mut reqs: std::collections::HashSet<String> = Default::default();
    for (_, d) in s.items.iter() {
        let (req, kind) = clean_request(d.get("problem").unwrap_or(&V::Null));
        bump(&mut src, &kind);
        if !req.is_empty() { reqs.insert(req); }
    }
    let n = s.items.len() as i64;
    let noise: i64 = src.iter().filter(|(k, _)| k.starts_with("noise:") || k == "none" || k == "scan-note").map(|(_, v)| *v).sum();
    let r = obj(vec![("items", V::int(n)), ("by_source", counter_obj(&src)), ("items_without_clean_request", V::int(noise)),
        ("items_with_clean_request", V::int(n - noise)), ("distinct_requests", V::int(reqs.len() as i64)), ("next", st("nothing to do"))]);
    let mut lines = vec![format!("{n} items: {} with a clean request, {noise} without; {} distinct requests", n - noise, reqs.len())];
    lines.extend(most_common(&src).iter().map(|(k, v)| format!("    {k}: {v}")));
    emit(json, &r, &lines);
    0
}

// ---------- corrections ----------

fn unq(v: &str) -> String {
    let v = v.trim();
    if v.len() >= 2 && v.starts_with('\'') && v.ends_with('\'') { return v[1..v.len() - 1].replace("''", "'"); }
    if v.len() >= 2 && v.starts_with('"') && v.ends_with('"') { return v[1..v.len() - 1].replace("\\\"", "\"").replace("\\\\", "\\"); }
    v.to_string()
}

/// the marker, the ignore pattern and the kinds (name, pattern, gate) of corrections.yaml
fn corr_table() -> Option<(crate::rx::Rx, Option<crate::rx::Rx>, Vec<(String, crate::rx::Rx, String)>)> {
    let (mut marker, mut ignore) = (None, None);
    let mut kinds: Vec<(String, String, String)> = vec![];
    for l in CORRECTIONS.lines() {
        if l.starts_with('#') || l.trim().is_empty() { continue; }
        if let Some(v) = l.strip_prefix("marker:") { marker = Some(unq(v)); }
        else if let Some(v) = l.strip_prefix("ignore:") { ignore = Some(unq(v)); }
        else if let Some(v) = l.trim_start().strip_prefix("- name:") { kinds.push((unq(v), String::new(), String::new())); }
        else if let Some(v) = l.trim_start().strip_prefix("pattern:") { kinds.last_mut()?.1 = unq(v); }
        else if let Some(v) = l.trim_start().strip_prefix("gate:") { kinds.last_mut()?.2 = unq(v); }
    }
    let m = crate::rx::Rx::new(&marker?)?;
    let ig = match ignore { Some(p) => Some(crate::rx::Rx::new(&p)?), None => None };
    let mut ks = vec![];
    for (n, p, g) in kinds { ks.push((n, crate::rx::Rx::new(&p)?, g)); }
    Some((m, ig, ks))
}

fn corrections(s: &State, json: bool, strict: bool, top: usize) -> Option<u8> {
    let (marker, ignore, kinds) = corr_table()?;
    let mut seen: std::collections::HashSet<String> = Default::default();
    let mut by_kind: Vec<(String, i64)> = vec![];
    let mut gates: BTreeMap<String, String> = BTreeMap::new();
    let mut ungated: Vec<(String, i64)> = vec![];
    for (_, d) in s.items.iter() {
        let (req, src) = clean_request(d.get("problem").unwrap_or(&V::Null));
        if src != "user" || req.is_empty() || !seen.insert(req.clone()) { continue; }
        if !marker.search(&req) || ignore.as_ref().map(|i| i.search(&req)).unwrap_or(false) { continue; }
        if let Some((n, _, g)) = kinds.iter().find(|(_, p, _)| p.search(&req)) {
            bump(&mut by_kind, n);
            gates.insert(n.clone(), g.clone());
        } else {
            bump(&mut ungated, &req.chars().take(160).collect::<String>());
        }
    }
    let n_g: i64 = by_kind.iter().map(|x| x.1).sum();
    let n_u: i64 = ungated.iter().map(|x| x.1).sum();
    let bk = most_common(&by_kind);
    let ut: Vec<String> = most_common(&ungated).into_iter().take(top).map(|x| x.0).collect();
    let next = if n_u > 0 { "add a kind and its gate to fieldkit/capture/corrections.yaml for the ungated ones" } else { "nothing to do" };
    let r = obj(vec![("corrections", V::int(n_g + n_u)), ("gated", V::int(n_g)), ("ungated", V::int(n_u)),
        ("by_kind", V::Arr(bk.iter().map(|(k, c)| obj(vec![("kind", st(k)), ("count", V::int(*c)), ("gate", st(&gates[k]))])).collect())),
        ("ungated_top", strs(&ut)), ("next", st(next))]);
    let mut lines = vec![format!("{} owner corrections: {n_g} gated, {n_u} ungated", n_g + n_u)];
    lines.extend(bk.iter().map(|(k, c)| format!("    {k}: {c} -> {}", gates[k])));
    if !ut.is_empty() { lines.push("  ungated, most frequent:".into()); lines.extend(ut.iter().map(|u| format!("    {u}"))); }
    emit(json, &r, &lines);
    Some(if strict && n_u > 0 { 3 } else { 0 })
}

// ---------- coverage ----------

fn is_ws(b: u8) -> bool { matches!(b, b' ' | b'\t' | b'\n' | b'\r' | 0x0b | 0x0c) }

fn lit(b: &[u8], i: usize, t: &str) -> Option<usize> {
    let t = t.as_bytes();
    if i + t.len() <= b.len() && b[i..i + t.len()].eq_ignore_ascii_case(t) { Some(i + t.len()) } else { None }
}

fn skip_ws(b: &[u8], mut i: usize) -> usize { while i < b.len() && is_ws(b[i]) { i += 1; } i }

/// episodes._WORK_CALL: "type": "tool_use", ["id": "...",] "name": "Bash|PowerShell|Write|Edit|MultiEdit|NotebookEdit"
fn work_call_at(b: &[u8], i: usize) -> bool {
    let Some(i) = lit(b, i, "\"type\":") else { return false };
    let i = skip_ws(b, i);
    let Some(i) = lit(b, i, "\"tool_use\",") else { return false };
    let mut starts = vec![i];
    if let Some(j) = lit(b, skip_ws(b, i), "\"id\":") {
        let j = skip_ws(b, j);
        if let Some(mut j) = lit(b, j, "\"") {
            while j < b.len() && b[j] != b'"' { j += 1; }
            if let Some(j) = lit(b, j, "\",") { starts.insert(0, j); }
        }
    }
    for k in starts {
        let k = skip_ws(b, k);
        let Some(k) = lit(b, k, "\"name\":") else { continue };
        let k = skip_ws(b, k);
        let Some(k) = lit(b, k, "\"") else { continue };
        for n in ["Bash", "PowerShell", "Write", "Edit", "MultiEdit", "NotebookEdit"] {
            if let Some(e) = lit(b, k, n) { if lit(b, e, "\"").is_some() { return true; } }
        }
    }
    false
}

fn has_work_call(b: &[u8]) -> bool { (0..b.len()).any(|i| b[i] == b'"' && work_call_at(b, i)) }

fn has_tool_calls(p: &Path) -> bool {
    use std::io::Read;
    let Ok(mut f) = fs::File::open(p) else { return false };
    let mut tail: Vec<u8> = vec![];
    let mut buf = vec![0u8; 1 << 20];
    loop {
        let n = match f.read(&mut buf) { Ok(n) => n, Err(_) => return false };
        if n == 0 { return false; }
        let mut chunk = tail.clone();
        chunk.extend_from_slice(&buf[..n]);
        if has_work_call(&chunk) { return true; }
        let c = &buf[..n];
        tail = c[c.len().saturating_sub(64)..].to_vec();
    }
}

fn walk_jsonl(dir: &Path, out: &mut Vec<PathBuf>) {
    let Ok(rd) = fs::read_dir(dir) else { return };
    for e in rd.flatten() {
        let p = e.path();
        if p.is_dir() { walk_jsonl(&p, out); } else if p.extension().map(|x| x == "jsonl").unwrap_or(false) { out.push(p); }
    }
}

fn sort_key(p: &Path, base: &Path) -> Vec<String> {
    p.strip_prefix(base).unwrap_or(p).components().map(|c| { let s = c.as_os_str().to_string_lossy().to_string(); if cfg!(windows) { s.to_lowercase() } else { s } }).collect()
}

fn hostname() -> String {
    crate::proc::command("hostname").output().ok().map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string()).filter(|s| !s.is_empty())
        .or_else(|| std::env::var("COMPUTERNAME").ok()).or_else(|| std::env::var("HOSTNAME").ok()).unwrap_or_default()
}

fn paired() -> bool {
    let h = std::env::var("FIELDKIT_LINK_HOME").ok().filter(|x| !x.is_empty()).map(PathBuf::from).unwrap_or_else(|| PathBuf::from(home()).join(".fieldkit").join("link"));
    h.join("household.json").is_file() || h.join("link.json").is_file()
}

fn coverage(s: &State, json: bool, strict: bool) -> Option<u8> {
    if paired() { return None; } // a paired computer is asked over the link: Python does that
    let home_dir = PathBuf::from(home());
    let captured: std::collections::HashSet<String> = s.items.iter().filter_map(|(_, d)| d.get("session").and_then(|x| x.s().map(|y| y.to_string())).filter(|x| !x.is_empty())).collect();
    let proj = home_dir.join(".claude").join("projects");
    let mut files = vec![];
    walk_jsonl(&proj, &mut files);
    // "*/**/*.jsonl": a file at least one folder below the projects folder
    files.retain(|p| p.strip_prefix(&proj).map(|r| r.components().count() >= 2).unwrap_or(false));
    files.sort_by_key(|p| sort_key(p, &proj));
    let (mut on, mut cap) = (0i64, 0i64);
    let mut unc: Vec<V> = vec![];
    for p in &files {
        let parts: Vec<String> = p.strip_prefix(&proj).unwrap().components().map(|c| c.as_os_str().to_string_lossy().to_string()).collect();
        let stem = p.file_stem().map(|x| x.to_string_lossy().to_string()).unwrap_or_default();
        let sid = if parts.len() >= 3 && parts[2] == "subagents" { parts[1].clone() } else { stem };
        on += 1;
        if captured.contains(&sid) { cap += 1; } else {
            let reason = if !has_tool_calls(p) { "no work call (Bash, Write, Edit): nothing to capture" } else { "GAP: has work calls, no item captured yet (run the capture scan)" };
            unc.push(obj(vec![("session", st(&sid)), ("file", st(&p.file_name().unwrap().to_string_lossy())), ("reason", st(reason))]));
        }
    }
    let claude = obj(vec![("store", st("~/.claude/projects")), ("on_disk", V::int(on)), ("captured", V::int(cap)), ("uncaptured", V::Arr(unc))]);
    let gem = home_dir.join(".gemini").join("antigravity").join("conversations");
    let mut pb: Vec<String> = fs::read_dir(&gem).map(|rd| rd.flatten().map(|e| e.file_name().to_string_lossy().to_string()).filter(|n| n.ends_with(".pb")).collect()).unwrap_or_default();
    pb.sort_by_key(|n| if cfg!(windows) { n.to_lowercase() } else { n.clone() });
    let gemini = obj(vec![("store", st("~/.gemini/antigravity/conversations")), ("on_disk", V::int(pb.len() as i64)), ("captured", V::int(0)),
        ("uncaptured", V::Arr(pb.iter().map(|n| obj(vec![("session", st(n.trim_end_matches(".pb"))), ("file", st(n)),
            ("reason", st("binary protobuf of the app: no reader built, listed (hook captures new sessions)"))])).collect()))]);
    let found: Vec<&str> = [".local/share/opencode", "AppData/Roaming/opencode", "AppData/Local/opencode"].into_iter().filter(|p| home_dir.join(p).is_dir()).map(|_| "opencode").collect();
    let opencode = obj(vec![("store", st(&if found.is_empty() { "none found".to_string() } else { found.join(", ") })), ("on_disk", V::int(0)), ("captured", V::int(0)),
        ("uncaptured", V::Arr(vec![])), ("reason", st(if found.is_empty() { "no session store on this computer" } else { "" }))]);
    let plat = if cfg!(windows) { "win32" } else if cfg!(target_os = "macos") { "darwin" } else { "linux" };
    let other = "not scanned: no other computer is paired";
    let agents = vec![("claude", claude), ("gemini", gemini), ("opencode", opencode)];
    let gaps = agents.iter().map(|(_, g)| match g.get("uncaptured") { Some(V::Arr(a)) => a.iter().filter(|u| u.get("reason").and_then(|r| r.s()).map(|r| r.starts_with("GAP")).unwrap_or(false)).count(), _ => 0 }).sum::<usize>();
    let next = if gaps > 0 { "run capture scan --legacy to backfill GAP sessions while capture is off" } else { "every transcript is read or listed with a reason" };
    let mut lines = vec![format!("machine {} ({plat})", hostname())];
    for (name, g) in &agents {
        let u = match g.get("uncaptured") { Some(V::Arr(a)) => a.clone(), _ => vec![] };
        let reason = g.get("reason").and_then(|r| r.s()).unwrap_or("");
        lines.push(format!("{name}: {} on disk, {} captured, {} listed{}", num(g, "on_disk"), num(g, "captured"), u.len(), if reason.is_empty() { String::new() } else { format!(" ({reason})") }));
        let mut why: Vec<(String, i64)> = vec![];
        for x in &u { bump(&mut why, x.get("reason").and_then(|r| r.s()).unwrap_or("")); }
        lines.extend(most_common(&why).iter().map(|(r, n)| format!("    {n} x {r}")));
    }
    lines.push(other.to_string());
    let d = obj(vec![("machine", st(&hostname())), ("platform", st(plat)), ("agents", V::Obj(agents.iter().map(|(k, g)| (k.to_string(), g.clone())).collect())),
        ("other_machines", st(other)), ("next", st(next))]);
    emit(json, &d, &lines);
    Some(if strict && gaps > 0 { 3 } else { 0 })
}

// ---------- workflow ----------

#[derive(Default, Clone)]
struct Recipe { id: String, intent: String, title: String, goal: String, superseded_by: String, accepted: bool, steps: Vec<(String, String, String)> }

fn scalar_of(v: &str) -> Option<String> {
    let v = v.trim();
    if v.starts_with('\'') || v.starts_with('"') {
        let q = v.chars().next().unwrap();
        if v.len() < 2 || !v.ends_with(q) { return None; } // a value on several lines: Python reads it
        return Some(unq(v));
    }
    let cut = v.find(" #").map(|i| &v[..i]).unwrap_or(v);
    Some(cut.trim().to_string())
}

fn parse_recipe(text: &str) -> Option<Recipe> {
    let mut r = Recipe::default();
    let mut in_steps = false;
    let mut cur: Option<(String, String, String)> = None;
    for l in text.lines() {
        if l.trim().is_empty() || l.starts_with('#') { continue; }
        if !l.starts_with(' ') && !l.starts_with('-') {
            if let Some(c) = cur.take() { r.steps.push(c); }
            in_steps = false;
            let (k, v) = l.split_once(':')?;
            match k {
                "id" => r.id = scalar_of(v)?, "intent" => r.intent = scalar_of(v)?, "title" => r.title = scalar_of(v)?, "goal" => r.goal = scalar_of(v)?,
                "superseded_by" => r.superseded_by = scalar_of(v)?, "accepted" => r.accepted = scalar_of(v)? == "true",
                "steps" => { if v.trim().is_empty() { in_steps = true; } else if v.trim() != "[]" { return None; } }
                _ => {}
            }
        } else if in_steps {
            let t = l.trim_start();
            if l.starts_with("- ") { if let Some(c) = cur.take() { r.steps.push(c); } cur = Some(Default::default()); }
            let body = t.strip_prefix("- ").unwrap_or(t);
            if l.starts_with("- ") || (l.starts_with("  ") && !l.starts_with("   ") && !t.starts_with('-')) {
                if let (Some(c), Some((k, v))) = (cur.as_mut(), body.split_once(':')) {
                    match k { "sentence" => c.0 = scalar_of(v)?, "command" => c.1 = scalar_of(v)?, "check" => c.2 = scalar_of(v)?, _ => {} }
                }
            }
        }
    }
    if let Some(c) = cur.take() { r.steps.push(c); }
    Some(r)
}

fn workflows_dir() -> Option<PathBuf> {
    if let Some(d) = std::env::var("FIELDKIT_WORKFLOWS_DIR").ok().filter(|d| !d.is_empty()) { return Some(PathBuf::from(d)); }
    let mut starts = vec![std::env::current_dir().ok()?];
    if let Ok(e) = std::env::current_exe() { if let Some(p) = e.parent() { starts.push(p.to_path_buf()); } }
    for s in starts {
        let mut d = Some(s.as_path());
        while let Some(x) = d {
            let c = x.join("fieldkit").join("method").join("workflows");
            if c.is_dir() { return Some(c); }
            d = x.parent();
        }
    }
    None
}

fn load_recipes(dir: &Path) -> Option<Vec<Recipe>> {
    let mut names: Vec<PathBuf> = fs::read_dir(dir).ok()?.flatten().map(|e| e.path()).filter(|p| p.extension().map(|x| x == "yaml").unwrap_or(false)).collect();
    names.sort_by_key(|p| p.file_name().map(|n| if cfg!(windows) { n.to_string_lossy().to_lowercase() } else { n.to_string_lossy().to_string() }));
    let mut out: Vec<Recipe> = vec![];
    for p in names {
        let r = parse_recipe(&String::from_utf8_lossy(&fs::read(&p).ok()?))?;
        if r.id.is_empty() { continue; }
        if let Some(e) = out.iter_mut().find(|x| x.id == r.id) { *e = r; } else { out.push(r); }
    }
    Some(out)
}

fn norm_words(text: &str) -> Vec<String> {
    let mut low = String::new();
    for c in text.to_lowercase().replace('\u{2019}', "'").chars() { low.push(fold(c)); }
    let cs: Vec<char> = low.chars().collect();
    let wc = |c: char| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '\'';
    let (mut out, mut i) = (vec![], 0);
    while i < cs.len() {
        if !wc(cs[i]) { i += 1; continue; }
        let mut w = String::new();
        loop {
            while i < cs.len() && wc(cs[i]) { w.push(cs[i]); i += 1; }
            if i + 1 < cs.len() && cs[i] == '-' && wc(cs[i + 1]) { w.push('-'); i += 1; } else { break; }
        }
        out.push(w);
    }
    out
}

/// NFKD then drop the combining marks, for the letters the report phrases use (Latin-1 and Latin Extended-A)
fn fold(c: char) -> char {
    const T: &[(&str, char)] = &[("àáâãäåāăą", 'a'), ("çćĉċč", 'c'), ("ď", 'd'), ("èéêëēĕėęě", 'e'), ("ĝğġģ", 'g'), ("ĥ", 'h'), ("ìíîïĩīĭį", 'i'),
        ("ĵ", 'j'), ("ķ", 'k'), ("ĺļľ", 'l'), ("ñńņň", 'n'), ("òóôõöōŏő", 'o'), ("ŕŗř", 'r'), ("śŝşšș", 's'), ("ţťț", 't'),
        ("ùúûüũūŭůűų", 'u'), ("ŵ", 'w'), ("ýÿŷ", 'y'), ("źżž", 'z')];
    for (set, base) in T { if set.contains(c) { return *base; } }
    // ø, đ, ħ, ł, ŧ have no decomposition: Python keeps them and the word splits there
    c
}

fn ratio(a: &[char], b: &[char]) -> f64 {
    if a.is_empty() && b.is_empty() { return 1.0; }
    fn matches(a: &[char], b: &[char], alo: usize, ahi: usize, blo: usize, bhi: usize) -> usize {
        let (mut bi, mut bj, mut bs) = (alo, blo, 0usize);
        let mut j2: Vec<usize> = vec![0; b.len() + 1];
        for i in alo..ahi {
            let mut n2 = vec![0usize; b.len() + 1];
            for j in blo..bhi {
                if a[i] == b[j] {
                    let k = j2[j] + 1; // j2[j] is the run ending at j-1
                    n2[j + 1] = k;
                    if k > bs { bi = i + 1 - k; bj = j + 1 - k; bs = k; }
                }
            }
            j2 = n2;
        }
        if bs == 0 { return 0; }
        let mut t = bs;
        if alo < bi && blo < bj { t += matches(a, b, alo, bi, blo, bj); }
        if bi + bs < ahi && bj + bs < bhi { t += matches(a, b, bi + bs, ahi, bj + bs, bhi); }
        t
    }
    2.0 * matches(a, b, 0, a.len(), 0, b.len()) as f64 / (a.len() + b.len()) as f64
}

fn same(a: &str, b: &str) -> bool {
    if a == b { return true; }
    let (x, y): (Vec<char>, Vec<char>) = (a.chars().collect(), b.chars().collect());
    let r = ratio(&x, &y);
    if x.len() >= 6 && y.len() >= 6 { return r >= 0.86; }
    x.len() >= 4 && y.len() >= 4 && x.len().abs_diff(y.len()) <= 1 && x[0] == y[0] && r >= 0.88
}

fn report_line(request: &str) -> Option<String> {
    let data = crate::yaml::parse(TRIGGERS).ok()?;
    let words = norm_words(request);
    if words.is_empty() { return Some(String::new()); }
    let mut best: Option<(usize, String, String)> = None;
    for rtype in data.keys() {
        let spec = data.get(rtype);
        for lang in spec.get("phrases").keys() {
            for ph in spec.get("phrases").get(lang).arr() {
                let pw = norm_words(ph.s());
                let n = pw.len();
                if n == 0 || (n == 1 && words.len() > 3) || words.len() < n { continue; }
                if (0..=words.len() - n).any(|i| (0..n).all(|j| same(&words[i + j], &pw[j]))) && best.as_ref().map(|b| n > b.0).unwrap_or(true) {
                    best = Some((n, rtype.to_string(), spec.get("command").s().to_string()));
                }
            }
        }
    }
    Some(match best { Some((_, t, c)) => format!("REPORT: this request asks for a '{t}' report: run {c}; it fills the facts and checks them, write only the [WRITE] lines, never free text"), None => String::new() })
}

fn jstr(s: &str) -> String {
    let mut o = String::new();
    esc(s, &mut o);
    o
}

fn workflow(a: &[String], json: bool) -> Option<u8> {
    let what = a.first().map(String::as_str).unwrap_or("");
    let words: Vec<String> = a.iter().skip(1).filter(|x| x.as_str() != "--json").cloned().collect();
    if what == "offer" {
        let rl = report_line(&words.join(" "))?;
        let line = if !rl.is_empty() { rl } else {
            let recipes = load_recipes(&workflows_dir()?)?;
            let kind = intent_of(&words.join(" "));
            match recipes.iter().find(|d| d.accepted && !d.steps.is_empty() && Some(d.intent.as_str()) == kind) {
                None => String::new(),
                Some(d) if !d.superseded_by.is_empty() => format!("WORKFLOW: this request looks like '{}': follow {} (recipe {} is historical)", d.intent, d.superseded_by, d.id),
                Some(d) => format!("WORKFLOW: this request looks like '{}': recipe {} has {} steps, each one sentence, one command, one check: fieldkit capture workflow show {}", d.intent, d.id, d.steps.len(), d.id),
            }
        };
        let lines = vec![if line.is_empty() { "no recipe matches this request".to_string() } else { line.clone() }];
        if json { println!("{}", dumps1(&obj(vec![("offer", st(&line))]))); }
        else { println!("{}\nNEXT: nothing to do", lines[0]); }
        return Some(0);
    }
    let recipes = load_recipes(&workflows_dir()?)?;
    let lines: Vec<String> = if what == "list" {
        recipes.iter().map(|d| {
            let kind = if d.accepted && !d.steps.is_empty() { format!("recipe, {} steps", d.steps.len()) } else { "procedure (did not replay)".to_string() };
            let old = if d.superseded_by.is_empty() { String::new() } else { format!("  historical, see {}", d.superseded_by) };
            format!("{}  [{}]  {kind}{old}", d.id, d.intent)
        }).collect()
    } else if what == "show" {
        let Some(d) = recipes.iter().find(|d| Some(&d.id) == words.first()) else { println!("no such workflow; `fieldkit capture workflow list`"); return Some(2); };
        let mut o = vec![format!("{}: {}", d.id, d.title), format!("Goal: {}", d.goal)];
        if !d.superseded_by.is_empty() { o.push(format!("HISTORICAL: follow {} instead", d.superseded_by)); }
        for (i, s) in d.steps.iter().enumerate() { o.extend([format!("{}. {}", i + 1, s.0), format!("   Command: {}", s.1), format!("   Check: {}", s.2)]); }
        o
    } else { return None; };
    if json { println!("{}", dumps1(&obj(vec![("lines", strs(&lines))]))); }
    else { println!("{}\nNEXT: nothing to do", lines.join("\n")); }
    Some(0)
}

const PROFILES: &str = include_str!("../../../fieldkit/capture/profiles.yaml");

/// `capture clean --list | --list-apps | apps [--json]` (profiles.list_apps): every AI app profile, its title and aliases
pub fn clean_list(json: bool) -> u8 {
    let mut rows: Vec<(String, String, Vec<String>)> = vec![];
    let mut inside = false;
    for l in PROFILES.lines() {
        if l.starts_with("profiles:") { inside = true; continue; }
        if !inside || l.trim().is_empty() || l.trim_start().starts_with('#') { continue; }
        if !l.starts_with(' ') { inside = false; continue; }
        if l.starts_with("  ") && !l.starts_with("   ") { if let Some(k) = l.trim().strip_suffix(':') { rows.push((unq(k), String::new(), vec![])); } }
        else if let Some(v) = l.strip_prefix("    title:") { if let Some(r) = rows.last_mut() { r.1 = unq(v); } }
        else if let Some(v) = l.strip_prefix("    aliases:") {
            if let Some(r) = rows.last_mut() { r.2 = v.trim().trim_start_matches('[').trim_end_matches(']').split(',').map(|x| unq(x)).filter(|x| !x.is_empty()).collect(); }
        }
    }
    rows.sort_by(|a, b| a.0.cmp(&b.0));
    if json {
        let v = V::Arr(rows.iter().map(|(i, t, a)| obj(vec![("id", st(i)), ("title", st(t)), ("aliases", strs(a))])).collect());
        println!("{}", dumps1(&v));
    } else {
        for (i, t, a) in &rows { println!("  {:18} {}  (aliases: {})", i, t, a.join(", ")); }
        println!("NEXT: fieldkit capture clean APP preview 30s  (or fk APP preview 30s)");
    }
    0
}

/// the verbs of this module; None = not mine, or Python must answer
pub fn run(verb: &str, a: &[String]) -> Option<Result<u8, (u8, String)>> {
    if verb == "workflow" { return workflow(a, a.iter().any(|x| x == "--json")).map(Ok); }
    let root = root_of(a);
    let json = a.iter().any(|x| x == "--json");
    if let Some(why) = recovery_due(&root) { return Some(Err((3, format!("capture {verb}: {why}")))); }
    let (s, _) = replay(&root);
    match verb {
        "requests" => Some(Ok(requests(&s, json))),
        "corrections" => {
            let top = a.iter().position(|x| x == "--top").and_then(|i| a.get(i + 1)).and_then(|x| x.parse().ok()).unwrap_or(10usize);
            corrections(&s, json, a.iter().any(|x| x == "--strict"), top).map(Ok)
        }
        "coverage" => coverage(&s, json, a.iter().any(|x| x == "--strict")).map(Ok),
        _ => None,
    }
}
