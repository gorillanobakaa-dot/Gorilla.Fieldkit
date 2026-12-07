//! Read-only discovery over a validated local capability snapshot.
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::fmt::Write;

#[cfg(target_arch = "wasm32")]
mod wasm;

const HEADER: &str = "FIELDKIT-FIND\t1";
const MAX_SNAPSHOT: usize = 32 * 1024 * 1024;
const MAX_QUERY: usize = 1024;
const LIMIT: usize = 3;
/// A word in the names of at most this many things says which one is meant.
const RARE: usize = 24;
/// The longest message `offer` reads: a pasted log is not a request.
const MAX_MESSAGE: usize = 4096;

#[derive(Debug)]
pub struct Record {
    pub id: String,
    pub kind: String,
    pub name: String,
    pub summary: String,
    pub aliases: Vec<String>,
    pub reference: String,
}

pub struct Search<'a> {
    pub hits: Vec<&'a Record>,
    pub correction: Option<String>,
}

/// A shelf of the browse menu: a plain label and the IDs on it.
pub struct Topic {
    pub label: String,
    pub ids: Vec<String>,
}

pub struct Index {
    records: Vec<Record>,
    topics: Vec<Topic>,
    ids: HashMap<String, usize>,
    exact: HashMap<String, Vec<usize>>,
    words: BTreeMap<String, Vec<(usize, u16)>>,
    spellings: HashMap<String, Vec<String>>,
}

fn tokens(value: &str) -> impl Iterator<Item = String> + '_ {
    value
        .split(|ch: char| !ch.is_alphanumeric())
        .filter(|part| !part.is_empty())
        .map(|part| part.to_lowercase().chars().map(plain).collect())
}

/// "fișier" and "fisier" are the same word: people type without the marks.
fn plain(ch: char) -> char {
    match ch {
        'ă' | 'â' | 'á' | 'à' | 'ä' | 'ã' => 'a',
        'é' | 'è' | 'ê' | 'ë' => 'e',
        'î' | 'í' | 'ì' | 'ï' => 'i',
        'ó' | 'ò' | 'ô' | 'ö' | 'õ' => 'o',
        'ú' | 'ù' | 'û' | 'ü' => 'u',
        'ș' | 'ş' => 's',
        'ț' | 'ţ' => 't',
        'ç' => 'c',
        'ñ' => 'n',
        other => other,
    }
}

fn key(value: &str) -> String {
    tokens(value).collect::<Vec<_>>().join(" ")
}

fn meaningful(word: &str) -> bool {
    !LITTLE_WORDS.contains(&word)
}

/// Words that say nothing about the job, in English and Romanian.
const LITTLE_WORDS: &[&str] = &[
    "a",
    "ai",
    "al",
    "ale",
    "am",
    "an",
    "and",
    "as",
    "at",
    "be",
    "can",
    "care",
    "ce",
    "cu",
    "cum",
    "da",
    "de",
    "din",
    "do",
    "dude",
    "e",
    "este",
    "eu",
    "fac",
    "fi",
    "for",
    "from",
    "get",
    "give",
    "help",
    "how",
    "i",
    "imi",
    "in",
    "is",
    "it",
    "just",
    "kind",
    "la",
    "le",
    "like",
    "ma",
    "me",
    "mea",
    "meu",
    "mi",
    "my",
    "need",
    "niste",
    "o",
    "of",
    "on",
    "or",
    "pe",
    "pentru",
    "please",
    "sa",
    "se",
    "si",
    "some",
    "something",
    "sunt",
    "that",
    "the",
    "thing",
    "things",
    "this",
    "to",
    "tool",
    "tools",
    "un",
    "una",
    "unde",
    "va",
    "vrea",
    "vreau",
    "wanna",
    "want",
    "what",
    "why",
    "with",
    "you",
    "your",
];

fn deletes(word: &[char]) -> impl Iterator<Item = String> + '_ {
    (0..word.len()).map(|drop_at| word[..drop_at].iter().chain(&word[drop_at + 1..]).collect())
}

fn one_edit(a: &[char], b: &[char]) -> bool {
    let common = a.iter().zip(b).take_while(|(a, b)| a == b).count();
    let (a, b) = (&a[common..], &b[common..]);
    match (a.len().cmp(&b.len()), a, b) {
        (std::cmp::Ordering::Less, _, [_, rest @ ..]) => a == rest,
        (std::cmp::Ordering::Greater, [_, rest @ ..], _) => b == rest,
        (_, [_, a_tail @ ..], [_, b_tail @ ..]) if a_tail == b_tail => true,
        (_, [a0, a1, a_tail @ ..], [b0, b1, b_tail @ ..]) => {
            a0 == b1 && a1 == b0 && a_tail == b_tail
        }
        _ => false,
    }
}

impl Index {
    pub fn open(text: &str) -> Result<Self, String> {
        if text.len() > MAX_SNAPSHOT {
            return Err("The search list is too large for this preview.".into());
        }
        let mut lines = text.lines();
        if lines.next() != Some(HEADER) {
            return Err("This search list uses a different format.".into());
        }
        let mut index = Self {
            records: Vec::new(),
            topics: Vec::new(),
            ids: HashMap::new(),
            exact: HashMap::new(),
            words: BTreeMap::new(),
            spellings: HashMap::new(),
        };
        for (offset, line) in lines.enumerate() {
            let fields: Vec<_> = line.split('\t').collect();
            let valid = fields.len() == 6
                && fields[0]
                    .split_once(':')
                    .is_some_and(|(kind, name)| kind == fields[1] && !name.is_empty())
                && !fields[2].is_empty()
                && !line.chars().any(|ch| ch != '\t' && ch.is_control());
            if !valid {
                return Err(format!("Invalid search record on line {}.", offset + 2));
            }
            if index.ids.contains_key(fields[0]) {
                return Err(format!("Duplicate search record on line {}.", offset + 2));
            }
            if fields[1] == "topic" {
                index.topics.push(Topic {
                    label: fields[2].into(),
                    ids: fields[5].split('|').map(str::to_owned).collect(),
                });
                continue;
            }
            index.add(Record {
                id: fields[0].into(),
                kind: fields[1].into(),
                name: fields[2].into(),
                summary: fields[3].into(),
                aliases: fields[4]
                    .split('|')
                    .filter(|s| !s.is_empty())
                    .map(str::to_owned)
                    .collect(),
                reference: fields[5].into(),
            });
        }
        if index.records.is_empty() {
            return Err("The search list is empty.".into());
        }
        for (word, hits) in &index.words {
            let chars: Vec<_> = word.chars().collect();
            if (2..=33).contains(&chars.len()) && hits.iter().any(|&(_, weight)| weight == 8) {
                for signature in deletes(&chars).collect::<BTreeSet<_>>() {
                    index
                        .spellings
                        .entry(signature)
                        .or_default()
                        .push(word.clone());
                }
            }
        }
        Ok(index)
    }

    fn add(&mut self, record: Record) {
        let id = self.records.len();
        self.ids.insert(record.id.clone(), id);
        let names =
            std::iter::once(record.name.as_str()).chain(record.aliases.iter().map(String::as_str));
        let mut weights = HashMap::new();
        for name in names {
            let phrase = key(name);
            if !phrase.is_empty() {
                let ids = self.exact.entry(phrase).or_default();
                if ids.last() != Some(&id) {
                    ids.push(id);
                }
            }
            for word in tokens(name) {
                weights.insert(word, 8);
            }
        }
        for word in tokens(&record.summary) {
            weights.entry(word).or_insert(2);
        }
        for (word, weight) in weights {
            self.words.entry(word).or_default().push((id, weight));
        }
        self.records.push(record);
    }

    pub fn get(&self, id: &str) -> Option<&Record> {
        self.ids.get(id).map(|&position| &self.records[position])
    }

    pub fn topics(&self) -> &[Topic] {
        &self.topics
    }

    pub fn on_shelf(&self, topic: &Topic) -> Vec<&Record> {
        topic.ids.iter().filter_map(|id| self.get(id)).collect()
    }

    pub fn complete(&self, prefix: &str) -> Vec<&str> {
        if prefix.len() > MAX_QUERY {
            return Vec::new();
        }
        let prefix = key(prefix);
        if prefix.is_empty() {
            return Vec::new();
        }
        self.words
            .range(prefix.clone()..)
            .take_while(|(word, _)| word.starts_with(&prefix))
            .filter(|(_, hits)| hits.iter().any(|&(_, weight)| weight == 8))
            .take(LIMIT)
            .map(|(word, _)| word.as_str())
            .collect()
    }

    pub fn search(&self, query: &str, kind: Option<&str>) -> Search<'_> {
        if query.len() > MAX_QUERY {
            return Search {
                hits: Vec::new(),
                correction: None,
            };
        }
        if let Some(record) = self
            .get(query.trim())
            .filter(|r| kind.is_none_or(|k| k == r.kind))
        {
            return Search {
                hits: vec![record],
                correction: None,
            };
        }
        let words: BTreeSet<_> = tokens(query).filter(|word| meaningful(word)).collect();
        let hits = self.rank(query, &words, kind);
        let corrected: Vec<_> = tokens(query)
            .enumerate()
            .map(|(position, word)| {
                if position < 24 && words.contains(&word) && !self.words.contains_key(&word) {
                    self.spelling(&word, kind)
                        .or_else(|| self.other_ending(&word))
                        .unwrap_or(word)
                } else {
                    word
                }
            })
            .collect();
        let repaired_query = corrected.join(" ");
        let correction = (repaired_query != key(query)).then_some(repaired_query);
        if let Some(phrase) = &correction {
            let corrected_words = corrected
                .into_iter()
                .filter(|word| meaningful(word))
                .collect();
            let alternatives = self.rank(phrase, &corrected_words, kind);
            if !alternatives.is_empty() {
                return Search {
                    hits: alternatives,
                    correction,
                };
            }
        }
        Search {
            hits,
            correction: None,
        }
    }

    /// What fits a message somebody wrote to a model, who did not ask for a tool: each sentence is searched on its own,
    /// and a result counts only when a rare word of its name is in that sentence. Nothing is better than a guess here.
    pub fn offer(&self, message: &str) -> Vec<&Record> {
        let mut found: Vec<&Record> = Vec::new();
        if message.len() > MAX_MESSAGE {
            return found;
        }
        let parts = message.split(['\n', '?', '!', ';']);
        for sentence in parts.flat_map(|part| part.split(". ")) {
            let search = self.search(sentence, None);
            let said: BTreeSet<_> = tokens(search.correction.as_deref().unwrap_or(sentence))
                .filter(|word| meaningful(word))
                .collect();
            for record in search.hits {
                let names = std::iter::once(&record.name).chain(&record.aliases);
                let named: BTreeSet<_> = names.flat_map(|name| tokens(name)).collect();
                let rare = said.intersection(&named).any(|word| {
                    let hits = &self.words[word];
                    hits.iter().filter(|&&(_, weight)| weight == 8).count() <= RARE
                });
                if rare && found.len() < LIMIT && !found.iter().any(|r| r.id == record.id) {
                    found.push(record);
                }
            }
        }
        found
    }

    fn rank(&self, query: &str, words: &BTreeSet<String>, kind: Option<&str>) -> Vec<&Record> {
        let mut scores = HashMap::<usize, (u16, u16, u32)>::new();
        for word in words {
            if let Some(postings) = self.words.get(word) {
                let rarity = 512 / (1 + postings.len().ilog2());
                for &(id, weight) in postings {
                    let score = scores.entry(id).or_default();
                    score.1 += 1;
                    score.2 += u32::from(weight) * rarity;
                }
            }
        }
        if let Some(ids) = self.exact.get(&key(query)) {
            for id in ids {
                scores.entry(*id).or_default().0 = 1;
            }
        }
        let mut ranked: Vec<_> = scores
            .into_iter()
            .filter(|(id, _)| kind.is_none_or(|k| k == self.records[*id].kind))
            .collect();
        ranked.sort_unstable_by(|(a, sa), (b, sb)| {
            sb.cmp(sa)
                .then_with(|| self.records[*a].id.cmp(&self.records[*b].id))
        });
        let strongest = ranked.first().map_or(0, |(_, score)| score.1);
        // One word out of three or more is a guess, and a wrong answer costs more than none.
        if usize::from(strongest) * 2 < words.len() {
            ranked.retain(|(_, score)| score.0 > 0);
        }
        ranked
            .into_iter()
            .filter(|(_, score)| score.0 > 0 || score.1 >= strongest)
            .take(LIMIT)
            .map(|(id, _)| &self.records[id])
            .collect()
    }

    /// The same word with another ending ("discul": disc, "duplicates": duplicate), at most three letters apart.
    fn other_ending(&self, word: &str) -> Option<String> {
        let length = word.chars().count();
        if !(4..=32).contains(&length) {
            return None;
        }
        let named = |w: &str| {
            self.words.get(w).map_or(0, |hits| {
                hits.iter().filter(|&&(_, weight)| weight == 8).count()
            })
        };
        let shorter = (1..=3)
            .filter(|cut| length - cut >= 4)
            .map(|cut| word.chars().take(length - cut).collect());
        let longer = self
            .words
            .range(word.to_owned()..)
            .map(|(other, _)| other)
            .take_while(|other| other.starts_with(word))
            .filter(|other| other.chars().count() <= length + 3)
            .cloned();
        shorter
            .chain(longer)
            .map(|other: String| (named(&other), other))
            .filter(|(count, _)| *count > 0)
            .max_by(|(a, x), (b, y)| a.cmp(b).then_with(|| y.cmp(x)))
            .map(|(_, other)| other)
    }

    fn spelling(&self, word: &str, kind: Option<&str>) -> Option<String> {
        let input: Vec<_> = word.chars().collect();
        if !(3..=32).contains(&input.len()) {
            return None;
        }
        let signatures = std::iter::once(word.to_owned()).chain(deletes(&input));
        let mut candidates = BTreeSet::new();
        for signature in signatures {
            if self.words.contains_key(&signature) {
                candidates.insert(signature.clone());
            }
            if let Some(entries) = self.spellings.get(&signature) {
                candidates.extend(entries.iter().take(32).cloned());
            }
        }
        // Two words one edit away ("windos": window, windows): the one more things are called by.
        candidates
            .into_iter()
            .filter(|candidate| one_edit(&input, &candidate.chars().collect::<Vec<_>>()))
            .map(|candidate| {
                let named = self.words[&candidate]
                    .iter()
                    .filter(|&&(id, weight)| {
                        weight == 8 && kind.is_none_or(|k| k == self.records[id].kind)
                    })
                    .count();
                (named, candidate)
            })
            .filter(|(named, _)| *named > 0)
            .max_by(|(a, x), (b, y)| a.cmp(b).then_with(|| y.cmp(x)))
            .map(|(_, candidate)| candidate)
    }
}

fn json_string(out: &mut String, value: &str) {
    out.push('"');
    for ch in value.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            ch if ch.is_control() => {
                let _ = write!(out, "\\u{:04x}", ch as u32);
            }
            ch => out.push(ch),
        }
    }
    out.push('"');
}

impl Search<'_> {
    /// The model chooses a stable ID; callers use the same index to inspect it.
    pub fn compact_json(&self) -> String {
        let status = if self.hits.is_empty() {
            "no_match"
        } else if self.correction.is_some() {
            "suggestion"
        } else {
            "ok"
        };
        let mut results = String::new();
        for record in &self.hits {
            let mut row = String::from("{\"id\":");
            json_string(&mut row, &record.id);
            row.push_str(",\"label\":");
            let mut end = record.name.len().min(64);
            while !record.name.is_char_boundary(end) {
                end -= 1;
            }
            json_string(&mut row, &record.name[..end]);
            row.push('}');
            if results.len() + row.len() + 1 > 420 {
                break;
            }
            if !results.is_empty() {
                results.push(',');
            }
            results.push_str(&row);
        }
        let status = if !self.hits.is_empty() && results.is_empty() {
            "result_too_large"
        } else {
            status
        };
        let next = if status == "suggestion" {
            "confirm"
        } else if results.is_empty() {
            "browse"
        } else {
            "inspect"
        };
        format!("{{\"v\":1,\"status\":\"{status}\",\"next\":\"{next}\",\"results\":[{results}]}}")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const LIST: &str = "FIELDKIT-FIND\t1
command:tools list\tcommand\ttools list\tevery tool\ttools list\tx
build-recipe:app-windows\tbuild-recipe\tBuild app-windows\tx\tapp-windows|windows app\tx
pipeline:app-windows\tpipeline\tPlan app-windows\tx\tapp-windows\tx
tool:bh-window\ttool\tbh-window\tx\tbh-window\tx
tool:fan-test\ttool\tfan-test\tTry the fan\tfan-test\tx
tool:lmstudio-log\ttool\tlmstudio-log\tWhat the model server did\tlmstudio-log|why is my local model slow\tx
tool:overhead\ttool\toverhead\tTime an LLM costs in a build\toverhead\tx
tool:models-menu\ttool\tmodels-menu\tEvery model\tchoose an llm|models-menu\tx
tool:thermal-monitor\ttool\tthermal-monitor\tTemperatures\tmy computer gets too hot|thermal-monitor\tx
";

    fn first(query: &str) -> String {
        let index = Index::open(LIST).unwrap();
        let found = index.search(query, None);
        found.hits.first().map_or(String::new(), |r| r.id.clone())
    }

    #[test]
    fn the_audited_queries_find_the_right_thing_first() {
        assert_eq!(first("tool lmstudio"), "tool:lmstudio-log");
        assert_eq!(first("LLM"), "tool:models-menu");
        assert_eq!(first("my computer gets too hot"), "tool:thermal-monitor");
        assert_eq!(first("why is my local model slow"), "tool:lmstudio-log");
    }

    #[test]
    fn a_misspelt_word_is_corrected_and_said() {
        let index = Index::open(LIST).unwrap();
        let found = index.search("fna", None);
        assert_eq!(found.correction.as_deref(), Some("fan"));
        assert_eq!(found.hits[0].id, "tool:fan-test");
        assert!(found.compact_json().contains("\"status\":\"suggestion\""));
        let two = index.search("windos", None);
        assert_eq!(two.correction.as_deref(), Some("windows"));
    }

    #[test]
    fn marks_endings_and_little_words_do_not_matter() {
        let list = format!("{LIST}tool:size\ttool\tsize\tFolders\tcurăț discul|ce ocupă loc pe disc\tx\n");
        let index = Index::open(&list).unwrap();
        for query in ["ce ocupa loc pe disc", "vreau sa curat discul", "discuri"] {
            let found = index.search(query, None);
            assert_eq!(found.hits.first().map(|r| r.id.as_str()), Some("tool:size"), "{query}");
        }
    }

    #[test]
    fn one_word_out_of_three_is_not_an_answer() {
        let index = Index::open(LIST).unwrap();
        assert!(index.search("bake bread computer", None).hits.is_empty());
    }

    #[test]
    fn a_message_is_offered_only_what_it_names() {
        let mut list = LIST.to_owned();
        for n in 0..=RARE {
            list += &format!("tool:write-{n}\ttool\twrite-{n}\tx\twrite\tx\n");
        }
        let index = Index::open(&list).unwrap();
        let ids = |message: &str| index.offer(message).iter().map(|r| r.id.clone()).collect::<Vec<_>>();
        // Each sentence on its own: as one question, the first hides the second.
        let long = "I had breakfast late and then went for a long walk outside. My computer gets too hot!";
        assert!(index.search(long, None).hits.is_empty());
        assert_eq!(ids(long), ["tool:thermal-monitor"]);
        // A word in many names, or only in a summary, points at nothing.
        assert!(!index.search("write", None).hits.is_empty() && ids("write").is_empty());
        assert!(!index.search("temperatures", None).hits.is_empty() && ids("temperatures").is_empty());
        assert!(ids(&"fan test\n".repeat(MAX_MESSAGE)).is_empty());
        assert_eq!(ids("fan test? fan test?"), ["tool:fan-test"]);
    }

    #[test]
    fn a_topic_is_a_shelf_and_never_a_result() {
        let list = format!("{LIST}topic:heat\ttopic\tMy zebra\t\t\ttool:fan-test|tool:gone\n");
        let index = Index::open(&list).unwrap();
        assert!(index.search("zebra", None).hits.is_empty());
        let shelf = index.on_shelf(&index.topics()[0]);
        assert_eq!(shelf.iter().map(|r| r.id.as_str()).collect::<Vec<_>>(), ["tool:fan-test"]);
    }

    #[test]
    fn nothing_close_says_so_and_the_answer_stays_small() {
        let index = Index::open(LIST).unwrap();
        let none = index.search("zzzzqqqq", None);
        assert!(none.hits.is_empty() && none.compact_json().contains("no_match"));
        for query in ["model", "tool", "computer", ""] {
            assert!(index.search(query, None).compact_json().len() < 512);
        }
    }

    #[test]
    fn a_broken_list_is_refused() {
        for bad in ["", "FIELDKIT-FIND\t2\n", "FIELDKIT-FIND\t1\n", "FIELDKIT-FIND\t1\ntool:a\ttool\ta\n"] {
            assert!(Index::open(bad).is_err(), "{bad:?}");
        }
        assert!(Index::open(&format!("{LIST}tool:fan-test\ttool\tx\tx\tx\tx\n")).is_err());
    }
}
