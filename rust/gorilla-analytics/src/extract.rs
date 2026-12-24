//! The deterministic rules: the error line, the failing test ids and the cluster key of one failed job.
//! fieldkit/analytics/engine_py.py is the same rules in Python; tests/golden.jsonl holds both to the same answers.

/// The kinds of error line, best first. A job's error line is the first line of its best kind.
pub const KINDS: [&str; 12] = [
    "gh-error", "pytest-failed", "go-fail", "cargo-fail", "compiler", "panic", "exception", "pytest-e", "generic",
    "annotation", "step", "job",
];

/// Drop an ANSI colour code and a leading GitHub timestamp ("2026-12-10T07:00:00.1234567Z ").
pub fn clean(line: &str) -> String {
    let mut s = String::with_capacity(line.len());
    let mut it = line.chars().peekable();
    while let Some(c) = it.next() {
        if c == '\u{1b}' {
            if it.peek() == Some(&'[') {
                it.next();
                while let Some(&d) = it.peek() {
                    it.next();
                    if d.is_ascii_alphabetic() {
                        break;
                    }
                }
            }
            continue;
        }
        if c != '\r' {
            s.push(c);
        }
    }
    let first = s.split(' ').next().unwrap_or("");
    let stamp = first.len() >= 20
        && first.as_bytes()[0].is_ascii_digit()
        && first.ends_with('Z')
        && first.as_bytes().get(10) == Some(&b'T');
    let rest = if stamp { &s[first.len()..] } else { &s[..] };
    rest.trim().to_string()
}

fn cut(s: &str, most: usize) -> &str {
    if s.len() <= most {
        return s;
    }
    let mut end = most;
    while !s.is_char_boundary(end) {
        end -= 1;
    }
    &s[..end]
}

fn is_exception(t: &str) -> bool {
    match t.find(": ") {
        Some(at) if at > 0 => {
            let head = &t[..at];
            head != "Error" && head != "Exception"
                && head.chars().all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '.')
                &&(head.ends_with("Error") || head.ends_with("Exception"))
        }
        _ => false,
    }
}

/// The kind index of an error line, with the text to keep; None when the line is not an error line.
pub fn kind_of(t: &str) -> Option<(usize, String)> {
    if let Some(rest) = t.strip_prefix("##[error]") {
        let rest = rest.trim();
        if !rest.is_empty() && !rest.starts_with("Process completed with exit code") {
            return Some((0, rest.to_string()));
        }
        return None;
    }
    if t.starts_with("FAILED ") {
        return Some((1, t.to_string()));
    }
    if t.starts_with("--- FAIL: ") {
        return Some((2, t.to_string()));
    }
    if t.starts_with("test ") && t.ends_with(" ... FAILED") {
        return Some((3, t.to_string()));
    }
    if t.starts_with("error[") || t.starts_with("error: ") || t.contains(": error: ") || t.contains(": error TS") {
        return Some((4, t.to_string()));
    }
    if t.contains("panicked at") {
        return Some((5, t.to_string()));
    }
    if is_exception(t) {
        return Some((6, t.to_string()));
    }
    if t.len() > 4 && t.starts_with("E   ") {
        let rest = t[1..].trim();
        if !rest.is_empty() {
            return Some((7, rest.to_string()));
        }
    }
    if t.starts_with("Error:") || t.starts_with("ERROR:") || t.starts_with("ERROR ") || t.starts_with("fatal:")
        || t.starts_with("FATAL:")
    {
        return Some((8, t.to_string()));
    }
    None
}

/// The failing test named on a line: pytest, go or cargo; "" when none.
pub fn test_id(t: &str) -> String {
    if let Some(rest) = t.strip_prefix("FAILED ") {
        let id = rest.split(' ').next().unwrap_or("");
        if id.contains("::") {
            return format!("pytest:{}", id);
        }
    }
    if t.ends_with(" FAILED") && !t.starts_with("test ") {
        let id = t.split(' ').next().unwrap_or("");
        if id.contains("::") {
            return format!("pytest:{}", id);
        }
    }
    if let Some(rest) = t.strip_prefix("--- FAIL: ") {
        let id = rest.split(' ').next().unwrap_or("");
        if !id.is_empty() {
            return format!("go:{}", id);
        }
    }
    // Both ends are taken off one after the other: in "test ... FAILED" they share a blank.
    if let Some(id) = t.strip_prefix("test ").and_then(|rest| rest.strip_suffix(" ... FAILED")) {
        let id = id.trim();
        if !id.is_empty() {
            return format!("rust:{}", id);
        }
    }
    String::new()
}

fn is_hex_run(run: &str) -> bool {
    run.len() >= 7 && run.chars().all(|c| c.is_ascii_hexdigit()) && run.chars().any(|c| c.is_ascii_digit())
        && run.chars().any(|c| c.is_ascii_alphabetic())
}

fn abs_path(tok: &str) -> bool {
    let b = tok.as_bytes();
    tok.starts_with('/') && tok[1..].contains('/')
        || (b.len() > 3 && b[0].is_ascii_alphabetic() && b[1] == b':' && b[2] == b'/')
}

/// The text a cluster is keyed on: paths, hashes and numbers that change from run to run are taken out.
pub fn normalize(line: &str) -> String {
    let mut toks = Vec::new();
    for raw in line.split_whitespace() {
        let mut tok = raw.replace('\\', "/");
        let lead: String = tok.chars().take_while(|c| matches!(c, '\'' | '"' | '(' | '[' | '`')).collect();
        let body = &tok[lead.len()..];
        if abs_path(body) {
            let last = body.trim_end_matches(|c| matches!(c, '\'' | '"' | ')' | ']' | ',' | ':' | '`'));
            let tail = &body[last.len()..];
            let name = last.rsplit('/').next().unwrap_or("");
            tok = format!("{}<abs>/{}{}", lead, name, tail);
        }
        let mut out = String::with_capacity(tok.len());
        let chars: Vec<char> = tok.chars().collect();
        let mut i = 0;
        while i < chars.len() {
            if chars[i].is_ascii_alphanumeric() {
                let mut j = i;
                while j < chars.len() && chars[j].is_ascii_alphanumeric() {
                    j += 1;
                }
                let run: String = chars[i..j].iter().collect();
                if is_hex_run(&run) {
                    out.push_str("<h>");
                } else {
                    let mut prev_digit = false;
                    for c in run.chars() {
                        if c.is_ascii_digit() {
                            if !prev_digit {
                                out.push('#');
                            }
                            prev_digit = true;
                        } else {
                            out.push(c);
                            prev_digit = false;
                        }
                    }
                }
                i = j;
            } else {
                out.push(chars[i]);
                i += 1;
            }
        }
        toks.push(out);
    }
    cut(&toks.join(" "), 200).to_string()
}

/// FNV-1a, 64 bits: the same number in Rust and in Python, on every system.
pub fn fnv1a(s: &str) -> u64 {
    let mut h: u64 = 0xcbf29ce484222325;
    for b in s.as_bytes() {
        h ^= *b as u64;
        h = h.wrapping_mul(0x100000001b3);
    }
    h
}

#[derive(Debug, Clone, PartialEq)]
pub struct Verdict {
    pub kind: &'static str,
    pub line: String,
    pub norm: String,
    pub key: String,
    pub tests: Vec<String>,
}

const GENERIC_ANNOTATION: &str = "Process completed with exit code";
/// Runner notices GitHub attaches to every job of an old workflow: never the cause of a failure.
pub const NOTICES: [&str; 4] = ["Node.js ", "The following actions use", "The `set-output` command",
                                "The `save-state` command"];

fn is_notice(a: &str) -> bool {
    NOTICES.iter().any(|p| a.starts_with(p))
}

/// One failed job -> its error line, kind, normalized text, cluster key and failing tests.
pub fn classify(excerpt: &str, annotations: &[String], failed_steps: &[String], job_name: &str) -> Verdict {
    let mut best: Option<(usize, String)> = None;
    let mut tests: Vec<String> = Vec::new();
    let mut add_test = |id: String, tests: &mut Vec<String>| {
        if !id.is_empty() && tests.len() < 20 && !tests.contains(&id) {
            tests.push(id);
        }
    };
    for raw in excerpt.lines() {
        let t = clean(raw);
        if t.is_empty() {
            continue;
        }
        add_test(test_id(&t), &mut tests);
        if let Some((k, text)) = kind_of(cut(&t, 400)) {
            if best.as_ref().map_or(true, |(b, _)| k < *b) {
                best = Some((k, text));
            }
        }
    }
    for a in annotations {
        for raw in a.lines() {
            add_test(test_id(&clean(raw)), &mut tests);
        }
    }
    let (kind, line) = match best {
        Some((k, text)) => (k, text),
        None => {
            let ann = annotations.iter().map(|a| clean(a.lines().next().unwrap_or(""))).find(|a| {
                !a.is_empty() && !a.starts_with(GENERIC_ANNOTATION) && !is_notice(a)
            });
            match ann {
                Some(a) => (9, a),
                None => match failed_steps.iter().find(|s| !s.trim().is_empty()) {
                    Some(s) => (10, format!("step failed: {}", s.trim())),
                    None => (11, format!("job failed: {}", job_name.trim())),
                },
            }
        }
    };
    let line = cut(&line, 400).to_string();
    let norm = normalize(&line);
    let key = format!("c-{:016x}", fnv1a(&format!("{}|{}", KINDS[kind], norm)));
    Verdict { kind: KINDS[kind], line, norm, key, tests }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn timestamps_and_colours_go() {
        assert_eq!(clean("2026-12-10T07:00:00.1234567Z \u{1b}[31mFAILED\u{1b}[0m x"), "FAILED x");
    }

    #[test]
    fn a_failed_line_without_a_name_is_no_test() {
        assert_eq!(test_id("test ... FAILED"), "");
        assert_eq!(test_id("test  ... FAILED"), "");
        assert_eq!(test_id("test a::b ... FAILED"), "rust:a::b");
    }

    #[test]
    fn best_kind_wins_over_first_line() {
        let log = "Error: something generic\nFAILED tests/test_a.py::test_b - AssertionError: assert 1 == 2\n";
        let v = classify(log, &[], &[], "j");
        assert_eq!(v.kind, "pytest-failed");
        assert_eq!(v.tests, vec!["pytest:tests/test_a.py::test_b".to_string()]);
    }

    #[test]
    fn numbers_and_hashes_do_not_split_a_cluster() {
        let a = classify("##[error]timeout after 30s at /srv/work/x/y/a.py 3f9a2b1c0d", &[], &[], "");
        let b = classify("##[error]timeout after 45s at D:\\a\\x\\y\\a.py 77aa00bb11", &[], &[], "");
        assert_eq!(a.key, b.key);
        assert_eq!(a.norm, "timeout after #s at <abs>/a.py <h>");
    }

    #[test]
    fn generic_exit_code_falls_back_to_the_step() {
        let v = classify("##[error]Process completed with exit code 1.", &["Process completed with exit code 1.".into()],
                         &["Run tests".into()], "build");
        assert_eq!(v.kind, "step");
        assert_eq!(v.line, "step failed: Run tests");
    }

    #[test]
    fn go_and_cargo_tests_are_named() {
        let v = classify("--- FAIL: TestThing (0.01s)\ntest a::b ... FAILED\n", &[], &[], "");
        assert_eq!(v.tests, vec!["go:TestThing".to_string(), "rust:a::b".to_string()]);
    }
}
