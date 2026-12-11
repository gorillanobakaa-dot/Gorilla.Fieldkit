//! The words of the search that are data (../words.yaml): little words, real words never corrected, intent aliases,
//! and the similarity floor of typo correction. Read once, from the copy the program carries.
use std::collections::{HashMap, HashSet};
use std::sync::OnceLock;

const WORDS: &str = include_str!("../words.yaml");

pub(crate) struct Data {
    pub floor: f32,
    pub transposition: f32,
    /// Every language's little words together: they are left out everywhere.
    pub little: HashSet<String>,
    pub little_english: String,
    pub known: HashSet<String>,
    pub intent: HashMap<String, String>,
}

/// `name: value` at the start of a line, `  CODE: words` under a name, and lines indented further go on the value.
fn sections(text: &str) -> HashMap<String, HashMap<String, String>> {
    let mut out: HashMap<String, HashMap<String, String>> = HashMap::new();
    let (mut section, mut entry) = (String::new(), String::new());
    for raw in text.lines() {
        let line = raw.split(" #").next().unwrap_or_default().trim_end();
        let indent = line.len() - line.trim_start().len();
        if line.trim().is_empty() || line.trim_start().starts_with('#') {
            continue;
        }
        let (key, value) = line.trim().split_once(':').map_or(("", line.trim()), |(k, v)| (k, v.trim()));
        match indent {
            0 => {
                section = key.to_owned();
                entry = String::new();
                out.entry(section.clone()).or_default().insert(entry.clone(), value.to_owned());
            }
            2 if !key.is_empty() && !key.contains(' ') => {
                entry = key.to_owned();
                out.entry(section.clone()).or_default().insert(entry.clone(), value.to_owned());
            }
            _ => {
                let held = out.entry(section.clone()).or_default().entry(entry.clone()).or_default();
                held.push(' ');
                held.push_str(line.trim());
            }
        }
    }
    out
}

pub(crate) fn parse(text: &str) -> Data {
    let all = sections(text);
    let words = |name: &str| -> Vec<String> {
        all.get(name).into_iter().flat_map(|codes| codes.values()).flat_map(|v| v.split_whitespace()).map(str::to_owned).collect()
    };
    let number = |name: &str, default: f32| {
        all.get(name).and_then(|codes| codes.get("")).and_then(|v| v.parse().ok()).unwrap_or(default)
    };
    Data {
        floor: number("floor", 0.7),
        transposition: number("transposition", 0.5),
        little: words("little").into_iter().collect(),
        little_english: words("little_english").join(" "),
        known: words("known").into_iter().collect(),
        intent: words("intent")
            .iter()
            .filter_map(|pair| pair.split_once('='))
            .map(|(said, meant)| (said.to_owned(), meant.to_owned()))
            .collect(),
    }
}

pub(crate) fn data() -> &'static Data {
    static DATA: OnceLock<Data> = OnceLock::new();
    DATA.get_or_init(|| parse(WORDS))
}

/// How alike two words are: 1 - edits / letters of the longer one. A swap of two letters next to each other costs
/// `transposition` of an edit (optimal string alignment).
pub(crate) fn similarity(a: &[char], b: &[char], transposition: f32) -> f32 {
    let longer = a.len().max(b.len());
    if longer == 0 {
        return 1.0;
    }
    let width = b.len() + 1;
    let mut d = vec![0f32; (a.len() + 1) * width];
    for i in 0..=a.len() {
        d[i * width] = i as f32;
    }
    for j in 0..=b.len() {
        d[j] = j as f32;
    }
    for i in 1..=a.len() {
        for j in 1..=b.len() {
            let change = if a[i - 1] == b[j - 1] { 0.0 } else { 1.0 };
            let mut best = (d[(i - 1) * width + j] + 1.0).min(d[i * width + j - 1] + 1.0).min(d[(i - 1) * width + j - 1] + change);
            if i > 1 && j > 1 && a[i - 1] == b[j - 2] && a[i - 2] == b[j - 1] {
                best = best.min(d[(i - 2) * width + j - 2] + transposition);
            }
            d[i * width + j] = best;
        }
    }
    1.0 - d[a.len() * width + b.len()] / longer as f32
}

#[cfg(test)]
mod tests {
    use super::*;

    fn chars(word: &str) -> Vec<char> {
        word.chars().collect()
    }

    #[test]
    fn the_carried_words_are_read() {
        let data = data();
        assert!((data.floor - 0.7).abs() < 1e-6 && (data.transposition - 0.5).abs() < 1e-6);
        for word in ["the", "what", "vreau", "pentru"] {
            assert!(data.little.contains(word), "{word}");
        }
        assert!(data.known.contains("chat") && data.known.contains("shown"));
        assert_eq!(data.intent.get("laggy").map(String::as_str), Some("slow"));
        assert!(data.little_english.split(' ').any(|word| word == "where"));
    }

    #[test]
    fn a_value_goes_on_in_lines_indented_further() {
        let data = parse("floor: 0.5\nlittle:\n  en: a b\n    c\n  ro: d # a comment\nknown: x y\n");
        assert_eq!(data.floor, 0.5);
        assert_eq!(data.little.len(), 4);
        assert!(data.known.contains("y"));
    }

    #[test]
    fn similarity_counts_edits_and_a_swap_costs_less() {
        let t = 0.5;
        assert_eq!(similarity(&chars("fan"), &chars("fan"), t), 1.0);
        assert!((similarity(&chars("fna"), &chars("fan"), t) - (1.0 - 0.5 / 3.0)).abs() < 1e-6);
        assert!((similarity(&chars("chat"), &chars("what"), t) - 0.75).abs() < 1e-6);
        assert!((similarity(&chars("doc"), &chars("dog"), t) - (2.0 / 3.0)).abs() < 1e-6);
        assert!(similarity(&chars("doc"), &chars("dog"), t) < data().floor);
    }
}
