//! G17.29 wave 5 round 3, `harvest index-doc`: the script-index readers of fieldkit/harvest/index.py that need no Python
//! parser: _first_para, _leading_comments, _powershell, _other (Rust, shell, batch, C-like). Std only; each regular
//! expression of the Python is written out by hand with the same greedy and lazy choices. Python files (read with
//! `ast`) and the whole-file entry (probe_safety, the owner's home-path list) stay in `fieldkit harvest`.

use crate::json::Json;

pub const HELP3: &str = "  harvest index-doc LANG FILE|--text TEXT [--limit N]   the doc, functions, options of one script: powershell, rust, shell, batch, other; plus its first paragraph (JSON)\n";

/// Python str.isspace() / re `\s`.
fn ws(c: char) -> bool { c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c) }
fn is_w(c: char) -> bool { c.is_alphanumeric() || c == '_' }
fn trim(s: &str) -> &str { s.trim_matches(ws) }

fn s(x: &str) -> Json { Json::Str(x.to_string()) }

/// index._first_para(text, limit)
pub fn first_para(text: &str, limit: usize) -> String {
    let t: Vec<char> = trim(text).chars().collect();
    // re.split(r"\n\s*\n", maxsplit=1)[0]: the first "\n" whose following whitespace run holds another "\n"
    let mut cut = t.len();
    for i in 0..t.len() {
        if t[i] != '\n' { continue; }
        let mut j = i + 1;
        while j < t.len() && ws(t[j]) { j += 1; }
        if t[i + 1..j].contains(&'\n') { cut = i; break; }
    }
    let body: String = t[..cut].iter().collect();
    let para: String = body.split(ws).filter(|w| !w.is_empty()).collect::<Vec<_>>().join(" ");
    let n = para.chars().count();
    let head: String = para.chars().take(limit).collect();
    if n > limit { format!("{head}\u{2026}") } else { head }
}

/// index._leading_comments(text, prefixes)
pub fn leading_comments(text: &str, prefixes: &[&str]) -> String {
    let mut out: Vec<String> = vec![];
    for line in py_lines(text) {
        let l = trim(&line);
        if l.is_empty() && out.is_empty() { continue; }
        if l.starts_with("#!") || l.starts_with("@echo") || l.to_lowercase().starts_with("# -*-") { continue; }
        let Some(hit) = prefixes.iter().find(|p| l.starts_with(**p)) else { break };
        out.push(l[hit.len()..].trim_matches(|c| " =-*!/#".contains(c)).to_string());
    }
    trim(&out.join("\n")).to_string()
}

/// str.splitlines(): \n \r\n \r \v \f \x1c-\x1e \x85 \u2028 \u2029
pub fn py_lines(text: &str) -> Vec<String> {
    let (mut out, mut cur) = (vec![], String::new());
    let cs: Vec<char> = text.chars().collect();
    let mut i = 0;
    while i < cs.len() {
        let c = cs[i];
        if matches!(c, '\n' | '\r' | '\u{b}' | '\u{c}' | '\u{1c}' | '\u{1d}' | '\u{1e}' | '\u{85}' | '\u{2028}' | '\u{2029}') {
            if c == '\r' && cs.get(i + 1) == Some(&'\n') { i += 1; }
            out.push(std::mem::take(&mut cur));
        } else { cur.push(c); }
        i += 1;
    }
    if !cur.is_empty() { out.push(cur); }
    out
}

fn find_from(h: &[char], pat: &str, from: usize) -> Option<usize> {
    let p: Vec<char> = pat.chars().collect();
    if p.is_empty() || h.len() < p.len() { return None; }
    (from..=h.len() - p.len()).find(|&i| h[i..i + p.len()] == p[..])
}

/// `.SYNOPSIS\s*(.*?)(?=\n\s*\.[A-Z]|\Z)` with DOTALL: the text after the keyword up to the next `.WORD` line, or the end.
fn section(h: &[char], key: &str) -> Option<String> {
    let at = find_from(h, key, 0)?;
    let mut i = at + key.chars().count();
    while i < h.len() && ws(h[i]) { i += 1; }
    let start = i;
    loop {
        let stop = i >= h.len() || (h[i] == '\n' && {
            let mut j = i + 1;
            while j < h.len() && ws(h[j]) { j += 1; }
            j + 1 < h.len() && h[j] == '.' && h[j + 1].is_ascii_uppercase()
        });
        if stop { return Some(h[start..i].iter().collect()); }
        i += 1;
    }
}

fn rows_start(t: &[char]) -> Vec<usize> {
    let mut v = vec![0];
    for (i, c) in t.iter().enumerate() { if *c == '\n' { v.push(i + 1); } }
    v
}

/// re.findall(r"^\s*KEYWORDS\s+(NAME)", re.M | re.I) for `pub fn` / `function`: names after the keyword words.
fn find_names(t: &[char], words: &[&str], name_ok: &dyn Fn(char) -> bool) -> Vec<String> {
    let (mut out, mut pos) = (vec![], 0usize);
    for st in rows_start(t) {
        if st < pos { continue; }
        let mut i = st;
        while i < t.len() && ws(t[i]) { i += 1; }
        let mut ok = true;
        for (k, w) in words.iter().enumerate() {
            if k > 0 {
                let b = i;
                while i < t.len() && ws(t[i]) { i += 1; }
                if i == b { ok = false; break; }
            }
            let wc: Vec<char> = w.chars().collect();
            if i + wc.len() > t.len() || !t[i..i + wc.len()].iter().zip(&wc).all(|(a, b)| a.to_lowercase().eq(b.to_lowercase())) { ok = false; break; }
            i += wc.len();
        }
        if !ok { continue; }
        let b = i;
        while i < t.len() && ws(t[i]) { i += 1; }
        if i == b { continue; }
        let n0 = i;
        while i < t.len() && name_ok(t[i]) { i += 1; }
        if i == n0 { continue; }
        out.push(t[n0..i].iter().collect());
        pos = i;
    }
    out
}

pub struct Info { pub doc: String, pub functions: Vec<String>, pub options: Vec<String> }

/// index._powershell(text)
pub fn powershell(text: &str) -> Info {
    let t: Vec<char> = text.chars().collect();
    let mut doc = String::new();
    if let Some(a) = find_from(&t, "<#", 0) {
        if let Some(b) = find_from(&t, "#>", a + 2) {
            let h: Vec<char> = t[a + 2..b].to_vec();
            let parts: Vec<String> = [section(&h, ".SYNOPSIS"), section(&h, ".DESCRIPTION")].into_iter().flatten().map(|x| trim(&x).to_string()).collect();
            doc = parts.join("\n\n");
            if doc.is_empty() { doc = trim(&h.iter().collect::<String>()).to_string(); }
        }
    }
    if doc.is_empty() { doc = leading_comments(text, &["#"]); }
    // param\s*\((.*?)\)\s*\n  (re.S | re.I)
    let mut options: Vec<String> = vec![];
    'p: for i in 0..t.len() {
        if i + 5 > t.len() || !t[i..i + 5].iter().zip("param".chars()).all(|(a, b)| a.to_lowercase().eq(b.to_lowercase())) { continue; }
        let mut j = i + 5;
        while j < t.len() && ws(t[j]) { j += 1; }
        if t.get(j) != Some(&'(') { continue; }
        for k in j + 1..t.len() {
            if t[k] != ')' { continue; }
            let mut m = k + 1;
            while m < t.len() && ws(t[m]) { m += 1; }
            if t[k + 1..m].contains(&'\n') {
                let g = &t[j + 1..k];
                let mut x = 0;
                while x < g.len() {
                    if g[x] == '$' && x + 1 < g.len() && g[x + 1].is_ascii_alphabetic() {
                        let mut y = x + 1;
                        while y < g.len() && is_w(g[y]) { y += 1; }
                        options.push(g[x + 1..y].iter().collect());
                        x = y;
                    } else { x += 1; }
                }
                break 'p;
            }
        }
    }
    options.sort();
    options.dedup();
    Info { doc, functions: find_names(&t, &["function"], &|c| is_w(c) || c == '-'), options }
}

/// index._other(text, lang)
pub fn other(text: &str, lang: &str) -> Info {
    let t: Vec<char> = text.chars().collect();
    let (doc, mut fns);
    match lang {
        "rust" => {
            doc = py_lines(text).iter().filter(|l| trim(l).starts_with("//!")).map(|l| trim(&trim(l)[3..]).to_string()).collect::<Vec<_>>().join("\n");
            fns = find_names(&t, &["pub", "fn"], &is_w);
        }
        "shell" => {
            doc = leading_comments(text, &["#"]);
            fns = shell_functions(&t);
        }
        "batch" => { doc = leading_comments(text, &["::", "REM", "rem"]); fns = vec![]; }
        _ => {
            let mut i = 0;
            while i < t.len() && ws(t[i]) { i += 1; }
            let block = if t.get(i) == Some(&'/') && t.get(i + 1) == Some(&'*') { find_from(&t, "*/", i + 2).map(|e| t[i + 2..e].iter().collect::<String>()) } else { None };
            doc = block.unwrap_or_else(|| leading_comments(text, &["//"]));
            fns = vec![];
        }
    }
    fns.truncate(30);
    Info { doc, functions: fns, options: vec![] }
}

/// re.findall(r"^\s*(?:function\s+)?(\w+)\s*\(\)\s*\{", re.M)
fn shell_functions(t: &[char]) -> Vec<String> {
    let (mut out, mut pos) = (vec![], 0usize);
    let name_then = |mut i: usize| -> Option<(String, usize)> {
        let n0 = i;
        while i < t.len() && is_w(t[i]) { i += 1; }
        if i == n0 { return None; }
        let name: String = t[n0..i].iter().collect();
        while i < t.len() && ws(t[i]) { i += 1; }
        if t.get(i) != Some(&'(') || t.get(i + 1) != Some(&')') { return None; }
        i += 2;
        while i < t.len() && ws(t[i]) { i += 1; }
        if t.get(i) != Some(&'{') { return None; }
        Some((name, i + 1))
    };
    for st in rows_start(t) {
        if st < pos { continue; }
        let mut i = st;
        while i < t.len() && ws(t[i]) { i += 1; }
        let mut hit = None;
        if i + 8 <= t.len() && t[i..i + 8].iter().collect::<String>() == "function" {
            let mut j = i + 8;
            let b = j;
            while j < t.len() && ws(t[j]) { j += 1; }
            if j > b { hit = name_then(j); }
        }
        if hit.is_none() { hit = name_then(i); }
        if let Some((n, end)) = hit { out.push(n); pos = end; }
    }
    out
}

pub fn run(a: &[String]) -> Result<u8, (u8, String)> {
    let lang = a.first().ok_or((2, "harvest index-doc LANG FILE".to_string()))?;
    let text = if let Some(i) = a.iter().position(|x| x == "--text") { a.get(i + 1).cloned().unwrap_or_default() } else {
        let f = a.get(1).ok_or((2, "harvest index-doc LANG FILE".to_string()))?;
        let b = std::fs::read(f).map_err(|e| (1, format!("{f}: {e}")))?;
        let b = b.strip_prefix(&[0xef, 0xbb, 0xbf][..]).unwrap_or(&b);
        String::from_utf8_lossy(b).to_string()
    };
    let limit = a.iter().position(|x| x == "--limit").and_then(|i| a.get(i + 1)).and_then(|x| x.parse().ok()).unwrap_or(400usize);
    let info = if lang == "powershell" { powershell(&text) } else { other(&text, lang) };
    let l = |v: &Vec<String>| Json::Arr(v.iter().map(|x| s(x)).collect());
    println!("{}", Json::Obj(vec![
        ("doc".into(), s(&info.doc)), ("functions".into(), l(&info.functions)), ("options".into(), l(&info.options)),
        ("first_para".into(), s(&first_para(&info.doc, limit))), ("leading".into(), s(&leading_comments(&text, &["#", "//", "::", "REM", "rem"]))),
    ]).dump());
    Ok(0)
}
