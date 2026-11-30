//! Redaction for exported sessions, std only. Replaces secrets, e-mail addresses and home-folder user names, and
//! counts what it replaced by kind. A hit is never echoed. The shapes follow `fieldkit privacy scan`; that scan
//! remains the check before anything is published.

use std::collections::BTreeMap;

pub type Counts = BTreeMap<&'static str, usize>;

const TOKENS: &[(&str, &str, usize)] = &[
    ("github-token", "github_pat_", 40),
    ("github-token", "ghp_", 30),
    ("github-token", "gho_", 30),
    ("github-token", "ghu_", 30),
    ("github-token", "ghs_", 30),
    ("github-token", "ghr_", 30),
    ("api-key", "sk-", 20),
    ("google-api-key", "AIza", 35),
    ("google-oauth-secret", "GOCSPX-", 28),
    ("aws-access-key", "AKIA", 16),
];

/// Names after Users\ or /home/ that are not a person.
const PLACEHOLDERS: &[&str] = &["public", "default", "default user", "all users", "you", "me", "user", "username",
                                "name", "yourname", "your-name", "example", "foo", "bar"];

fn is_token_char(c: u8) -> bool {
    c.is_ascii_alphanumeric() || c == b'_' || c == b'-'
}

fn is_local_char(c: u8) -> bool {
    c.is_ascii_alphanumeric() || b"._%+-".contains(&c)
}

fn hit(out: &mut String, counts: &mut Counts, kind: &'static str) {
    out.push_str("[redacted ");
    out.push_str(kind);
    out.push(']');
    *counts.entry(kind).or_insert(0) += 1;
}

/// The length of a private key block that starts at the beginning of `s`; the whole rest when it never closes.
fn key_block(s: &str) -> Option<usize> {
    let head = s.strip_prefix("-----BEGIN ")?;
    let close = head.find("-----")?;
    if !head[..close].ends_with("PRIVATE KEY") || head[..close].len() > 40 {
        return None;
    }
    match s.find("-----END ") {
        Some(e) => Some(s[e + 9..].find("-----").map_or(s.len(), |t| e + 9 + t + 5)),
        None => Some(s.len()),
    }
}

/// The length of a home-folder user name that starts at byte `i`, when the text before `i` names a home folder.
fn home_name(s: &str, i: usize) -> Option<usize> {
    if !s.is_char_boundary(i) {
        return None;
    }
    let before = &s.as_bytes()[..i];
    let ends = |w: &[u8]| before.len() >= w.len() && before[before.len() - w.len()..].eq_ignore_ascii_case(w);
    let after_users = {
        let mut n = before.len();
        while n > 0 && (before[n - 1] == b'\\' || before[n - 1] == b'/') {
            n -= 1;
        }
        n < before.len() && n >= 5 && before[n - 5..n].eq_ignore_ascii_case(b"users")
    };
    // "C--Users-name-..." is how Claude Code names a project folder.
    let encoded = ends(b"--Users-");
    if !(after_users || ends(b"/home/") || encoded) {
        return None;
    }
    let rest = &s[i..];
    let len = rest
        .find(|c: char| c.is_whitespace() || "\\/\"'`<>:,;()|".contains(c) || (encoded && c == '-'))
        .unwrap_or(rest.len());
    let name = rest[..len].trim_end_matches('.');
    if name.is_empty() || name.starts_with('[') || PLACEHOLDERS.contains(&name.to_ascii_lowercase().as_str()) {
        return None;
    }
    Some(name.len())
}

/// The length of the domain of an e-mail address: `s` starts right after the `@`.
fn domain(s: &str) -> Option<usize> {
    let n = s.bytes().take_while(|c| c.is_ascii_alphanumeric() || *c == b'.' || *c == b'-').count();
    let d = s[..n].trim_end_matches(|c| c == '.' || c == '-');
    let (host, tld) = d.rsplit_once('.')?;
    let real = !host.is_empty() && tld.len() >= 2 && tld.bytes().all(|c| c.is_ascii_alphabetic());
    let picture = ["png", "jpg", "jpeg", "svg", "ico", "webp", "gif"].contains(&tld);
    let public = d.eq_ignore_ascii_case("example.com") || d.eq_ignore_ascii_case("users.noreply.github.com");
    (real && !picture && !public).then_some(d.len())
}

/// `user:password@` or `token@` in a URL: the length up to the `@`, when `s` starts right after `://`.
fn url_user(s: &str) -> Option<usize> {
    let end = s.find(|c: char| c == '/' || c.is_whitespace() || c == '"' || c == '\'').unwrap_or(s.len());
    s[..end].rfind('@').filter(|n| *n > 0)
}

pub fn redact(text: &str) -> (String, Counts) {
    let b = text.as_bytes();
    let mut out = String::with_capacity(text.len());
    let mut counts = Counts::new();
    let mut i = 0;
    'next: while i < b.len() {
        let rest = &text[i..];
        if let Some(n) = key_block(rest) {
            hit(&mut out, &mut counts, "private-key");
            i += n;
            continue;
        }
        if rest.starts_with("://") {
            out.push_str("://");
            i += 3;
            if let Some(n) = url_user(&text[i..]) {
                hit(&mut out, &mut counts, "url-credentials");
                i += n; // the "@host" that is left is not an address: nothing stands before the "@"
            }
            continue;
        }
        if i == 0 || !is_token_char(b[i - 1]) {
            for &(kind, prefix, min) in TOKENS {
                if let Some(tail) = rest.strip_prefix(prefix) {
                    let n = tail.bytes().take_while(|c| is_token_char(*c)).count();
                    if n >= min {
                        hit(&mut out, &mut counts, kind);
                        i += prefix.len() + n;
                        continue 'next;
                    }
                }
            }
        }
        if b[i] == b'@' {
            let local = out.bytes().rev().take_while(|c| is_local_char(*c)).count();
            if local > 0 {
                if let Some(n) = domain(&text[i + 1..]) {
                    out.truncate(out.len() - local);
                    hit(&mut out, &mut counts, "email");
                    i += 1 + n;
                    continue;
                }
            }
        }
        if let Some(n) = home_name(text, i) {
            hit(&mut out, &mut counts, "user-name");
            i += n;
            continue;
        }
        let Some(c) = rest.chars().next() else { break };
        out.push(c);
        i += c.len_utf8();
    }
    (out, counts)
}

pub fn summary(c: &Counts) -> String {
    c.iter().map(|(k, n)| format!("{k}: {n}")).collect::<Vec<_>>().join(", ")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn secrets_names_and_addresses_go() {
        // The fakes are assembled here so no scanner reads this file as holding one.
        let token = format!("ghp_{}", "a".repeat(36));
        let home = ["C:", "Users", "jane", "x"].join("\\");
        let nix = ["", "home", "jane", "y"].join("/");
        let text = format!("t {token} m jane.doe{at}corp.io p {home} {nix} C--{u}-jane-Docs u https://x:y{at}host/z",
                           at = "@", u = "Users");
        let (out, c) = redact(&text);
        assert!(!out.contains("jane") && !out.contains(&token) && !out.contains("x:y"), "{out}");
        assert_eq!(c["user-name"], 3);
        assert_eq!((c["github-token"], c["email"], c["url-credentials"]), (1, 1, 1));
    }

    #[test]
    fn key_block_goes_whole() {
        let k = ["RSA", "PRIVATE", "KEY"].join(" ");
        let text = format!("a\n-----BEGIN {k}-----\nQUJD\n-----END {k}-----\nb");
        assert_eq!(redact(&text).0, "a\n[redacted private-key]\nb");
    }

    #[test]
    fn ordinary_text_is_unchanged() {
        let text = "task-skipping C:\\Users\\Public\\x /home/user/a icon@2x.png a@b ș";
        assert_eq!(redact(text).0, text);
    }
}
