//! The few regular expressions of fieldkit/handoff.py redact() and fieldkit/core/privacy.py, hand-written (std only),
//! each with the backtracking Python's `re` does. G17.29 wave 5. Text is a slice of chars.

pub fn is_w(c: char) -> bool { c.is_alphanumeric() || c == '_' }
/// Python `\b` at position `i` of `s`.
pub fn boundary(s: &[char], i: usize) -> bool {
    let a = i > 0 && is_w(s[i - 1]);
    let b = i < s.len() && is_w(s[i]);
    a != b
}
fn ci(a: char, b: char) -> bool { a == b || a.to_lowercase().eq(b.to_lowercase()) }
/// `lit` (ASCII, any case when `nocase`) at `i`; the end position.
pub fn lit(s: &[char], i: usize, lit: &str, nocase: bool) -> Option<usize> {
    let mut j = i;
    for c in lit.chars() {
        if j >= s.len() { return None; }
        if !(if nocase { ci(s[j], c) } else { s[j] == c }) { return None; }
        j += 1;
    }
    Some(j)
}
pub fn run_end(s: &[char], i: usize, f: impl Fn(char) -> bool) -> usize { let mut j = i; while j < s.len() && f(s[j]) { j += 1; } j }
/// `class{min,}` then `\b`: the greedy end, backed off until the boundary holds; None when it never does.
pub fn run_min_b(s: &[char], i: usize, min: usize, f: impl Fn(char) -> bool) -> Option<usize> {
    let e = run_end(s, i, f);
    let mut k = e;
    while k >= i + min { if boundary(s, k) { return Some(k); } if k == 0 { break; } k -= 1; }
    None
}
pub fn alnum(c: char) -> bool { c.is_ascii_alphanumeric() }
pub fn ws(c: char) -> bool { c.is_whitespace() }

/// Python `re.sub(pat, rep, s)`: the matcher gives the end of a match at a position.
pub fn sub(s: &str, rep: &str, m: &dyn Fn(&[char], usize) -> Option<usize>) -> String {
    let c: Vec<char> = s.chars().collect();
    let mut out = String::new();
    let mut i = 0;
    while i < c.len() {
        match m(&c, i) {
            Some(e) if e > i => { out.push_str(rep); i = e; }
            _ => { out.push(c[i]); i += 1; }
        }
    }
    out
}

// ---- privacy.SECRETS (all with re.I) ----
fn gh_token(s: &[char], i: usize) -> Option<usize> {
    if !boundary(s, i) { return None; }
    for p in ["ghp_", "gho_", "ghu_", "ghs_", "ghr_"] {
        if let Some(j) = lit(s, i, p, true) { if let Some(e) = run_min_b(s, j, 30, alnum) { return Some(e); } }
    }
    None
}
fn gh_fine(s: &[char], i: usize) -> Option<usize> {
    if !boundary(s, i) { return None; }
    let j = lit(s, i, "github_pat_", true)?;
    run_min_b(s, j, 40, |c| alnum(c) || c == '_')
}
fn key_chars(c: char) -> bool { alnum(c) || c == '_' || c == '-' }
fn openai(s: &[char], i: usize) -> Option<usize> {
    if i > 0 && (is_w(s[i - 1]) || s[i - 1] == '.' || s[i - 1] == '-') { return None; }
    let j = lit(s, i, "sk-", true)?;
    if let Some(k) = lit(s, j, "proj-", true) { if let Some(e) = run_min_b(s, k, 20, key_chars) { return Some(e); } }
    run_min_b(s, j, 20, key_chars)
}
fn anthropic(s: &[char], i: usize) -> Option<usize> {
    if !boundary(s, i) { return None; }
    let j = lit(s, i, "sk-ant-", true)?;
    run_min_b(s, j, 20, key_chars)
}
fn exact_b(s: &[char], j: usize, n: usize, f: impl Fn(char) -> bool) -> Option<usize> {
    if j + n > s.len() || !s[j..j + n].iter().all(|c| f(*c)) { return None; }
    if boundary(s, j + n) { Some(j + n) } else { None }
}
fn google(s: &[char], i: usize) -> Option<usize> {
    if !boundary(s, i) { return None; }
    let j = lit(s, i, "AIza", true)?;
    exact_b(s, j, 35, key_chars)
}
fn oauth(s: &[char], i: usize) -> Option<usize> {
    if !boundary(s, i) { return None; }
    let j = lit(s, i, "GOCSPX-", true)?;
    exact_b(s, j, 28, key_chars)
}
fn aws(s: &[char], i: usize) -> Option<usize> {
    if !boundary(s, i) { return None; }
    let j = lit(s, i, "AKIA", true)?;
    exact_b(s, j, 16, alnum)
}
fn private_key(s: &[char], i: usize) -> Option<usize> {
    let j = lit(s, i, "-----BEGIN ", true)?;
    for p in ["RSA ", "EC ", "OPENSSH ", "DSA ", ""] {
        if let Some(k) = lit(s, j, p, true) { if let Some(e) = lit(s, k, "PRIVATE KEY-----", true) { return Some(e); } }
    }
    None
}
fn url_cred(s: &[char], i: usize) -> Option<usize> {
    let mut j = lit(s, i, "http", true)?;
    if let Some(k) = lit(s, j, "s", true) { if let Some(e) = lit(s, k, "://", true) { j = e; } else { j = lit(s, j, "://", true)?; } } else { j = lit(s, j, "://", true)?; }
    let e = run_end(s, j, |c| !(c == '/' || ws(c) || c == '@' || c == '"' || c == '\''));
    if e == j || e >= s.len() || s[e] != '@' { return None; }
    let f = run_end(s, e + 1, |c| !(c == '/' || ws(c)));
    if f == e + 1 { None } else { Some(f) }
}
// ---- privacy.PERSONAL (re.I) ----
fn win_path(s: &[char], i: usize) -> Option<usize> {
    if !(s[i].is_ascii_alphabetic() && i + 1 < s.len() && s[i + 1] == ':') { return None; }
    let mut j = i + 2;
    let b = run_end(s, j, |c| c == '\\');
    if b == j { return None; }
    j = lit(s, b, "Users", true)?;
    let b2 = run_end(s, j, |c| c == '\\');
    if b2 == j { return None; }
    for p in ["Public\\", "Default\\", "Default User\\", "All Users\\", "<"] { if lit(s, b2, p, true).is_some() { return None; } }
    let e = run_end(s, b2, |c| !(c == '\\' || ws(c) || c == '"' || c == '\'' || c == '<' || c == '>'));
    if e == b2 { None } else { Some(e) }
}
fn win_slash(s: &[char], i: usize) -> Option<usize> {
    if !(s[i].is_ascii_alphabetic() && i + 1 < s.len() && s[i + 1] == ':') { return None; }
    let j = lit(s, i + 2, "/Users/", true)?;
    if lit(s, j, "Public/", true).is_some() || lit(s, j, "Default/", true).is_some() { return None; }
    let e = run_end(s, j, |c| !(c == '/' || ws(c) || c == '"' || c == '\''));
    if e == j { None } else { Some(e) }
}
fn linux_home(s: &[char], i: usize) -> Option<usize> {
    let j = lit(s, i, "/home/", true)?;
    if j >= s.len() || !(s[j].is_ascii_alphabetic() || s[j] == '_') { return None; }
    Some(run_end(s, j + 1, |c| alnum(c) || c == '_' || c == '-'))
}
fn email(s: &[char], i: usize) -> Option<usize> {
    if !boundary(s, i) { return None; }
    let lc = |c: char| alnum(c) || "._%+-".contains(c);
    let a = run_end(s, i, lc);
    if a == i || a >= s.len() || s[a] != '@' { return None; }
    let dc = |c: char| alnum(c) || c == '.' || c == '-';
    let r = run_end(s, a + 1, dc);
    let mut k = r;
    while k > a + 1 {
        k -= 1;
        if s[k] == '.' && k > a + 1 {
            let l = run_end(s, k + 1, |c| c.is_ascii_alphabetic());
            let mut e = l;
            while e >= k + 3 { if boundary(s, e) { return Some(e); } e -= 1; }
        }
    }
    None
}
// ---- handoff.SECRET_PATTERNS (no flags) ----
fn plain(s: &[char], i: usize, p: &str, min: usize, f: impl Fn(char) -> bool) -> Option<usize> {
    let j = lit(s, i, p, false)?;
    let e = run_end(s, j, f);
    if e >= j + min { Some(e) } else { None }
}
fn bearer(s: &[char], i: usize) -> Option<usize> {
    let j = lit(s, i, "bearer", true)?;
    let k = run_end(s, j, ws);
    if k == j { return None; }
    let e = run_end(s, k, |c| alnum(c) || c == '.' || c == '_' || c == '-');
    if e >= k + 20 { Some(e) } else { None }
}
fn assign(s: &[char], i: usize) -> Option<usize> {
    let mut j = None;
    if let Some(k) = lit(s, i, "api", true) {
        let k2 = if k < s.len() && (s[k] == '_' || s[k] == '-') { lit(s, k + 1, "key", true) } else { None };
        j = k2.or_else(|| lit(s, k, "key", true));
    }
    let j = j.or_else(|| lit(s, i, "token", true)).or_else(|| lit(s, i, "secret", true)).or_else(|| lit(s, i, "password", true))?;
    let k = run_end(s, j, ws);
    if k >= s.len() || !(s[k] == ':' || s[k] == '=') { return None; }
    let m = run_end(s, k + 1, ws);
    let mut st = m;
    if st < s.len() && (s[st] == '\'' || s[st] == '"') { st += 1; }
    let e = run_end(s, st, |c| !(ws(c) || c == '\'' || c == '"'));
    if e >= st + 8 { Some(e) } else { None }
}

pub fn redact_secrets(s: &str) -> String {
    let mut t = s.to_string();
    // privacy.PERSONAL + SECRETS in the order handoff.redact walks them: PERSONAL first, then SECRETS
    t = sub(&t, "~", &win_path);
    t = sub(&t, "~", &win_slash);
    t = sub(&t, "~", &linux_home);
    t = sub(&t, "[REDACTED]", &email);
    t = sub(&t, "[REDACTED]", &gh_token);
    t = sub(&t, "[REDACTED]", &gh_fine);
    t = sub(&t, "[REDACTED]", &openai);
    t = sub(&t, "[REDACTED]", &anthropic);
    t = sub(&t, "[REDACTED]", &google);
    t = sub(&t, "[REDACTED]", &oauth);
    t = sub(&t, "[REDACTED]", &aws);
    t = sub(&t, "[REDACTED]", &private_key);
    t = sub(&t, "[REDACTED]", &url_cred);
    t = sub(&t, "[REDACTED]", &|s, i| plain(s, i, "sk-", 20, key_chars));
    t = sub(&t, "[REDACTED]", &|s, i| plain(s, i, "ghp_", 30, alnum));
    t = sub(&t, "[REDACTED]", &|s, i| plain(s, i, "github_pat_", 30, key_chars));
    t = sub(&t, "[REDACTED]", &|s, i| { let j = lit(s, i, "AKIA", false)?; let e = j + 16; if e <= s.len() && s[j..e].iter().all(|c| c.is_ascii_digit() || c.is_ascii_uppercase()) { Some(e) } else { None } });
    t = sub(&t, "[REDACTED]", &|s, i| plain(s, i, "AIza", 30, key_chars));
    t = sub(&t, "[REDACTED]", &|s, i| { let j = lit(s, i, "xox", false)?; if j + 1 < s.len() && "baprs".contains(s[j]) && s[j + 1] == '-' { let e = run_end(s, j + 2, |c| alnum(c) || c == '-'); if e >= j + 12 { return Some(e); } } None });
    t = sub(&t, "[REDACTED]", &bearer);
    t = sub(&t, "[REDACTED]", &assign);
    t
}
