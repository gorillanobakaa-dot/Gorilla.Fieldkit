//! The small YAML the adapters, mixes and block patterns use, std only: maps, lists of plain values, inline lists
//! `[a, b]`, quoted values, `#` comments. Every value is a string (a list is an array of strings). Anything else
//! (anchors, multi-line text, lists of maps) is an error that names the line, never a silent guess.

use crate::json::Json;

fn unquote(v: &str) -> String {
    let v = v.trim();
    for q in ['"', '\''] {
        if v.len() >= 2 && v.starts_with(q) && v.ends_with(q) {
            return v[1..v.len() - 1].replace("\\\"", "\"").replace("\\\\", "\\");
        }
    }
    v.to_string()
}

fn scalar(v: &str) -> Json {
    let v = v.trim();
    if let Some(inner) = v.strip_prefix('[').and_then(|x| x.strip_suffix(']')) {
        let mut items = Vec::new();
        let (mut cur, mut quote) = (String::new(), None::<char>);
        for c in inner.chars() {
            match (c, quote) {
                ('"' | '\'', None) => { quote = Some(c); cur.push(c); }
                (q, Some(o)) if q == o => { quote = None; cur.push(c); }
                (',', None) => { items.push(std::mem::take(&mut cur)); }
                _ => cur.push(c),
            }
        }
        items.push(cur);
        return Json::Arr(items.iter().filter(|x| !x.trim().is_empty()).map(|x| Json::Str(unquote(x))).collect());
    }
    Json::Str(unquote(v))
}

/// A comment starts at `#` at the start of a line or after a space, outside quotes.
fn strip_comment(l: &str) -> &str {
    let mut quote = None::<char>;
    let mut prev = ' ';
    for (i, c) in l.char_indices() {
        match (c, quote) {
            ('"' | '\'', None) => quote = Some(c),
            (q, Some(o)) if q == o => quote = None,
            ('#', None) if prev == ' ' => return &l[..i],
            _ => {}
        }
        prev = c;
    }
    l
}

type Lines = Vec<(usize, usize, String)>; // indent, line number, text

fn block(l: &Lines, i: &mut usize, indent: usize) -> Result<Json, String> {
    if l[*i].2.starts_with("- ") || l[*i].2 == "-" {
        let mut items = Vec::new();
        while *i < l.len() && l[*i].0 == indent && (l[*i].2.starts_with("- ") || l[*i].2 == "-") {
            let rest = l[*i].2[1..].trim();
            if rest.contains(": ") && !rest.starts_with(['"', '\'', '[']) {
                return Err(format!("line {}: a list of maps is not supported here", l[*i].1));
            }
            items.push(scalar(rest));
            *i += 1;
        }
        return Ok(Json::Arr(items));
    }
    let mut out: Vec<(String, Json)> = Vec::new();
    while *i < l.len() && l[*i].0 == indent {
        let (_, no, text) = &l[*i];
        let (key, value) = match text.split_once(": ") {
            Some((k, v)) => (k, v.trim()),
            None => (text.strip_suffix(':').ok_or(format!("line {no}: expected `key: value`"))?, ""),
        };
        let key = unquote(key);
        *i += 1;
        let v = if !value.is_empty() {
            scalar(value)
        } else if *i < l.len() && (l[*i].0 > indent || (l[*i].0 == indent && l[*i].2.starts_with("- "))) {
            let deeper = l[*i].0;
            block(l, i, deeper)?
        } else {
            Json::Str(String::new())
        };
        if out.iter().any(|(k, _)| *k == key) {
            return Err(format!("line {no}: `{key}` is there twice"));
        }
        out.push((key, v));
    }
    if *i < l.len() && l[*i].0 > indent {
        return Err(format!("line {}: indented without a key above it", l[*i].1));
    }
    Ok(Json::Obj(out))
}

pub fn parse(text: &str) -> Result<Json, String> {
    let lines: Lines = text
        .lines()
        .enumerate()
        .filter_map(|(n, raw)| {
            let t = strip_comment(raw.trim_end());
            let body = t.trim_start();
            (!body.is_empty()).then(|| (t.len() - body.len(), n + 1, body.to_string()))
        })
        .collect();
    if lines.is_empty() {
        return Ok(Json::Obj(vec![]));
    }
    let mut i = 0;
    let first = lines[0].0;
    let j = block(&lines, &mut i, first)?;
    if i < lines.len() {
        return Err(format!("line {}: not understood", lines[i].1));
    }
    Ok(j)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn maps_lists_quotes_and_comments() {
        let j = parse("# top\na: 1\nb:\n  c: \"x: y\"  # c\n  d: [p, \"q,r\"]\ne:\n  - one\n  - two\n").unwrap();
        assert_eq!(j.get("a").s(), "1");
        assert_eq!(j.at("b.c").s(), "x: y");
        assert_eq!(j.at("b.d").arr().iter().map(|x| x.s()).collect::<Vec<_>>(), ["p", "q,r"]);
        assert_eq!(j.get("e").arr().len(), 2);
    }

    #[test]
    fn what_it_cannot_read_is_an_error_not_a_guess() {
        assert!(parse("a: 1\na: 2\n").is_err());
        assert!(parse("a:\n  - k: v\n").is_err());
        assert!(parse("a: 1\n    b: 2\n").is_err());
    }
}
